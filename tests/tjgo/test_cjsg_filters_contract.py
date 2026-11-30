"""Filter-propagation contract for TJGO cjsg.

TJGO's backend filter is ``data_publicacao_*`` (canonical). The
``data_julgamento_*`` parameter is **not** accepted: the Projudi backend
does not expose a release-date filter and the schema
:class:`InputCJSGTJGO` rejects it via ``extra="forbid"`` (refs #93,
#165). Code that previously relied on the silent ``warn_unsupported``
behaviour now receives a :class:`TypeError`.
"""
import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjgo.download import SEARCH_URL, build_cjsg_payload
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_enviado, load_sample_bytes


def _add_get_prime() -> None:
    responses.add(responses.GET, SEARCH_URL, body=b"", status=200)


def _add_post(expected_body: dict) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample_bytes("tjgo", "cjsg/single_page.html"),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(expected_body, allow_blank=True)],
    )


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJGO public filter must reach the Projudi form body."""
    mocker.patch("time.sleep")
    _add_get_prime()
    _add_post(build_cjsg_payload(
        pesquisa="dano moral",
        page=1,
        id_instancia="15",
        id_area="2",
        id_serventia_subtipo="20",
        numero_processo="0000000-00.0000.0.00.0000",
        qtde_itens_pagina=20,
        data_publicacao_inicio="01/02/2024",
        data_publicacao_fim="30/04/2024",
    ))

    df = jus.scraper("tjgo").cjsg(
        "dano moral",
        paginas=1,
        id_instancia=15,
        id_area=2,
        id_serventia_subtipo=20,
        numero_processo="0000000-00.0000.0.00.0000",
        tamanho_pagina=20,
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do Projudi ficam pinados aqui.
    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_form_enviado(busca.request) == {
        "PaginaAtual": "2",
        "PosicaoPaginaAtual": "0",
        "Viewstate": "",
        "Texto": "dano moral",
        "Id_Instancia": "15",
        "Id_Area": "2",
        "Id_ServentiaSubTipo": "20",
        "Serventia": "",
        "Id_Serventia": "",
        "Usuario": "",
        "Id_Usuario": "",
        "ArquivoTipo": "",
        "Id_ArquivoTipo": "",
        "ProcessoNumero": "0000000-00.0000.0.00.0000",
        "DataInicial": "01/02/2024",
        "DataFinal": "30/04/2024",
        "cf-turnstile-response": "",
        "g-recaptcha-response": "",
        "Localizar": "Consultar",
        "qtdeItensPagina": "20",
    }


def test_cjsg_data_julgamento_raises_typeerror():
    """``data_julgamento_*`` is not supported by TJGO; the schema rejects it.

    Was previously ``warn_unsupported`` (silent drop) — switched to ``TypeError``
    in refs #93/#165 so callers cannot accidentally believe the filter was
    applied.
    """
    with pytest.raises(TypeError, match=r"data_julgamento_inicio"):
        jus.scraper("tjgo").cjsg(
            "dano moral",
            paginas=1,
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-03-31",
        )


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJGO` raise ``TypeError`` with
    the field name, instead of being silently dropped (refs #84, #93, #165)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjgo").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjgo").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_data_julgamento_raises_typeerror():
    """``cjsg_download`` tambem rejeita ``data_julgamento_*`` — TJGO Projudi nao
    expoe esse filtro, e o pipeline em ``cjsg_download`` agora pega o caso
    direto (antes do #183 era silenciosamente dropado pelo trio
    normalize_pesquisa/_paginas/_datas)."""
    with pytest.raises(TypeError, match=r"data_julgamento_inicio"):
        jus.scraper("tjgo").cjsg_download(
            "dano moral",
            paginas=1,
            data_julgamento_inicio="2024-01-01",
        )


@responses.activate
def test_cjsg_data_publicacao_canonico_no_extra_warning(mocker):
    """``data_publicacao_*`` is canonical for TJGO — no deprecation/unsupported."""
    mocker.patch("time.sleep")
    _add_get_prime()
    _add_post(build_cjsg_payload(
        pesquisa="dano moral", page=1,
        data_publicacao_inicio="01/01/2024",
        data_publicacao_fim="31/03/2024",
    ))

    df = jus.scraper("tjgo").cjsg(
        "dano moral",
        paginas=1,
        data_publicacao_inicio="2024-01-01",
        data_publicacao_fim="2024-03-31",
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    ("filtros", "mensagem"),
    [
        ({"id_instancia": 151, "id_area": 1}, r"id_area=1 nao existe com id_instancia=151"),
        (
            {"id_instancia": 15, "id_serventia_subtipo": 6},
            r"id_serventia_subtipo='6' .* id_instancia=15 e id_area=0",
        ),
        (
            {"id_instancia": 15, "id_area": 1, "id_serventia_subtipo": 20},
            r"id_serventia_subtipo='20' .* id_instancia=15 e id_area=1",
        ),
    ],
    ids=["area_nas_turmas_recursais", "orgao_de_outra_instancia", "orgao_de_outra_area"],
)
@responses.activate
def test_cjsg_combinacao_fora_do_formulario_falha_antes_da_requisicao(metodo, filtros, mensagem):
    """Combinacoes que o formulario do Projudi nao monta levantam ``ValidationError``
    sem nenhuma requisicao (``responses`` sem rotas recusaria qualquer uma)."""
    with pytest.raises(ValidationError, match=mensagem):
        getattr(jus.scraper("tjgo"), metodo)("dano moral", paginas=1, **filtros)

    assert len(responses.calls) == 0


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    "nome_antigo",
    ["query", "termo", "qtde_itens_pagina", "data_inicio", "data_fim", "data_publicacao_de", "data_publicacao_ate"],
)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """Os aliases deprecados saíram na 0.6.0: o nome antigo levanta ``TypeError``.

    ``qtde_itens_pagina`` virou ``tamanho_pagina`` (refs #211).
    """
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjgo"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJGOScraper.{metodo}()",
    )


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("antigo", [1, 2, 3, "1", "2", "3"])
@responses.activate
def test_cjsg_id_instancia_fora_do_seletor_falha_antes_da_requisicao(metodo, antigo):
    """``1``, ``2`` e ``3``, da docstring antiga, saíram na 0.6.0: o seletor
    "Instancia" do Projudi só tem ``0``, ``15`` e ``151``, e o valor antigo
    levanta ``ValidationError`` sem nenhuma requisição."""
    with pytest.raises(ValidationError, match=r"id_instancia\s+Input should be 0, 15, 151"):
        getattr(jus.scraper("tjgo"), metodo)("dano moral", paginas=1, id_instancia=antigo)

    assert len(responses.calls) == 0
