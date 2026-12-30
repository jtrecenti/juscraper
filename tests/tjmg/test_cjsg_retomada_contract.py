"""Contrato da ``retomada=`` no cjsg do TJMG: a busca categorizada e a dividida por data, interrompidas e retomadas.

O portal de mentira é o de ``test_cjsg_auto_chunk_contract.py`` (51 acórdãos
reais, teto de 30): a busca sem data passa do teto e é dividida, e a janela
com o acórdão de repetitivos (24/02/2025) vem como a busca categorizada, uma
lista por categoria. A busca de janeiro e fevereiro de 2025 (21 acórdãos)
cabe no teto e vem categorizada: a lista de repetitivos, de uma página, e a
dos demais, de duas.
"""
from __future__ import annotations

import warnings
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjmg import download
from juscraper.courts.tjmg.client import TJMGScraper
from tests.tjmg import _cjsg_auto_chunk_contract as auto_chunk
from tests.tjmg._helpers import SEARCH_URL, TAMANHO_DOS_SAMPLES

pytestmark = [
    # O aviso da divisão sai da função comum, testada em tests/utils/test_divisao_por_data.py; aqui é esperado.
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning"),
    pytest.mark.usefixtures("txtcaptcha_falso"),
]


#: O portal de mentira de ``test_cjsg_auto_chunk_contract.py``, com a sessão do captcha.
portal = auto_chunk.portal


def _categorizada(tjmg: TJMGScraper, **kwargs: Any) -> pd.DataFrame:
    """A busca de janeiro e fevereiro de 2025, que cabe no teto e vem categorizada."""
    filtros: dict[str, Any] = {
        "data_julgamento_inicio": "2025-01-01",
        "data_julgamento_fim": "2025-02-28",
        "tamanho_pagina": TAMANHO_DOS_SAMPLES,
    }
    df: pd.DataFrame = tjmg.cjsg("dano moral", **(filtros | kwargs))
    return df


def _pedido(consulta: dict) -> tuple:
    """O pedido da busca sem o ``totalLinhas``, que só ecoa o total lido na página 1 da lista."""
    return tuple(sorted((chave, valor) for chave, valor in consulta.items() if chave != "totalLinhas"))


def _n_capturas() -> int:
    return sum(str(chamada.request.url).startswith(download.CAPTCHA_CJSG.imagem_url) for chamada in responses.calls)


