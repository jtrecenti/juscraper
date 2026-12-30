"""Filter-propagation contract for TJSC cjsg."""
import warnings
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import urlencoded_params_matcher

import juscraper as jus
from juscraper.common.exceptions import TermoSoNaEmentaWarning
from juscraper.courts._eproc.enderecos import endereco_da_pagina
from juscraper.courts.tjsc.download import CONTROLADOR_URL, build_cjsg_form_body
from juscraper.courts.tjsc.exceptions import PrimeiroGrauDesdeNovembroWarning
from juscraper.courts.tjsc.parse import cjsg_parse_manager
from juscraper.courts.tjsc.schemas import TIPOS_DOCUMENTO, InputCJSGTJSC
from tests._helpers import corpo_enviado, corpo_form_enviado, ler_html, load_sample_bytes


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJSC public filter must reach the eproc form body."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        endereco_da_pagina(CONTROLADOR_URL, 1),
        body=load_sample_bytes("tjsc", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=iso-8859-1",
        match=[urlencoded_params_matcher(
            build_cjsg_form_body(
                InputCJSGTJSC(
                    pesquisa="dano moral",
                    buscar_em="inteiro_teor",
                    processo="5020554-95.2023.8.24.0008",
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
        processo="5020554-95.2023.8.24.0008",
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
        "txtProcesso": "5020554-95.2023.8.24.0008",
        "dtDecisaoInicio": "01/01/2024",
        "dtDecisaoFim": "31/03/2024",
        "dtPublicacaoInicio": "01/02/2024",
        "dtPublicacaoFim": "30/04/2024",
        "hdnPaginaAtual": "1",
        "selTamanhoPagina": "10",
    }


@responses.activate
def test_cjsg_datas_aceitam_formato_brasileiro(mocker):
    """Entrada ja em ``DD/MM/YYYY`` chega igual ao form body (#495)."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        endereco_da_pagina(CONTROLADOR_URL, 1),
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


@pytest.mark.parametrize(("buscar_em", "rdo_campo"), [("ementa", "E"), ("inteiro_teor", "I")])
@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_buscar_em_chega_ao_rdo_campo(mocker, metodo, buscar_em, rdo_campo):
    """``buscar_em="ementa"``/``"inteiro_teor"`` vira ``rdoCampo`` ``"E"``/``"I"`` no formulário."""
    mocker.patch("time.sleep")
    responses.add(
        responses.POST,
        endereco_da_pagina(CONTROLADOR_URL, 1),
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
def test_cjsg_valores_antigos_de_campo_em_buscar_em_levantam(valor_antigo):
    """Os valores de ``campo`` (``"E"``/``"I"``) não são mais convertidos em ``buscar_em`` desde a 0.7.0.

    A terceira posição já é recusada pela assinatura de ``cjsg``.
    """
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjsc").cjsg("dano moral", 1, buscar_em=valor_antigo)


def test_buscar_em_none_usa_o_padrao():
    """``buscar_em=None`` vale como o padrão, ``"ementa"``, e não como erro."""
    assert InputCJSGTJSC.model_validate({"pesquisa": "x", "buscar_em": None}).buscar_em == "ementa"


@pytest.mark.parametrize(
    ("tipo_documento", "enviados"),
    [
        ("decisoes monocraticas do tribunal de justica", ["2"]),
        (["Sentenças", "Acórdãos das Turmas Recursais"], ["11", "7"]),
    ],
    ids=["um-nome-sem-acento", "lista"],
)
@responses.activate
def test_cjsg_tipo_documento_vai_como_o_codigo_do_formulario(tipo_documento, enviados):
    """O nome do tipo, sem diferença de acento e caixa, vira o valor de ``selTipoDocumento[]``, um por tipo."""
    responses.add(
        responses.POST, endereco_da_pagina(CONTROLADOR_URL, 1), body=load_sample_bytes("tjsc", "cjsg/no_results.html")
    )

    jus.scraper("tjsc").cjsg("dano moral", paginas=1, tipo_documento=tipo_documento)

    assert parse_qs(corpo_enviado(responses.calls[0].request))["selTipoDocumento[]"] == enviados


def test_cjsg_tipo_documento_fora_do_formulario_levanta():
    with pytest.raises(ValidationError, match="tipo_documento"):
        jus.scraper("tjsc").cjsg("dano moral", paginas=1, tipo_documento="Súmulas")


def test_tipos_documento_sao_os_que_os_resultados_trazem():
    """O nome do filtro é o que o portal escreve no resultado, e a coluna serve de filtro."""
    paginas = [
        ler_html("tjsc", f"cjsg/{nome}.html", encoding="latin-1")
        for nome in ("results_normal_page_01", "processo_sem_link", "monocratica")
    ]
    assert set(cjsg_parse_manager(paginas)["tipo_documento"]) <= set(TIPOS_DOCUMENTO)


@pytest.mark.parametrize(
    ("filtros", "avisa"),
    [
        ({}, True),
        ({"buscar_em": None}, True),
        ({"buscar_em": "ementa"}, False),
        ({"buscar_em": "inteiro_teor"}, False),
        ({"pesquisa": " "}, False),
        ({"tipo_documento": "Sentenças"}, True),
        ({"tipo_documento": ["Acórdãos do Tribunal de Justiça", "Sentenças"], "buscar_em": "ementa"}, True),
        ({"tipo_documento": "Sentenças", "buscar_em": "inteiro_teor"}, False),
        ({"tipo_documento": "Acórdãos do Tribunal de Justiça"}, False),
    ],
)
def test_termo_na_ementa_avisa_dos_tipos_sem_ementa(filtros, avisa):
    """Monocráticas e sentenças quase nunca têm ementa, onde o termo é procurado (#1462)."""
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        InputCJSGTJSC(**{"pesquisa": "dano moral", **filtros})

    mensagens = [str(aviso.message) for aviso in registro if aviso.category is TermoSoNaEmentaWarning]
    assert len(mensagens) == avisa
    assert all('buscar_em="inteiro_teor"' in mensagem for mensagem in mensagens)


@pytest.mark.parametrize(
    ("filtros", "avisa"),
    [
        pytest.param({"buscar_em": "inteiro_teor"}, True, id="sem-datas"),
        pytest.param({"pesquisa": ""}, True, id="sem-termo"),
        pytest.param({}, False, id="termo-na-ementa"),
        pytest.param({"buscar_em": "inteiro_teor", "tipo_documento": "Sentenças"}, False, id="tipo-escolhido"),
        pytest.param({"buscar_em": "inteiro_teor", "turmas_recursais": False}, False, id="so-o-segundo-grau"),
        pytest.param({"pesquisa": "", "processo": "50001234520268240023"}, False, id="pelo-numero"),
        pytest.param(
            {"pesquisa": "", "data_julgamento_inicio": "2026-10-01", "data_julgamento_fim": "2026-10-31"},
            False, id="ate-outubro",
        ),
        pytest.param(
            {"pesquisa": "", "data_julgamento_inicio": "2026-11-01", "data_julgamento_fim": "2026-11-30"},
            True, id="so-novembro",
        ),
        pytest.param(
            {"pesquisa": "", "data_publicacao_inicio": "2026-10-01", "data_publicacao_fim": "2026-11-01"},
            True, id="publicacao-no-primeiro-dia",
        ),
    ],
)
def test_busca_que_alcanca_a_entrada_do_primeiro_grau_avisa(filtros, avisa):
    """As varas e os juizados entraram na busca em novembro de 2026: 22 decisões em outubro e 54.642 no mês seguinte."""
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        InputCJSGTJSC(**{"pesquisa": "dano moral", **filtros})

    mensagens = [str(a.message) for a in registro if a.category is PrimeiroGrauDesdeNovembroWarning]
    assert len(mensagens) == avisa
    assert all("tipo_documento" in mensagem for mensagem in mensagens)


@responses.activate
def test_cjsg_avisa_uma_vez_do_primeiro_grau_na_linha_de_quem_chama():
    responses.post(
        endereco_da_pagina(CONTROLADOR_URL, 1),
        body=load_sample_bytes("tjsc", "cjsg/no_results.html"),
        content_type="text/html; charset=iso-8859-1",
    )

    with pytest.warns(PrimeiroGrauDesdeNovembroWarning) as avisos:
        jus.scraper("tjsc", sleep_time=0).cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")

    assert [aviso.filename for aviso in avisos if aviso.category is PrimeiroGrauDesdeNovembroWarning] == [__file__]
