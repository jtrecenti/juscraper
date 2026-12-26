"""Contrato do ``buscar_em`` no cjsg do TJPR: o campo do formulário, a decisão sem ementa e a pasta de ``retomada``."""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import corpo_form_enviado, gravar_meta_da_retomada, load_sample
from tests.fixtures.capture.tjpr import BUSCA_NO_INTEIRO_TEOR
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page, corpo_da_busca
from tests.tjpr._inteiro_teor_contract import add_selecionadas

pytestmark = pytest.mark.usefixtures("pausas")

MONOCRATICA_SEM_EMENTA = "4100000031803782"


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    ("filtros", "local"),
    [({}, "1"), ({"buscar_em": None}, "1"), ({"buscar_em": "ementa"}, "1"), ({"buscar_em": "inteiro_teor"}, "99")],
)
@responses.activate
def test_buscar_em_vai_no_id_local_pesquisa(metodo, filtros, local):
    """O inteiro teor é o "AMBAS" (99): o "INTEIRO TEOR" (2) deixa de fora o termo que só está na ementa."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/no_results.html", **filtros)

    getattr(jus.scraper("tjpr"), metodo)("dano moral", paginas=1, **filtros)

    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_form_enviado(busca.request) == corpo_da_busca(idLocalPesquisa=local)


@responses.activate
def test_decisao_sem_ementa_traz_o_texto_sem_pedido_so_dela():
    """A lista mostra o começo do texto no lugar da ementa que falta, e o resto vem no pedido das outras ementas.

    Um pedido por monocrática sem ementa, dezenas por página, levaria ao bloqueio do portal: o GET individual não
    está registrado, e fazê-lo falharia.
    """
    add_home()
    add_search_page(sample_path="cjsg/busca_no_inteiro_teor.html", pagina=1, **BUSCA_NO_INTEIRO_TEOR)
    add_selecionadas(lambda _ids: load_sample("tjpr", "cjsg/selecionadas_do_inteiro_teor.html"))

    df = jus.scraper("tjpr").cjsg(paginas=1, **BUSCA_NO_INTEIRO_TEOR)

    assert len(responses.calls) == 3
    assert sorted(df["tipo_decisao"]) == ["Acórdão"] * 4 + ["Decisão monocrática"]
    assert not df["ementa"].str.contains(r"\.\.\.$|<br", regex=True).any()
    texto = str(df.set_index("id_documento").loc[MONOCRATICA_SEM_EMENTA, "ementa"])
    assert texto.startswith("TRIBUNAL DE JUSTIÇA DO ESTADO DO PARANÁ\n5ª CÂMARA CÍVEL Autos nº. 0132569-07.2024")
    assert texto.endswith("Desembargador Carlos Mansur Arida\nRelator")


@responses.activate
def test_quebra_de_linha_que_a_lista_troca_por_espaco_nao_pede_a_decisao_sozinha():
    """Numa das 13 monocráticas sem ementa vistas em 26/12/2026, a lista tinha espaço onde o texto quebra a linha."""
    lista = load_sample("tjpr", "cjsg/busca_no_inteiro_teor.html")
    trecho = "ESTADO DO PARANÁ\n5ª CÂMARA CÍVEL Autos"
    assert trecho in lista.replace("\r\n", "\n")
    add_home()
    add_search_page(
        body=lista.replace("\r\n", "\n").replace(trecho, trecho.replace("\n", " ")), pagina=1, **BUSCA_NO_INTEIRO_TEOR
    )
    add_selecionadas(lambda _ids: load_sample("tjpr", "cjsg/selecionadas_do_inteiro_teor.html"))

    df = jus.scraper("tjpr").cjsg(paginas=1, **BUSCA_NO_INTEIRO_TEOR)

    assert len(responses.calls) == 3
    assert df["ementa"].str.endswith("Mansur Arida\nRelator").sum() == 1


@responses.activate
def test_pasta_gravada_sem_buscar_em_retoma_so_a_busca_na_ementa(tmp_path):
    """A pasta da 0.7.0, que só procurava na ementa, continua a mesma busca; a no inteiro teor é outra."""
    add_home()
    add_search_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    add_ementa_completa()
    tjpr = jus.scraper("tjpr")
    antes = tjpr.cjsg("dano moral", paginas=1, retomada=tmp_path)
    busca_da_0_7_0 = {
        "data_publicacao_inicio": None, "data_publicacao_fim": None,
        "data_julgamento_inicio": None, "data_julgamento_fim": None,
        "pesquisa": "dano moral", "incluir_corte_idh": False,
        "paginas": {"inicio": 1, "fim": 2, "passo": 1},
    }
    gravar_meta_da_retomada(tmp_path, "identidade", {"tribunal": "TJPR", "metodo": "cjsg", "busca": busca_da_0_7_0})
    responses.calls.reset()

    pd.testing.assert_frame_equal(tjpr.cjsg("dano moral", paginas=1, retomada=tmp_path), antes)
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: buscar_em"):
        tjpr.cjsg("dano moral", paginas=1, retomada=tmp_path, buscar_em="inteiro_teor")
    assert len(responses.calls) == 0
