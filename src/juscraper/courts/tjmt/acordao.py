"""PDF das decisões do TJMT pela Consulta Processual do tribunal, sem login nem captcha.

A API da jurisprudência manda parte das monocráticas do PJe sem texto nenhum
(#1328). A Consulta Processual (``consultaprocessual.tjmt.jus.br``), para onde
as consultas públicas do PJe redirecionam, tem o PDF delas. São três pedidos
por decisão: os autos do número, os eventos dos autos de 2º grau, com os
documentos de cada um, e o PDF. O ``idDocumento`` do evento é o mesmo da
jurisprudência (a coluna ``id`` do ``cjsg``), e é ele que diz qual é o
documento (sondas de 25/12/2026).

As respostas trazem CPF, filiação e nascimento das partes: daqui só saem o
código dos autos e a chave do documento, e nada mais é guardado nem vai para mensagem.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from typing import Any

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.common.cnj import clean_cnj, numero_de_processo_valido
from juscraper.core.corpo_json import corpo_json
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, RespostaSemPdfError, tem_cabecalho_pdf
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.core.http import RequestFn
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha
from juscraper.utils.pagination import RespostaJson

logger = logging.getLogger("juscraper.tjmt")

CONSULTA_URL = "https://hellsgate.tjmt.jus.br/consultaprocessual"

#: Autos por pedido. Um número tem poucos: os do 1º grau, os do 2º e os dos recursos. O firewall do portal
#: recusa 100 (HTTP 403, "Acesso Negado") e aceita 20 (25/12/2026).
AUTOS_POR_PEDIDO = 20
_AUTOS = RespostaJson(("totalRegistros",), ("itens",), "codigoProcesso")
_MARCA_DO_BLOQUEIO = b"TJMT - Acesso Negado"
_SEGUNDO_GRAU = 2
_ID = re.compile(r"[1-9][0-9]*")
_SEM_DOCUMENTO = "a Consulta Processual não traz o documento nos autos de 2º grau"


class DecisaoInvalidaError(EntradaInvalidaError):
    """O ``processo`` não é um número CNJ, ou o ``id`` não é o de um documento do PJe; nada é pedido."""


class DocumentoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """A Consulta Processual não traz o documento da decisão, ou o marca como sigiloso; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, processo: str, id_documento: str, *, sigiloso: bool = False) -> None:
        """Guarda o processo e o id pedidos."""
        self.processo = processo
        self.id_documento = id_documento
        self.sigiloso = sigiloso
        causa = "a Consulta Processual marca o documento como sigiloso" if sigiloso else _SEM_DOCUMENTO
        super().__init__(f"TJMT: processo {processo}, id {id_documento}: {causa}; nada foi gravado.")


class AcordaoNaoPdfError(RespostaSemPdfError):
    """O link do documento respondeu com algo que não é PDF; nada é gravado (``nao_pdf``)."""


