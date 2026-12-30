"""Inteiro teor do documento do TRF2 e do TRF4 pelo ``id_jurisprudencia`` da busca, em HTML.

A rota é a do eproc (:mod:`.inteiro_teor`), com id de 29 ou 30 dígitos. Os documentos do TRF4 anteriores ao eproc
vêm noutro HTML, sem ``<title>``, às vezes com um quadro do Diário Eletrônico antes. Os mais antigos não têm texto:
nas sondas de 26/12/2026, os acórdãos de 1989, 1995 e 2001 respondiam "Data de publicação ou disponibilização deve
ser informada", e os de 2005 em diante abriam.

O TRF4 busca o documento das turmas recursais no eproc de cada seção judiciária. Em 27/12/2026, os do RS abriam, e os de
SC respondiam "Erro acessando serviço", porque o portal não alcançava o servidor de lá; os do PR abriam na véspera.
"""
from __future__ import annotations

import re

import requests

from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, ErroComMotivo
from juscraper.utils.lote import codigo_da_celula

from .inteiro_teor import e_documento_do_eproc, erro_de_id, erro_sem_documento

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``perfis_http``."""

_ID = re.compile(r"[0-9]{29,30}")
_DOCUMENTO_ANTERIOR = re.compile(
    rb"\s*(?:<table border=1 align=right[^>]*>|<html>\s*<head>\s*<style>\s*table\s*\{)", re.IGNORECASE
)
# Os acentos ficam de fora: a página vem em ISO-8859-1.
_SEM_TEXTO = re.compile(rb"Data de publica.{2,4}o ou disponibiliza.{2,4}o deve ser informada")
SEM_INTEIRO_TEOR = "o portal não tem o inteiro teor do id_jurisprudencia"


class InteiroTeorIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal lista o documento, mas não tem o inteiro teor dele; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, tribunal: str, id_jurisprudencia: str) -> None:
        """Guarda o ``id_jurisprudencia`` pedido."""
        self.tribunal = tribunal
        self.id_jurisprudencia = id_jurisprudencia
        super().__init__(f"{tribunal}: {SEM_INTEIRO_TEOR} {id_jurisprudencia}.")


def id_da_linha(tribunal: str, valor: object) -> str:
    """O ``id_jurisprudencia`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal, como o
            id que virou número ao voltar de um CSV.
    """
    return codigo_da_celula(valor, _ID.fullmatch, erro_de_id(tribunal, valor, "29 ou 30 dígitos"))


def conteudo_do_documento(tribunal: str, resposta: requests.Response, id_jurisprudencia: str) -> bytes:
    """O HTML do documento, como veio; levanta quando a resposta não é o documento.

    Raises:
        InteiroTeorIndisponivelError: A resposta aos documentos antigos sem texto.
        PaginaInesperadaError: Outra página, como a de erro do portal.
    """
    conteudo = resposta.content
    if e_documento_do_eproc(conteudo) or _DOCUMENTO_ANTERIOR.match(conteudo):
        return conteudo
    if _SEM_TEXTO.search(conteudo):
        raise InteiroTeorIndisponivelError(tribunal, id_jurisprudencia)
    raise erro_sem_documento(tribunal, "baixar_acordaos", resposta, id_jurisprudencia)
