"""Peças dos autos eletrônicos do STF: o incidente do processo, a árvore de peças e o PDF de cada uma.

O visualizador (``ConsultarProcessoEletronico.jsf``) abre pelo número do
incidente, o identificador interno do processo no STF, e mostra os autos numa
árvore: as peças, na ordem, e os grupos (petições avulsas, protocolos e
incidentes, como ``ADI-MC``) com as peças deles. O portal
(``listarProcessos.asp``) leva da classe e do número ao incidente.

O visualizador e o servidor dos PDFs ficam atrás do AWS WAF, que desafia todo
pedido sem o cookie ``aws-waf-token`` (23/12/2026); o portal, não.
"""
from __future__ import annotations

import re
from typing import Any, NamedTuple
from urllib.parse import parse_qs, urlsplit

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html

HOST_DOS_AUTOS = "redir.stf.jus.br"
VISUALIZADOR_URL = (
    f"https://{HOST_DOS_AUTOS}/estfvisualizadorpub/jsp/consultarprocessoeletronico/ConsultarProcessoEletronico.jsf"
)
BUSCA_POR_NUMERO_URL = "https://portal.stf.jus.br/processos/listarProcessos.asp"
_CAMINHO_DA_PECA = "/paginadorpub/paginador.jsp"

COLUNAS_PECAS = ["processo", "incidente", "grupo", "titulo", "situacao", "id_peca", "url_peca", "motivo_falha"]

# O portal diferencia maiúsculas: "RCL 53688" sai "Processo não encontrado", e "Rcl 53688" abre.
_CLASSES_COM_MINUSCULA = {classe.upper(): classe for classe in ("AImp", "Cm", "Ext", "Inq", "Pet", "Rcl", "Rp", "RvC")}
_CLASSE_E_NUMERO = re.compile(r"([A-Za-z]+)[\s/]*(\d[\d.]*)")
_INCIDENTE_NO_ENDERECO = re.compile(r"[?&]incidente=(\d+)")
_NAO_ENCONTRADO_NO_PORTAL = "Processo não encontrado"
_NAO_ENCONTRADO_NO_VISUALIZADOR = "Documento Judiciário não localizado"
_RAIZ = re.compile(r"Processo \((.+)\)")
_EXCLUIDA = re.compile(r"\(Documento excluído: [\d/]+\)$")
_NO = re.compile(r"serverTree:([\d:]+):t2$")


class ProcessoNaoEncontradoError(_RecriaSemInit, ErroComMotivo):
    """O STF não tem o processo pedido; no lote, a linha sai com ``motivo_falha`` ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, processo: str) -> None:
        """Guarda o processo pedido."""
        self.processo = processo
        super().__init__(f"STF: processo {processo} não encontrado.")


class PecaIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O STF respondeu sem o PDF da peça, como na de acesso restrito; nada é gravado.

    No lote, a linha sai com ``motivo_falha`` ``nao_pdf``.
    """

    def __init__(self, url: str, mensagem: str) -> None:
        """Guarda o endereço e prefixa a mensagem com ele."""
        self.url = url
        super().__init__(f"Peça {url}: {mensagem}")


class Pedido(NamedTuple):
    """Um processo da entrada: pelo ``incidente``, ou pela ``classe`` e pelo ``numero``."""

    incidente: str | None
    classe: str = ""
    numero: str = ""


def ler_pedido(entrada: object) -> Pedido | None:
    """O pedido de uma entrada: só dígitos é o incidente; classe e número, o processo; o resto, ``None``.

    Examples: Exemplo
        >>> ler_pedido("rcl 53.688")
        Pedido(incidente=None, classe='Rcl', numero='53688')
        >>> ler_pedido(2224694).incidente
        '2224694'
    """
    texto = texto_da_celula(entrada) or ""
    if re.fullmatch(r"[0-9]+", texto):
        return Pedido(texto)
    partes = _CLASSE_E_NUMERO.fullmatch(texto)
    if partes is None:
        return None
    classe = partes[1].upper()
    # Com zeros à esquerda o portal não acha o processo.
    return Pedido(None, _CLASSES_COM_MINUSCULA.get(classe, classe), partes[2].replace(".", "").lstrip("0") or "0")


def exigir_pedido(entrada: object) -> Pedido:
    """O pedido de uma entrada; levanta ``EntradaInvalidaError`` na que :func:`ler_pedido` não lê."""
    pedido = ler_pedido(entrada)
    if pedido is None:
        raise EntradaInvalidaError(
            f"STF: o processo deve ser a classe e o número (\"ADI 3220\") ou o incidente (\"2224694\"), "
            f"recebido {entrada!r}."
        )
    return pedido


def incidente_da_resposta(resposta: requests.Response, processo: str) -> str:
    """O incidente para o qual o portal redireciona a busca por classe e número.

    Raises:
        ProcessoNaoEncontradoError: O portal diz que não achou, ou responde sem corpo (classe que não existe).
        PaginaInesperadaError: Outra resposta.
    """
    if incidente := _INCIDENTE_NO_ENDERECO.search(resposta.headers.get("Location", "")):
        return incidente[1]
    corpo = resposta.content
    if not corpo.strip() or _NAO_ENCONTRADO_NO_PORTAL.encode("utf-8") in corpo:
        raise ProcessoNaoEncontradoError(processo)
    raise PaginaInesperadaError(
        f"STF: a busca de {processo} no portal não levou a um processo nem disse que ele não existe.",
        tribunal="STF", etapa="busca do incidente", url=resposta.url,
    )


