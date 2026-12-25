"""Inteiro teor dos acórdãos do TRF3 pela "Pesquisa de Acórdãos" (``web.trf3.jus.br/acordaos``).

O botão "Exibir a íntegra do acórdão" da busca (a ``url_inteiro_teor`` do
``cjsg``) leva a ``Acordao/PesquisarDocumento?processo=<número>``, que lista os
acórdãos do processo pela data de publicação, sem login nem captcha. Cada data
aponta para o documento em um de quatro acervos (sondas de 24/12/2026, com 96
acórdãos julgados de 1989 a 2022 que na busca só têm o resultado, três por ano
em quase todos os anos, e 12 do PJe; as datas são as de publicação vistas):

- ``BuscarDocumentoIta``, de 1989 a 11/2002: PDF digitalizado, sem texto;
- ``BuscarDocumentoSita``, de 12/2002 a 04/2010: PDF com texto;
- ``BuscarDocumentoGedpro``, de 02/2010 a 2022: HTML, da ementa ao voto assinado;
- ``BuscarDocumentoPje``, desde 2017: HTML.

O documento da linha é o da ``data_publicacao``: a lista trazia a data exata em
106 dos 108. Outra data é outro acórdão do processo (embargos, por exemplo),
que não serve no lugar dele.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import date
from typing import Any

import requests

from ...common.celula import texto_da_celula
from ...common.cnj import clean_cnj, numero_de_processo_valido
from ...common.datas import ler_data_br, ler_data_usuario
from ...common.texto import html_para_texto
from ...core.download import COLUNA_CAMINHO_ACORDAO, tem_cabecalho_pdf
from ...core.exceptions import PaginaInesperadaError, _RecriaSemInit
from ...core.failures import MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_ACORDAO, EntradaInvalidaError, ErroComMotivo
from ...core.html import css_first, css_select, element_text, parse_html
from ...utils.lote import DownloadEmLote, rotulo_da_linha
from ...utils.pagination import AvisoVazio
from .cjsg_download import PORTAL_URL

logger = logging.getLogger("juscraper.trf3.acordao")

ACORDAOS_URL = PORTAL_URL + "acordaos/"
LISTA_URL = ACORDAOS_URL + "Acordao/PesquisarDocumento"

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP da lista e do documento, declarado em ``TRF3Scraper.perfis_http``."""

# O CNJ (20 dígitos) e os números anteriores a ele: 2001.03.99.008673-4 e 89.03.011120-6.
_DIGITOS = (20, 15, 11)
_LINK = re.compile(r"/acordaos/Acordao/(BuscarDocumento[A-Za-z]+/([0-9]+))")
_GEDPRO = "BuscarDocumentoGedpro/"
_NENHUM_ACORDAO = AvisoVazio(("fieldset",), ("Nenhum acórdão foi encontrado",))
_DOCUMENTO_INVALIDO = "encontrar um documento válido"
_SEM_PROCESSO = "a Pesquisa de Acórdãos do portal não tem o processo"


