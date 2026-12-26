"""Filter-propagation contract for TJES cjsg/cjpg."""
from datetime import datetime

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from tests._helpers import load_sample, params_enviados
from tests._listas_de_opcoes import buscas_feitas, registrar_listas
from tests.tjes._cjsg_contract import BASE, TAMANHO_DOS_SAMPLES, _add_page, _clausula


@responses.activate
def test_cjsg_all_supported_filters_land_in_query_params(mocker):
    """All TJES cjsg filters supported by the endpoint must reach query params."""
    mocker.patch("time.sleep")
    registrar_listas("tjes")
    _add_page(
        "dano moral",
        1,
        "cjsg/no_results.json",
        core="pje2g_mono",
        tamanho_pagina=5,
        busca_exata=True,
        data_inicio="2024-01-01",
        data_fim="2024-03-31",
        relator="BRUNO SILVEIRA DE OLIVEIRA",
        orgao_julgador="Turma Recursal - 1ª Turma",
        classe="Recurso Inominado Cível",
        jurisdicao="Turma Recursal",
        assunto="Indenização por Dano Moral",
        ordenacao="dt_juntada desc",
    )

    df = jus.scraper("tjes", sleep_time=0).cjsg(
        "dano moral",
        paginas=1,
        core="pje2g_mono",
        tamanho_pagina=5,
        busca_exata=True,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        relator="BRUNO SILVEIRA DE OLIVEIRA",
        orgao_julgador="Turma Recursal - 1ª Turma",
        classe="Recurso Inominado Cível",
        segundo_grau=False,
        assunto="Indenização por Dano Moral",
        ordenacao="dt_juntada desc",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_all_supported_filters_land_in_query_params(mocker):
    """The cjpg search uses the same filter mapping as cjsg, fixed to core pje1g."""
    mocker.patch("time.sleep")
    registrar_listas("tjes")
    _add_page(
        "obrigacao de fazer",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        tamanho_pagina=5,
        busca_exata=True,
        data_inicio="2024-01-01",
        data_fim="2024-03-31",
        relator="ALCENIR JOSE DEMO",
        orgao_julgador="Juízo de Direito do 1º Juizado Especial Cível, Criminal e da Fazenda Pública de São Mateus",
        classe="Procedimento do Juizado Especial Cível",
        comarca="Vitória",
        assunto="Indenização por Dano Moral",
        ordenacao="dt_juntada desc",
    )

    df = jus.scraper("tjes", sleep_time=0).cjpg(
        "obrigacao de fazer",
        paginas=1,
        tamanho_pagina=5,
        busca_exata=True,
        data_juntada_inicio="2024-01-01",
        data_juntada_fim="2024-03-31",
        relator="ALCENIR JOSE DEMO",
        orgao_julgador="Juízo de Direito do 1º Juizado Especial Cível, Criminal e da Fazenda Pública de São Mateus",
        classe="Procedimento do Juizado Especial Cível",
        comarca="Vitória",
        assunto="Indenização por Dano Moral",
        ordenacao="dt_juntada desc",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_ordenacao_do_core_legado_vai_como_sort(mocker):
    """No core ``legado``, a ordenacao usa os campos desse core."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", core="legado", ordenacao="numero_processo_legado asc")

    df = jus.scraper("tjes", sleep_time=0).cjsg(
        "dano moral", paginas=1, core="legado", ordenacao="numero_processo_legado asc",
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(
    ("core", "filtro", "campo", "valor"),
    [
        ("pje2g", "relator", "magistrado", "BRUNO SILVEIRA DE OLIVEIRA"),
        ("legado", "relator", "nome_desembargador", "ADALTO DIAS TRISTÃO"),
        ("turma_recursal_legado", "relator", "nome_juiz", "PAULO ABIGUENEM ABIB"),
        ("pje2g", "classe", "classe_judicial", "Recurso Inominado Cível"),
        ("turma_recursal_legado", "classe", "classe_processo", "Embargos de Declaração"),
    ],
)
@pytest.mark.filterwarnings("ignore:TJES. a busca não trouxe nada:UserWarning")
@responses.activate
def test_cjsg_filtro_vai_no_campo_do_core(core, filtro, campo, valor):
    """Os cores legados guardam relator e classe em outros campos; nos dos cores novos, viravam busca no texto."""
    registrar_listas("tjes")
    corpo = load_sample("tjes", "cjsg/no_results.json")
    responses.add(responses.GET, BASE, body=corpo, status=200, content_type="application/json")

    jus.scraper("tjes", sleep_time=0).cjsg(
        "dano moral", paginas=1, core=core, **{filtro: valor}, tamanho_pagina=TAMANHO_DOS_SAMPLES
    )

    assert params_enviados(buscas_feitas()[0]) == {
        "core": core,
        "q": f"(dano moral) AND {_clausula(campo, valor)}",
        "page": "1",
        "per_page": "20",
    }


@pytest.mark.parametrize("orgao", ["TERCEIRA CÂMARA CÍVEL", "TERCEIRA CÂMARA CÍVEL "])
@responses.activate
def test_orgao_com_espaco_no_indice_vai_na_q_com_e_sem_espaco(orgao):
    """O ``legado`` guarda "TERCEIRA CÂMARA CÍVEL " com o espaço, e o servidor apara o parâmetro.

    Pelo parâmetro ``orgao_julgador``, o órgão dava zero com e sem o espaço
    (20/12/2026); na ``q``, as quatro formas pegam o nome como o índice o guarda.
    """
    registrar_listas("tjes")
    corpo = load_sample("tjes", "cjsg/no_results.json")
    responses.add(responses.GET, BASE, body=corpo, status=200, content_type="application/json")

    jus.scraper("tjes", sleep_time=0).cjsg(
        "dano moral", paginas=1, core="legado", orgao_julgador=orgao, tamanho_pagina=TAMANHO_DOS_SAMPLES
    )

    assert params_enviados(buscas_feitas()[0]) == {
        "core": "legado",
        "q": (
            "(dano moral) AND orgao_julgador:"
            '("TERCEIRA CÂMARA CÍVEL" OR "TERCEIRA CÂMARA CÍVEL "'
            ' OR " TERCEIRA CÂMARA CÍVEL" OR " TERCEIRA CÂMARA CÍVEL ")^=0'
        ),
        "page": "1",
        "per_page": "20",
    }


@pytest.mark.parametrize(
    ("kwargs", "q"),
    [
        # O servidor junta as datas ao termo (ver ``tjes.download._q``).
        ({"data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "2024-06-30"}, "(dano moral)"),
        ({"pesquisa": "", "orgao_julgador": "SEGUNDA CÂMARA CÍVEL"},
         _clausula("orgao_julgador", "SEGUNDA CÂMARA CÍVEL")),
        # Aspas e barra invertida no nome vão escapadas dentro das aspas da frase.
        ({"core": "pje2g", "relator": 'A "B" \\ C'}, "(dano moral) AND " + _clausula("magistrado", 'A \\"B\\" \\\\ C')),
        ({"orgao_julgador": "  "}, "dano moral"),
    ],
    ids=["so-datas", "sem-termo", "aspas-e-barra", "filtro-em-branco"],
)
@pytest.mark.filterwarnings("ignore:TJES. a busca não trouxe nada:UserWarning")
@responses.activate
def test_composicao_da_q(kwargs, q):
    """Termo entre parênteses só quando algo se junta a ele; filtro sem termo vai sozinho na ``q``."""
    registrar_listas("tjes")
    corpo = load_sample("tjes", "cjsg/no_results.json")
    responses.add(responses.GET, BASE, body=corpo, status=200, content_type="application/json")
    kwargs = {"pesquisa": "dano moral", "core": "legado", **kwargs}

    jus.scraper("tjes", sleep_time=0).cjsg(paginas=1, **kwargs)

    params = params_enviados(buscas_feitas()[0])
    assert params["q"] == q
    assert "orgao_julgador" not in params


@pytest.mark.parametrize(
    ("core", "filtro", "valor"),
    [
        ("legado", "classe", "Apelação Cível"),
        ("legado", "assunto", "Indenização por Dano Moral"),
        ("legado", "jurisdicao", "Turma Recursal"),
        ("turma_recursal_legado", "assunto", "Indenização por Dano Moral"),
        ("turma_recursal_legado", "jurisdicao", "Turma Recursal"),
    ],
)
@responses.activate
def test_cjsg_filtro_sem_campo_no_core_legado_falha_antes_da_rede(core, filtro, valor):
    """O core legado não tem o campo, e o Solr trataria o valor como busca no texto."""
    with pytest.raises(ValidationError, match=f"{filtro} nao existe"):
        jus.scraper("tjes", sleep_time=0).cjsg("dano moral", paginas=1, core=core, **{filtro: valor})
    assert len(responses.calls) == 0


@responses.activate
def test_cjsg_ordenacao_de_outro_core_falha_antes_da_rede():
    """``dt_juntada`` nao existe no core ``legado``: a API responderia HTTP 500."""
    with pytest.raises(ValidationError, match="nao existe no core 'legado'"):
        jus.scraper("tjes", sleep_time=0).cjsg("dano moral", paginas=1, core="legado", ordenacao="dt_juntada desc")
    assert len(responses.calls) == 0


# --- Auto-fill de data parcial (TJES não passa por dividir_em_janelas) -----------
# Refs bug TJSP cjpg: o pipeline canônico (``apply_input_pipeline_search``)
# autopreenche a data faltante, garantindo que TJES (backend Solr, formato
# ISO) também receba ambas as datas no query param.


@responses.activate
def test_cjpg_so_data_inicio_autopreenche_fim_com_hoje(mocker):
    """Só ``data_juntada_inicio`` → backend recebe ``dataFim=hoje`` em ISO."""
    mocker.patch("time.sleep")
    hoje_iso = datetime.now().astimezone().strftime("%Y-%m-%d")  # o "hoje" local, como em utils/params.py
    _add_page(
        "dano moral",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        data_inicio="2024-01-01",
        data_fim=hoje_iso,
    )

    with pytest.warns(UserWarning, match=r"data_juntada_fim"):
        df = jus.scraper("tjes", sleep_time=0).cjpg(
            "dano moral", paginas=1,
            data_juntada_inicio="2024-01-01",
            tamanho_pagina=TAMANHO_DOS_SAMPLES,
        )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjpg_so_data_fim_autopreenche_inicio_com_1990(mocker):
    """Só ``data_juntada_fim`` → backend recebe ``dataIni=1990-01-01``."""
    mocker.patch("time.sleep")
    _add_page(
        "dano moral",
        1,
        "cjpg/no_results.json",
        core="pje1g",
        data_inicio="1990-01-01",
        data_fim="2024-12-31",
    )

    with pytest.warns(UserWarning, match=r"1990-01-01"):
        df = jus.scraper("tjes", sleep_time=0).cjpg(
            "dano moral", paginas=1,
            data_juntada_fim="2024-12-31",
            tamanho_pagina=TAMANHO_DOS_SAMPLES,
        )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(
    ("metodo", "core", "data"), [("cjsg", "pje2g", "data_julgamento"), ("cjpg", "pje1g", "data_juntada")]
)
@responses.activate
def test_datas_brasileiras_chegam_em_iso_ao_solr(metodo, core, data):
    _add_page("dano moral", 1, f"{metodo}/no_results.json", core=core, data_inicio="2024-01-01", data_fim="2024-03-31")
    df = getattr(jus.scraper("tjes", sleep_time=0), metodo)(
        "dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES,
        **{f"{data}_inicio": "01/01/2024", f"{data}_fim": "31/03/2024"},
    )
    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("metodo", ["cjsg", "cjpg"])
@responses.activate
def test_busca_exata_poe_o_termo_entre_aspas(metodo):
    """``busca_exata`` põe o termo entre aspas, como o portal; ``exact_match`` zerava a busca."""
    responses.add(
        responses.GET,
        BASE,
        body=load_sample("tjes", f"{metodo}/no_results.json"),
        status=200,
        content_type="application/json",
    )

    scraper = jus.scraper("tjes", sleep_time=0)
    getattr(scraper, metodo)(" dano moral ", paginas=1, busca_exata=True)
    getattr(scraper, metodo)('dano "moral" ', paginas=1, busca_exata=True)

    params = params_enviados(responses.calls[0].request)
    assert params["q"] == '"dano moral"'
    assert "exact_match" not in params
    # Termo que já traz aspas segue como o usuário o escreveu.
    assert params_enviados(responses.calls[1].request)["q"] == 'dano "moral"'
