"""Contrato offline do ``auto_chunk`` do TJPA: a busca cuja contagem para no teto é dividida por data de julgamento.

Acima de 10.000 resultados, o BFF informa ``totalElements: 10000`` com
``excedeuLimiteTecnico: true`` e ``limiteMaximo: 10000`` (sample real
``teto_sem_termo.json``, 01/12/2026), e o total real fica desconhecido. O
portal de mentira responde com as 50 decisões reais de
``datas_variadas_page_0{1,2}.json``, filtradas pelas datas do payload
(``dataJulgamentoInicio``/``dataJulgamentoFim``, limites inclusivos, como
medido ao vivo em 01/12/2026: 175 + 2 = 177 decisões em 05 e 06/03/2024) e
paginadas por ``page``/``size``. Só o teto (10 no lugar de 10.000) é do teste.
"""
import json
from datetime import date

import pytest
import responses

import juscraper as jus
from juscraper.common.janelas_de_data import partir_ao_meio
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpa import download
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import load_sample
from tests.tjpa._cjsg_auto_chunk_contract import HOJE, _portal

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning")


portal = pytest.fixture(_portal, name="portal")


def test_busca_no_teto_e_dividida_por_data_de_julgamento_e_vem_inteira(portal):
    with pytest.warns(UserWarning, match="TJPA: a busca tem pelo menos 10 resultados.*data_julgamento") as avisos:
        df = jus.scraper("tjpa").cjsg("dano moral")

    assert len(df) == 50
    assert df["id"].is_unique
    assert len([aviso for aviso in avisos if "dividida por" in str(aviso.message)]) == 1
    # A busca original vai sem data; a divisão vai do ano 1 até hoje, em ISO.
    assert "dataJulgamentoInicio" not in portal.pedidos[0]
    assert portal.pedidos[1]["dataJulgamentoFim"] == HOJE
    assert min(pedido["dataJulgamentoInicio"] for pedido in portal.pedidos[1:]) == "0001-01-01"
    assert all(pedido["query"] == "dano moral" for pedido in portal.pedidos)


@responses.activate
def test_sample_real_no_teto_divide_e_confere_as_datas_da_janela(mocker):
    """A busca sem termo de 01/12/2026 (10.000 com ``excedeuLimiteTecnico``) é dividida.

    O portal de mentira repete a mesma página em todo pedido, como um portal que
    ignora o filtro de data: a primeira janela traz decisões de fora dela, e a
    coleta para em vez de descer até cada dia.
    """
    mocker.patch("time.sleep")
    mocker.patch("juscraper.utils.divisao_por_data.hoje", return_value=date.fromisoformat(HOJE))
    responses.add(responses.POST, download.BASE_URL, body=load_sample("tjpa", "cjsg/teto_sem_termo.json"))

    with (
        pytest.warns(UserWarning, match="TJPA: a busca tem pelo menos 10000 resultados"),
        pytest.raises(RespostaInesperadaDaDivisaoError, match="filtro de data_julgamento"),
    ):
        jus.scraper("tjpa").cjsg("")

    pedidos = [json.loads(chamada.request.body or "") for chamada in responses.calls]
    assert "dataJulgamentoInicio" not in pedidos[0]
    # A metade mais recente da busca sem data, que vai do ano 1 a hoje, é a primeira janela pedida.
    recente = partir_ao_meio(download.PISO_DATA_JULGAMENTO, date.fromisoformat(HOJE))[1]
    assert (pedidos[1]["dataJulgamentoInicio"], pedidos[1]["dataJulgamentoFim"]) == tuple(map(str, recente))
    assert len(pedidos) == 2


@responses.activate
def test_pagina_alem_do_teto_levanta_antes_de_requisitar():
    with pytest.raises(ValueError, match="só entrega as 100 primeiras páginas"):
        jus.scraper("tjpa").cjsg("dano moral", paginas=101)


@responses.activate
def test_ultima_pagina_do_teto_e_pedida(mocker):
    mocker.patch("time.sleep")
    responses.add(responses.POST, download.BASE_URL, body=load_sample("tjpa", "cjsg/teto_sem_termo.json"))

    brutos = jus.scraper("tjpa").cjsg_download("", paginas=[100])

    assert len(brutos) == 1
    assert [json.loads(chamada.request.body or "")["page"] for chamada in responses.calls] == [99]


@responses.activate
def test_sample_real_no_teto_com_pagina_ao_alcance_nao_avisa(recwarn, mocker):
    mocker.patch("time.sleep")
    responses.add(responses.POST, download.BASE_URL, body=load_sample("tjpa", "cjsg/teto_sem_termo.json"))

    df = jus.scraper("tjpa").cjsg("", paginas=1)

    assert len(df) == 100
    assert not [aviso for aviso in recwarn.list if issubclass(aviso.category, UserWarning)]


@responses.activate
def test_janela_abaixo_do_teto_nao_divide(recwarn, mocker):
    """Sample real de três dias com 643 decisões: sem ``excedeuLimiteTecnico``, a busca não é dividida."""
    mocker.patch("time.sleep")
    corpo = json.loads(load_sample("tjpa", "cjsg/janela_abaixo_do_teto.json"))
    assert corpo["data"]["excedeuLimiteTecnico"] is None
    responses.add(responses.POST, download.BASE_URL, json=corpo)

    # Só acórdãos: com monocráticas, o filtro de julgamento avisa das que não têm a data (outro teste).
    df = jus.scraper("tjpa").cjsg(
        "", paginas=1, tipo=["acórdão"], data_julgamento_inicio="2024-03-04", data_julgamento_fim="2024-03-06"
    )

    assert len(df) == 100
    assert not [aviso for aviso in recwarn.list if issubclass(aviso.category, UserWarning)]


@pytest.mark.parametrize("limite", [5000, None])
@responses.activate
def test_teto_sinalizado_diferente_levanta(mocker, limite):
    """``excedeuLimiteTecnico`` com outro ``limiteMaximo``: a contagem cortada não passa por total real."""
    mocker.patch("time.sleep")
    corpo = json.loads(load_sample("tjpa", "cjsg/teto_sem_termo.json"))
    corpo["data"].update(totalElements=5000, limiteMaximo=limite)
    responses.add(responses.POST, download.BASE_URL, json=corpo)

    with pytest.raises(PaginaInesperadaError, match=f"sinaliza um teto de {limite!r} resultados") as erro:
        jus.scraper("tjpa").cjsg("")

    assert (erro.value.tribunal, erro.value.etapa, erro.value.pagina) == ("TJPA", "contagem", 1)
