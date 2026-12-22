"""Raspador do TJPA.

``TJPAScraper`` é importado só quando pedido: o ``filterwarnings`` do
``pyproject.toml`` importa ``juscraper.courts.tjpa.exceptions`` antes de a
cobertura começar, e um import do client aqui deixaria fora da medição as
linhas de definição dos módulos que ele carrega (a cobertura do CI caiu de 98%
para 91% no #1138).
"""
import importlib


def __getattr__(nome: str) -> type:
    if nome == "TJPAScraper":
        # ``import_module`` em vez de ``import``: o import tardio é deliberado (ver docstring).
        client = importlib.import_module("juscraper.courts.tjpa.client")
        scraper: type = client.TJPAScraper
        return scraper
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")
