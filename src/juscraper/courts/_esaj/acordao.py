"""Inteiro teor do acórdão pela movimentação do processo no cposg do eSAJ.

Serve a quem tem o número do processo e a data de julgamento, mas não o
``cd_acordao`` do cjsg. No TJAC, no TJAL e no TJAM, é a única rota: a direta do cjsg
(``cjsg/getArquivo.do?cdAcordao=...``, em :mod:`.acordao_cjsg`) pede
reCAPTCHA. No TJSP, a direta funciona e é a de ``baixar_acordaos``; esta fica
como ``baixar_acordaos_por_processo``. Esta rota, a mesma de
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
from dataclasses import dataclass, replace
from datetime import date
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, cast

from juscraper.common.sob_demanda import modulo_sob_demanda, pd, requests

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
from ...utils.lote import DownloadEmLote, codigo_da_celula
from .base import EsajSearchScraper
from .escolha_da_decisao import (
    TIPOS_DECISAO,
    DecisaoDaLinha,
    TipoDecisao,
    por_que_nao_e_o_acordao,
)
from .outro_sistema import avisar_decisoes_fora_do_esaj, mudancas

if TYPE_CHECKING:
    from ...common import caminhos as _caminhos
    from ...common import celula as _celula
    from ...common import cnj as _cnj
    from ...common import datas as _datas
    from ...core import html as _core_html
    from ...core.html import HtmlElement
    from . import pasta as _pasta
    from . import processo as _processo
    from . import schemas as _schemas
else:
    _caminhos = modulo_sob_demanda("juscraper.common.caminhos")
    _celula = modulo_sob_demanda("juscraper.common.celula")
    _cnj = modulo_sob_demanda("juscraper.common.cnj")
    _datas = modulo_sob_demanda("juscraper.common.datas")
    _core_html = modulo_sob_demanda("juscraper.core.html")
    _pasta = modulo_sob_demanda("juscraper.courts._esaj.pasta")
    _processo = modulo_sob_demanda("juscraper.courts._esaj.processo")
    _schemas = modulo_sob_demanda("juscraper.courts._esaj.schemas")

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
    celula = _core_html.css_first(linha, "td.dataMovimentacaoProcesso")
    if celula is None:
        raise _inesperada(tribunal, etapa, "linha de movimentação sem célula de data")
    texto = _core_html.element_text(celula, strip=True)
    data = _datas.ler_data_br(texto)
    if data is None:
        raise _inesperada(tribunal, etapa, f"linha de movimentação com data fora de DD/MM/AAAA ({texto!r})")
    return data


def parse_movimentacoes(
    html: str, cd_processo: str, tribunal: str, *, inicio: int = 0
) -> tuple[list[Movimentacao], list[tuple[date, str]]]:
    """Movimentações com documento e a data e o texto de todas as linhas, com ou sem documento, na ordem da página.

    O texto começa pelo título da movimentação, e a descrição vem depois dele.
    ``inicio`` desloca ``ordem`` nas páginas seguintes.

    Raises:
        PaginaInesperadaError: Linha sem data legível, ou link de documento
            sem ``cddocumento``.
        ValueError: ``cddocumento`` impróprio para nome de arquivo (ver
            :func:`~juscraper.common.caminhos.safe_path_component`).
    """
    etapa = f"movimentações do cdProcesso {cd_processo}"
    movimentacoes: list[Movimentacao] = []
    linhas: list[tuple[date, str]] = []
    for ordem, linha in enumerate(_processo.linhas_movimentacao(html), start=inicio):
        data = _data_da_linha(linha, tribunal, etapa)
        celula = _core_html.css_first(linha, "td.descricaoMovimentacaoProcesso")
        linhas.append((data, "" if celula is None else _core_html.element_text(celula, " ", strip=True)))
        # O TJSP põe o mesmo link no ícone e na descrição; a descrição basta.
        link = None if celula is None else _core_html.css_first(celula, "a.linkMovVincProc")
        if link is None:
            continue
        cd_documento = link.get("cddocumento")
        if not cd_documento:
            raise _inesperada(tribunal, etapa, "link de documento sem cddocumento")
        movimentacoes.append(
            Movimentacao(
                cd_processo=cd_processo,
                data=data,
                cd_documento=_caminhos.safe_path_component(cd_documento, field="cdDocumento"),
                descricao=_core_html.element_text(link, " ", strip=True),
                ordem=ordem,
            )
        )
    return movimentacoes, linhas


@contextmanager
def _resposta_inesperada(cnj: str) -> Generator[None, None, None]:
    """Troca o ``PaginaInesperadaError`` pelo erro do acórdão por processo, :class:`RespostaInesperadaError`.

    É o erro da página fora do formato conhecido, ao lado dos outros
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
    data = _datas.ler_data_usuario(valor)
    if data is None:
        raise EntradaInvalidaError(f"{campo} inválida: {valor!r}. Use DD/MM/AAAA ou date.")
    return data


