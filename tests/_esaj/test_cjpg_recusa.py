"""Recusa do cjpg do eSAJ que chega ao raspador: o erro traz a mensagem do portal.

A busca sem campo é recusada antes da rede pelo schema
(``tests/schemas/test_cjsg_schemas.py``); a que chega mesmo assim (chamada
direta do download, ou campo que o eSAJ deixou de aceitar) volta ao
formulário com o motivo em ``#mensagemRetorno``. Samples dos dois tribunais
do ``cjpg``, gravados por ``capture_cjpg_sem_campo`` dos scripts de captura.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, PaginaInesperadaError
from juscraper.courts._esaj.cjpg_download import cjpg_download
from juscraper.courts._esaj.cjpg_parse import cjpg_n_results
from tests._helpers import load_sample_bytes

MENSAGEM = "Preencha ao menos um campo de pesquisa."
BASES = {sigla: jus.scraper(sigla).BASE_URL for sigla in ("tjsp", "tjms")}


@pytest.mark.parametrize("tribunal", sorted(BASES))
def test_contagem_da_recusa_traz_a_mensagem_do_portal(tribunal):
    with pytest.raises(BuscaRecusadaError) as erro:
        cjpg_n_results(load_sample_bytes(tribunal, "cjpg/sem_campo.html"), tribunal=tribunal.upper())

    assert erro.value.mensagem_do_portal == MENSAGEM
    assert erro.value.tribunal == tribunal.upper()
    assert MENSAGEM in str(erro.value)


@pytest.mark.parametrize("tribunal", sorted(BASES))
@responses.activate
def test_download_mantem_a_recusa_sem_html_de_depuracao(tribunal, tmp_path):
    """O download não troca a recusa por ``PaginaInesperadaError`` genérico nem grava a página de depuração."""
    raspador = jus.scraper(tribunal, download_path=str(tmp_path), sleep_time=0)
    responses.add(
        responses.GET,
        f"{BASES[tribunal]}cjpg/pesquisar.do",
        body=load_sample_bytes(tribunal, "cjpg/sem_campo.html"),
        content_type="text/html; charset=utf-8",
    )

    with pytest.raises(BuscaRecusadaError, match=MENSAGEM):
        cjpg_download(raspador, raspador.INPUT_CJPG.model_construct(pesquisa=""))

    assert len(responses.calls) == 1
    assert not (tmp_path / "cjpg_debug").exists()


@pytest.mark.parametrize("tribunal", sorted(BASES))
def test_mensagem_passageira_nao_vira_recusa(tribunal):
    """Outra mensagem de ``#mensagemRetorno`` (erro passageiro) sai como página inesperada, com o texto do eSAJ."""
    passageira = "Não foi possível executar esta operação. Tente novamente mais tarde."
    pagina = load_sample_bytes(tribunal, "cjpg/sem_campo.html").decode("utf-8").replace(MENSAGEM, passageira)
    assert passageira in pagina

    with pytest.raises(PaginaInesperadaError, match="Tente novamente mais tarde") as erro:
        cjpg_n_results(pagina, tribunal=tribunal.upper())

    assert not isinstance(erro.value, BuscaRecusadaError)


@pytest.mark.parametrize("tribunal", sorted(BASES))
def test_parse_da_recusa_levanta_como_o_download(tribunal, tmp_path):
    """O ``cjpg_parse`` sobre a recusa salva levanta, com a mensagem do portal, em vez de devolver busca vazia."""
    pagina = tmp_path / "sem_campo.html"
    pagina.write_bytes(load_sample_bytes(tribunal, "cjpg/sem_campo.html"))

    with pytest.raises(BuscaRecusadaError) as erro:
        jus.scraper(tribunal).cjpg_parse(str(pagina))

    assert erro.value.mensagem_do_portal == MENSAGEM