class ProcessoSemAcordaoError(_RecriaSemInit, ErroComMotivo):
    """O portal não lista acórdão nenhum do processo; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, processo: str) -> None:
        """Guarda o ``processo`` pedido."""
        self.processo = processo
        super().__init__(f"TRF3: {_SEM_PROCESSO} {processo}.")


class AcordaoDeOutraDataError(_RecriaSemInit, ErroComMotivo):
    """O portal só lista acórdãos do processo publicados em outras datas; no lote, ``sem_acordao``."""

    motivo = MOTIVO_SEM_ACORDAO

    def __init__(self, processo: str, publicacao: date, listadas: list[date]) -> None:
        """Guarda o ``processo``, a ``publicacao`` pedida e as datas ``listadas``."""
        self.processo = processo
        self.publicacao = publicacao
        self.listadas = listadas
        datas = ", ".join(f"{data:%d/%m/%Y}" for data in listadas)
        super().__init__(
            f"TRF3: o portal não tem acórdão do processo {processo} publicado em {publicacao:%d/%m/%Y}, só em {datas}."
        )


class MonocraticaSemAcordaoError(ErroComMotivo):
    """A linha da busca é de decisão monocrática, que não tem acórdão; no lote, ``sem_acordao``."""

    motivo = MOTIVO_SEM_ACORDAO


def recusar_monocratica(baixar: Callable[[Any], str]) -> Callable[[object], str]:
    """``baixar`` só para as linhas de acórdão, pela coluna ``base`` do ``cjsg``, quando a tabela a tem.

    O processo da monocrática pode ter acórdão publicado no mesmo dia, e ele
    não é a decisão da linha.

    Raises:
        MonocraticaSemAcordaoError: A ``base`` da linha é de monocráticas.
    """

    def baixar_acordao(linha: object) -> str:
        base = texto_da_celula(getattr(linha, "base", None)) or ""
        if base.startswith("monocraticas"):
            raise MonocraticaSemAcordaoError(
                f"TRF3: linha da base {base!r}, sem acórdão; o texto da decisão está no inteiro_teor da busca."
            )
        return baixar(linha)

    return baixar_acordao


def numero_da_linha(valor: object) -> str:
    """O número do processo só com dígitos.

    Raises:
        EntradaInvalidaError: Célula vazia ou que não é um número do TRF3.
    """
    texto = texto_da_celula(valor)
    if not numero_de_processo_valido(texto, _DIGITOS):
        raise EntradaInvalidaError(f"TRF3: processo {valor!r} não é um número de processo do tribunal.")
    return clean_cnj(texto)


def publicacao_da_linha(valor: object) -> date:
    """A data de publicação; levanta ``EntradaInvalidaError`` na célula vazia ou que não é data."""
    data = ler_data_usuario(valor)
    if data is None:
        raise EntradaInvalidaError(f"TRF3: data_publicacao {valor!r} não é uma data.")
    return data


def _inesperada(resposta: requests.Response, problema: str) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"TRF3: {problema}.", tribunal="TRF3", etapa="baixar_acordao", url=resposta.url)


def url_do_documento(resposta: requests.Response, numero: str, publicacao: date) -> str:
    """O endereço do acórdão de ``publicacao`` na lista de acórdãos do processo.

    Raises:
        ProcessoSemAcordaoError: O portal não lista acórdão do processo.
        AcordaoDeOutraDataError: Os acórdãos listados são de outras datas.
        PaginaInesperadaError: Outra página, a lista de outro processo ou
            mais de um documento na data, sem como saber qual é o da linha.
    """
    html = resposta.content.decode("utf-8", errors="replace")
    doc = parse_html(html)
    if _NENHUM_ACORDAO.presente(doc):
        raise ProcessoSemAcordaoError(numero)
    campo = css_first(doc, "input#numeroProcessoSemFormatacao")
    if campo is None or campo.get("value") != numero:
        raise _inesperada(resposta, f"a resposta não é a lista de acórdãos do processo {numero}")
    documentos: dict[date, set[str]] = {}
    for link in css_select(doc, "fieldset li a"):
        data, rota = ler_data_br(element_text(link, strip=True)), _LINK.fullmatch(link.get("href") or "")
        if data is None or rota is None:
            raise _inesperada(resposta, f"a lista de acórdãos do processo {numero} tem um link fora do formato")
        documentos.setdefault(data, set()).add(rota[1])
    if not documentos:
        raise _inesperada(resposta, f"a lista de acórdãos do processo {numero} veio sem nenhum link")
    if publicacao not in documentos:
        raise AcordaoDeOutraDataError(numero, publicacao, sorted(documentos))
    do_dia = documentos[publicacao]
    if len(do_dia) > 1:
        raise _inesperada(
            resposta,
            f"o processo {numero} tem {len(do_dia)} acórdãos publicados em {publicacao:%d/%m/%Y}, e a lista não diz "
            "qual é o da linha; abra a url_inteiro_teor",
        )
    return f"{ACORDAOS_URL}Acordao/{do_dia.pop()}"


def extensao_do_documento(resposta: requests.Response, url: str, numero: str) -> str:
    """``.pdf`` ou ``.html``, conferido que a resposta é o documento pedido.

    O portal responde HTTP 200 também com páginas de erro. O HTML do Gedpro
    traz o id do documento num comentário; o do PJe, o número do processo.

    Raises:
        PaginaInesperadaError: A resposta é outra página.
    """
    if tem_cabecalho_pdf(resposta.content):
        return ".pdf"
    html = resposta.content.decode("utf-8", errors="replace")
    if _GEDPRO in url:
        e_o_documento = f"IdDoc[{url.rsplit('/', 1)[1]}]" in html and _DOCUMENTO_INVALIDO not in html
    else:
        e_o_documento = numero in clean_cnj(html_para_texto(html) or "")
    if not e_o_documento:
        raise _inesperada(resposta, f"a resposta a {url} não é o acórdão do processo {numero}")
    return ".html"


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("processo", "data_publicacao"),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de acórdão",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo"),
    sinal_nao_encontrado=_SEM_PROCESSO,
)
