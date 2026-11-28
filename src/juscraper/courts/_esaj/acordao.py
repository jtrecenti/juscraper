"""Inteiro teor do acórdão pela movimentação do processo no cposg do eSAJ.

Serve a quem tem o número do processo e a data de julgamento, mas não o
``cd_acordao`` do cjsg. No TJAC, é a única rota: a direta do cjsg
(``cjsg/getArquivo.do?cdAcordao=...``, em :mod:`.acordao_cjsg`) pede
reCAPTCHA. No TJSP, a direta funciona e é a de ``baixar_acordao``; esta fica
como ``baixar_acordao_por_processo``. Esta rota, a mesma de
``tjsp_baixar_acordaos_cposg`` no pacote R ``tjsp`` de jjesusfilho, funciona
sem login e sem captcha:

1. ``<cposg>/search.do`` com o número CNJ devolve a página do processo ou o
   modal de incidentes (apelação e embargos têm ``cdProcesso``
   próprio no TJSP);
2. as movimentações trazem links ``a.linkMovVincProc`` com ``cdDocumento``;
   no TJAC vêm na página do processo, no TJSP em
   ``carregarMovimentacoesAjax.do``, paginado por ``cursor``;
3. ``verificarAcessoMovimentacao.do`` devolve, em texto, a URL da pasta
   digital do documento, ou a janela de senha quando o documento é restrito;
4. a pasta traz ``"parametros":"..."``, com o tipo do documento
   (``deTipoDocDigital``), e ``pastadigital/getPDF.do?<parametros>`` devolve
   o PDF do documento inteiro.

O ``verificarAcessoMovimentacao.do`` do TJSP só libera documento que a sessão
já listou (probe 2026-10: o mesmo ``cdDocumento`` devolve uma página HTML em
vez da URL quando a página de movimentações que o contém não foi carregada).
Por isso as movimentações são carregadas antes de qualquer verificação.

O acórdão se escolhe pela ``data_julgamento`` do cjsg: é o primeiro documento
de tipo de acórdão com data de movimentação igual ou posterior a ela. A
movimentação sai no dia do julgamento ou depois (TJAC: julgado em 27/10,
movimentação de 28/10; TJSP: cjsg com 28/10, acórdão registrado em 30/10), e o
acórdão seguinte do mesmo processo (embargos) vem depois deste.
"""

from __future__ import annotations

import itertools
import logging
import math
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import ClassVar

import pandas as pd
import requests
from bs4 import BeautifulSoup, Tag

from ...core.exceptions import _RecriaSemInit
from ...core.failures import (
    EXCECOES_DE_FALHA_POR_LINHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_NAO_PDF,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_ACORDAO,
)
from ...core.lote import DownloadEmLote, baixar_em_lote
from ...utils import safe_path_component
from ...utils.cnj import clean_cnj, format_cnj
from ...utils.params import coerce_brazilian_date
from .base import EsajSearchScraper
from .pasta import conteudo_pdf, gravar_pdf, parse_parametros_pasta, tipo_documento

logger = logging.getLogger("juscraper._esaj.acordao")

COLUNA_CAMINHO_ACORDAO = "caminho_acordao"
"""Coluna que os downloads de acórdão em lote acrescentam, nas duas rotas (movimentação e ``cd_acordao``)."""

_SEM_INFORMACOES = "Não existem informações disponíveis"


class AcordaoIndisponivelError(_RecriaSemInit):
    """Base dos casos em que a rota responde, mas não entrega o acórdão.

    ``motivo`` é o valor que :meth:`EsajAcordaoScraper.baixar_acordaos_por_processo`
    grava na coluna ``motivo_falha``.
    """

    motivo: ClassVar[str]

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
    """Nenhum documento acessível de tipo de acórdão a partir da data de julgamento."""

    motivo = MOTIVO_SEM_ACORDAO


class RespostaNaoPdfError(AcordaoIndisponivelError):
    """``getPDF.do`` respondeu com algo que não começa por ``%PDF``; nada é gravado."""

    motivo = MOTIVO_NAO_PDF


class RespostaInesperadaError(AcordaoIndisponivelError):
    """Página do cposg ou da pasta fora do formato conhecido.

    Inclui o ``verificarAcessoMovimentacao.do`` que não devolve URL nem pede
    senha. Pular esse documento levaria ao acórdão seguinte do processo, que
    não é o da linha do cjsg; por isso a busca para.
    """

    motivo = MOTIVO_RESPOSTA_INESPERADA


