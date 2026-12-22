"""O que outros testes usam de ``test_listar_processos_retomada_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import json

import requests

TAMANHO = 400


TOTAL = 2000


CNJ_TJSP = "1000413-22.2017.8.26.0415"


CNJ_TJMG = "1000413-22.2017.8.13.0415"


class _Indice:
    """O ``_search`` de mentira de um alias, com ``total`` processos ordenados pelo número.

    ``cair_em`` derruba a conexão na busca que parte desse ``search_after``;
    ``chamadas_com_504``, contadas a partir de 1, respondem 504 (o fallback de
    ``size``). ``buscas`` guarda o ``(search_after, size)`` de cada pedido.
    """

    def __init__(
        self, *, total: int = TOTAL, cair_em: int | None = None, chamadas_com_504: frozenset[int] = frozenset()
    ) -> None:
        self.total, self.cair_em, self.chamadas_com_504 = total, cair_em, chamadas_com_504
        self.buscas: list[tuple[int, int]] = []

    def __call__(self, request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        corpo = json.loads(request.body or "{}")
        inicio = corpo.get("search_after", [0])[0]
        self.buscas.append((inicio, corpo["size"]))
        if len(self.buscas) in self.chamadas_com_504:
            return 504, {}, ""
        if inicio == self.cair_em:
            raise requests.ConnectionError(f"queda depois do processo {inicio}")
        fim = min(inicio + corpo["size"], self.total)
        hits = [
            {"_id": f"id-{n:04d}", "_source": {"numeroProcesso": f"{n:04d}"}, "sort": [n]}
            for n in range(inicio + 1, fim + 1)
        ]
        return 200, {}, json.dumps({"hits": {"total": {"value": self.total, "relation": "eq"}, "hits": hits}})
