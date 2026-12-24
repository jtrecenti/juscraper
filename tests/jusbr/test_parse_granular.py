"""Parse das respostas do JusBR, nas formas que ``download`` deixa passar."""
import logging

import pandas as pd

from juscraper.aggregators.jusbr.linhas import falhas_do_download
from juscraper.aggregators.jusbr.parse import parse_process_details_response, parse_process_list_response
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