class EntradaInvalidaError(ValueError):
    """``processo`` ou ``data_julgamento`` da linha não servem para a consulta.

    Herda de ``ValueError`` porque é erro de argumento em :meth:`EsajAcordaoScraper.baixar_acordao_por_processo`;
    :meth:`EsajAcordaoScraper.baixar_acordaos_por_processo` o converte em linha de falha. Só a
    validação deste módulo o levanta, então ``ValueError`` de outra origem não vira
    motivo de linha.
    """

    motivo: ClassVar[str] = MOTIVO_ENTRADA_INVALIDA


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


def parse_codigos_processo(html: str, processo: str) -> list[str] | None:
    """Códigos (``cdProcesso``) da resposta do ``search.do``.

    Returns:
        A lista de códigos quando a resposta é o modal de incidentes, caso em
            que cada código precisa do próprio ``show.do``; ``None`` nos demais
            casos, em que a resposta deve ser a página do único processo. A
            listagem de processos (``#listagemDeProcessos``) não apareceu na busca
            por número nas sondas e cai em :class:`RespostaInesperadaError`.

    Raises:
        ProcessoNaoEncontradoError: Quando a consulta diz que não há informações.
        ValueError: Código impróprio para URL e nome de arquivo (ver
            :func:`~juscraper.utils.safe_path_component`).
    """
    soup = BeautifulSoup(html, "html.parser")
    if busca_sem_informacoes(soup):
        raise ProcessoNaoEncontradoError(
            processo,
            "a consulta de 2º grau não o encontra. O número pode não existir no "
            "tribunal, ou o processo está em segredo de justiça, que o eSAJ não "
            "mostra na consulta pública.",
        )
    if soup.select_one("#modalIncidentes") is None:
        return None
    return [
        safe_path_component(entrada["value"], field="processo.codigo")
        for entrada in soup.select("input#processoSelecionado")
    ]


def busca_sem_informacoes(soup: BeautifulSoup) -> bool:
    """``True`` quando a busca do eSAJ responde "Não existem informações disponíveis"."""
    mensagem = soup.select_one("#mensagemRetorno")
    return mensagem is not None and _SEM_INFORMACOES in mensagem.get_text()


def parse_cd_processo(html: str) -> str | None:
    """``cdProcesso`` da página de um processo, ou ``None`` quando ela não o traz."""
    entrada = BeautifulSoup(html, "html.parser").find("input", {"name": "cdProcesso"})
    valor = entrada.get("value") if entrada is not None else None
    return safe_path_component(valor, field="cdProcesso") if valor else None


def _linhas_movimentacao(html: str) -> list[Tag]:
    """Linhas de movimentação da página do processo ou do fragmento AJAX.

    A página do processo do TJAC repete as últimas movimentações em
    ``#tabelaUltimasMovimentacoes``; só ``#tabelaTodasMovimentacoes`` entra.
    O fragmento do ``carregarMovimentacoesAjax.do`` não tem nenhuma das duas.
    """
    soup = BeautifulSoup(html, "html.parser")
    raiz = soup.select_one("#tabelaTodasMovimentacoes") or soup
    return list(raiz.select("tr.movimentacaoProcesso"))


def _data_da_linha(linha: Tag) -> date:
    celula = linha.select_one("td.dataMovimentacaoProcesso") or linha.find("td")
    if celula is None:
        raise ValueError("Linha de movimentação sem célula de data.")
    return _data_br(celula.get_text(strip=True))


def parse_datas(html: str) -> list[date]:
    """Datas de todas as movimentações, com ou sem documento, na ordem da página."""
    return [_data_da_linha(linha) for linha in _linhas_movimentacao(html)]


def parse_movimentacoes(html: str, cd_processo: str, *, inicio: int = 0) -> list[Movimentacao]:
    """Movimentações com documento; ``inicio`` desloca ``ordem`` nas páginas seguintes."""
    movimentacoes = []
    for ordem, linha in enumerate(_linhas_movimentacao(html), start=inicio):
        # O TJSP põe o mesmo link no ícone e na descrição; a descrição basta.
        link = linha.select_one("td.descricaoMovimentacaoProcesso a.linkMovVincProc")
        if link is None:
            continue
        movimentacoes.append(
            Movimentacao(
                cd_processo=cd_processo,
                data=_data_da_linha(linha),
                cd_documento=safe_path_component(link.get("cddocumento"), field="cdDocumento"),
                descricao=link.get_text(" ", strip=True),
                ordem=ordem,
            )
        )
    return movimentacoes


