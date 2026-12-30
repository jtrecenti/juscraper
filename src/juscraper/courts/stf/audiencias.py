"""Leitura das audiências públicas do STF: a lista do portal e os arquivos de cada uma.

O portal publica cada audiência como um texto livre, com os arquivos em links
no meio dele. O número, o período e os links têm lugar fixo; o ministro e a
classe do processo saem do texto.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from juscraper.common.datas import ler_data_br
from juscraper.common.sob_demanda import pd, requests
from juscraper.core.download import INICIO_DO_PDF, RespostaSemPdfError, mensagem_sem_pdf
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import EntradaInvalidaError
from juscraper.core.html import HtmlElement, css_first, css_select, parse_html
from juscraper.core.tabelas import tabela

from .pecas import texto_do_elemento
from .portal import levantar_bloqueio
from .schemas import CLASSES

AUDIENCIAS_URL = "https://portal.stf.jus.br/audienciapublica/audienciaPublica.asp"
COLUNAS_AUDIENCIAS = [
    "numero", "titulo", "data_inicio", "data_fim", "ministro", "processos", "incidentes", "descricao",
    "documento", "url_documento",
]
_ASSINATURAS = {".pdf": INICIO_DO_PDF, ".docx": b"PK\x03\x04"}

_NUMERO = re.compile(r"audiências?\s+públicas?\W*n[º°o.]+\s*(\d+)", re.IGNORECASE)
_ULTIMA_PAGINA = re.compile(r"[?&]pagina=(\d+)")
_NOME = r"[A-ZÀ-Ý][\wÀ-ÿ]+(?:\s+(?:(?:de|da|do|dos|das)\s+)?[A-ZÀ-Ý][\wÀ-ÿ]+)*"
_MINISTROS = rf"[Mm]inistr[oa]s?\s+({_NOME}(?:\s+e\s+{_NOME})?)"
# A frase da convocação vem antes: o texto pode citar outro ministro no começo (audiência nº 8).
_CONVOCACAO = tuple(re.compile(padrao) for padrao in (
    rf"convocad[ao]s?\s+pel[oa]s?\s+{_MINISTROS}",
    rf"{_MINISTROS}(?:,\s+do\s+Supremo Tribunal Federal\s+\(STF\),)?\s+convocou",
    _MINISTROS,
))
_DIGITOS = r"\d[\d.]*\d|\d"
# Na sequência da lista, só três algarismos ou mais: "ADI 5956, 19 de agosto" não cita a ADI 19.
_DA_LISTA = r"\d[\d.]+\d"
_SIGLAS = "|".join(opcao.valor for opcao in CLASSES.opcoes)
# "ADI 7788", "ADI nº 3.510", "(ARE) 1532603" e "ADIs 7995, 7688 e 7697".
_PROCESSOS = re.compile(rf"\b({_SIGLAS})s?\)?\s+(?:n[º°o.]+\s*)?((?:{_DIGITOS})(?:(?:\s*,\s*|\s+e\s+){_DA_LISTA})*)")
_BALDE_DE_NOTICIAS = "noticias-stf-wp-prd.s3.sa-east-1.amazonaws.com"


class DocumentoIndisponivelError(RespostaSemPdfError):
    """O STF respondeu sem o PDF nem o DOCX do documento da audiência; nada é gravado."""


def parse_ultima_pagina(html: str) -> int:
    """O número da última página da lista, do link "Última"."""
    paginas = [
        int(achado[1]) for link in css_select(parse_html(html), ".pagination a[aria-label='Última']")
        if (achado := _ULTIMA_PAGINA.search(link.get("href", "")))
    ]
    if len(paginas) != 1:
        raise _inesperada("a lista veio sem o link da última página")
    return paginas[0]


def parse_audiencias(html: str) -> list[dict[str, Any]]:
    """Uma linha por documento de cada audiência; a audiência sem documento sai numa linha."""
    audiencias = css_select(parse_html(html), ".audiencia")
    if not audiencias:
        raise _inesperada("a página veio sem nenhuma audiência")
    return [linha for audiencia in audiencias for linha in _linhas(audiencia)]


def tabela_de_audiencias(linhas: list[dict[str, Any]]) -> pd.DataFrame:
    """As linhas numa tabela, com ``numero`` inteiro: há audiência sem número."""
    return tabela(linhas, COLUNAS_AUDIENCIAS).astype({"numero": "Int64"})


def _inesperada(o_que: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"STF: {o_que}.", tribunal="STF", etapa="audiências públicas")


def _linhas(audiencia: HtmlElement) -> Iterator[dict[str, Any]]:
    conteudo = css_first(audiencia, ".conteudo")
    if conteudo is None:
        raise _inesperada("uma audiência veio sem o texto")
    titulo = texto_do_elemento(css_first(audiencia, ".titulo"))
    numero = _NUMERO.search(titulo)
    datas = [ler_data_br(texto_do_elemento(data)) for data in css_select(audiencia, ".periodo span")]
    descricao = texto_do_elemento(conteudo)
    dados = {
        "numero": int(numero[1]) if numero else None,
        "titulo": titulo or None,
        "data_inicio": datas[0] if datas else None,
        "data_fim": datas[-1] if datas else None,
        "ministro": _ministro(descricao),
        **_processos(conteudo, descricao),
        "descricao": descricao or None,
    }
    documentos = _documentos(conteudo) or {None: None}
    for url, documento in documentos.items():
        yield {**dados, "documento": documento, "url_documento": url}


def _ministro(descricao: str) -> str | None:
    achado = next((achado for padrao in _CONVOCACAO if (achado := padrao.search(descricao))), None)
    return achado[1] if achado else None


def _processos(conteudo: HtmlElement, descricao: str) -> dict[str, list[str]]:
    """Os processos com link na página, com a classe que o texto dá ao número, e depois os que só o texto cita.

    Os dois entram: na nº 48, o link traz a ADI errada, e só o texto diz qual é o processo.
    """
    citados = [
        (numero := com_ponto.replace(".", ""), f"{classe} {numero}")
        for classe, numeros in _PROCESSOS.findall(descricao)
        for com_ponto in re.findall(_DIGITOS, numeros)
    ]
    ligados: list[str] = []
    incidentes: dict[str, None] = {}
    for link in css_select(conteudo, "a[href*='detalhe.asp']"):
        incidente = parse_qs(urlsplit(_endereco(link)).query).get("incidente", [""])[0]
        if incidente.isdecimal():
            incidentes[incidente] = None
            ligados += [numero.replace(".", "") for numero in re.findall(_DIGITOS, texto_do_elemento(link))]
    com_link = [processo for ligado in ligados for numero, processo in citados if numero == ligado]
    processos = dict.fromkeys([*com_link, *(processo for _, processo in citados)])
    return {"processos": list(processos), "incidentes": list(incidentes)}


def _endereco(link: HtmlElement) -> str:
    """O endereço completo do link; vazio no que não se lê: o texto do portal é escrito à mão."""
    try:
        url = urljoin(AUDIENCIAS_URL, link.get("href", "").strip())
        urlsplit(url)
    except ValueError:
        return ""
    return url


def _documentos(conteudo: HtmlElement) -> dict[str | None, str | None]:
    """O título de cada arquivo, pelo endereço; o que se repete fica com o último, o da lista de arquivos."""
    documentos: dict[str | None, str | None] = {}
    for link in css_select(conteudo, "a[href]"):
        # O portal redireciona o ``http`` para o ``https``: um pedido a menos.
        url = re.sub(r"^http:", "https:", _endereco(link))
        if _nome_do_documento(url) is not None:
            documentos[url] = texto_do_elemento(link).strip(" |/") or documentos.get(url)
    return documentos


def _nome_do_documento(url: str) -> str | None:
    """O nome do arquivo; ``None`` no endereço que não é de documento de audiência."""
    try:
        partes = urlsplit(url)
    except ValueError:
        return None
    if partes.scheme not in {"http", "https"}:
        return None
    if partes.netloc == "portal.stf.jus.br" and partes.path == "/processos/downloadPeca.asp":
        id_peca = parse_qs(partes.query).get("id", [""])[0]
        return f"{id_peca}.pdf" if id_peca.isdecimal() else None
    do_site = partes.netloc == "www.stf.jus.br" and partes.path.startswith("/arquivo/")
    if do_site or partes.netloc == _BALDE_DE_NOTICIAS:
        # O caminho entra no nome: o mesmo arquivo ("downloadPeca.asp2.pdf") se repete em pastas diferentes.
        return re.sub(r"^/(?:arquivo/(?:cms/)?)?", "", partes.path).replace("/", "_")
    return None


def endereco_e_nome(url_documento: object) -> tuple[str, str]:
    """O endereço a pedir e o nome do arquivo.

    Raises:
        EntradaInvalidaError: Não é um endereço da coluna ``url_documento``, como a célula vazia,
            ou o arquivo não é PDF nem DOCX.
    """
    url = url_documento.strip() if isinstance(url_documento, str) else ""
    nome = _nome_do_documento(url)
    if nome and _extensao(nome) in _ASSINATURAS:
        return url, nome
    raise EntradaInvalidaError(
        "STF: url_documento deve ser um endereço de PDF ou DOCX da coluna 'url_documento' do listar_audiencias, "
        f"recebido {url_documento!r}."
    )


def conferir_acesso(resposta: requests.Response) -> None:
    """O 403 do STF encerra o lote; o do S3, que responde assim ao arquivo que não existe, é falha só do documento."""
    if resposta.status_code == 403 and urlsplit(resposta.url).netloc == _BALDE_DE_NOTICIAS:
        raise DocumentoIndisponivelError(f"Documento {resposta.url}: {mensagem_sem_pdf('o STF', resposta)}")
    levantar_bloqueio(resposta)


def conteudo_do_documento(resposta: requests.Response, url: str, nome: str) -> bytes:
    """O arquivo da resposta, conferido com a extensão do nome.

    Raises:
        DocumentoIndisponivelError: A resposta não é o PDF ou o DOCX que o endereço promete.
    """
    if resposta.content.startswith(_ASSINATURAS[_extensao(nome)]):
        return resposta.content
    raise DocumentoIndisponivelError(f"Documento {url}: {mensagem_sem_pdf('o STF', resposta)}")


def _extensao(nome: str) -> str:
    return PurePosixPath(nome).suffix.lower()
