"""O PDF do inteiro teor do acórdão, que o STJ serve pelo número de registro e pela data de publicação."""
from __future__ import annotations

import re
from datetime import date

import requests

from juscraper.common.celula import celula_vazia, texto_da_celula
from juscraper.common.datas import ler_data_usuario
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, EntradaInvalidaError, ErroComMotivo

INTEIRO_TEOR_URL = "https://processo.stj.jus.br/SCON/GetInteiroTeorDoAcordao"

_REGISTRO = re.compile(r"\d{12}")
_NAO_ENCONTRADO = "Acórdão não encontrado".encode("latin-1")


class AcordaoInvalidoError(EntradaInvalidaError):
    """Número de registro ou data de publicação que não serve para o pedido; no lote, ``entrada_invalida``."""


class AcordaoNaoEncontradoError(ErroComMotivo):
    """O STJ não tem acórdão com esse registro e essa data de publicação; no lote, ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO


class AcordaoIndisponivelError(RespostaSemPdfError):
    """O STJ respondeu sem PDF; nada é gravado, e no lote a linha sai ``nao_pdf``."""


def ler_acordao(numero_registro: object, data_publicacao: object) -> tuple[str, date]:
    """O registro e a data conferidos.

    Raises:
        AcordaoInvalidoError: Registro sem 12 dígitos, ou data vazia ou ilegível.
    """
    registro = re.sub(r"[/.\-\s]", "", texto_da_celula(numero_registro) or "")
    publicacao = None if celula_vazia(data_publicacao) else ler_data_usuario(data_publicacao)
    if not _REGISTRO.fullmatch(registro) or publicacao is None:
        raise AcordaoInvalidoError(
            "STJ: o acórdão se pede pelas colunas numero_registro (12 dígitos) e data_publicacao do listar_decisoes; "
            f"recebido {numero_registro!r} e {data_publicacao!r}."
        )
    return registro, publicacao


def pdf_da_resposta(resposta: requests.Response, registro: str, publicacao: date) -> bytes:
    """O PDF da ``resposta``.

    Raises:
        AcordaoNaoEncontradoError: O STJ respondeu que não tem o acórdão.
        AcordaoIndisponivelError: Veio outra coisa no lugar do PDF.
    """
    if tem_cabecalho_pdf(resposta.content):
        return resposta.content
    if resposta.content.strip() == _NAO_ENCONTRADO:
        raise AcordaoNaoEncontradoError(
            f"STJ: não há acórdão do registro {registro} publicado em {publicacao:%d/%m/%Y}."
        )
    raise AcordaoIndisponivelError(mensagem_sem_pdf("o STJ", resposta))
