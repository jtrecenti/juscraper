"""Contratos offline do arquivo das turmas recursais e das sentenças do TJMG.

O corpo é fictício, porque o real cita as partes.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.failures import EntradaInvalidaError
from juscraper.courts.tjmg.documento import ArquivoIndisponivelError
from tests._baixar_um import baixar_um
from tests._helpers import load_sample_bytes
from tests.tjmg._acordao_contract import ID_ACORDAO, PDF, registrar
from tests.tjmg._decisoes_contract import ERRO_DO_SERVIDOR, HTML, ID_PJE, ID_SENTENCA, registrar_arquivo

pytestmark = pytest.mark.usefixtures("pausas")

SEM_HASH = "2-3047713-null"


@pytest.mark.parametrize(("corpo", "extensao"), [(HTML, ".html"), (PDF, ".pdf")], ids=["html", "pdf"])
@responses.activate
def test_sentenca_e_gravada_com_a_extensao_da_resposta_e_nao_e_pedida_de_novo(tmp_path, corpo, extensao):
    registrar_arquivo(ID_SENTENCA, corpo, "application/pdf" if extensao == ".pdf" else "text/html")
    tjmg = jus.scraper("tjmg")

    caminho = Path(baixar_um(tjmg.baixar_sentencas, tmp_path, id_sentenca=ID_SENTENCA))

    assert caminho == tmp_path / "sentencas" / f"{ID_SENTENCA}{extensao}"
    assert caminho.read_bytes() == corpo
    assert baixar_um(tjmg.baixar_sentencas, tmp_path, id_sentenca=ID_SENTENCA) == str(caminho)
    assert len(responses.calls) == 1


@pytest.mark.parametrize("id_acordao", [ID_PJE, ID_SENTENCA, SEM_HASH])
@responses.activate
def test_baixar_acordao_aceita_o_arquivo_das_turmas(tmp_path, id_acordao):
    registrar_arquivo(id_acordao)

    assert Path(baixar_um(jus.scraper("tjmg").baixar_acordaos, tmp_path, id_acordao=id_acordao)) == (
        tmp_path / "acordaos" / f"{id_acordao}.html"
    )


@pytest.mark.parametrize(
    ("corpo", "tipo"),
    [
        (ERRO_DO_SERVIDOR, None),
        (ERRO_DO_SERVIDOR, "text/html"),
        (b"", "text/html"),
        (b"{}", "application/json"),
        (load_sample_bytes("tjmg", "cjsg/decisoes_vazia.html"), "text/html"),
    ],
    ids=["erro-java", "erro-java-html", "vazio", "json", "pagina-do-portal"],
)
@responses.activate
def test_resposta_que_nao_e_o_documento_levanta_e_nao_grava(tmp_path, corpo, tipo):
    registrar_arquivo(ID_SENTENCA, corpo, tipo)

    with pytest.raises(ArquivoIndisponivelError, match=ID_SENTENCA):
        baixar_um(jus.scraper("tjmg").baixar_sentencas, tmp_path, id_sentenca=ID_SENTENCA)

    assert not (tmp_path / "sentencas").exists()


@pytest.mark.parametrize("valor", ["", None, ID_ACORDAO, "0015228-50.2017.8.13.0141", ID_SENTENCA[:-1], "../x"])
@responses.activate
def test_id_sentenca_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="id_sentenca"):
        baixar_um(jus.scraper("tjmg").baixar_sentencas, tmp_path, id_sentenca=valor)

    assert len(responses.calls) == 0


@responses.activate
def test_lote_de_acordaos_junta_as_bases_e_nao_pede_a_monocratica(tmp_path):
    registrar(ID_ACORDAO)
    registrar_arquivo(ID_PJE)
    tabela = pd.DataFrame({
        "processo": ["a", "b", "c", "d"],
        "id_acordao": [ID_ACORDAO, ID_PJE, None, None],
        "base": [None, "turmas_recursais_pje", "monocraticas", "vice_presidencia"],
    })

    with pytest.warns(UserWarning, match="2 download"):
        df = jus.scraper("tjmg", sleep_time=0).baixar_acordaos(tabela, tmp_path)

    assert df["motivo_falha"].tolist() == [None, None, "sem_acordao", "sem_acordao"]
    assert df["caminho_acordao"].notna().tolist() == [True, True, False, False]
    assert len(responses.calls) == 2


@responses.activate
def test_lote_de_sentencas_segue_depois_do_arquivo_que_o_portal_nao_da(tmp_path):
    registrar_arquivo(ID_SENTENCA, ERRO_DO_SERVIDOR, None)
    registrar_arquivo(SEM_HASH)
    tabela = pd.DataFrame({"processo": ["a", "b", "c"], "id_sentenca": [ID_SENTENCA, SEM_HASH, None]})

    with pytest.warns(UserWarning, match="download\\(s\\) de sentença"):
        df = jus.scraper("tjmg", sleep_time=0).baixar_sentencas(tabela, tmp_path)

    assert df["motivo_falha"].tolist() == ["nao_pdf", None, "entrada_invalida"]
    assert df["caminho_sentenca"][1] == str(tmp_path / "sentencas" / f"{SEM_HASH}.html")