def test_busca_categorizada_interrompida_retoma_sem_pedir_a_lista_completa(portal, tmp_path):
    tjmg = jus.scraper("tjmg")
    sem_retomada = _categorizada(tjmg)
    assert len(sem_retomada) == 21
    portal.pedidos.clear()

    portal.falhar = lambda consulta: "excluirRepetitivos" in consulta and consulta["paginaNumero"] == "2"
    with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
        _categorizada(tjmg, retomada=tmp_path)
    assert len(erro.value.resultado) == 11  # o de repetitivos e a página 1 dos demais
    primeira_sessao = {_pedido(consulta) for consulta in portal.pedidos}
    portal.pedidos.clear()

    portal.falhar = None
    df = _categorizada(tjmg, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    # A página 1 da busca e a da lista interrompida (para ler o total de agora); a lista de repetitivos,
    # completa, não volta.
    assert not any("listaClasse" in consulta for consulta in portal.pedidos)
    assert [consulta["paginaNumero"] for consulta in portal.pedidos if "excluirRepetitivos" in consulta] == ["1", "2"]
    assert len({_pedido(consulta) for consulta in portal.pedidos} & primeira_sessao) == 2


def test_divisao_interrompida_retoma_sem_pedir_janela_nem_lista_completas(portal, tmp_path):
    tjmg = jus.scraper("tjmg")
    sem_retomada = tjmg.cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    portal.pedidos.clear()

    # A janela categorizada cai na página 2 da lista dos demais, depois de outras janelas já gravadas.
    portal.falhar = lambda consulta: "excluirRepetitivos" in consulta and consulta["paginaNumero"] == "2"
    with pytest.raises(ColetaParcialError, match=r"mesma retomada=.*Parou na janela") as erro:
        tjmg.cjsg("dano moral", retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    assert 0 < len(erro.value.resultado) < len(sem_retomada)
    primeira_sessao = [_pedido(consulta) for consulta in portal.pedidos]
    portal.pedidos.clear()

    portal.falhar = None
    df = tjmg.cjsg("dano moral", retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    pd.testing.assert_frame_equal(df, sem_retomada)
    retomados = [_pedido(consulta) for consulta in portal.pedidos]
    # De novo, só o índice da janela interrompida e a página 1 da lista interrompida; nem a página 1 da busca inteira
    # (a pasta já está dividida), nenhuma janela já baixada, e nem a lista de repetitivos dela.
    repetidos = [dict(pedido) for pedido in set(retomados) & set(primeira_sessao)]
    assert len(repetidos) == 2
    assert not any(pedido["dataJulgamentoInicial"] == "" for pedido in repetidos)
    assert not any("listaClasse" in consulta for consulta in portal.pedidos)
    assert not any(pedido["dataJulgamentoInicial"] == "" for pedido in portal.pedidos)


def test_coleta_completa_volta_sem_requisicao_e_nao_repete_o_aviso_da_primeira_divisao(portal, tmp_path):
    tjmg = jus.scraper("tjmg")
    primeira = tjmg.cjsg("dano moral", retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)
    portal.pedidos.clear()
    chamadas, capturas = len(responses.calls), _n_capturas()

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        segunda = tjmg.cjsg("dano moral", retomada=tmp_path, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    # Nem a página 1, nem o formulário, nem o captcha: a sessão abre no primeiro pedido de página.
    assert not portal.pedidos
    assert len(responses.calls) == chamadas
    assert _n_capturas() == capturas
    assert not any("Ela será dividida" in str(aviso.message) for aviso in avisos)
    pd.testing.assert_frame_equal(primeira, segunda)


@pytest.mark.usefixtures("portal")
def test_selecao_sem_a_pagina_1_le_as_listas_da_busca_categorizada_com_e_sem_pasta(tmp_path):
    tjmg = jus.scraper("tjmg")
    sem_retomada = _categorizada(tjmg, paginas=[2])
    assert not sem_retomada.empty

    com_retomada = _categorizada(tjmg, paginas=[2], retomada=tmp_path)

    pd.testing.assert_frame_equal(com_retomada, sem_retomada)


@pytest.mark.usefixtures("portal")
def test_parametro_diferente_na_mesma_pasta_levanta_antes_da_busca(tmp_path):
    tjmg = jus.scraper("tjmg")
    _categorizada(tjmg, retomada=tmp_path)
    n_buscas = sum(str(chamada.request.url).startswith(SEARCH_URL) for chamada in responses.calls)

    with pytest.raises(ValueError, match="tamanho_pagina"):
        _categorizada(tjmg, tamanho_pagina=20, retomada=tmp_path)

    assert sum(str(chamada.request.url).startswith(SEARCH_URL) for chamada in responses.calls) == n_buscas


def test_pasta_completa_com_paginas_explicitas_volta_sem_requisicao(portal, tmp_path):
    """Com ``paginas`` que inclui a 1, a pasta completa também volta sem abrir a sessão nem pedir a página 1."""
    tjmg = jus.scraper("tjmg")
    primeira = _categorizada(tjmg, paginas=range(1, 3), retomada=tmp_path)
    portal.pedidos.clear()
    chamadas = len(responses.calls)

    segunda = _categorizada(tjmg, paginas=range(1, 3), retomada=tmp_path)

    assert not portal.pedidos
    assert len(responses.calls) == chamadas
    pd.testing.assert_frame_equal(primeira, segunda)
