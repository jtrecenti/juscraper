"""O alias plural ``assuntos`` do DataJud saiu na 0.7.0 (refs #232).

``assuntos=`` levanta ``TypeError`` de kwarg desconhecido antes de qualquer
requisição, sozinho ou junto do canônico ``assunto``, em
``listar_processos`` e ``contar_processos``. O payload do singular
``assunto`` está coberto em ``test_listar_processos_filters_contract.py`` e
``test_contar_processos.py``.
"""
from __future__ import annotations

from typing import Any

import pytest
import responses

import juscraper as jus
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises

#: ``query`` fica de fora: no DataJud é parâmetro real (corpo Elasticsearch), não alias.
_REMOVIDOS_NO_DATAJUD = [*(nome for nome in ALIASES_REMOVIDOS if nome != "query"), "assuntos"]


@pytest.mark.parametrize("metodo", ["listar_processos", "contar_processos"])
@pytest.mark.parametrize("com_canonico", [False, True], ids=["sozinho", "com_assunto"])
@responses.activate
def test_assuntos_removido_levanta_typeerror(metodo, com_canonico):
    """``assuntos`` não é mais lido como ``assunto``: o nome chega ao schema e é recusado.

    Os aliases de busca e de data que saíram na 0.7.0 vão na mesma chamada.
    """
    extra: dict[str, Any] = {"assunto": [12503]} if com_canonico else {}
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("datajud"), metodo),
        _REMOVIDOS_NO_DATAJUD,
        valor="12503",
        rotulo=f"DatajudScraper.{metodo}()",
        tribunal="TJMG",
        **extra,
    )
    assert not responses.calls
