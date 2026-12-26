"""As respostas gravadas do eproc do TJSP e o corpo que o raspador enviou, para os testes de contrato."""
from __future__ import annotations

from urllib.parse import parse_qs

import responses

from juscraper.courts.tjsp.eproc.busca import URL
from tests._helpers import corpo_enviado, corpo_form_exato_matcher, load_sample_bytes


def responder(*caminhos: str, corpo: list[tuple[str, str]] | None = None) -> None:
    """Uma resposta do ``POST`` da busca por sample, na ordem; com ``corpo``, só ao pedido com esse formulário."""
    campos: dict[str, str | list[str]] = {}
    for nome, valor in corpo or []:
        campos[nome] = [*campos.get(nome, []), valor]
    for caminho in caminhos:
        responses.add(
            responses.POST, URL, body=load_sample_bytes("tjsp", caminho), content_type="text/html; charset=iso-8859-1",
            match=[corpo_form_exato_matcher(campos)] if corpo is not None else [],
        )


def enviado(numero: int) -> dict[str, list[str]]:
    """O formulário do pedido ``numero``, com a lista de valores de cada campo."""
    return parse_qs(corpo_enviado(responses.calls[numero].request), keep_blank_values=True)
