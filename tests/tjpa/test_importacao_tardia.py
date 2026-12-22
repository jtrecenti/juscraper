"""O ``TJPAScraper`` sai do pacote ``juscraper.courts.tjpa`` só quando pedido (``__getattr__`` do pacote)."""
import importlib

import pytest

from juscraper.courts.tjpa.client import TJPAScraper


def test_pacote_entrega_o_raspador_quando_pedido():
    pacote = importlib.import_module("juscraper.courts.tjpa")

    assert pacote.TJPAScraper is TJPAScraper


def test_pacote_recusa_outro_nome_como_o_python():
    pacote = importlib.import_module("juscraper.courts.tjpa")

    with pytest.raises(AttributeError, match=r"^module 'juscraper\.courts\.tjpa' has no attribute 'TJPAscraper'$"):
        pacote.TJPAscraper  # noqa: B018 -- o acesso é o que se testa
    assert not hasattr(pacote, "tjpascraper")
