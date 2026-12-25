"""PDF do inteiro teor do TJMG pelo ``id_acordao`` da busca, sem sessão nem captcha.

O espelho do acórdão, que se abre pelo link de cada resultado, tem o botão
"Inteiro Teor PDF". Ele leva a ``relatorioEspelhoAcordao.do`` com os seis
números que a lista de resultados já traz em cada acórdão (``procAno=24&...``),
e por isso o espelho não precisa ser pedido. A rota responde também sem a
sessão da busca e sem a validação do captcha (sondas de 24/12/2026).

O número do processo não basta como chave: ``sequencialAcordao`` separa os
acórdãos do mesmo recurso. A chave que o portal não conhece volta HTTP 200, com
o formulário de busca e o aviso "Acórdão não encontrado.".
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

import requests

from juscraper.common.celula import texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_ACORDAO, EntradaInvalidaError, ErroComMotivo
from juscraper.utils.lote import DownloadEmLote, rotulo_da_linha

from .documento import pedido_do_documento
from .download import BASE

logger = logging.getLogger("juscraper.tjmg")

PERFIL_ACORDAO = "acordao"
"""Perfil HTTP do PDF do inteiro teor, declarado em ``TJMGScraper.perfis_http``."""

INTEIRO_TEOR_URL = f"{BASE}/relatorioEspelhoAcordao.do"

# Os parâmetros da rota, na ordem dos números do ``id_acordao`` (:func:`~.parse.id_acordao`).
_PARAMETROS = ("ano", "ttriCodigo", "codigoOrigem", "numero", "sequencial", "sequencialAcordao")
_ID = re.compile(r"[0-9]+(?:-[0-9]+){5}")

_SEM_ACORDAO = 'o portal respondeu "Acórdão não encontrado."'
_MARCA_SEM_ACORDAO = "Acórdão não encontrado".encode("iso-8859-1")


class InteiroTeorIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O portal respondeu, mas não entregou o PDF do ``id_acordao``; nada é gravado (``nao_pdf``)."""

    def __init__(self, id_acordao: str, mensagem: str) -> None:
        """Guarda o ``id_acordao`` pedido e prefixa a mensagem com ele."""
        self.id_acordao = id_acordao
        super().__init__(f"TJMG: id_acordao {id_acordao}: {mensagem}")


class AcordaoNaoEncontradoError(InteiroTeorIndisponivelError):
    """O portal respondeu "Acórdão não encontrado." ao ``id_acordao``; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO


class MonocraticaSemAcordaoError(ErroComMotivo):
    """A linha da busca é de decisão monocrática, que não tem acórdão; no lote, ``sem_acordao``."""

    motivo = MOTIVO_SEM_ACORDAO


_BASES_SEM_ACORDAO = ("monocraticas", "vice_presidencia")


def recusar_monocratica(baixar: Callable[[Any], str]) -> Callable[[object], str]:
    """``baixar`` só para as linhas com arquivo, pela coluna ``base`` do ``cjsg``, quando a tabela a tem.

    Raises:
        MonocraticaSemAcordaoError: A linha é das monocráticas ou da Vice-Presidência.
    """

    def baixar_acordao(linha: object) -> str:
        base = texto_da_celula(getattr(linha, "base", None))
        if base in _BASES_SEM_ACORDAO:
            raise MonocraticaSemAcordaoError(
                f"TJMG: linha da base {base!r}, sem acórdão; o texto da decisão está no inteiro_teor da busca."
            )
        return baixar(linha)

    return baixar_acordao


def id_da_linha(valor: object) -> str:
    """O ``id_acordao`` da busca, conferido.

    Raises:
        EntradaInvalidaError: Célula vazia ou fora da forma da coluna.
    """
    texto = texto_da_celula(valor)
    if texto is None or not (_ID.fullmatch(texto) or pedido_do_documento(texto)):
        raise EntradaInvalidaError(
            f"TJMG: id_acordao {valor!r} fora da forma da coluna id_acordao do cjsg (seis números separados por "
            "hífen, como 24-1-0-506095-1-0, ou o código do arquivo das turmas recursais). O número do processo não "
            "serve."
        )
    return texto


def parametros_do_pdf(id_acordao: str) -> dict[str, str]:
    """Os parâmetros do botão "Inteiro Teor PDF" do espelho, a partir do ``id_acordao`` já conferido."""
    return {"inteiroTeor": "true", **dict(zip(_PARAMETROS, id_acordao.split("-"), strict=True))}


def conteudo_do_pdf(resposta: requests.Response, id_acordao: str) -> bytes:
    """O PDF da resposta.

    Raises:
        AcordaoNaoEncontradoError: A página "Acórdão não encontrado.".
        InteiroTeorIndisponivelError: Outra resposta que não é PDF.
    """
    if tem_cabecalho_pdf(resposta.content):
        return resposta.content
    if _MARCA_SEM_ACORDAO in resposta.content:
        raise AcordaoNaoEncontradoError(id_acordao, f"{_SEM_ACORDAO}; nada foi gravado.")
    raise InteiroTeorIndisponivelError(id_acordao, mensagem_sem_pdf("o portal", resposta))


LOTE_ACORDAOS = DownloadEmLote(
    origem="cjsg",
    colunas=("id_acordao",),
    coluna_caminho=COLUNA_CAMINHO_ACORDAO,
    descricao="download(s) de inteiro teor",
    logger=logger,
    # O id antes do processo, que é o mesmo nos acórdãos de um recurso.
    rotulo=lambda linha: rotulo_da_linha(linha, "id_acordao", "processo"),
    sinal_nao_encontrado=_SEM_ACORDAO,
    opcionais=("base",),
)
