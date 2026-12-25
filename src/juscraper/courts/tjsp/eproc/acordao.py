"""Inteiro teor do documento do eproc do TJSP pelo ``id_jurisprudencia`` da busca, em HTML.

O botão "Exibir inteiro teor do documento" leva a ``download_inteiro_teor``, no
mesmo endereço da busca. No portal da consulta pública
(``eproc-consulta.tjsp.jus.br``), onde a coleta busca, essa rota e a do PDF
redirecionam à página inicial, também num navegador, com a sessão da busca
aberta. O ``eproc2g.tjsp.jus.br`` tem a mesma busca, também sem login nem
CAPTCHA, e nele o mesmo link entrega o documento, do 2º grau e do Colégio
Recursal (sondas de 25/12/2026).

A resposta é uma página em ISO-8859-1, com um ``<article>`` por documento do
julgamento: o relatório com o voto, a ementa com o acórdão e, quando há, os
outros votos e o extrato da ata.
"""
from __future__ import annotations

import logging
import re

import requests

from ....common.celula import texto_da_celula
from ....core.download import COLUNA_CAMINHO_ACORDAO
from ....core.exceptions import PaginaInesperadaError
from ....core.failures import EntradaInvalidaError
from ....utils.lote import DownloadEmLote, rotulo_da_linha
from .parse import TRIBUNAL

URL_DO_DOCUMENTO = (
    "https://eproc2g.tjsp.jus.br/eproc/externo_controlador.php"
    "?acao=jurisprudencia@jurisprudencia/download_inteiro_teor&id_jurisprudencia="
)

_ID = re.compile(r"[0-9]{30}")
_DOCUMENTO = re.compile(rb"<title>\s*Documento:")


def id_da_linha(valor: object) -> str:
    """O ``id_jurisprudencia`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal, como o
            id que virou número ao voltar de um CSV.
    """
    texto = texto_da_celula(valor)
    if texto is None or not _ID.fullmatch(texto):
        raise EntradaInvalidaError(
            f"{TRIBUNAL} eproc: id_jurisprudencia {valor!r} fora da forma do portal (30 dígitos). Ao ler a tabela de "
            "um CSV, use dtype={'id_jurisprudencia': str}: como número, o id perde dígitos."
        )
    return texto


def conteudo_do_documento(resposta: requests.Response, id_jurisprudencia: str) -> bytes:
    """O HTML do documento, como veio.

    Raises:
        PaginaInesperadaError: A resposta é outra página, como a de erro do
            portal ou a inicial.
    """
    if _DOCUMENTO.search(resposta.content[:2000]):
        return resposta.content
    raise PaginaInesperadaError(
        f"{TRIBUNAL} eproc: a resposta ao id_jurisprudencia {id_jurisprudencia} não é o inteiro teor. O portal "
        'responde com a página "Falha no processamento da solicitação" ao id que não conhece.',
        tribunal=TRIBUNAL,
        etapa="baixar_acordao_eproc",
        url=resposta.url,
    )


def e_do_eproc(fonte: object) -> bool:
    """Se a célula ``fonte`` da tabela do ``cjsg`` diz que a linha veio do eproc."""
    return texto_da_celula(fonte) == "eproc"


LOTE_COM_EPROC = DownloadEmLote(
    origem="cjsg",
    colunas=("id_jurisprudencia",),
    opcionais=("cd_acordao", "cd_foro", "fonte"),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de acórdão",
    logger=logging.getLogger("juscraper.tjsp.eproc"),
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_jurisprudencia", "cd_acordao"),
)
"""O lote da tabela com linhas do eproc. A só do eSAJ fica no lote da família, e as pastas de ``retomada`` dela valem.

``fonte`` identifica a tabela na pasta, porque é ela que escolhe a rota da linha.
"""
