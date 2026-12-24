"""As respostas gravadas do eproc do TJSP e o corpo que o raspador enviou, para os testes de contrato."""
from __future__ import annotations

from urllib.parse import parse_qs

import responses
from responses.matchers import urlencoded_params_matcher

from juscraper.courts.tjsp.eproc.busca import URL
from tests._helpers import corpo_enviado, load_sample_bytes


def responder(*caminhos: str, corpo: list[tuple[str, str]] | None = None) -> None:
    """Uma resposta do ``POST`` da busca por sample, na ordem; com ``corpo``, só ao pedido com esse formulário."""
    for caminho in caminhos:
        responses.add(
            responses.POST, URL, body=load_sample_bytes("tjsp", caminho), content_type="text/html; charset=iso-8859-1",
            match=[urlencoded_params_matcher(dict(corpo), allow_blank=True)] if corpo is not None else [],
        )


def enviado(numero: int) -> dict[str, list[str]]:
    """O formulário do pedido ``numero``, com a lista de valores de cada campo."""
    return parse_qs(corpo_enviado(responses.calls[numero].request), keep_blank_values=True)