def conferir_bloqueio(resposta: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` na página "Acesso Negado" do firewall do portal.

    Vai em ``on_response=``, para valer antes da política de novas tentativas.
    """
    if resposta.status_code == 403 and _MARCA_DO_BLOQUEIO in resposta.content:
        raise BotChallengeBlockedError("TJMT", resposta.url, bot_manager="firewall do portal")


def conferir_decisao(processo: object, id_documento: object) -> tuple[str, str]:
    """O número do processo, só com dígitos, e o id do documento, em texto.

    Raises:
        DecisaoInvalidaError: Número que não é CNJ (``396/2007``, dos sistemas
            antigos) ou id que não é inteiro positivo: as monocráticas do
            Proteus vêm com ``0``.
    """
    if not numero_de_processo_valido(processo):
        raise DecisaoInvalidaError(f"TJMT: processo {processo!r} não é um número CNJ, de 20 dígitos.")
    texto = texto_da_celula(id_documento) or ""
    if not _ID.fullmatch(texto):
        raise DecisaoInvalidaError(
            f"TJMT: id {id_documento!r} não é o de um documento do PJe. As monocráticas do sistema anterior "
            "(origem Proteus) vêm com 0."
        )
    return clean_cnj(processo), texto


def decisao_da_linha(linha: object) -> tuple[str, str]:
    """O número e o id da linha do ``cjsg``, conferidos por :func:`conferir_decisao`.

    Recusa também a ``origem`` Proteus, o sistema anterior: os acórdãos dele
    têm ids de outra contagem, que no PJe podem ser de outro documento.
    """
    if getattr(linha, "origem", None) == "Proteus":
        raise DecisaoInvalidaError("TJMT: a decisão é do sistema anterior (origem Proteus), e o id não é do PJe.")
    return conferir_decisao(getattr(linha, "processo", None), getattr(linha, "id", None))


def _resposta_inesperada(url: str, problema: str) -> PaginaInesperadaError:
    """O erro da resposta em outra forma, sem trecho do corpo, que pode trazer dados das partes."""
    return PaginaInesperadaError(
        f"TJMT: a Consulta Processual respondeu {problema}.", tribunal="TJMT", etapa="baixar_acordao", url=url
    )


def _pedir_objeto(request_fn: RequestFn, url: str, **kwargs: Any) -> dict[str, Any]:
    """O objeto JSON da resposta; não usa ``exigir_json``, cujo erro cita o começo do corpo."""
    corpo = corpo_json(request_fn("GET", url, perfil="consulta", **kwargs))
    if not isinstance(corpo, dict):
        raise _resposta_inesperada(url, "sem um objeto JSON")
    return corpo


def _objetos(corpo: dict[str, Any], chave: str, url: str) -> list[dict[str, Any]]:
    """A lista de objetos em ``corpo[chave]``; vazia no ``null``, como a API grava a lista sem itens.

    A chave ausente levanta: é resposta em outra forma, e não lista vazia.
    """
    if chave in corpo and corpo[chave] is None:
        return []
    valor = corpo.get(chave)
    if not isinstance(valor, list) or not all(isinstance(item, dict) for item in valor):
        raise _resposta_inesperada(url, f"sem a lista {chave!r}")
    return valor


def _campo(item: dict[str, Any], chave: str, url: str) -> str:
    """O campo obrigatório ``chave``, em texto."""
    valor = item.get(chave)
    if not valor:
        raise _resposta_inesperada(url, f"sem o campo {chave!r}")
    return str(valor)


def _documentos(
    request_fn: RequestFn, numero: str, itens: list[dict[str, Any]]
) -> Iterator[tuple[str, dict[str, Any]]]:
    """A pasta e cada documento dos autos de 2º grau de ``numero`` em ``itens``, com um pedido por autos.

    Só os de 2º grau: o 1º é outra instalação do PJe, com a própria contagem
    de ids, em que o mesmo id pode ser de outro documento.
    """
    for autos in itens:
        if autos.get("idInstancia") != _SEGUNDO_GRAU or autos.get("numeroUnico") != numero:
            continue
        codigo = _campo(autos, "codigoProcesso", CONSULTA_URL)
        url = f"{CONSULTA_URL}/ProcessosJudiciais/{numero}/{codigo}"
        pasta = f"{CONSULTA_URL}/DocumentosProcessosJudiciais/{numero}/{codigo}/documentos"
        for evento in _objetos(_pedir_objeto(request_fn, url), "eventos", url):
            for documento in _objetos(evento, "documentos", url):
                yield pasta, documento


def url_do_documento(request_fn: RequestFn, numero: str, id_documento: str) -> str:
    """O endereço do PDF do documento ``id_documento`` nos autos de 2º grau de ``numero``.

    A API entrega o PDF pela chave mesmo com o número de outro processo, então
    a chave só sai do documento que tem o id pedido, nos autos do número pedido.

    Raises:
        DocumentoIndisponivelError: Nenhum dos autos traz o id, ou o documento é sigiloso.
        PaginaInesperadaError: Resposta em outra forma, ou o número tem mais
            autos do que a resposta trouxe e o id não está nos que vieram.
    """
    url = f"{CONSULTA_URL}/ProcessosJudiciais/v2"
    busca = _pedir_objeto(request_fn, url, params={"Skip": 0, "Take": AUTOS_POR_PEDIDO, "numeroUnico": numero})
    itens = _objetos(busca, "itens", url)
    for pasta, documento in _documentos(request_fn, numero, itens):
        if str(documento.get("idDocumento")) == id_documento:
            if documento.get("sigiloso"):
                raise DocumentoIndisponivelError(numero, id_documento, sigiloso=True)
            return f"{pasta}/{_campo(documento, 'chaveAcesso', pasta)}"
    total = _AUTOS.n_resultados(busca)
    if total is None or total > len(itens):
        raise _resposta_inesperada(url, f"{len(itens)} dos {total} autos do processo {numero}")
    raise DocumentoIndisponivelError(numero, id_documento)


def conteudo_do_pdf(resposta: requests.Response) -> bytes:
    """O PDF da resposta; levanta :class:`AcordaoNaoPdfError`, sem citar o corpo, com outro conteúdo."""
    if not tem_cabecalho_pdf(resposta.content):
        tipo = resposta.headers.get("Content-Type")
        raise AcordaoNaoPdfError(f"TJMT: a Consulta Processual respondeu {tipo!r} sem PDF; nada foi gravado.")
    return resposta.content


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("processo", "id"),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de decisão",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id"),
    sinal_nao_encontrado=f"{_SEM_DOCUMENTO}, ou o marca como sigiloso",
    opcionais=("origem",),
)
