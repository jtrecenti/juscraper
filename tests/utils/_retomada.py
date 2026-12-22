"""O que outros testes usam de ``test_retomada.py``, fora dele para não os acoplar."""

from __future__ import annotations

from datetime import date

import pandas as pd

from juscraper.schemas import DiretorioMixin, PaginasMixin, RetomadaMixin
from juscraper.utils.pagination import Contagem
from tests._helpers import com_nota

POR_PAGINA = 2


class _Entrada(PaginasMixin, RetomadaMixin, DiretorioMixin):
    pesquisa: str = "dano"


def _pagina(numero: int, total: int = 5) -> dict:
    inicio = (numero - 1) * POR_PAGINA
    itens = [f"doc{i}" for i in range(inicio, min(inicio + POR_PAGINA, total))]
    return {"pagina": numero, "total": total, "itens": itens}


def _parse(paginas: list[dict]) -> pd.DataFrame:
    linhas = [
        {"id": item, "pagina": p["pagina"], "data": date(2024, 1, 1) if item != "doc1" else pd.NaT}
        for p in paginas
        for item in p["itens"]
    ]
    return pd.DataFrame(linhas, columns=["id", "pagina", "data"])


def _contagem(pagina: dict) -> Contagem:
    total = pagina["total"]
    return Contagem(n_pags=-(-total // POR_PAGINA), n_resultados=total)


class _Portal:
    """O ``buscar`` de mentira: conta as páginas pedidas e falha nas de ``falhar``."""

    def __init__(self, total: int = 5, falhar: tuple[int, ...] = (), nota: str | None = None) -> None:
        self.total = total
        self.falhar = set(falhar)
        self.nota = nota
        self.pedidas: list[int] = []

    def __call__(self, pagina: int) -> dict:
        self.pedidas.append(pagina)
        if pagina in self.falhar:
            raise com_nota(ConnectionError(f"página {pagina}"), self.nota)
        return _pagina(pagina, self.total)
