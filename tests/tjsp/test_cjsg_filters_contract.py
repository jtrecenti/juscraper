"""Filter-propagation contract for TJSP cjsg (refs #84, #104 comment).

TJSP's body shape differs from the 5 eSAJ-puros: no ``conversationId``,
no ``dtPublicacao*``, ``origem`` derived from ``baixar_sg``. See
``make_tjsp_cjsg_body`` in ``tests/fixtures/capture/_util.py``.
"""
import pandas as pd
import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, load_sample_bytes
from tests.fixtures.capture._util import make_tjsp_cjsg_body

BASE = "https://esaj.tjsp.jus.br/cjsg"

_EMENTA = "responsabilidade"
_NUMERO_RECURSO = "1507541-25.2025.8.26.0425"
_CLASSE = "cls-value"
_ASSUNTO = "subj-value"
_COMARCAS = ["94", "1"]  # Brodowski e Adamantina (#1098): ids reais, de listar_varas()
_ORGAO = "og-value"
_RELATORES = ["14563", "10145"]  # ids reais, de listar_relatores() (17/12/2026)
_JUIZ_PROLATOR = "16575"  # id real, de listar_juizes_prolatores() (17/12/2026)
_DATA_INI = "01/01/2024"
_DATA_FIM = "31/03/2024"
_BAIXAR_SG = False
_TIPO = "monocratica"


@responses.activate
def test_cjsg_all_filters_land_in_post_body(tmp_path, mocker):
    mocker.patch("time.sleep")
    # `make_tjsp_cjsg_body` mirrors ``TJSPScraper._build_cjsg_body`` in production
    # code: maps ``baixar_sg=False`` -> ``origem="R"`` and
    # ``tipo_decisao="monocratica"`` -> ``tipoDecisaoSelecionados="D"``.
    expected_body = make_tjsp_cjsg_body(
        pesquisa="dano moral",
        ementa=_EMENTA,
        numero_recurso=_NUMERO_RECURSO,
        classe=_CLASSE,
        assunto=_ASSUNTO,
        comarca=tuple(_COMARCAS),
        orgao_julgador=_ORGAO,
        relator=tuple(_RELATORES),
        juiz_prolator=(_JUIZ_PROLATOR,),
        data_inicio=_DATA_INI,
        data_fim=_DATA_FIM,
        baixar_sg=_BAIXAR_SG,
        tipo_decisao=_TIPO,
    )
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=load_sample_bytes("tjsp", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(expected_body, allow_blank=True)],
    )
    # monocratica => tipoDeDecisao=D on GET
    responses.add(
        responses.GET,
        f"{BASE}/trocaDePagina.do",
        body=load_sample_bytes("tjsp", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": "D", "pagina": "1"})],
    )

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
        "dano moral",
        paginas=1,
        ementa=_EMENTA,
        numero_recurso=_NUMERO_RECURSO,
        classe=_CLASSE,
        assunto=_ASSUNTO,
        comarca=_COMARCAS,
        orgao_julgador=_ORGAO,
        relator=_RELATORES,
        juiz_prolator=_JUIZ_PROLATOR,
        data_julgamento_inicio=_DATA_INI,
        data_julgamento_fim=_DATA_FIM,
        baixar_sg=_BAIXAR_SG,
        tipo_decisao=_TIPO,
    )
    assert isinstance(df, pd.DataFrame)


def test_cjsg_rejects_esaj_puro_only_fields(tmp_path):
    """TJSP doesn't expose ``data_publicacao_*``/``origem``."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    for bad in ("data_publicacao_inicio", "origem"):
        assert_unknown_kwarg_raises(scraper.cjsg, bad, "dano moral", paginas=1)


# --- refs #232: classe/assunto aceitam int e list (CSV) ---------------------


@responses.activate
def test_cjsg_classe_lista_int_vira_csv_no_body(tmp_path, mocker):
    """``classe=[417, 5885]`` deve produzir CSV em ``classesTreeSelection.values``."""
    mocker.patch("time.sleep")
    expected_body = make_tjsp_cjsg_body(
        pesquisa="",
        ementa="",
        classe="417,5885",
        assunto="3607",
        orgao_julgador="",
        data_inicio="",
        data_fim="",
    )
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=load_sample_bytes("tjsp", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[urlencoded_params_matcher(expected_body, allow_blank=True)],
    )
    responses.add(
        responses.GET,
        f"{BASE}/trocaDePagina.do",
        body=load_sample_bytes("tjsp", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": "1"})],
    )

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
        pesquisa="",
        paginas=1,
        classe=[417, 5885],
        assunto=3607,
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_numero_recurso_sozinho_filtra_pelo_recurso(tmp_path, mocker):
    """Só ``numero_recurso`` vai em ``dados.nuProcOrigem`` e devolve o próprio recurso.

    Sample gravado por ``capture_cjsg_numero_recurso`` (busca sem termo, uma linha).
    """
    mocker.patch("time.sleep")
    sample = load_sample_bytes("tjsp", "cjsg/numero_recurso.html")
    responses.add(
        responses.POST,
        f"{BASE}/resultadoCompleta.do",
        body=sample,
        status=200,
        content_type="text/html; charset=latin-1",
        match=[
            urlencoded_params_matcher(
                make_tjsp_cjsg_body("", numero_recurso=_NUMERO_RECURSO), allow_blank=True
            )
        ],
    )
    responses.add(
        responses.GET,
        f"{BASE}/trocaDePagina.do",
        body=sample,
        status=200,
        content_type="text/html; charset=latin-1",
        match=[query_param_matcher({"tipoDeDecisao": "A", "pagina": "1"})],
    )

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
        numero_recurso=_NUMERO_RECURSO, paginas=1
    )

    assert df["processo"].tolist() == [_NUMERO_RECURSO]
