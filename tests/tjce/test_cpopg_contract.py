"""Contrato offline do ``cpopg`` do TJCE para o processo cuja página pede a senha.

Os contratos comuns aos quatro tribunais estão em
``tests/_esaj/test_cpopg_familia_contract.py``. Aqui fica o caso que só o TJCE
tem em sample: a busca lista o processo, e o ``show.do`` devolve a página do
processo sem os dados dele, com o pedido da senha (``search_pede_senha.html``
e ``show_pede_senha.html``, com número e códigos fictícios).
"""
from __future__ import annotations

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._esaj.test_cpopg_familia_contract import base_url, registrar_busca
from tests._helpers import load_sample_bytes, rotas_enviadas
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio

CNJ_SENHA = cnj_ficticio(1, 2025, "06", "0001")


@responses.activate
def test_processo_que_pede_senha_sai_nao_encontrado_sem_arquivo(tmp_path, mocker):
    """Lida, a página da senha daria uma linha sem número, classe, partes nem movimentações, sem aviso."""
    mocker.patch("time.sleep")
    registrar_busca("tjce", CNJ_SENHA, "cpopg/search_pede_senha.html")
    responses.add(
        responses.GET,
        f"{base_url('tjce')}cpopg/show.do",
        body=load_sample_bytes("tjce", "cpopg/show_pede_senha.html"),
        content_type="text/html;charset=UTF-8",
        match=[query_param_matcher({"processo.codigo": "CODIGOFICTICIO"}, strict_match=False)],
    )
    scraper = jus.scraper("tjce", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=rf"TJCEScraper\.cpopg_download: .*{CNJ_SENHA}: nao_encontrado"):
        falhas = scraper.cpopg_download(CNJ_SENHA)

    assert falhas == {CNJ_SENHA: "nao_encontrado"}
    assert rotas_enviadas() == ["search.do", "show.do"]
    assert not list(tmp_path.rglob("*.html"))