def parse_pecas(html: str, incidente: str) -> list[dict[str, Any]]:
    """Uma linha por peça da árvore do visualizador, na ordem dos autos, com as colunas de :data:`COLUNAS_PECAS`.

    O grupo vazio e a peça que o visualizador não mostra também são linhas,
    sem ``id_peca`` nem ``url_peca``.

    Raises:
        ProcessoNaoEncontradoError: O visualizador não localiza o incidente.
        PaginaInesperadaError: Página sem a árvore.
    """
    arvore = css_first(parse_html(html), "#tdTree")
    nos = {} if arvore is None else _nos_da_arvore(arvore)
    if not nos:
        raise PaginaInesperadaError(
            f"STF: a página do incidente {incidente} veio sem a árvore de peças.",
            tribunal="STF", etapa="lista de peças", url=f"{VISUALIZADOR_URL}?seqobjetoincidente={incidente}",
        )
    raiz, *filhos = nos
    titulo_da_raiz = _titulo(nos[raiz])
    if _NAO_ENCONTRADO_NO_VISUALIZADOR in titulo_da_raiz:
        raise ProcessoNaoEncontradoError(f"de incidente {incidente}")
    processo = _RAIZ.fullmatch(titulo_da_raiz)
    base = {
        "processo": (processo[1] if processo else titulo_da_raiz).replace("/", " "),
        "incidente": incidente,
    }
    com_filhos = {no[:-1] for no in filhos}
    return [
        {**base, "grupo": _grupo(no, nos), **_peca(nos[no]), "motivo_falha": None}
        for no in filhos
        if no not in com_filhos
    ]


def _nos_da_arvore(arvore: HtmlElement) -> dict[tuple[str, ...], HtmlElement]:
    """Cada nó pela posição, lida do ``id`` do ícone ao lado: ``("0", "6", "0")`` é filho de ``("0", "6")``."""
    nos = {}
    for elemento in css_select(arvore, "a[href], span.nodeFolder"):
        for linha in elemento.iterancestors("tr"):
            posicoes = [no for icone in linha.xpath("./td/img/@id") if (no := _NO.search(icone))]
            if posicoes:
                nos[tuple(posicoes[-1][1].split(":"))] = elemento
                break
    return nos


def _titulo(elemento: HtmlElement) -> str:
    return " ".join(element_text(elemento).split())


def _grupo(no: tuple[str, ...], nos: dict[tuple[str, ...], HtmlElement]) -> str | None:
    """Os títulos dos nós acima da peça, sem a raiz; ``None`` na peça direto nos autos."""
    acima = [_titulo(nos[no[:fim]]) for fim in range(2, len(no)) if no[:fim] in nos]
    return " / ".join(acima) or None


def _peca(elemento: HtmlElement) -> dict[str, str | None]:
    titulo = _titulo(elemento)
    if elemento.tag == "a":
        url = str(elemento.get("href")).removesuffix("#")
        return {"titulo": titulo, "situacao": "disponivel", "id_peca": _ids_da_peca(url)[1], "url_peca": url}
    situacao = "excluida" if _EXCLUIDA.search(titulo) else "indisponivel"
    return {"titulo": titulo, "situacao": situacao, "id_peca": None, "url_peca": None}


def _ids_da_peca(url_peca: object) -> tuple[str, str]:
    """O incidente e o id da peça no endereço ``url_peca``.

    Raises:
        EntradaInvalidaError: Não é um endereço da coluna ``url_peca``.
    """
    if isinstance(url_peca, str):
        partes = urlsplit(url_peca.strip())
        if (partes.scheme, partes.netloc, partes.path) == ("https", HOST_DOS_AUTOS, _CAMINHO_DA_PECA):
            consulta = parse_qs(partes.query)
            ids = [*consulta.get("prcID", []), *consulta.get("docID", [])]
            if len(ids) == 2 and all(re.fullmatch(r"[0-9]+", valor) for valor in ids):
                return ids[0], ids[1]
    raise EntradaInvalidaError(
        f"STF: url_peca deve ser um endereço da coluna 'url_peca' do listar_pecas "
        f"(https://{HOST_DOS_AUTOS}{_CAMINHO_DA_PECA}?docTP=...&docID=...&prcID=...), recebido {url_peca!r}."
    )


def endereco_e_nome(url_peca: object) -> tuple[str, str]:
    """O endereço a pedir e o nome do PDF, ``<incidente>_<id_peca>.pdf``.

    Raises:
        EntradaInvalidaError: Não é um endereço da coluna ``url_peca``, como a célula vazia da peça excluída.
    """
    incidente, id_peca = _ids_da_peca(url_peca)
    return str(url_peca).strip(), f"{incidente}_{id_peca}.pdf"


def pdf_da_resposta(resposta: requests.Response, url: str) -> bytes:
    """O PDF da peça em ``resposta``.

    Raises:
        PecaIndisponivelError: A resposta não é um PDF.
    """
    if tem_cabecalho_pdf(resposta.content):
        return resposta.content
    raise PecaIndisponivelError(url, mensagem_sem_pdf("o STF", resposta))
