"""``listar_processos`` sem ``paginas`` avisa o tamanho da coleta grande (#1451)."""
from __future__ import annotations

import warnings
from typing import Any

import pytest
import requests

import juscraper as jus
from juscraper.aggregators.datajud import client as datajud_client
from juscraper.core.exceptions import ColetaParcialError

pytestmark = pytest.mark.usefixtures("pausas")


def _pagina(total: int, *, pagina: int = 1, tamanho: int = 10) -> dict[str, Any]:
    hits = [
        {"_source": {"numeroProcesso": f"{n:020d}"}, "sort": [f"id-{pagina:02d}-{n:03d}"]} for n in range(tamanho)
    ]
    return {"hits": {"total": {"value": total, "relation": "eq"}, "hits": hits}}


def _uma_pagina_e_a_queda(mocker, resposta: dict[str, Any]) -> None:
    """A primeira busca responde e a seguinte cai, para a coleta grande acabar logo."""
    mocker.patch.object(
        datajud_client, "call_datajud_api", side_effect=[resposta, requests.ConnectionError("queda simulada")]
    )


def test_coleta_grande_sem_paginas_avisa_uma_vez(mocker):
    _uma_pagina_e_a_queda(mocker, _pagina(1001))
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        with pytest.raises(ColetaParcialError):
            jus.scraper("datajud").listar_processos(tribunal="TJSP", tamanho_pagina=10)
    assert len(avisos) == 1
    assert "api_publica_tjsp achou 1001 processos, e esta coleta faz 101 pedidos" in str(avisos[0].message)
    assert avisos[0].filename == __file__


def test_no_limite_de_pedidos_nao_avisa(mocker):
    """100 pedidos ainda não é grande; o aviso viraria erro (``filterwarnings``)."""
    _uma_pagina_e_a_queda(mocker, _pagina(1000))
    with pytest.raises(ColetaParcialError):
        jus.scraper("datajud").listar_processos(tribunal="TJSP", tamanho_pagina=10)


def test_com_paginas_nao_avisa(mocker):
    _uma_pagina_e_a_queda(mocker, _pagina(71_899_024))
    assert len(jus.scraper("datajud").listar_processos(tribunal="TJSP", tamanho_pagina=10, paginas=1)) == 10


def test_retomada_conta_so_os_pedidos_que_faltam(mocker, tmp_path):
    """De 101 páginas, a primeira já está na pasta: sobram 100 pedidos, e a segunda sessão não avisa."""
    def coletar() -> None:
        jus.scraper("datajud").listar_processos(tribunal="TJSP", tamanho_pagina=10, retomada=tmp_path / "coleta")

    _uma_pagina_e_a_queda(mocker, _pagina(1010))
    with pytest.warns(UserWarning, match="faz 101 pedidos"), pytest.raises(ColetaParcialError):
        coletar()
    _uma_pagina_e_a_queda(mocker, _pagina(1010, pagina=2))
    with pytest.raises(ColetaParcialError):
        coletar()


def test_conta_os_pedidos_pelo_tamanho_reduzido_no_504(mocker):
    """Com 400 por página seriam 30 pedidos; depois do 504, as páginas de 100 fazem 120."""
    def busca_reduzida(**kwargs):
        if "search_after" in kwargs["query_payload"]:
            raise requests.ConnectionError("queda simulada")
        kwargs["query_payload"]["size"] = 100
        return _pagina(12_000, tamanho=100)

    mocker.patch.object(datajud_client, "call_datajud_api", side_effect=busca_reduzida)
    with pytest.warns(UserWarning, match="faz 120 pedidos"), pytest.raises(ColetaParcialError):
        jus.scraper("datajud").listar_processos(tribunal="TJSP", tamanho_pagina=400)
