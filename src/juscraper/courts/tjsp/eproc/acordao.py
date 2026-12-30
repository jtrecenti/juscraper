"""Inteiro teor do documento do eproc do TJSP pelo ``id_jurisprudencia`` da busca, em HTML.

O botão "Exibir inteiro teor do documento" leva a ``download_inteiro_teor``, no
mesmo endereço da busca. No portal da consulta pública
(``eproc-consulta.tjsp.jus.br``), onde a coleta busca, essa rota e a do PDF
redirecionam à página inicial, também num navegador, com a sessão da busca
aberta. O ``eproc2g.tjsp.jus.br`` tem a mesma busca, também sem login nem
CAPTCHA, e nele o mesmo link entrega o documento, do 2º grau e do Colégio
Recursal (sondas de 25/12/2026). O formato da resposta está em
:mod:`juscraper.courts._eproc.inteiro_teor`.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from ....utils.lote import DownloadEmLote, codigo_da_celula, rotulo_da_linha
from ..._eproc.enderecos import url_do_inteiro_teor
from ..._eproc.inteiro_teor import e_documento_do_eproc, e_id_do_eproc, erro_de_id, erro_sem_documento

if TYPE_CHECKING:
    import requests

_TRIBUNAL = "TJSP"

URL_DO_DOCUMENTO = url_do_inteiro_teor("https://eproc2g.tjsp.jus.br/eproc/externo_controlador.php", "")


def id_da_linha(valor: object) -> str:
    """O ``id_jurisprudencia`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal, como o
            id que virou número ao voltar de um CSV.
    """
    return codigo_da_celula(valor, e_id_do_eproc, erro_de_id(_TRIBUNAL, valor, "30 dígitos"))


def conteudo_do_documento(resposta: requests.Response, id_jurisprudencia: str) -> bytes:
    """O HTML do documento, como veio.

    Raises:
        PaginaInesperadaError: A resposta é outra página, como a de erro do
            portal ou a inicial.
    """
    if e_documento_do_eproc(resposta.content):
        return resposta.content
    raise erro_sem_documento(_TRIBUNAL, "baixar_acordao_eproc", resposta, id_jurisprudencia)


LOTE_COM_EPROC = DownloadEmLote(
    colunas=("id_jurisprudencia",),
    opcionais=("cd_acordao", "cd_foro", "fonte"),
    descricao="download(s) de acórdão",
    logger=logging.getLogger("juscraper.tjsp.eproc"),
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_jurisprudencia", "cd_acordao"),
)
"""O lote da tabela com linhas do eproc. A só do eSAJ fica no lote da família, e as pastas de ``retomada`` dela valem.

``fonte`` identifica a tabela na pasta, porque é ela que escolhe a rota da linha.
"""
