"""Inteiro teor do acórdão pela movimentação do processo no cposg do eSAJ.

Serve a quem tem o número do processo e a data de julgamento, mas não o
``cd_acordao`` do cjsg. No TJAC, no TJAL e no TJAM, é a única rota: a direta do cjsg
(``cjsg/getArquivo.do?cdAcordao=...``, em :mod:`.acordao_cjsg`) pede
reCAPTCHA. No TJSP, a direta funciona e é a de ``baixar_acordao``; esta fica
como ``baixar_acordao_por_processo``. Esta rota, a mesma de
``tjsp_baixar_acordaos_cposg`` no pacote R ``tjsp`` de jjesusfilho, funciona
sem login e sem captcha:

1. ``<cposg>/search.do`` com o número CNJ devolve a página do processo ou o
   modal de incidentes (apelação e embargos têm ``cdProcesso``
   próprio no TJSP e no TJAL);
2. as movimentações trazem links ``a.linkMovVincProc`` com ``cdDocumento``;
   vêm na página do processo (``#tabelaTodasMovimentacoes``, no TJAC e no
   TJAM) ou em ``carregarMovimentacoesAjax.do``, paginado por ``cursor``,
   quando a página só traz ``#containerMovimentacoesAjax`` vazio (no TJSP e,
   desde dezembro de 2026, no TJAL; sonda de 2026-12-23). A rota se escolhe
   pela página, e não pelo tribunal: o TJAL passou de uma à outra sem aviso;
3. ``verificarAcessoMovimentacao.do`` devolve, em texto, a URL da pasta
   digital do documento, ou a janela de senha quando o documento é restrito;
4. a pasta traz ``"parametros":"..."``, com o tipo do documento
   (``deTipoDocDigital``), e ``pastadigital/getPDF.do?<parametros>`` devolve
   o PDF do documento inteiro.

O ``verificarAcessoMovimentacao.do`` do TJSP só libera documento que a sessão
já listou (probe 2026-10: o mesmo ``cdDocumento`` devolve uma página HTML em
vez da URL quando a página de movimentações que o contém não foi carregada).
Por isso as movimentações são carregadas antes de qualquer verificação.

O documento se escolhe pelas datas e pelo tipo da linha do cjsg, com a regra de
:mod:`.escolha_da_decisao`. Sem documento que corresponda, a linha sai
``sem_acordao``, em vez de levar outra decisão do processo (#1341).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, cast

import requests

from juscraper.common.sob_demanda import pd

from ...common.caminhos import safe_path_component
from ...common.celula import celula_vazia, texto_da_celula
from ...common.cnj import clean_cnj, format_cnj
from ...common.datas import ler_data_br, ler_data_usuario
from ...core.download import COLUNA_CAMINHO_ACORDAO, RespostaSemPdfError, gravar_arquivo, pdf_ja_baixado
from ...core.exceptions import PaginaInesperadaError, _RecriaSemInit
from ...core.failures import (
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_ACORDAO,
    ErroComMotivo,
    falha_propaga,
)
from ...core.failures import EntradaInvalidaError as _EntradaInvalida
from ...core.html import HtmlElement, css_first, element_text
from ...utils.lote import DownloadEmLote, baixar_em_lote, codigo_da_celula, rotulo_da_linha
from ...utils.pagination import Chamada
from .base import EsajSearchScraper
from .escolha_da_decisao import TIPOS_DECISAO, DecisaoDaLinha, por_que_nao_e_o_acordao
from .pasta import conteudo_pdf, parse_parametros_pasta, tipo_documento
from .processo import (
    SINAL_NAO_ENCONTRADO,
    datas_dos_julgamentos,
    linhas_movimentacao,
    paginas_movimentacoes,
    processos_da_busca,
    rota_das_movimentacoes,
)
from .schemas import InputBaixarAcordaosEsaj, TipoDecisao

logger = logging.getLogger("juscraper._esaj.acordao")


class AcordaoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """Base dos casos em que a rota responde, mas não entrega o acórdão.

    ``motivo`` é o valor que :meth:`EsajAcordaoScraper.baixar_acordaos_por_processo`
    grava na coluna ``motivo_falha``.
    """

    def __init__(self, processo: str, mensagem: str) -> None:
        self.processo = processo
        super().__init__(f"Processo {processo}: {mensagem}")


class ProcessoNaoEncontradoError(AcordaoIndisponivelError):
    """A consulta pública de 2º grau não mostra o processo.

    O eSAJ responde igual para número inexistente e para processo em segredo
    de justiça, que não aparece na consulta pública; a mensagem cita os dois.
    """

    motivo = MOTIVO_NAO_ENCONTRADO


class AcordaoNaoEncontradoError(AcordaoIndisponivelError):
    """Nenhum documento acessível corresponde à decisão da linha, acórdão ou monocrática."""

    motivo = MOTIVO_SEM_ACORDAO


class RespostaNaoPdfError(AcordaoIndisponivelError, RespostaSemPdfError):
    """``getPDF.do`` respondeu com algo que não começa por ``%PDF-``; nada é gravado."""


class RespostaInesperadaError(AcordaoIndisponivelError):
    """Página do cposg ou da pasta fora do formato conhecido.

    Inclui o ``verificarAcessoMovimentacao.do`` que não devolve URL nem pede
    senha. Pular esse documento levaria ao acórdão seguinte do processo, que
    não é o da linha do cjsg; por isso a busca para.
    """

    motivo = MOTIVO_RESPOSTA_INESPERADA


class EntradaInvalidaError(_EntradaInvalida):
    """``processo`` ou ``data_julgamento`` da linha não servem para a consulta.

    Herda de ``ValueError`` porque é erro de argumento em :meth:`EsajAcordaoScraper.baixar_acordao_por_processo`;
    :meth:`EsajAcordaoScraper.baixar_acordaos_por_processo` o converte em linha de falha. Só a
    validação deste módulo o levanta, então ``ValueError`` de outra origem não vira
    motivo de linha.
    """


def _avisar_com_senha_antes(cnj: str, restritos: int, escolhido: Movimentacao, data: date) -> None:
    """Avisa quando ``restritos`` documentos com senha foram olhados antes do escolhido: pode ser um deles."""
    if restritos:
        logger.warning(
            "%s: %d documento(s) com senha pulado(s) antes do documento %s; o devolvido "
            "pode não ser o da data %s, se o da data estava entre eles.",
            cnj,
            restritos,
            escolhido.cd_documento,
            f"{data:%d/%m/%Y}",
        )


class _DocumentoRestritoError(Exception):
    """O ``verificarAcessoMovimentacao.do`` pediu a senha do processo."""


@dataclass(frozen=True)
class Movimentacao:
    """Movimentação com documento vinculado.

    ``ordem`` é a posição na listagem do processo ``cd_processo``, que o eSAJ
    ordena da mais nova para a mais antiga; desempata movimentações do mesmo
    dia dentro dele. Entre processos (incidentes) ela não se compara.
    """

    cd_processo: str
    data: date
    cd_documento: str
    descricao: str
    ordem: int


def _inesperada(tribunal: str, etapa: str, problema: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"{tribunal} {etapa}: {problema}.", tribunal=tribunal, etapa=etapa)


def _data_da_linha(linha: HtmlElement, tribunal: str, etapa: str) -> date:
    """Data de ``td.dataMovimentacaoProcesso``; célula ausente ou sem data ``DD/MM/AAAA`` válida é página inesperada."""
    celula = css_first(linha, "td.dataMovimentacaoProcesso")
    if celula is None:
        raise _inesperada(tribunal, etapa, "linha de movimentação sem célula de data")
    texto = element_text(celula, strip=True)
    data = ler_data_br(texto)
    if data is None:
        raise _inesperada(tribunal, etapa, f"linha de movimentação com data fora de DD/MM/AAAA ({texto!r})")
    return data


def parse_movimentacoes(
    html: str, cd_processo: str, tribunal: str, *, inicio: int = 0
) -> tuple[list[Movimentacao], list[date]]:
    """Movimentações com documento e as datas de todas as linhas, com ou sem documento, na ordem da página.

    ``inicio`` desloca ``ordem`` nas páginas seguintes.

    Raises:
        PaginaInesperadaError: Linha sem data legível, ou link de documento
            sem ``cddocumento``.
        ValueError: ``cddocumento`` impróprio para nome de arquivo (ver
            :func:`~juscraper.common.caminhos.safe_path_component`).
    """
    etapa = f"movimentações do cdProcesso {cd_processo}"
    movimentacoes: list[Movimentacao] = []
    datas: list[date] = []
    for ordem, linha in enumerate(linhas_movimentacao(html), start=inicio):
        data = _data_da_linha(linha, tribunal, etapa)
        datas.append(data)
        # O TJSP põe o mesmo link no ícone e na descrição; a descrição basta.
        link = css_first(linha, "td.descricaoMovimentacaoProcesso a.linkMovVincProc")
        if link is None:
            continue
        cd_documento = link.get("cddocumento")
        if not cd_documento:
            raise _inesperada(tribunal, etapa, "link de documento sem cddocumento")
        movimentacoes.append(
            Movimentacao(
                cd_processo=cd_processo,
                data=data,
                cd_documento=safe_path_component(cd_documento, field="cdDocumento"),
                descricao=element_text(link, " ", strip=True),
                ordem=ordem,
            )
        )
    return movimentacoes, datas


@contextmanager
def _resposta_inesperada(cnj: str) -> Generator[None, None, None]:
    """Troca o ``PaginaInesperadaError`` pelo erro do acórdão por processo, :class:`RespostaInesperadaError`.

    É o erro que :meth:`EsajAcordaoScraper.baixar_acordao_por_processo`
    documenta para a página fora do formato conhecido, ao lado dos outros
    :class:`AcordaoIndisponivelError`.
    """
    try:
        yield
    except PaginaInesperadaError as erro:
        raise RespostaInesperadaError(cnj, str(erro)) from erro


def codigo_da_linha(campo: str, valor: object, formato: re.Pattern[str], origem: str) -> str:
    """Código de uma coluna do cjsg ou do cjpg, validado contra o formato que o eSAJ usa.

    A célula é lida por :func:`~juscraper.common.celula.texto_da_celula`: aceita
    o ``float`` inteiro (``3834193.0``, também o do numpy), que a coluna
    numérica vira ao voltar de CSV ou parquet com alguma célula vazia, e
    recusa o ``bool``. A célula vazia é ``""``, que ``formato`` aceita ou não.

    Raises:
        EntradaInvalidaError: Valor vazio, ``bool`` ou fora de ``formato``.
    """
    erro = EntradaInvalidaError(f"{campo} inválido: {valor!r}. Use o valor da coluna {campo} do {origem}.")
    return codigo_da_celula(valor, formato.fullmatch, erro)


def _como_data(valor: object, campo: str) -> date:
    """A data ``campo`` do usuário nos formatos de :func:`ler_data_usuario`."""
    data = ler_data_usuario(valor)
    if data is None:
        raise EntradaInvalidaError(f"{campo} inválida: {valor!r}. Use DD/MM/AAAA ou date.")
    return data


def _como_tipo(valor: object) -> TipoDecisao | None:
    """``tipo_decisao`` da linha; a célula vazia é ``None``."""
    if celula_vazia(valor):
        return None
    if valor not in TIPOS_DECISAO:
        raise EntradaInvalidaError(f'tipo_decisao inválido: {valor!r}. Use "acordao" ou "monocratica".')
    return cast("TipoDecisao", valor)


def _como_cnj(valor: object) -> str:
    """Número CNJ formatado; ``str`` ou ``int``, com ou sem máscara."""
    if celula_vazia(valor) or len(clean_cnj(str(valor))) != 20:
        raise EntradaInvalidaError(f"processo inválido: {valor!r}. Use o número CNJ de 20 dígitos.")
    return format_cnj(str(valor))


def so_do_esaj(baixar: Callable[[Any], str], fontes: frozenset[str]) -> Callable[[Any], str]:
    """``baixar`` da linha do download em lote, com a linha cuja ``fonte`` está em ``fontes`` recusada sem pedido.

    É o ``FONTES_FORA_DO_ESAJ`` do raspador (a linha do eproc no TJSP): o
    documento dela não está no eSAJ. A célula ``fonte`` se lê por
    :func:`~juscraper.common.celula.texto_da_celula`; a tabela sem a coluna vai
    toda a ``baixar``.

    Raises:
        EntradaInvalidaError: A ``fonte`` da linha está em ``fontes``.
    """

    def baixar_do_esaj(linha: object) -> str:
        if (fonte := texto_da_celula(getattr(linha, "fonte", None))) in fontes:
            raise EntradaInvalidaError(f"decisão do {fonte}, cujo documento não está no eSAJ.")
        return baixar(linha)

    return baixar_do_esaj


def _sem_turma_recursal(baixar: Callable[[Any], str]) -> Callable[[Any], str]:
    """``baixar`` com a linha de turma recursal (a coluna ``instancia``) recusada sem pedido.

    Raises:
        EntradaInvalidaError: A decisão é de turma recursal.
    """

    def baixar_do_tribunal(linha: object) -> str:
        if texto_da_celula(getattr(linha, "instancia", None)) == "turma_recursal":
            raise EntradaInvalidaError("decisão de turma recursal, que não está na consulta de 2º grau.")
        return baixar(linha)

    return baixar_do_tribunal


# O que a checagem de empate entre incidentes engole: ela roda depois do PDF gravado.
_LOTE_ACORDAO = DownloadEmLote(
    origem="cjsg",
    colunas=("processo", "data_julgamento"),
    opcionais=("data_publicacao", "tipo_decisao"),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de acórdão",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo"),
    sinal_nao_encontrado=SINAL_NAO_ENCONTRADO,
)


class _Documentos:
    """Os documentos do processo, abertos uma vez cada, e a escolha do que é o da linha."""

    def __init__(
        self,
        linha: DecisaoDaLinha,
        diretorio: Path,
        tipos_de_acordao: frozenset[str],
        abrir: Callable[[Movimentacao], str | None],
    ) -> None:
        self._linha = linha
        self._tipos_de_acordao = tipos_de_acordao
        self._abrir = abrir
        # Uma pasta por tipo: o PDF que já está nela dispensa abrir o documento para saber se é acórdão ou monocrática.
        self._pasta = diretorio / ("monocraticas" if linha.monocratica else "acordaos")
        self._abertos: dict[Movimentacao, str | None] = {}

    def destino(self, mov: Movimentacao) -> Path:
        """``<pasta do tipo>/<cnj>_<cdProcesso>_<cdDocumento>.pdf``, que só se conhece com o documento."""
        return self._pasta / f"{clean_cnj(self._linha.cnj)}_{mov.cd_processo}_{mov.cd_documento}.pdf"

    def parametros(self, mov: Movimentacao) -> str | None:
        """``parametros`` da pasta digital do documento; ``None`` se ele pede senha."""
        if mov not in self._abertos:
            self._abertos[mov] = self._abrir(mov)
        return self._abertos[mov]

    @property
    def restritos(self) -> int:
        """Quantos dos documentos abertos pediram senha."""
        return sum(parametros is None for parametros in self._abertos.values())

    def acordao(self, candidatas: list[Movimentacao], julgados: list[date]) -> Movimentacao:
        """O acórdão da linha entre as ``candidatas``, em ordem de data.

        Raises:
            AcordaoNaoEncontradoError: Nenhum, ou só o de outro julgamento do processo.
        """
        publicacao = self._linha.dia_da_publicacao
        # O dia da publicação primeiro; a ordenação é estável, e os outros dias seguem em ordem.
        achado = next(self._do_tipo(sorted(candidatas, key=lambda mov: mov.data != publicacao)), None)
        if achado is None:
            raise self._nao_encontrado("nenhum documento de acórdão acessível nas movimentações")
        if achado.data == publicacao:
            return achado
        monocraticas = {mov.data for mov, parametros in self._abertos.items() if _e_monocratica(parametros)}
        if motivo := por_que_nao_e_o_acordao(self._linha, achado.data, julgados, monocraticas):
            raise self._nao_encontrado(f"nenhum acórdão que corresponda à linha: {motivo}")
        return achado

    def monocratica(self, candidatas: list[Movimentacao]) -> Movimentacao:
        """A monocrática da linha entre as ``candidatas``.

        Raises:
            AcordaoNaoEncontradoError: Nenhuma nos dias em que ela deve estar, ou mais de uma no mesmo dia.
        """
        for dia in self._linha.dias_da_monocratica():
            achados = list(self._do_tipo(m for m in candidatas if m.data == dia))
            if len(achados) > 1:
                raise self._nao_encontrado(
                    f"{len(achados)} decisões monocráticas em {dia:%d/%m/%Y}, e a linha não diz qual delas é a sua"
                )
            if achados:
                return achados[0]
        raise self._nao_encontrado("nenhuma decisão monocrática acessível nas datas da linha")

    def _do_tipo(self, movs: Iterable[Movimentacao]) -> Iterator[Movimentacao]:
        """Os ``movs`` cujo documento é do tipo da linha, abertos um a um; o já baixado não se abre."""
        for mov in movs:
            if pdf_ja_baixado(self.destino(mov)) or self._e_do_tipo(self.parametros(mov)):
                yield mov

    def _e_do_tipo(self, parametros: str | None) -> bool:
        if self._linha.monocratica:
            return _e_monocratica(parametros)
        return parametros is not None and tipo_documento(parametros) in self._tipos_de_acordao

    def _nao_encontrado(self, problema: str) -> AcordaoNaoEncontradoError:
        linha = self._linha
        datas = f"julgamento em {linha.julgamento:%d/%m/%Y}"
        if linha.publicacao is not None:
            datas += f", publicação em {linha.publicacao:%d/%m/%Y}"
        mensagem = f"{problema} ({datas}; {len(self._abertos)} documento(s) olhado(s))."
        if restritos := self.restritos:
            mensagem += (
                f" {restritos} pede(m) a senha do processo, exigida em segredo de "
                "justiça e em peças restritas; a decisão pode estar entre eles."
            )
        if linha.tipo is None:
            mensagem += (
                " Sem tipo_decisao, só acórdão é procurado; passe a data_publicacao e o tipo_decisao da linha do cjsg."
            )
        return AcordaoNaoEncontradoError(linha.cnj, mensagem)


def _e_monocratica(parametros: str | None) -> bool:
    """O documento é uma decisão monocrática.

    O ``deTipoDocDigital`` dela é "Decisão" no TJAL e "Decisão Monocrática
    Terminativa" no TJAM e no TJSP, com "Com Resolução de Mérito" ou "Sem
    Resolução de Mérito" no TJAC (sonda de 24/12/2026).
    """
    return parametros is not None and tipo_documento(parametros).startswith("Decisão")


class EsajAcordaoScraper(EsajSearchScraper):
    """Base eSAJ que baixa o PDF da decisão, acórdão ou monocrática, de linhas do cjsg; ver o docstring do módulo.

    Atributos que o tribunal define:
        CPOSG_PATH: Caminho da consulta de 2º grau, relativo a ``BASE_URL``
            (``"cposg5/"`` no TJAC, onde ``cposg/`` responde 503, e no
            TJAL, onde ``cposg/`` serve o "Portal de Serviços" sem a consulta;
            ``"cposgcr/"`` no TJAM, onde ``cposg/`` responde 503 e ``cposg5/``
            leva ao login do portal).
        TIPOS_DOCUMENTO_ACORDAO: Valores de ``deTipoDocDigital`` aceitos como
            acórdão. O TJAC tipa o acórdão de embargos como "Embargos de
            Declaração" (probe 2026-10, processo 0700021-98.2018.8.01.0001).
    """

    CPOSG_PATH: ClassVar[str]
    TIPOS_DOCUMENTO_ACORDAO: ClassVar[frozenset[str]] = frozenset({"Acórdão"})

    def baixar_acordao_por_processo(
        self,
        processo: str,
        data_julgamento: str | date,
        diretorio: str | Path | None = None,
        *,
        data_publicacao: str | date | None = None,
        tipo_decisao: TipoDecisao | None = None,
    ) -> str:
        """Baixa o PDF da decisão de uma linha do cjsg, acórdão ou monocrática, pela movimentação do processo.

        Sem login e sem captcha. Devolve o PDF como o tribunal o publica; a
        extração de texto fica com quem usa a biblioteca. Passe os quatro
        valores da linha do cjsg: a ``data_publicacao`` é o que identifica o
        documento quando o processo tem mais de uma decisão, porque o portal
        repete a ``data_julgamento`` da primeira em monocráticas dadas depois.
        O documento que não corresponde à linha não é entregue.

        O PDF escolhido que já está no destino (o arquivo começa com
        ``%PDF-``) volta sem pedir a pasta nem o PDF de novo; o processo ainda
        é consultado, para achar o documento. O arquivo que não começa com
        ``%PDF-`` (vazio, uma página HTML) é baixado outra vez. No TJSP, a
        decisão do eproc (``fonte="eproc"`` no cjsg) não está na consulta de
        2º grau do eSAJ, nem a do Colégio Recursal: o processo sai não
        encontrado ou sem acórdão. A do Colégio se baixa por ``baixar_acordaos``.

        Args:
            processo: Número CNJ, como na coluna ``processo`` do cjsg.
            data_julgamento: ``DD/MM/AAAA`` ou ``date``, como na
                coluna ``data_julgamento`` do cjsg. Nenhum documento anterior a
                ela é olhado.
            diretorio: Pasta de destino. Default
                :attr:`download_path`. O acórdão vai para
                ``<diretorio>/acordaos/<cnj>_<cdProcesso>_<cdDocumento>.pdf``, e
                a monocrática, para ``<diretorio>/monocraticas/``, com o mesmo nome.
            data_publicacao: Como na coluna ``data_publicacao`` do cjsg. Vale o
                documento desse dia; a monocrática, sem ele, a de até três dias
                antes. O acórdão que não estiver ali, ou sem ``data_publicacao``, é o
                primeiro a partir de ``data_julgamento``, desde que o processo
                não tenha outro julgamento entre os dois; a monocrática sem
                ``data_publicacao`` só vale no dia do julgamento. No empate de
                data entre acórdãos de incidentes, vale o que a busca lista
                primeiro, e um aviso no log cita o do outro; entre monocráticas
                do mesmo dia, nenhuma é entregue.
            tipo_decisao: ``"acordao"`` ou ``"monocratica"``, como na coluna
                ``tipo_decisao`` do cjsg. Sem ele, só acórdão é entregue, e não
                quando os documentos indicam que a linha é de monocrática.

        Raises:
            EntradaInvalidaError: ``processo`` sem 20 dígitos,
                ``data_julgamento`` vazia (``None``, ``NaN``, ``NaT``), data
                fora dos formatos aceitos ou impossível (31/02), ou
                ``tipo_decisao`` desconhecido. Herda de ``ValueError``.
            ProcessoNaoEncontradoError: Número inexistente ou processo em
                segredo de justiça (o eSAJ não distingue os dois).
            AcordaoNaoEncontradoError: Nenhum documento acessível corresponde à
                decisão da linha.
            RespostaNaoPdfError: ``getPDF.do`` respondeu sem ``%PDF-``.
            RespostaInesperadaError: Página do cposg ou da pasta fora do formato
                conhecido; a busca para em vez de cair na decisão seguinte.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> caminho = tjsp.baixar_acordao_por_processo("1001667-32.2025.8.26.0356", "13/10/2026")
        """
        julgamento = _como_data(data_julgamento, "data_julgamento")
        publicacao = None if celula_vazia(data_publicacao) else _como_data(data_publicacao, "data_publicacao")
        linha = DecisaoDaLinha(_como_cnj(processo), julgamento, publicacao, _como_tipo(tipo_decisao))
        candidatas, julgados = self._documentos_do_processo(linha)
        documentos = _Documentos(
            linha,
            Path(diretorio or self.download_path),
            self.TIPOS_DOCUMENTO_ACORDAO,
            partial(self._parametros_da_pasta, linha.cnj),
        )
        escolhido = (
            documentos.monocratica(candidatas) if linha.monocratica else documentos.acordao(candidatas, julgados)
        )
        _avisar_com_senha_antes(linha.cnj, documentos.restritos, escolhido, julgamento)
        destino = documentos.destino(escolhido)
        if pdf_ja_baixado(destino):
            return str(destino)
        caminho = self._gravar_pdf(linha.cnj, escolhido, documentos.parametros(escolhido) or "", destino)
        if not linha.monocratica:
            self._conferir_empate_depois_de_gravar(linha.cnj, escolhido, candidatas[candidatas.index(escolhido) + 1 :])
        return caminho

    def _documentos_do_processo(self, linha: DecisaoDaLinha) -> tuple[list[Movimentacao], list[date]]:
        """As movimentações em que o documento da linha pode estar, em ordem, e as datas dos julgamentos do processo."""
        desde = min(linha.dias_da_monocratica()) if linha.monocratica else linha.julgamento
        # As páginas do cposg são conferidas ao ser lidas; a fora do formato vira RespostaInesperadaError.
        with _resposta_inesperada(linha.cnj):
            paginas = self._abrir_processo(linha.cnj)
            movimentacoes = [
                m for cd, html in paginas for m in self._carregar_movimentacoes(cd, html, desde)
            ]
        # Incidente na ordem da busca entre data e ``ordem``: ``ordem`` só se
        # compara dentro do mesmo processo, e o empate de data entre incidentes
        # precisa de regra fixa.
        incidente = {cd: i for i, (cd, _) in enumerate(paginas)}
        candidatas = sorted(
            (m for m in movimentacoes if m.data >= desde),
            key=lambda m: (m.data, incidente[m.cd_processo], -m.ordem),
        )
        return candidatas, [data for _, html in paginas for data in datas_dos_julgamentos(html)]

    def _conferir_empate_depois_de_gravar(
        self, cnj: str, escolhido: Movimentacao, seguintes: list[Movimentacao]
    ) -> None:
        """:meth:`_avisar_empate_entre_incidentes` sem custar o acórdão já gravado.

        A falha dos pedidos do aviso fica no log; só a que propaga sobe. O
        bloqueio não custa o acórdão gravado: o item seguinte o encontra.

        Raises:
            Exception: A falha que a matriz de falhas manda propagar (``falha_propaga``), como veio.
        """
        try:
            self._avisar_empate_entre_incidentes(cnj, escolhido, seguintes)
        except Exception as erro:
            if falha_propaga(erro):
                raise
            logger.debug("%s: checagem de empate entre incidentes falhou: %s", cnj, erro)

    def baixar_acordaos_por_processo(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF da decisão de cada linha do cjsg; ver :meth:`baixar_acordao_por_processo`.

        Args:
            cjsg: Saída de ``cjsg``, de acórdãos ou de monocráticas, ou
                qualquer tabela com as colunas ``processo`` e
                ``data_julgamento``. As colunas ``data_publicacao`` e
                ``tipo_decisao``, que a saída do ``cjsg`` traz, dizem qual
                documento é o da linha; sem elas, a linha de monocrática não é
                baixada, e o acórdão se escolhe só pela data de julgamento.
            diretorio: Pasta de destino. Default :attr:`download_path`.
            retomada: Pasta da coleta retomável. Com ela, cada linha vai para a
                pasta assim que baixada, e repetir a chamada com a mesma tabela e
                a mesma pasta baixa só as que faltam, que falharam por motivo
                passageiro (a de falha definitiva, como ``nao_encontrado``, fica) ou
                cujo PDF não está mais no caminho gravado; a
                tabela devolvida é a da pasta, com índice novo. A pasta com
                outra tabela levanta ``PastaRecusadaError`` antes de qualquer
                pedido. Ver ``docs/api-conventions.md`` > "Coleta retomável".

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.

        Returns:
            As linhas de entrada com ``caminho_acordao`` (``None``
                quando falhou) e ``motivo_falha``. O motivo é ``entrada_invalida``,
                ``nao_encontrado``, ``sem_acordao``, ``nao_pdf``,
                ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`; as falhas saem
                também num único ``UserWarning`` ao fim. O primeiro
                ``bloqueio_anti_bot`` encerra o lote: as linhas seguintes saem
                com o mesmo motivo, sem pedido ao tribunal. O mesmo vale para
                o ``erro_de_gravacao``, do PDF que chegou e não pôde ser
                gravado (disco cheio, pasta sem permissão). No TJSP, a linha
                que veio do eproc (``fonte="eproc"``) sai com
                ``entrada_invalida``, sem pedido: o acórdão dela não está no
                eSAJ. A conferência lê a coluna ``fonte``; sem ela, a linha
                do eproc vai ao eSAJ. A do Colégio Recursal
                (``instancia="turma_recursal"``) também sai com
                ``entrada_invalida``, sem pedido: baixe-a por
                ``baixar_acordaos``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal com esta rota
            >>> cjsg = tjac.cjsg("dano moral", paginas=1)
            >>> cjsg = tjac.baixar_acordaos_por_processo(cjsg, diretorio="acordaos")
        """
        inp = InputBaixarAcordaosEsaj(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        por_processo = so_do_esaj(
            lambda linha: self.baixar_acordao_por_processo(
                linha.processo,
                linha.data_julgamento,
                inp.diretorio,
                # Só a saída do cjsg traz as duas; a tabela feita à mão pode não ter.
                data_publicacao=getattr(linha, "data_publicacao", None),
                tipo_decisao=getattr(linha, "tipo_decisao", None),
            ),
            self.FONTES_FORA_DO_ESAJ,
        )
        return baixar_em_lote(
            inp.cjsg,
            por_processo if self.TURMAS_RECURSAIS_NO_CPOSG else _sem_turma_recursal(por_processo),
            _LOTE_ACORDAO,
            Chamada(self.tribunal_name, f"{type(self).__name__}.baixar_acordaos_por_processo"),
            inp=inp,
        )

    def _abrir_processo(self, cnj: str) -> list[tuple[str, str]]:
        """``(cdProcesso, html da página)`` de cada processo que a busca devolve, conferidos.

        Raises:
            ProcessoNaoEncontradoError: Quando a consulta diz que não há informações.
            PaginaInesperadaError: Busca ou ``show.do`` fora do formato
                (:func:`~juscraper.courts._esaj.processo.processos_da_busca`).
        """
        paginas = processos_da_busca(self._get_espacado, f"{self.BASE_URL}{self.CPOSG_PATH}", cnj, self.tribunal_name)
        if paginas is None:
            raise ProcessoNaoEncontradoError(
                cnj,
                "a consulta de 2º grau não o encontra. O número pode não existir no "
                "tribunal, ou o processo está em segredo de justiça, que o eSAJ não "
                "mostra na consulta pública.",
            )
        return paginas

    def _carregar_movimentacoes(self, cd_processo: str, html_processo: str, desde: date) -> list[Movimentacao]:
        """Movimentações com documento, da página do processo ou do ``carregarMovimentacoesAjax.do``.

        A página com ``#tabelaTodasMovimentacoes`` traz a lista inteira. A que
        só tem ``#containerMovimentacoesAjax`` a carrega à parte, paginada da
        mais nova para a mais antiga: quando uma página termina antes de
        ``desde``, as seguintes não têm candidato. A página sem nenhum dos
        dois levanta ``PaginaInesperadaError``, em vez de passar por processo
        sem documento. Página sem linhas que anuncia outra, ou cursor
        repetido, também: seguir o cursor não avançaria. A linha de
        movimentação sem data legível também, com ou sem documento.
        """
        tribunal = self.tribunal_name
        rota = rota_das_movimentacoes(html_processo)
        if rota is None:
            raise _inesperada(
                tribunal,
                f"página do cdProcesso {cd_processo}",
                "sem a tabela de movimentações (#tabelaTodasMovimentacoes) e sem o container "
                "que as carrega à parte (#containerMovimentacoesAjax)",
            )
        if rota == "pagina":
            return parse_movimentacoes(html_processo, cd_processo, tribunal)[0]
        movimentacoes: list[Movimentacao] = []
        linhas = 0
        url = f"{self.BASE_URL}{self.CPOSG_PATH}carregarMovimentacoesAjax.do"
        for html in paginas_movimentacoes(self._get_espacado, url, cd_processo, tribunal):
            pagina, datas = parse_movimentacoes(html, cd_processo, tribunal, inicio=linhas)
            movimentacoes += pagina
            linhas += len(datas)
            if datas and min(datas) < desde:
                break
        return movimentacoes

    def _parametros_da_pasta(self, cnj: str, mov: Movimentacao) -> str | None:
        """``parametros`` da pasta digital do documento; ``None`` se ele pede senha."""
        url_pasta = self._url_da_pasta(cnj, mov)
        if url_pasta is None:
            return None
        parametros = parse_parametros_pasta(self._get_espacado(url_pasta).text)
        if parametros is None:
            raise RespostaInesperadaError(
                cnj, f"a pasta digital do documento {mov.cd_documento} não traz 'parametros'."
            )
        return parametros

    def _avisar_empate_entre_incidentes(self, cnj: str, escolhido: Movimentacao, seguintes: list[Movimentacao]) -> None:
        """Avisa quando outro incidente tem acórdão no mesmo dia do escolhido.

        A ``data_julgamento`` não distingue os dois; o escolhido é o do
        incidente que a busca lista primeiro. Só olha as movimentações do mesmo
        dia em outro processo, então o caso comum não faz pedido a mais.
        """
        for mov in seguintes:
            if mov.data != escolhido.data:
                return
            if mov.cd_processo == escolhido.cd_processo:
                continue
            parametros = self._parametros_da_pasta(cnj, mov)
            if parametros is None:
                logger.warning(
                    "%s: o incidente %s tem documento com senha em %s (documento %s), que pode ser outro "
                    "acórdão do dia; devolvido o do incidente %s (documento %s), listado antes na busca.",
                    cnj,
                    mov.cd_processo,
                    f"{mov.data:%d/%m/%Y}",
                    mov.cd_documento,
                    escolhido.cd_processo,
                    escolhido.cd_documento,
                )
            elif tipo_documento(parametros) in self.TIPOS_DOCUMENTO_ACORDAO:
                logger.warning(
                    "%s: o incidente %s também tem acórdão em %s (documento %s); devolvido o do incidente %s "
                    "(documento %s), listado antes na busca.",
                    cnj,
                    mov.cd_processo,
                    f"{mov.data:%d/%m/%Y}",
                    mov.cd_documento,
                    escolhido.cd_processo,
                    escolhido.cd_documento,
                )

    def _url_da_pasta(self, cnj: str, mov: Movimentacao) -> str | None:
        """URL da pasta digital do documento, ou ``None`` quando ele não abre sem senha."""

        def _senha(resposta: requests.Response) -> None:
            # O 403 da janela de senha é resposta da aplicação, não do WAF:
            # repetir só atrasaria. Ver RETRYABLE_STATUSES em core/http.py.
            if resposta.status_code == 403 and "senhaProcesso" in resposta.text:
                raise _DocumentoRestritoError

        try:
            resposta = self._get_espacado(
                f"{self.BASE_URL}{self.CPOSG_PATH}verificarAcessoMovimentacao.do",
                params={
                    "cdDocumento": mov.cd_documento,
                    "origemRecurso": "M",
                    "cdProcesso": mov.cd_processo,
                    "conversationId": "",
                },
                on_response=_senha,
            )
        except _DocumentoRestritoError:
            return None
        texto = resposta.text.strip()
        # A URL volta do servidor; só segue a que aponta para a pasta do próprio tribunal.
        if not texto.startswith(f"{self.BASE_URL}pastadigital/"):
            raise RespostaInesperadaError(
                cnj,
                f"verificarAcessoMovimentacao.do do documento {mov.cd_documento} não devolveu a URL da "
                f"pasta digital nem pediu senha; começa por {texto[:60]!r}.",
            )
        return texto

    def _gravar_pdf(self, cnj: str, mov: Movimentacao, parametros: str, destino: Path) -> str:
        resposta = self._get_espacado(f"{self.BASE_URL}pastadigital/getPDF.do?{parametros}")
        conteudo = conteudo_pdf(
            resposta, f"getPDF.do do documento {mov.cd_documento}", partial(RespostaNaoPdfError, cnj)
        )
        return str(gravar_arquivo(conteudo, destino))
