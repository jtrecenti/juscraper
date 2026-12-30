"""Testes ao vivo do inteiro teor do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from tests._baixar_um import baixar_um

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]

# Endereço que o portal publicou sem a barra entre a pasta e o arquivo: 404 como veio, PDF com a barra.
URL_SEM_BARRA = "https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.000014501.0000145.pdf"


def test_baixar_inteiros_teores_dos_dois_enderecos_ao_vivo(tmp_path):
    """Um acórdão do eproc e um de ``www2`` saídos do cjsg, mais o endereço sem a barra."""
    stm = jus.scraper("stm")
    cjsg = stm.cjsg("deserção", paginas=1)
    urls = cjsg["url_inteiro_teor"].dropna()
    eproc = urls[urls.str.contains("eproc2g")].head(1)
    assert len(eproc) == 1
    tabela = pd.DataFrame({"url_inteiro_teor": [*eproc, URL_SEM_BARRA]})

    df = stm.baixar_inteiros_teores(tabela, diretorio=str(tmp_path))

    assert df["motivo_falha"].isna().all()
    for caminho in df["caminho_inteiro_teor"]:
        assert Path(caminho).read_bytes().startswith(b"%PDF-")


def test_baixar_inteiro_teor_sem_a_barra_ao_vivo(tmp_path):
    caminho = baixar_um(jus.scraper("stm").baixar_inteiros_teores, str(tmp_path), url_inteiro_teor=URL_SEM_BARRA)

    assert Path(caminho).name == "2005_510_01.0000145.pdf"
    assert Path(caminho).read_bytes().startswith(b"%PDF-")
