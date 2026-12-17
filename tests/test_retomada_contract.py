"""Retomada pelo método público nos portais que usam o laço comum de páginas."""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.utils.pagination.retomada import BANCO
from tests.stm.test_cjsg_contract import _add_page as pagina_stm
from tests.tjdft.test_cjsg_contract import _add_page as pagina_tjdft
from tests.tjsp.test_cpopg_retomada_contract import IDS


def _stm(pesquisa, pagina, status):
    pagina_stm(pesquisa, pagina, f"results_normal_page_{pagina:02d}.html", status=status)


def _tjdft(pesquisa, pagina, status):
    pagina_tjdft(pesquisa, pagina, f"cjsg/todas_paginas_page_{pagina:02d}.json", status=status)


@pytest.mark.parametrize(
    ("sigla", "pesquisa", "registrar", "falha"),
    [("stm", '"corrupção ativa"', _stm, (3, 200)), ("tjdft", "enfiteuse", _tjdft, (2, 10))],
)
@responses.activate
def test_cjsg_retoma_da_ultima_pagina_e_reabre_sem_rede(sigla, pesquisa, registrar, falha, tmp_path):
    ultima, parcial = falha
    scraper = jus.scraper(sigla, sleep_time=0)
    for numero in range(1, ultima + 1):
        registrar(pesquisa, numero, 200)
    inteiro = scraper.cjsg(pesquisa)
    responses.reset()

    for numero in range(1, ultima):
        registrar(pesquisa, numero, 200)
    registrar(pesquisa, ultima, 404)
    with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
        scraper.cjsg(pesquisa, retomada=tmp_path)
    assert len(erro.value.resultado) == parcial
    responses.reset()

    registrar(pesquisa, 1, 200)  # relê o total
    registrar(pesquisa, ultima, 200)
    novo = jus.scraper(sigla, sleep_time=0)
    pd.testing.assert_frame_equal(novo.cjsg(pesquisa, retomada=tmp_path), inteiro)
    # Cada matcher identifica a página exata pelo corpo ou pela query.
    assert list(responses.calls) == [registro.calls[0] for registro in responses.registered()]
    responses.reset()

    pd.testing.assert_frame_equal(novo.cjsg(pesquisa, retomada=tmp_path), inteiro)
    assert novo.cjsg_download(pesquisa, retomada=tmp_path) == str(tmp_path)
    pd.testing.assert_frame_equal(novo.cjsg_parse(str(tmp_path)), inteiro)
    assert not responses.calls


@responses.activate
def test_tjdft_recusa_outro_tamanho_de_pagina(tmp_path):
    for numero in (1, 2):
        _tjdft("enfiteuse", numero, 200)
    jus.scraper("tjdft", sleep_time=0).cjsg("enfiteuse", retomada=tmp_path)
    responses.reset()
    with pytest.raises(PastaRecusadaError, match="tamanho_pagina"):
        jus.scraper("tjdft").cjsg("enfiteuse", tamanho_pagina=20, retomada=tmp_path)
    assert not responses.calls


@pytest.mark.parametrize(
    ("sigla", "metodo", "argumentos"),
    [
        ("stm", "cjsg", ['"corrupção ativa"']),
        ("tjsp", "cpopg", [IDS]),
        ("falcao", "listar_decisoes", ["dano moral"]),
        ("stf", "listar_decisoes", []),
    ],
)
@pytest.mark.parametrize("arquivo", [BANCO, "user-file"])
@responses.activate
def test_recusa_pasta_sem_requisitar_nem_apagar(sigla, metodo, argumentos, arquivo, tmp_path):
    motivo = "corrompido" if arquivo == BANCO else "não é de uma retomada: tem user-file"
    (tmp_path / arquivo).write_bytes(b"corrompido")
    with pytest.raises(PastaRecusadaError, match=motivo):
        getattr(jus.scraper(sigla), metodo)(*argumentos, retomada=tmp_path)
    assert not responses.calls
    if arquivo != BANCO:
        assert list(tmp_path.iterdir()) == [tmp_path / arquivo]
    assert (tmp_path / arquivo).read_bytes() == b"corrompido"
