"""Inteiro teor do documento do TJSC pelo ``id_jurisprudencia`` da busca, em HTML.

O botão "Exibir inteiro teor do documento" leva a uma de duas rotas, conforme
a origem do documento, e as duas devolvem HTML em ISO-8859-1 (sondas de
24/12/2026):

- ``download_inteiro_teor``, dos documentos do eproc, com id de 30 dígitos: a
  página inteira, com um ``<article>`` por documento do julgamento (no
  acórdão, o relatório com o voto, a ementa com o acórdão e o extrato da ata);
- ``tj_sc@jurisprudenciaInteiroTeor/inteiroTeor``, dos documentos dos sistemas
  anteriores e do Conselho da Magistratura, com id de 7 dígitos: um trecho de
  HTML, sem ``<html>``. O link do portal leva também o número do processo, que
  a rota não usa.

O tamanho do id separou as rotas nos 220 links conferidos, dos 11 tipos
de documento. O id pedido à rota errada, ou que o portal não conhece, volta
HTTP 200 com a página "Falha no processamento da solicitação".
"""

from __future__ import annotations

import logging
import re

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .download import CONTROLADOR_URL

logger = logging.getLogger("juscraper.tjsc")

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do inteiro teor, declarado em ``TJSCScraper.perfis_http``."""

_ID_DO_EPROC = re.compile(r"[0-9]{30}")
_ID_ANTERIOR = re.compile(r"[0-9]{1,10}")
_ACAO_DO_EPROC = "jurisprudencia@jurisprudencia/download_inteiro_teor"
_ACAO_ANTERIOR = "tj_sc@jurisprudenciaInteiroTeor/inteiroTeor"

_DOCUMENTO_DO_EPROC = re.compile(rb"<title>\s*Documento:")
# O documento anterior é só o miolo do HTML, em parágrafos desde o começo (``<p align="justify">``, ou ``<p>`` em
# acórdãos de 2006); as páginas do portal (erro, documento indisponível) são HTML completas.
_DOCUMENTO_ANTERIOR = re.compile(rb"<p[\s>]", re.IGNORECASE)
_PAGINA_COMPLETA = re.compile(rb"\s*(?:<\?xml[^>]*>\s*)?<(?:!doctype|html)\b", re.IGNORECASE)
# Os acentos ficam de fora: a página declara UTF-8 e vem em ISO-8859-1.
_INDISPONIVEL = re.compile(rb"<title>\s*Conte.{1,2}do Indispon.{1,2}vel\s*</title>")
# As duas barreiras do portal: a verificação com CAPTCHA e a página, em HTTP 298, "Bloqueio temporário do portal
# institucional", que recusa todo pedido do IP (24/12/2026).
_BLOQUEIO = re.compile(rb"verifica.{2,4}o de seguran.{1,2}a|<title>[^<]*bloqueio tempor[^<]*</title>", re.IGNORECASE)
_SEM_DOCUMENTO = 'o portal respondeu "Conteúdo Indisponível" ao id_jurisprudencia'


class DocumentoIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal diz que o conteúdo não está disponível (restrição de acesso); no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO

    def __init__(self, id_jurisprudencia: str) -> None:
        """Guarda o ``id_jurisprudencia`` pedido."""
        self.id_jurisprudencia = id_jurisprudencia
        super().__init__(f"TJSC: {_SEM_DOCUMENTO} {id_jurisprudencia}.")


def id_da_linha(valor: object) -> str:
    """O ``id_jurisprudencia`` da busca, em texto, sem os espaços das pontas.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma do portal, como o
            id de 30 dígitos que virou número ao voltar de um CSV.
    """
    texto = texto_da_celula(valor)
    if texto is None or not (_ID_DO_EPROC.fullmatch(texto) or _ID_ANTERIOR.fullmatch(texto)):
        raise EntradaInvalidaError(
            f"TJSC: id_jurisprudencia {valor!r} fora da forma do portal (30 dígitos, ou até 10 nos documentos "
            "antigos). Ao ler a tabela de um CSV, use dtype={'id_jurisprudencia': str}: como número, o id perde "
            "dígitos."
        )
    return texto


def _e_do_eproc(id_jurisprudencia: str) -> bool:
    return _ID_DO_EPROC.fullmatch(id_jurisprudencia) is not None


def url_do_documento(id_jurisprudencia: str) -> str:
    """O endereço do inteiro teor, na rota do id."""
    acao = _ACAO_DO_EPROC if _e_do_eproc(id_jurisprudencia) else _ACAO_ANTERIOR
    return f"{CONTROLADOR_URL}?acao={acao}&id_jurisprudencia={id_jurisprudencia}"


def conteudo_do_documento(resposta: requests.Response, id_jurisprudencia: str) -> bytes:
    """O HTML do documento, como veio; levanta quando a resposta não é o documento.

    Raises:
        DocumentoIndisponivelError: A página "Conteúdo Indisponível".
        BotChallengeBlockedError: A página "Verificação de segurança", com CAPTCHA, ou a de
            "Bloqueio temporário do portal institucional".
        PaginaInesperadaError: Outra página, como a de erro do portal.
    """
    conteudo = resposta.content
    inicio = conteudo[:2000]
    if _e_do_eproc(id_jurisprudencia):
        e_o_documento = _DOCUMENTO_DO_EPROC.search(inicio) is not None
    else:
        e_o_documento = _PAGINA_COMPLETA.match(inicio) is None and _DOCUMENTO_ANTERIOR.search(inicio) is not None
    if e_o_documento:
        return conteudo
    if _INDISPONIVEL.search(conteudo):
        raise DocumentoIndisponivelError(id_jurisprudencia)
    if _BLOQUEIO.search(conteudo):
        raise BotChallengeBlockedError(
            "TJSC", resposta.url, bot_manager="WAF",
            mensagem=(
                f"O TJSC respondeu a {resposta.url} com a verificação de segurança (CAPTCHA) ou o bloqueio temporário "
                "do acesso, que o raspador não resolve. Aguarde antes de tentar de novo, com sleep_time maior."
            ),
        )
    raise PaginaInesperadaError(
        f"TJSC: a resposta ao id_jurisprudencia {id_jurisprudencia} não é o inteiro teor. O portal responde com a "
        'página "Falha no processamento da solicitação" ao id que não conhece.',
        tribunal="TJSC",
        etapa="baixar_acordao",
        url=resposta.url,
    )


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_jurisprudencia",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_jurisprudencia"),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
