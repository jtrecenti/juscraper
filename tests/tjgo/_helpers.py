"""Pedidos falsos da busca do TJGO para os contratos offline: um POST por página, na ordem registrada."""
from __future__ import annotations

from typing import Final

import responses

from juscraper.courts.tjgo.download import CODIFICACAO, SEARCH_URL
from tests._helpers import corpo_form_enviado, load_sample_bytes

#: Os samples têm 10 decisões por página, e não as 50 do padrão.
TAMANHO_DOS_SAMPLES: Final = 10


def responder(*samples: str | bytes) -> None:
    """Registra um POST da busca por sample (nome em ``cjsg/`` ou o corpo), na ordem; o último se repete."""
    for sample in samples:
        corpo = sample if isinstance(sample, bytes) else load_sample_bytes("tjgo", f"cjsg/{sample}")
        responses.post(SEARCH_URL, body=corpo, status=200, content_type="text/html; charset=iso-8859-1")


def formularios() -> list[dict[str, str]]:
    """O formulário de cada POST enviado, lido em ISO-8859-1 como o Projudi o lê."""
    return [
        corpo_form_enviado(chamada.request, encoding=CODIFICACAO)
        for chamada in responses.calls
        if chamada.request.method == "POST"
    ]


def tokens_enviados() -> list[str]:
    """O ``g-recaptcha-response`` de cada POST, vazio na página que foi sem token."""
    return [formulario["g-recaptcha-response"] for formulario in formularios()]


def paginas_pedidas() -> list[int]:
    """A página (1-based) de cada POST, pelo deslocamento ``PosicaoPaginaAtual``."""
    return [int(formulario["PosicaoPaginaAtual"]) + 1 for formulario in formularios()]