def parse_cursor(html: str) -> str | None:
    """Cursor da próxima página de movimentações do TJSP, ou ``None`` na última.

    A primeira página traz o cursor no link "Mais"; as seguintes, numa linha
    oculta ``#metaPaginaMovimentacoes`` que diz se há mais páginas.
    """
    soup = BeautifulSoup(html, "html.parser")
    meta = soup.select_one("#metaPaginaMovimentacoes")
    if meta is not None:
        if meta.get("data-tem-mais-paginas") != "true":
            return None
        return str(meta.get("data-cursor") or "") or None
    link = soup.select_one("#linkMaisRecolherMovimentacoes")
    return str(link.get("data-cursor") or "") or None if link is not None else None


def _exigir_movimentacoes(html: str, cnj: str, cd_processo: str, numero: int) -> None:
    """Levanta :class:`RespostaInesperadaError` se ``html`` não é a página ``numero`` das movimentações."""
    marca = "metaPaginaMovimentacoes" if numero > 1 else "tabelaMovimentacoesAjax"
    # Busca no HTML bruto: a página ainda é parseada por quem a lê.
    if not re.search(rf"""id=["']{marca}["']""", html):
        raise RespostaInesperadaError(
            cnj,
            f"carregarMovimentacoesAjax.do do cdProcesso {cd_processo}: a página {numero} veio sem #{marca}; "
            "a resposta não é a lista de movimentações.",
        )


def paginas_movimentacoes(
    get: Callable[..., requests.Response], url: str, cnj: str, cd_processo: str
) -> Iterator[str]:
    """Cada página do ``carregarMovimentacoesAjax.do`` do TJSP, da mais nova à mais antiga.

    Segue o cursor até a última página. Quem só precisa do começo da lista
    para de iterar. Cada página é conferida antes de sair: a primeira traz a
    tabela ``#tabelaMovimentacoesAjax``, e as seguintes, a linha
    ``#metaPaginaMovimentacoes``. A resposta sem elas (erro, sessão perdida,
    página do processo) levanta :class:`RespostaInesperadaError`, porque lida
    daria processo sem movimentações ou com a lista cortada. Página sem linhas
    que anuncia outra, ou cursor repetido, também levantam: seguir o cursor
    não avançaria.
    """
    cursor: str | None = None
    vistos: set[str] = set()
    for numero in itertools.count(1):
        params = {"cdProcesso": cd_processo, **({"cursor": cursor} if cursor else {})}
        html = get(url, params=params).text
        _exigir_movimentacoes(html, cnj, cd_processo, numero)
        yield html
        cursor = parse_cursor(html)
        if cursor is None:
            return
        sem_linhas = not _linhas_movimentacao(html)
        if sem_linhas or cursor in vistos:
            problema = "veio sem movimentações e com" if sem_linhas else "repetiu o"
            raise RespostaInesperadaError(
                cnj,
                f"carregarMovimentacoesAjax.do do cdProcesso {cd_processo} {problema} cursor {cursor!r}; "
                "a paginação não avançaria.",
            )
        vistos.add(cursor)


def _data_br(texto: str) -> date:
    """``date`` de ``DD/MM/AAAA``, sem passar por ``datetime`` ingênuo."""
    dia, mes, ano = texto.strip().split("/")
    return date(int(ano), int(mes), int(dia))


def _ausente(valor: object) -> bool:
    """``None``, ``NaN``, ``NaT`` ou ``pd.NA``: a célula vazia do DataFrame do cjsg.

    ``NaT`` vem antes de qualquer teste de tipo porque é instância de
    ``datetime`` e quebraria no ``strftime`` de :func:`coerce_brazilian_date`.
    """
    return valor is None or valor is pd.NaT or valor is pd.NA or (isinstance(valor, float) and math.isnan(valor))