def _como_tipo(valor: object) -> TipoDecisao | None:
    """``tipo_decisao`` da linha; a célula vazia é ``None``."""
    if _celula.celula_vazia(valor):
        return None
    if valor not in TIPOS_DECISAO:
        raise EntradaInvalidaError(f'tipo_decisao inválido: {valor!r}. Use "acordao" ou "monocratica".')
    return cast("TipoDecisao", valor)


def _como_cnj(valor: object) -> str:
    """Número CNJ formatado; ``str`` ou ``int``, com ou sem máscara."""
    if _celula.celula_vazia(valor) or len(_cnj.clean_cnj(str(valor))) != 20:
        raise EntradaInvalidaError(f"processo inválido: {valor!r}. Use o número CNJ de 20 dígitos.")
    return _cnj.format_cnj(str(valor))


def _decisao_da_linha(linha: object) -> DecisaoDaLinha:
    """A decisão que a ``linha`` da tabela (de ``itertuples``) pede.

    Raises:
        EntradaInvalidaError: Número, data ou tipo que não servem para a consulta.
    """
    julgamento = _como_data(getattr(linha, "data_julgamento", None), "data_julgamento")
    # Só a saída do cjsg traz as duas; a tabela feita à mão pode não ter.
    publicacao = getattr(linha, "data_publicacao", None)
    return DecisaoDaLinha(
        _como_cnj(getattr(linha, "processo", None)),
        julgamento,
        None if _celula.celula_vazia(publicacao) else _como_data(publicacao, "data_publicacao"),
        _como_tipo(getattr(linha, "tipo_decisao", None)),
    )


def _sem_turma_recursal(baixar: Callable[[Any], str], *, na_consulta: bool) -> Callable[[Any], str]:
    """``baixar`` com a linha de turma recursal (coluna ``instancia``) recusada sem pedido, se não está ``na_consulta``.

    Raises:
        EntradaInvalidaError: A decisão é de turma recursal.
    """

    def baixar_do_tribunal(linha: object) -> str:
        if not na_consulta and _celula.texto_da_celula(getattr(linha, "instancia", None)) == "turma_recursal":
            raise EntradaInvalidaError("decisão de turma recursal, que não está na consulta de 2º grau.")
        return baixar(linha)

    return baixar_do_tribunal


