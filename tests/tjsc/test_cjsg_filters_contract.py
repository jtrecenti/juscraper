"""Filter-propagation contract for TJSC cjsg."""
import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.courts.tjsc.download import build_cjsg_form_body, cjsg_url_for_page
from juscraper.courts.tjsc.schemas import InputCJSGTJSC
from tests._helpers import ALIASES_REMOVIDOS, assert_unknown_kwarg_raises, corpo_form_enviado, load_sample_bytes


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJSC public filter must reach the eproc form body."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        cjsg_url_for_page(1),
        body=load_sample_bytes("tjsc", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(
                InputCJSGTJSC(
                    pesquisa="dano moral",
                    buscar_em="inteiro_teor",
                    processo="00000000000000000000",
                    data_julgamento_inicio="01/01/2024",
                    data_julgamento_fim="31/03/2024",
                    data_publicacao_inicio="01/02/2024",
                    data_publicacao_fim="30/04/2024",
                ),
                page=1,
            ),
            allow_blank=True,
        )],
    )

    df = jus.scraper("tjsc").cjsg(
        "dano moral",
        paginas=1,
        buscar_em="inteiro_teor",
        processo="00000000000000000000",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
    )

    assert isinstance(df, pd.DataFrame)
    # O matcher deriva do builder; os nomes de campo do eproc ficam pinados aqui.
    assert corpo_form_enviado(responses.calls[0].request) == {
        "txtPesquisa": "dano moral",
        "rdoCampo": "I",
        "txtProcesso": "00000000000000000000",
        "dtDecisaoInicio": "01/01/2024",
        "dtDecisaoFim": "31/03/2024",
        "dtPublicacaoInicio": "01/02/2024",
        "dtPublicacaoFim": "30/04/2024",
        "hdnPaginaAtual": "1",
        "numResultadosPorPagina": "10",
    }


def test_cjsg_unknown_kwarg_raises():
    """Kwargs not declared in :class:`InputCJSGTJSC` raise ``TypeError`` with
    the field name (refs #84, #93)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjsc").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


def test_cjsg_download_unknown_kwarg_raises():
    """``cjsg_download`` rejects unknown kwargs at the lower-level entry point
    too — guards against silent drop when the caller skips :meth:`cjsg` (refs #183)."""
    assert_unknown_kwarg_raises(
        jus.scraper("tjsc").cjsg_download,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


@responses.activate
def test_cjsg_datas_aceitam_formato_brasileiro(mocker):
    """Entrada ja em ``DD/MM/YYYY`` chega igual ao form body (#495)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        cjsg_url_for_page(1),
        body=load_sample_bytes("tjsc", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(
                InputCJSGTJSC(
                    pesquisa="dano moral",
                    data_julgamento_inicio="01/01/2024",
                    data_julgamento_fim="31/03/2024",
                    data_publicacao_inicio="01/02/2024",
                    data_publicacao_fim="30/04/2024",
                ),
                page=1,
            ),
            allow_blank=True,
        )],
    )

    df = jus.scraper("tjsc").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="01/02/2024",
        data_publicacao_fim="30/04/2024",
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_aliases_removidos_levantam_typeerror(metodo):
    """Os aliases deprecados saíram na 0.7.0: os nomes antigos chegam ao schema e levantam ``TypeError``."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjsc"), metodo),
        [*ALIASES_REMOVIDOS, "campo"],
        "dano moral",
        valor="E",
        paginas=1,
        rotulo=f"TJSCScraper.{metodo}()",
    )


@pytest.mark.parametrize(("buscar_em", "rdo_campo"), [("ementa", "E"), ("inteiro_teor", "I")])
@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_buscar_em_chega_ao_rdo_campo(mocker, metodo, buscar_em, rdo_campo):
    """``buscar_em="ementa"``/``"inteiro_teor"`` vira ``rdoCampo`` ``"E"``/``"I"`` no formulário."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        cjsg_url_for_page(1),
        body=load_sample_bytes("tjsc", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(InputCJSGTJSC(pesquisa="dano moral", buscar_em=buscar_em), page=1), allow_blank=True,
        )],
    )

    getattr(jus.scraper("tjsc"), metodo)("dano moral", paginas=1, buscar_em=buscar_em)

    assert corpo_form_enviado(responses.calls[0].request)["rdoCampo"] == rdo_campo


@pytest.mark.parametrize("kwargs", [{"buscar_em": "inteiroTeor"}, {"buscar_em": "numero"}])
def test_cjsg_buscar_em_fora_do_portal_levanta_validation_error(kwargs):
    """O TJSC so tem ementa e inteiro teor."""
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjsc").cjsg("dano moral", paginas=1, **kwargs)


@pytest.mark.parametrize("valor_antigo", ["E", "I"])
@pytest.mark.parametrize("por_posicao", [True, False])
def test_cjsg_valores_antigos_de_campo_em_buscar_em_levantam(valor_antigo, por_posicao):
    """Os valores de ``campo`` (``"E"``/``"I"``) não são mais convertidos em ``buscar_em`` desde a 0.7.0.

    Nem por nome nem por posição (``cjsg("x", 1, "I")``, quando ``campo`` era o
    terceiro parâmetro): o schema recusa o valor com ``ValidationError``.
    """
    args = ("dano moral", 1, valor_antigo) if por_posicao else ("dano moral", 1)
    kwargs = {} if por_posicao else {"buscar_em": valor_antigo}
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjsc").cjsg(*args, **kwargs)