def codigo_da_linha(campo: str, valor: object, formato: re.Pattern[str], origem: str) -> str:
    """Código de uma coluna do cjsg ou do cjpg, validado contra o formato que o eSAJ usa.

    Aceita o ``float`` inteiro (``3834193.0``), que a coluna numérica vira ao
    voltar de CSV ou parquet com alguma célula vazia.

    Raises:
        EntradaInvalidaError: Valor vazio ou fora de ``formato``.
    """
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    texto = "" if _ausente(valor) else str(valor).strip()
    if not formato.fullmatch(texto):
        raise EntradaInvalidaError(f"{campo} inválido: {valor!r}. Use o valor da coluna {campo} do {origem}.")
    return texto


def _como_data(valor: object) -> date:
    """``data_julgamento`` do usuário nos formatos de :func:`coerce_brazilian_date`."""
    erro = EntradaInvalidaError(f"data_julgamento inválida: {valor!r}. Use DD/MM/AAAA ou date.")
    if _ausente(valor):
        raise erro
    convertida = coerce_brazilian_date(valor, "%d/%m/%Y")
    if not isinstance(convertida, str) or not re.fullmatch(r"\d{2}/\d{2}/\d{4}", convertida):
        raise erro
    try:
        return _data_br(convertida)
    except ValueError as causa:  # data impossível, como 31/02
        raise erro from causa


def _como_cnj(valor: object) -> str:
    """Número CNJ formatado; ``str`` ou ``int``, com ou sem máscara."""
    if _ausente(valor) or len(clean_cnj(str(valor))) != 20:
        raise EntradaInvalidaError(f"processo inválido: {valor!r}. Use o número CNJ de 20 dígitos.")
    return format_cnj(str(valor))


# O que a checagem de empate entre incidentes engole: ela roda depois do PDF gravado.
_FALHAS_DA_CHECAGEM_DE_EMPATE: tuple[type[BaseException], ...] = (
    AcordaoIndisponivelError,
    *EXCECOES_DE_FALHA_POR_LINHA,
)


_LOTE_ACORDAO = DownloadEmLote(
    origem="cjsg",
    colunas=("processo", "data_julgamento"),
    erros_com_motivo=(AcordaoIndisponivelError, EntradaInvalidaError),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de acórdão",
    logger=logger,
    rotulo=lambda linha: str(linha.processo),
)


