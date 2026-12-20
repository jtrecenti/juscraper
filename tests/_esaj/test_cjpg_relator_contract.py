"""O filtro ``relator`` do ``cjpg`` do eSAJ (TJSP e TJMS): o magistrado que deu a sentença.

No formulário, o magistrado é escolhido no popup "Magistrados", de seleção
múltipla (``property="dadosConsulta.agentes"``), e cada escolhido vai como
``dadosConsulta.agentes[<i>].cdAgente``. Ao vivo, em 17/12/2026, "dano moral"
em 10 e 11/03/2025 no TJSP deu 3.815 sentenças; com o magistrado 49342, 6, e
com o 6963, 15; com os dois, 21.
"""
import pytest
import responses

import juscraper as jus
from tests._helpers import chamadas_para, load_sample_bytes, params_enviados

# O ``no_results.html`` responde todas as buscas; ``tentativas_no_zero=1`` dispensa a
# nova consulta do zero (#1089), e cada chamada faz um pedido só.
HOSTS = {"tjsp": "https://esaj.tjsp.jus.br", "tjms": "https://esaj.tjms.jus.br"}

# Ids reais de magistrado, de listar_relatores(grau="1"), conferidos em 17/12/2026.
MAGISTRADOS = {"tjsp": ("49342", "6963"), "tjms": ("17376", "13486")}


def _indexados(params: dict) -> dict:
    return {campo: valor for campo, valor in params.items() if campo.startswith("dadosConsulta.agentes")}


@pytest.mark.parametrize("count_only", [False, True])
@pytest.mark.parametrize("sigla", HOSTS)
@responses.activate
def test_relator_vai_no_campo_indexado_do_magistrado(sigla, count_only, tmp_path, mocker):
    """Um item por magistrado em ``dadosConsulta.agentes[<i>].cdAgente``, também no ``count_only``."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{HOSTS[sigla]}/cjpg/pesquisar.do", body=load_sample_bytes(sigla, "cjpg/no_results.html"),
    )
    primeiro, segundo = MAGISTRADOS[sigla]

    paginas = {} if count_only else {"paginas": 1}
    jus.scraper(sigla, download_path=str(tmp_path)).cjpg(
        "dano moral", relator=[primeiro, int(segundo)], count_only=count_only, tentativas_no_zero=1, **paginas,
    )

    (pedido,) = chamadas_para("cjpg/pesquisar.do")
    assert _indexados(params_enviados(pedido)) == {
        "dadosConsulta.agentes[0].cdAgente": primeiro,
        "dadosConsulta.agentes[1].cdAgente": segundo,
    }


@pytest.mark.parametrize("sigla", HOSTS)
@responses.activate
def test_sem_relator_nenhum_campo_de_magistrado(sigla, tmp_path, mocker):
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{HOSTS[sigla]}/cjpg/pesquisar.do", body=load_sample_bytes(sigla, "cjpg/no_results.html"),
    )

    jus.scraper(sigla, download_path=str(tmp_path)).cjpg("dano moral", paginas=1, tentativas_no_zero=1)

    (pedido,) = chamadas_para("cjpg/pesquisar.do")
    assert _indexados(params_enviados(pedido)) == {}


@pytest.mark.parametrize("sigla", HOSTS)
@responses.activate
def test_relator_sozinho_basta_para_o_portal(sigla, tmp_path, mocker):
    """Só com o magistrado, o portal roda a busca (TJMS, 17/12/2026: 7.249 sentenças), e o schema a aceita."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{HOSTS[sigla]}/cjpg/pesquisar.do", body=load_sample_bytes(sigla, "cjpg/no_results.html"),
    )

    jus.scraper(sigla, download_path=str(tmp_path)).cjpg(relator=MAGISTRADOS[sigla][0], paginas=1, tentativas_no_zero=1)

    assert len(chamadas_para("cjpg/pesquisar.do")) == 1
