"""``baixar_em_sequencia``: a pesquisa que o portal só responde em mais de uma busca."""
from __future__ import annotations

import pandas as pd
import pytest
import requests

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.pagination import baixar_em_sequencia


def _ler(paginas: list[int]) -> pd.DataFrame:
    return pd.DataFrame({"pagina": paginas})


def _baixar(buscas):
    return baixar_em_sequencia(buscas, lambda busca, parte: busca(parte), _ler, tribunal="TJXX", retomada=None)


def _falhar(exc: Exception):
    def baixar(_parte):
        raise exc

    return baixar


def test_as_paginas_saem_na_ordem_das_buscas():
    assert _baixar({"a": lambda _: [1, 2], "b": lambda _: [], "c": lambda _: [3]}) == [1, 2, 3]


def test_uma_busca_so_deixa_a_falha_como_veio():
    falha = requests.Timeout("fora do ar")

    with pytest.raises(requests.Timeout) as erro:
        _baixar({"a": _falhar(falha)})

    assert erro.value is falha


def test_a_falha_antes_de_qualquer_pagina_sobe_como_veio():
    with pytest.raises(requests.Timeout) as erro:
        _baixar({"a": _falhar(requests.Timeout("fora do ar")), "b": lambda _: [1]})

    assert erro.value.__notes__ == ["TJXX: a coleta parou na busca a, e não começou a busca b."]


def test_a_falha_leva_as_paginas_anteriores_e_diz_a_busca_que_nao_comecou():
    with pytest.raises(ColetaParcialError, match=r"^TJXX: a coleta parou na busca b, e não começou a busca c") as erro:
        _baixar({"a": lambda _: [1, 2], "b": _falhar(requests.Timeout("fora do ar")), "c": lambda _: [3]})

    assert erro.value.resultado["pagina"].tolist() == [1, 2]


def test_o_parcial_da_segunda_busca_ganha_as_paginas_da_primeira():
    parcial = ColetaParcialError("faltou a página 4", resultado=_ler([3]), falhas=[])

    with pytest.raises(ColetaParcialError) as erro:
        _baixar({"a": lambda _: [1, 2], "b": _falhar(parcial)})

    assert erro.value.__cause__ is parcial
    assert erro.value.resultado["pagina"].tolist() == [1, 2, 3]
    assert str(erro.value) == "TJXX: a coleta parou na busca b. faltou a página 4"


def test_a_primeira_busca_interrompida_diz_que_a_segunda_nao_comecou():
    parcial = ColetaParcialError("faltou a página 4", resultado=_ler([3]), falhas=[])

    with pytest.raises(ColetaParcialError, match=r"não começou a busca b\. faltou a página 4$") as erro:
        _baixar({"a": _falhar(parcial), "b": lambda _: [1]})

    assert erro.value.resultado["pagina"].tolist() == [3]
