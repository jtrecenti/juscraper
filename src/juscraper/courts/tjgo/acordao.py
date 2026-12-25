"""PDF do inteiro teor do TJGO pelo ``id_arquivo`` da busca.

O botão "Baixar Inteiro teor" da página de resultados faz um POST na própria
``ConsultaJurisprudencia``, com o id e o token do Turnstile na query string, e
o Projudi devolve o PDF num pedido só (sondas de 24/12/2026):

- a sessão que fez a busca baixa sem token os arquivos que ela listou, de
  todas as páginas baixadas;
- o arquivo que a sessão não listou pede um token, que vale só para ele;
- sem token, volta HTTP 200 com o formulário da busca e o aviso
  :data:`~juscraper.courts.tjgo.turnstile.MENSAGEM_DA_RECUSA_DO_ARQUIVO`. A
  recusa não desautoriza a sessão para os outros arquivos.

Por isso cada arquivo é pedido primeiro sem token, e o token só é gerado na
recusa. O id que o portal não conhece volta HTTP 200, com token, na página
"Erro, arquivo não disponível ou bloqueado".
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import MOTIVO_CAPTCHA_ESGOTADO, MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA
from juscraper.utils.consulta_em_lote import seguidos
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .download import CODIFICACAO, TurnstileRecusadoError
from .parse import mensagem_do_portal
from .turnstile import recusou

logger = logging.getLogger("juscraper.tjgo")

# Arquivos seguidos com todos os tokens recusados que encerram o lote, como no ``cpopg`` do TJMS.
RECUSAS_SEGUIDAS = 2

_ID_ARQUIVO = re.compile(r"[0-9]+")
_MARCA_SEM_DOCUMENTO = "arquivo não disponível ou bloqueado"
_SEM_DOCUMENTO = f'o Projudi respondeu "{_MARCA_SEM_DOCUMENTO}"'


class InteiroTeorIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O portal respondeu, mas não entregou o PDF do ``id_arquivo``; nada é gravado (``nao_pdf``)."""

    def __init__(self, id_arquivo: str, mensagem: str) -> None:
        """Guarda o ``id_arquivo`` pedido e prefixa a mensagem com ele."""
        self.id_arquivo = id_arquivo
        super().__init__(f"TJGO: id_arquivo {id_arquivo}: {mensagem}")


class ArquivoIndisponivelError(InteiroTeorIndisponivelError):
    """O portal respondeu "arquivo não disponível ou bloqueado"; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO


def id_da_linha(valor: object) -> str:
    """O ``id_arquivo`` da busca, em texto; levanta ``EntradaInvalidaError`` vazio ou com algo além de dígitos."""
    texto = texto_da_celula(valor)
    if texto is None or not _ID_ARQUIVO.fullmatch(texto):
        raise EntradaInvalidaError(f"TJGO: id_arquivo {valor!r} fora da forma do portal (só dígitos).")
    return texto


def parametros_do_arquivo(id_arquivo: str, token: str) -> dict[str, str]:
    """A query string do POST do botão "Baixar Inteiro teor"; ``token`` vazio, na sessão que listou o arquivo."""
    return {"PaginaAtual": "1", "Id_Arquivo": id_arquivo, "g-recaptcha-response": token}


def baixar_inteiro_teor(
    id_arquivo: str, pedir: Callable[[dict[str, str]], requests.Response], gerar_token: Callable[[], str]
) -> bytes:
    """O PDF do ``id_arquivo``: um pedido sem token e, enquanto o portal recusar, um por token novo.

    Args:
        id_arquivo: O id, já conferido por :func:`id_da_linha`.
        pedir: Faz o POST com os parâmetros da query string.
        gerar_token: Devolve um token novo do Turnstile; só é chamada na recusa.

    Raises:
        TurnstileRecusadoError: O portal recusou todos os tokens.
        ArquivoIndisponivelError: O portal diz que o arquivo não está disponível.
        InteiroTeorIndisponivelError: Outra resposta que não é PDF.
    """
    for tentativa in range(TOKENS_POR_RECUSA + 1):
        token = gerar_token() if tentativa else ""
        resposta = pedir(parametros_do_arquivo(id_arquivo, token))
        if tem_cabecalho_pdf(resposta.content):
            return resposta.content
        pagina = resposta.content.decode(CODIFICACAO)
        if _MARCA_SEM_DOCUMENTO in pagina:
            raise ArquivoIndisponivelError(id_arquivo, f"{_SEM_DOCUMENTO}; nada foi gravado.")
        if not recusou(pagina):
            aviso = mensagem_do_portal(pagina)
            raise InteiroTeorIndisponivelError(
                id_arquivo,
                f"o Projudi avisou {aviso!r}; nada foi gravado." if aviso else mensagem_sem_pdf("o Projudi", resposta),
            )
    raise TurnstileRecusadoError(
        f"TJGO: o Projudi recusou o token do Turnstile {TOKENS_POR_RECUSA} vezes no id_arquivo {id_arquivo}. "
        "Espere alguns minutos e tente de novo."
    )


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_arquivo",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "processo", "id_arquivo"),
    encerrar=seguidos(MOTIVO_CAPTCHA_ESGOTADO, RECUSAS_SEGUIDAS),
    sinal_nao_encontrado=_SEM_DOCUMENTO,
)
