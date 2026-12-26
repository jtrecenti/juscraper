"""Parse das respostas do JusBR, nas formas que ``download`` deixa passar."""
import logging

import numpy as np
import pandas as pd
import pytest

from juscraper.aggregators.jusbr.linhas import falhas_do_download
from juscraper.aggregators.jusbr.parse import (
    documentos_do_detalhe,
    parse_process_details_response,
    parse_process_list_response,
)
from tests.jusbr._raspador import CNJ_1 as CNJ
from tests.jusbr._raspador import CNJ_1_FORMATADO


def test_lista_devolve_o_content():
    processos = [{"numeroProcesso": "A"}, {"numeroProcesso": "B"}]
    assert parse_process_list_response({"content": processos}) is processos


def test_detalhes_em_objeto_solto_viram_a_linha():
    detalhes = {"numeroProcesso": "N", "idCodexTribunal": 7}

    linha = parse_process_details_response(detalhes, CNJ)

    assert linha == {"processo": CNJ_1_FORMATADO, "numeroProcesso": "N", "idCodexTribunal": 7, "detalhes": detalhes}


def test_detalhes_em_lista_usam_o_primeiro_e_avisam_quando_ha_mais(caplog):
    primeiro, segundo = {"numeroProcesso": "1"}, {"numeroProcesso": "2"}

    with caplog.at_level(logging.WARNING, logger="juscraper.aggregators.jusbr.parse"):
        linha = parse_process_details_response([primeiro, segundo], CNJ)

    assert linha["detalhes"] is primeiro
    assert "lista com 2 itens para o CNJ 00000000000000000000; só o primeiro é usado" in caplog.text


def test_detalhes_em_lista_de_um_item_nao_avisam(caplog):
    with caplog.at_level(logging.WARNING, logger="juscraper.aggregators.jusbr.parse"):
        linha = parse_process_details_response([{"numeroProcesso": "1"}], CNJ)

    assert linha["numeroProcesso"] == "1"
    assert not caplog.records


def test_aviso_da_pasta_antiga_le_o_processo_de_numero_processo():
    """Na pasta de retomada gravada antes do #12, o documento antigo tem o número em ``numero_processo``."""
    href = "/processos/x/documentos/00000000-0000-0000-0000-000000000001/texto"
    linhas = pd.DataFrame([
        {"numero_processo": CNJ_1_FORMATADO, "hrefTexto": href, "motivo_falha": "http_404"},
        {"processo": CNJ_1_FORMATADO, "hrefTexto": href, "motivo_falha": "http_500"},
    ])

    falhas = falhas_do_download(linhas)

    assert [f.startswith(f"processo {CNJ_1_FORMATADO}") for f in falhas] == [True, True], falhas


def _doc(uuid: str) -> dict:
    return {"hrefTexto": f"/processos/x/documentos/{uuid}/texto"}


def _lidos(detalhes: dict) -> list[tuple]:
    return [(d["hrefTexto"].split("/")[-2], d["grau"]) for d in documentos_do_detalhe(detalhes, CNJ)]


G1, G2 = {"sigla": "G1", "numero": 1}, {"sigla": "G2", "numero": 2}


def test_documentos_de_todas_as_listas_com_o_grau_e_a_tramitacao_atual_primeiro():
    detalhes = {
        "dadosBasicos": {"documentos": [_doc("a")]},
        "documentos": [_doc("b")],
        "tramitacaoAtual": {"grau": G2, "documentos": [_doc("c")]},
        "tramitacoes": [{"grau": G1, "documentos": [_doc("d")]}, {"documentos": [_doc("e")]}],
    }

    assert _lidos(detalhes) == [("c", "G2"), ("d", "G1"), ("e", None), ("a", None), ("b", None)]


def test_documento_repetido_entre_tramitacoes_sai_uma_vez():
    atual = {"grau": G2, "documentos": [_doc("a"), _doc("b")]}
    detalhes = {"tramitacaoAtual": atual, "tramitacoes": [atual, {"grau": G1, "documentos": [_doc("b"), _doc("c")]}]}

    assert _lidos(detalhes) == [("a", "G2"), ("b", "G2"), ("c", "G1")]


def test_listas_da_pasta_da_retomada_voltam_como_ndarray():
    antiga = {"grau": G1, "documentos": np.array([_doc("b")], dtype=object)}
    detalhes = {
        "tramitacaoAtual": {"grau": G2, "documentos": np.array([_doc("a")], dtype=object)},
        "tramitacoes": np.array([antiga], dtype=object),
    }

    assert _lidos(detalhes) == [("a", "G2"), ("b", "G1")]


def test_documento_repetido_fora_das_tramitacoes_sai_com_o_grau():
    detalhes = {"documentos": [_doc("a")], "tramitacaoAtual": {"grau": G2, "documentos": [_doc("a")]}}

    assert _lidos(detalhes) == [("a", "G2")]


@pytest.mark.parametrize("malformado", [None, "texto", {"x": 1}, 42, ["item"], [None]])
def test_lista_malformada_nao_derruba_as_outras(malformado):
    """Cada lista fora da forma sai com aviso no log, e as demais são lidas."""
    detalhes = {
        "dadosBasicos": malformado,
        "documentos": malformado,
        "tramitacaoAtual": {"grau": "G2", "documentos": [_doc("a")]},
        "tramitacoes": malformado,
    }

    assert _lidos(detalhes) == [("a", None)]
