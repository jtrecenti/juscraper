"""Raspador autenticado e processos dos contratos offline do PDPJ."""
from __future__ import annotations

from typing import Any

import juscraper as jus

# Token JWT minimo (header + payload com ``exp`` futura) so para passar pelo
# decoder do PyJWT em ``PdpjScraper.auth``. Nao bate com nenhuma chave real:
# os testes mockam a rede e nunca o enviam para fora.
FAKE_TOKEN = (
    "eyJhbGciOiJub25lIiwidHlwIjoiSldUIn0."
    "eyJzdWIiOiJ0ZXN0IiwiZXhwIjo5OTk5OTk5OTk5LCJpYXQiOjE3MDAwMDAwMDB9."
)
PROC = "10029886420194014100"
OUTRO = "00000011120248260100"

# Método -> (sufixo do endpoint, sample do processo que responde bem).
METODOS_DE_LISTA = {
    "cpopg": ("", "cpopg/processo_encontrado.json"),
    "documentos": ("/documentos", "documentos/lista_normal.json"),
    "movimentos": ("/movimentos", "movimentos/lista_normal.json"),
    "partes": ("/partes", "partes/lista_normal.json"),
}


def _mk_scraper(**kwargs: Any):
    s = jus.scraper("pdpj", sleep_time=0, **kwargs)
    s.auth(FAKE_TOKEN)
    return s