# O que a checagem de empate entre incidentes engole: ela roda depois do PDF gravado.
_LOTE_ACORDAO = DownloadEmLote(
    colunas=("processo", "data_julgamento"),
    opcionais=("data_publicacao", "tipo_decisao"),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    logger=logger,
    descricao="download(s) de acórdão",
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
        return self._pasta / f"{_cnj.clean_cnj(self._linha.cnj)}_{mov.cd_processo}_{mov.cd_documento}.pdf"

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
        return parametros is not None and _pasta.tipo_documento(parametros) in self._tipos_de_acordao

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
    return parametros is not None and _pasta.tipo_documento(parametros).startswith("Decisão")


class EsajAcordaoScraper(EsajSearchScraper):
    """Base eSAJ que baixa o PDF da decisão, acórdão ou monocrática, de linhas do cjsg; ver o docstring do módulo.

    Atributos que o tribunal define:
        TIPOS_DOCUMENTO_ACORDAO: Valores de ``deTipoDocDigital`` aceitos como
            acórdão. O TJAC tipa o acórdão de embargos como "Embargos de
            Declaração" (probe 2026-10, processo 0700021-98.2018.8.01.0001).
    """

    TIPOS_DOCUMENTO_ACORDAO: ClassVar[frozenset[str]] = frozenset({"Acórdão"})

    def _baixar_acordao_por_processo(
        self, linha: DecisaoDaLinha, diretorio: str | Path | None, levados: dict[str, dict[str, date]]
    ) -> str:
        """Baixa o PDF da decisão de uma linha e devolve o caminho.

        Em ``levados`` entra o processo sem a decisão da linha cuja página
        registra a mudança para outro sistema, com os autos que mudaram e a data.

        O PDF escolhido que já está no destino volta sem pedir a pasta nem o
        PDF de novo; o processo ainda é consultado, para achar o documento.

        Raises:
            AcordaoIndisponivelError: A subclasse diz por que nenhum documento foi entregue.
        """
        candidatas, julgados, mudaram = self._documentos_do_processo(linha)
        documentos = _Documentos(
            linha,
            Path(diretorio or self.download_path),
            self.TIPOS_DOCUMENTO_ACORDAO,
            partial(self._parametros_da_pasta, linha.cnj),
        )
        try:
            escolhido = (
                documentos.monocratica(candidatas) if linha.monocratica else documentos.acordao(candidatas, julgados)
            )
        except AcordaoNaoEncontradoError:
            if mudaram:
                levados[linha.cnj] = mudaram
            raise
        _avisar_com_senha_antes(linha.cnj, documentos.restritos, escolhido, linha.julgamento)
        destino = documentos.destino(escolhido)
        if pdf_ja_baixado(destino):
            return str(destino)
        caminho = self._gravar_pdf(linha.cnj, escolhido, documentos.parametros(escolhido) or "", destino)
        if not linha.monocratica:
            self._conferir_empate_depois_de_gravar(linha.cnj, escolhido, candidatas[candidatas.index(escolhido) + 1 :])
        return caminho

    def _documentos_do_processo(
        self, linha: DecisaoDaLinha
    ) -> tuple[list[Movimentacao], list[date], dict[str, date]]:
        """As movimentações em que o documento da linha pode estar, em ordem, e duas informações do processo.

        São as datas dos julgamentos e, de cada ``cd_processo`` levado para outro sistema, a data da mudança.
        """
        desde = min(linha.dias_da_monocratica()) if linha.monocratica else linha.julgamento
        # As páginas do cposg são conferidas ao ser lidas; a fora do formato vira RespostaInesperadaError.
        with _resposta_inesperada(linha.cnj):
            paginas = self._abrir_processo(linha.cnj)
            carregadas = [self._carregar_movimentacoes(cd, html, desde) for cd, html in paginas]
        # Incidente na ordem da busca entre data e ``ordem``: ``ordem`` só se
        # compara dentro do mesmo processo, e o empate de data entre incidentes
        # precisa de regra fixa.
        incidente = {cd: i for i, (cd, _) in enumerate(paginas)}
        candidatas = sorted(
            (m for movimentacoes, _ in carregadas for m in movimentacoes if m.data >= desde),
            key=lambda m: (m.data, incidente[m.cd_processo], -m.ordem),
        )
        julgados = [data for _, html in paginas for data in _processo.datas_dos_julgamentos(html)]
        linhas = (
            (cd, texto, data)
            for (cd, _), (_, lidas) in zip(paginas, carregadas, strict=True)
            for data, texto in lidas
        )
        mudaram: dict[str, date] = {}
        for cd, data in mudancas(linhas, self.OUTRO_SISTEMA):
            mudaram.setdefault(cd, data)
        return candidatas, julgados, mudaram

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
        """Baixa o PDF da decisão de cada linha do cjsg, acórdão ou monocrática, pela movimentação do processo.

        Sem login e sem captcha. Grava o PDF como o tribunal o publica; a
        extração de texto fica com quem usa a biblioteca. O documento que não
        corresponde à linha não é entregue. Para uma decisão só, passe uma
        linha (``df.head(1)``).

        O PDF escolhido que já está no destino (o arquivo começa com
        ``%PDF-``) volta sem pedir a pasta nem o PDF de novo; o processo ainda
        é consultado, para achar o documento. O arquivo que não começa com
        ``%PDF-`` (vazio, uma página HTML) é baixado outra vez.

        Args:
            cjsg: Saída de ``cjsg``, de acórdãos ou de monocráticas, ou
                qualquer tabela com as colunas ``processo`` (o número CNJ) e
                ``data_julgamento`` (``DD/MM/AAAA`` ou ``date``), como
                ``pd.DataFrame({"processo": [...], "data_julgamento": [...]})``.
                As colunas ``data_publicacao`` e ``tipo_decisao``
                (``"acordao"`` ou ``"monocratica"``), que a saída do ``cjsg``
                traz, dizem qual documento é o da linha: o portal repete a
                ``data_julgamento`` da primeira decisão em monocráticas dadas
                depois. Vale o documento do dia da ``data_publicacao``; se
                não houver nenhum nesse dia, a monocrática de até três dias
                antes também vale. A linha de monocrática sem
                ``data_publicacao`` só vale com documento do dia da
                ``data_julgamento``. O acórdão que não estiver ali é o primeiro a partir da ``data_julgamento``,
                desde que o processo não tenha outro julgamento entre os dois.
                Sem as duas colunas, a linha de monocrática não é baixada, e o
                acórdão se escolhe só pela data de julgamento. No empate de
                data entre acórdãos de incidentes, vale o que a busca lista
                primeiro, e um aviso no log cita o do outro; entre monocráticas
                do mesmo dia, nenhuma é entregue.
            diretorio: Pasta de destino. Default
                :attr:`download_path`. O acórdão vai para
                ``<diretorio>/acordaos/<cnj>_<cdProcesso>_<cdDocumento>.pdf``, e
                a monocrática, para ``<diretorio>/monocraticas/``, com o mesmo nome.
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
                ``nao_encontrado`` (número inexistente ou processo em segredo
                de justiça, que o eSAJ não distingue), ``sem_acordao`` (nenhum
                documento acessível corresponde à linha), ``nao_pdf``,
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
                ``baixar_acordaos``. No TJSP e no TJAM, os processos
                ``sem_acordao`` que o tribunal levou para outro sistema (eproc,
                Projudi) saem num ``ProcessoEmOutroSistemaWarning`` por
                chamada, com a data da mudança: a decisão dada depois dela
                pode estar lá, e o eSAJ só tem a cópia parada naquele dia. Sem
                o aviso, a decisão ainda pode estar lá: no TJSP, as
                movimentações vêm em páginas, e o registro da mudança pode
                estar numa que não é lida. Na coleta retomada, o aviso traz
                só os processos consultados nesta chamada.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal com esta rota
            >>> cjsg = tjac.cjsg("dano moral", paginas=1)
            >>> cjsg = tjac.baixar_acordaos_por_processo(cjsg, diretorio="acordaos")
        """
        inp = _schemas.InputBaixarAcordaosEsaj(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        levados: dict[str, dict[str, date]] = {}
        try:
            return self._baixar_lote(
                inp.cjsg,
                _sem_turma_recursal(
                    lambda linha: self._baixar_acordao_por_processo(
                        _decisao_da_linha(linha), inp.diretorio, levados
                    ),
                    na_consulta=self.TURMAS_RECURSAIS_NO_CPOSG,
                ),
                replace(_LOTE_ACORDAO, sinal_nao_encontrado=self._sinal_nao_encontrado()),
                "baixar_acordaos_por_processo",
                inp,
            )
        finally:
            # Também quando o lote para no meio: a retomada não consulta de novo a linha sem_acordao.
            avisar_decisoes_fora_do_esaj(
                levados, self.OUTRO_SISTEMA, f"{self.tribunal_name} baixar_acordaos_por_processo"
            )

    def _abrir_processo(self, cnj: str) -> list[tuple[str, str]]:
        """``(cdProcesso, html da página)`` de cada processo que a busca devolve, conferidos.

        Raises:
            ProcessoNaoEncontradoError: Quando a consulta diz que não há informações.
            PaginaInesperadaError: Busca ou ``show.do`` fora do formato
                (:func:`~juscraper.courts._esaj.processo.processos_da_busca`).
        """
        paginas = _processo.processos_da_busca(self._get_espacado, self.url_cposg, cnj, self.tribunal_name)
        if paginas is None:
            raise ProcessoNaoEncontradoError(
                cnj,
                f"a consulta de 2º grau não o encontra: {self._sinal_nao_encontrado()}.",
            )
        return paginas

    def _carregar_movimentacoes(
        self, cd_processo: str, html_processo: str, desde: date
    ) -> tuple[list[Movimentacao], list[tuple[date, str]]]:
        """O que :func:`parse_movimentacoes` lê na página do processo ou no ``carregarMovimentacoesAjax.do``.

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
        rota = _processo.rota_das_movimentacoes(html_processo)
        if rota is None:
            raise _inesperada(
                tribunal,
                f"página do cdProcesso {cd_processo}",
                "sem a tabela de movimentações (#tabelaTodasMovimentacoes) e sem o container "
                "que as carrega à parte (#containerMovimentacoesAjax)",
            )
        if rota == "pagina":
            return parse_movimentacoes(html_processo, cd_processo, tribunal)
        movimentacoes: list[Movimentacao] = []
        linhas: list[tuple[date, str]] = []
        url = f"{self.url_cposg}carregarMovimentacoesAjax.do"
        for html in _processo.paginas_movimentacoes(self._get_espacado, url, cd_processo, tribunal):
            pagina, lidas = parse_movimentacoes(html, cd_processo, tribunal, inicio=len(linhas))
            movimentacoes += pagina
            linhas += lidas
            if any(data < desde for data, _ in lidas):
                break
        return movimentacoes, linhas

    def _parametros_da_pasta(self, cnj: str, mov: Movimentacao) -> str | None:
        """``parametros`` da pasta digital do documento; ``None`` se ele pede senha."""
        url_pasta = self._url_da_pasta(cnj, mov)
        if url_pasta is None:
            return None
        parametros = _pasta.parse_parametros_pasta(self._get_espacado(url_pasta).text)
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
                achado = "tem documento com senha em %s (documento %s), que pode ser outro acórdão do dia"
            elif _pasta.tipo_documento(parametros) in self.TIPOS_DOCUMENTO_ACORDAO:
                achado = "também tem acórdão em %s (documento %s)"
            else:
                continue
            aviso = f"%s: o incidente %s {achado}; devolvido o do incidente %s (documento %s), listado antes na busca."
            logger.warning(
                aviso,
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
                f"{self.url_cposg}verificarAcessoMovimentacao.do",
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
        conteudo = _pasta.conteudo_pdf(
            resposta, f"getPDF.do do documento {mov.cd_documento}", partial(RespostaNaoPdfError, cnj)
        )
        return str(gravar_arquivo(conteudo, destino))