class EsajAcordaoScraper(EsajSearchScraper):
    """Base eSAJ que baixa o PDF do acórdão a partir de linhas do cjsg; ver o docstring do módulo.

    Atributos que o tribunal define:
        CPOSG_PATH: Caminho da consulta de 2º grau, relativo a ``BASE_URL``
            (``"cposg5/"`` no TJAC, onde ``cposg/`` responde 503).
        MOVIMENTACOES_AJAX: ``True`` quando as movimentações vêm de
            ``carregarMovimentacoesAjax.do`` (TJSP) e não da página do processo.
        TIPOS_DOCUMENTO_ACORDAO: Valores de ``deTipoDocDigital`` aceitos como
            acórdão. O TJAC tipa o acórdão de embargos como "Embargos de
            Declaração" (probe 2026-10, processo 0700021-98.2018.8.01.0001).
    """

    CPOSG_PATH: ClassVar[str]
    MOVIMENTACOES_AJAX: ClassVar[bool] = False
    TIPOS_DOCUMENTO_ACORDAO: ClassVar[frozenset[str]] = frozenset({"Acórdão"})

    def baixar_acordao_por_processo(
        self, processo: str, data_julgamento: str | date, diretorio: str | None = None
    ) -> str:
        """Baixa o PDF do acórdão de uma linha do cjsg pela movimentação do processo.

        Sem login e sem captcha. Devolve o PDF como o tribunal o publica; a
        extração de texto fica com quem usa a biblioteca.

        Args:
            processo: Número CNJ, como na coluna ``processo`` do cjsg.
            data_julgamento: ``DD/MM/AAAA`` ou ``date``, como na
                coluna ``data_julgamento`` do cjsg. Escolhe o acórdão quando o
                processo tem mais de um: vale o primeiro documento de acórdão
                com data de movimentação igual ou posterior a ela. No empate de
                data entre incidentes, vale o que a busca lista primeiro, e um
                aviso no log cita o acórdão do outro.
            diretorio: Pasta de destino. Default
                :attr:`download_path`. O PDF vai para
                ``<diretorio>/acordaos/<cnj>_<cdProcesso>_<cdDocumento>.pdf``.

        Raises:
            EntradaInvalidaError: ``processo`` sem 20 dígitos, ou
                ``data_julgamento`` vazia (``None``, ``NaN``, ``NaT``), fora dos
                formatos aceitos ou impossível (31/02). Herda de ``ValueError``.
            ProcessoNaoEncontradoError: Número inexistente ou processo em
                segredo de justiça (o eSAJ não distingue os dois).
            AcordaoNaoEncontradoError: Nenhum documento de acórdão acessível a
                partir de ``data_julgamento``.
            RespostaNaoPdfError: ``getPDF.do`` respondeu sem ``%PDF``.
            RespostaInesperadaError: Página do cposg ou da pasta fora do formato
                conhecido; a busca para em vez de cair no acórdão seguinte.

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> caminho = tjsp.baixar_acordao_por_processo("1001667-32.2025.8.26.0356", "13/10/2026")
        """
        data = _como_data(data_julgamento)
        cnj = _como_cnj(processo)
        paginas = self._abrir_processo(cnj)
        movimentacoes = [m for cd, html in paginas for m in self._carregar_movimentacoes(cnj, cd, html, data)]
        # Incidente na ordem da busca entre data e ``ordem``: ``ordem`` só se
        # compara dentro do mesmo processo, e o empate de data entre incidentes
        # precisa de regra fixa.
        incidente = {cd: i for i, (cd, _) in enumerate(paginas)}
        candidatas = sorted(
            (m for m in movimentacoes if m.data >= data),
            key=lambda m: (m.data, incidente[m.cd_processo], -m.ordem),
        )
        restritos = 0
        for posicao, mov in enumerate(candidatas):
            parametros = self._parametros_do_acordao(cnj, mov)
            if parametros is None:
                restritos += 1
                continue
            if not parametros:
                continue
            if restritos:
                logger.warning(
                    "%s: %d documento(s) com senha pulado(s) antes do documento %s; o acórdão devolvido "
                    "pode não ser o da data %s, se o da data estava entre eles.",
                    cnj,
                    restritos,
                    mov.cd_documento,
                    f"{data:%d/%m/%Y}",
                )
            caminho = self._gravar_pdf(cnj, mov, parametros, diretorio)
            # Depois de gravar: os pedidos do aviso não podem custar o acórdão já escolhido.
            try:
                self._avisar_empate_entre_incidentes(cnj, mov, candidatas[posicao + 1 :])
            except _FALHAS_DA_CHECAGEM_DE_EMPATE as erro:
                logger.debug("%s: checagem de empate entre incidentes falhou: %s", cnj, erro)
            return caminho
        mensagem = (
            f"nenhum documento de acórdão acessível nas movimentações a partir de "
            f"{data:%d/%m/%Y} ({len(candidatas)} documento(s) olhado(s))."
        )
        if restritos:
            mensagem += (
                f" {restritos} pede(m) a senha do processo, exigida em segredo de "
                "justiça e em peças restritas; o acórdão pode estar entre eles."
            )
        raise AcordaoNaoEncontradoError(cnj, mensagem)

    def baixar_acordaos_por_processo(self, cjsg: pd.DataFrame, diretorio: str | None = None) -> pd.DataFrame:
        """Baixa o PDF do acórdão de cada linha do cjsg; ver :meth:`baixar_acordao_por_processo`.

        Args:
            cjsg: Saída de ``cjsg``, ou qualquer tabela com as
                colunas ``processo`` e ``data_julgamento``.
            diretorio: Pasta de destino. Default :attr:`download_path`.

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
                gravado (disco cheio, pasta sem permissão).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal com esta rota
            >>> cjsg = tjac.cjsg("dano moral", paginas=1)
            >>> cjsg = tjac.baixar_acordaos_por_processo(cjsg, diretorio="acordaos")
        """
        return baixar_em_lote(
            cjsg,
            lambda linha: self.baixar_acordao_por_processo(linha.processo, linha.data_julgamento, diretorio),
            _LOTE_ACORDAO,
            f"{type(self).__name__}.baixar_acordaos_por_processo",
        )

    def _abrir_processo(self, cnj: str) -> list[tuple[str, str]]:
        """``(cdProcesso, html da página)`` de cada processo que a busca devolve."""
        digitos = clean_cnj(cnj)
        resposta = self._get_espacado(
            f"{self.BASE_URL}{self.CPOSG_PATH}search.do",
            params={
                "conversationId": "",
                "paginaConsulta": "1",
                "localPesquisa.cdLocal": "-1",
                "cbPesquisa": "NUMPROC",
                "tipoNuProcesso": "UNIFICADO",
                "numeroDigitoAnoUnificado": cnj[:15],
                "foroNumeroUnificado": digitos[-4:],
                "dePesquisaNuUnificado": cnj,
                "dePesquisa": "",
                "uuidCaptcha": "",
                "pbEnviar": "Pesquisar",
            },
        )
        codigos = parse_codigos_processo(resposta.text, cnj)
        if codigos is None:
            cd_processo = parse_cd_processo(resposta.text)
            if cd_processo is None:
                raise RespostaInesperadaError(cnj, "a busca do cposg não devolveu processo, listagem nem mensagem.")
            return [(cd_processo, resposta.text)]
        return [(cd, self._abrir_incidente(cnj, cd)) for cd in codigos]

    def _abrir_incidente(self, cnj: str, cd_processo: str) -> str:
        """HTML do ``show.do`` de um incidente do modal, conferido como a página desse processo.

        Raises:
            RespostaInesperadaError: A resposta não traz o ``cdProcesso``
                pedido (página de erro com HTTP 200, formulário de busca,
                outro processo): lida, daria um incidente sem movimentações.
        """
        url = f"{self.BASE_URL}{self.CPOSG_PATH}show.do"
        html = self._get_espacado(url, params={"processo.codigo": cd_processo}).text
        if parse_cd_processo(html) != cd_processo:
            raise RespostaInesperadaError(
                cnj, f"o show.do do cdProcesso {cd_processo} não devolveu a página desse processo."
            )
        return html

    def _carregar_movimentacoes(
        self, cnj: str, cd_processo: str, html_processo: str, desde: date
    ) -> list[Movimentacao]:
        """Movimentações com documento; no TJSP, pagina até passar de ``desde``.

        A listagem vem da mais nova para a mais antiga: quando uma página
        termina antes de ``desde``, as seguintes não têm candidato. Página sem
        linhas que anuncia outra, ou cursor repetido, levantam
        :class:`RespostaInesperadaError`: seguir o cursor não avançaria.
        """
        if not self.MOVIMENTACOES_AJAX:
            return parse_movimentacoes(html_processo, cd_processo)
        movimentacoes: list[Movimentacao] = []
        linhas = 0
        url = f"{self.BASE_URL}{self.CPOSG_PATH}carregarMovimentacoesAjax.do"
        for html in paginas_movimentacoes(self._get_espacado, url, cnj, cd_processo):
            movimentacoes += parse_movimentacoes(html, cd_processo, inicio=linhas)
            datas = parse_datas(html)
            linhas += len(datas)
            if datas and min(datas) < desde:
                break
        return movimentacoes

    def _parametros_do_acordao(self, cnj: str, mov: Movimentacao) -> str | None:
        """``parametros`` da pasta quando o documento é acórdão; ``""`` se é outro tipo, ``None`` se pede senha."""
        url_pasta = self._url_da_pasta(cnj, mov)
        if url_pasta is None:
            return None
        parametros = parse_parametros_pasta(self._get_espacado(url_pasta).text)
        if parametros is None:
            raise RespostaInesperadaError(
                cnj, f"a pasta digital do documento {mov.cd_documento} não traz 'parametros'."
            )
        tipo = tipo_documento(parametros)
        if tipo not in self.TIPOS_DOCUMENTO_ACORDAO:
            logger.debug("%s: documento %s é %r, não acórdão.", cnj, mov.cd_documento, tipo)
            return ""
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
            parametros = self._parametros_do_acordao(cnj, mov)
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
            elif parametros:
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

    def _gravar_pdf(self, cnj: str, mov: Movimentacao, parametros: str, diretorio: str | None) -> str:
        resposta = self._get_espacado(f"{self.BASE_URL}pastadigital/getPDF.do?{parametros}")
        conteudo = conteudo_pdf(
            resposta, f"getPDF.do do documento {mov.cd_documento}", partial(RespostaNaoPdfError, cnj)
        )
        destino = (
            Path(diretorio or self.download_path)
            / "acordaos"
            / f"{clean_cnj(cnj)}_{mov.cd_processo}_{mov.cd_documento}.pdf"
        )
        return str(gravar_pdf(conteudo, destino))
