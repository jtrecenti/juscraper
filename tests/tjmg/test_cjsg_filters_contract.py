"""Filter-propagation contract for TJMG cjsg.

TJMG's ``cjsg`` accepts ``pesquisar_por`` (``"ementa"`` | ``"acordao"``),
``order_by`` (``0``/``1``/``2``), ``tamanho_pagina``, the two
date ranges (``data_julgamento_inicio/fim``,
``data_publicacao_inicio/fim``) and the selection filters ``orgao_julgador``,
``relator``, ``classe`` and ``assunto`` (names resolved to the form's option
codes). These ride into the GET on ``pesquisaPalavrasEspelhoAcordao.do`` as
query params.

Os aliases deprecados (``query``/``termo``, ``data_inicio``/``data_fim`` e
``linhas_por_pagina``) saíram na 0.7.0 e levantam ``TypeError``.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts.tjmg.download import _build_params, _listas
from juscraper.courts.tjmg.schemas import InputCJSGTJMG
from tests._helpers import chamadas_para, load_sample_bytes, query_param_subset_matcher, trocar, url_enviada
from tests.tjmg._helpers import FORM_URL, SEARCH_URL, add_captcha, add_dwr, add_form

_SAMPLES_DIR = Path(__file__).parent / "samples" / "cjsg"
pytestmark = pytest.mark.skipif(
    not (_SAMPLES_DIR / "form_acordao.html").exists(),
    reason=(
        "TJMG samples ainda não capturados — rode "
        "`uv pip install -e \".[captcha]\" && python -m tests.fixtures.capture.tjmg` "
        "para popular tests/tjmg/samples/cjsg/."
    ),
)


def _add_search(expected_query_subset: dict[str, str]):
    responses.add(
        responses.GET,
        SEARCH_URL,
        body=load_sample_bytes("tjmg", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
        match=[query_param_subset_matcher(expected_query_subset)],
    )


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_request(mocker):
    """All public filters propagate to the query string of the search GET."""
    mocker.patch("time.sleep")
    add_form()
    add_captcha()
    add_dwr()
    _add_search({
        "palavras": "dano moral",
        "numeroRegistro": "1",
        "pesquisarPor": "acordao",
        "orderByData": "1",
        "linhasPorPagina": "20",
        "dataJulgamentoInicial": "01/01/2024",
        "dataJulgamentoFinal": "31/03/2024",
        "dataPublicacaoInicial": "02/01/2024",
        "dataPublicacaoFinal": "01/04/2024",
    })

    df = jus.scraper("tjmg").cjsg(
        "dano moral",
        paginas=1,
        pesquisar_por="acordao",
        order_by=1,
        tamanho_pagina=20,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="02/01/2024",
        data_publicacao_fim="01/04/2024",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


def _busca_enviada() -> dict[str, list[str]]:
    """Os parâmetros da busca, com todas as ocorrências de cada um."""
    [busca] = chamadas_para(SEARCH_URL)
    return parse_qs(urlparse(url_enviada(busca)).query, keep_blank_values=True)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_filtros_de_selecao_vao_nas_listas_do_formulario(mocker):
    """Os nomes viram os códigos das opções do formulário, nas listas que ele envia.

    As caixas soltas (``codigoOrgaoJulgador``, ``codigoCompostoRelator``,
    ``classe`` e ``codigoAssunto``) vão vazias, como no navegador: com o
    código nelas, "dano moral" de 01 a 15/03/2024 trazia os mesmos 2.226
    acórdãos; na lista do relator, 33, todos dele (18/12/2026).
    """
    mocker.patch("time.sleep")
    add_form()
    add_captcha()
    add_dwr()
    _add_search({"palavras": "dano moral"})

    jus.scraper("tjmg").cjsg(
        "dano moral",
        paginas=1,
        orgao_julgador=["1ª câmara cível", "2ª CÂMARA CÍVEL"],
        relator="Des.(a) Newton Teixeira Carvalho",
        classe="Apelação Cível",
        assunto="ADMINISTRATIVO E OUTRAS MATÉRIAS DE PÚBLICO > Responsabilidade da Administração > "
        "Indenização por Dano Moral",
    )

    enviados = _busca_enviada()
    listas = ("listaOrgaoJulgador", "listaRelator", "listaClasse", "listaAssunto")
    assert {lista: enviados[lista] for lista in listas} == {
        "listaOrgaoJulgador": ["1-1", "1-2"],
        "listaRelator": ["0-11643"],
        "listaClasse": ["8"],
        "listaAssunto": ["9992"],
    }
    caixas = ("codigoOrgaoJulgador", "codigoCompostoRelator", "classe", "codigoAssunto")
    assert [enviados[caixa] for caixa in caixas] == [[""], [""], [""], [""]]


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_nome_com_duas_opcoes_no_formulario_leva_as_duas(mocker):
    """A classe "Arg Inconstitucionalidade" tem dois códigos no formulário; a busca leva os dois."""
    mocker.patch("time.sleep")
    add_form()
    add_captcha()
    add_dwr()
    _add_search({"palavras": "dano moral"})

    jus.scraper("tjmg").cjsg("dano moral", paginas=1, classe="Arg Inconstitucionalidade")

    assert sorted(_busca_enviada()["listaClasse"]) == ["232", "254"]


_NEWTON = '<option value="0-11643">Newton Teixeira Carvalho</option>'
# Opção inventada: o formulário de 18/12/2026 lista 22 relatores "(JD Convocado)" sem o nome sem sufixo ao lado.
_NEWTON_CONVOCADO = '<option value="0-99999">Newton Teixeira Carvalho (JD Convocado)</option>'


@pytest.mark.usefixtures("txtcaptcha_falso")
@pytest.mark.parametrize(
    ("relator", "codigos"),
    [
        ("Newton Teixeira Carvalho", ["0-11643", "0-99999"]),
        ("Des.(a) newton teixeira carvalho", ["0-11643", "0-99999"]),
        ("Newton Teixeira Carvalho (JD Convocado)", ["0-99999"]),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_relator_sem_o_sufixo_do_jd_leva_tambem_o_convocado(mocker, relator, codigos):
    """"X" e "X (JD Convocado)" têm códigos diferentes: o nome sem sufixo leva os dois; com ele, só o convocado."""
    mocker.patch("time.sleep")
    form = load_sample_bytes("tjmg", "cjsg/form_acordao.html").decode("iso-8859-1")
    responses.add(
        responses.GET,
        FORM_URL,
        body=trocar(form, _NEWTON, _NEWTON + _NEWTON_CONVOCADO).encode("iso-8859-1"),
        status=200,
        content_type="text/html; charset=ISO-8859-1",
    )
    add_captcha()
    add_dwr()
    _add_search({"palavras": "dano moral"})

    jus.scraper("tjmg").cjsg("dano moral", paginas=1, relator=relator)

    assert _busca_enviada()["listaRelator"] == codigos


@pytest.mark.parametrize(
    ("filtro", "valor", "mensagem"),
    [
        ("relator", "Newton Carvalho", "Newton Teixeira Carvalho"),
        ("assunto", "Indenização por Dano Moral", "casa com mais de uma opção no formulário"),
        ("orgao_julgador", "1a camara civil", "1ª CÂMARA CÍVEL"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_nome_fora_do_formulario_levanta_antes_do_captcha(mocker, filtro, valor, mensagem):
    """O nome desconhecido ou ambíguo levanta com o formulário só: o captcha não é pedido."""
    mocker.patch("time.sleep")
    add_form()

    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tjmg").cjsg("dano moral", paginas=1, **{filtro: valor})

    assert len(responses.calls) == 1


def test_busca_categorizada_com_classe_segue_as_classes_do_link():
    """Com a classe na busca, o link dos repetitivos repete as classes e acrescenta a dele.

    Em 18/12/2026, "usucapiao" em 2025 com ``listaClasse=8&listaClasse=600``
    veio categorizada, e o link dos repetitivos trazia
    ``listaClasse=8&listaClasse=600&listaClasse=600``; o dos demais acórdãos,
    as classes da busca e ``excluirRepetitivos=true``. A lista dos repetitivos
    vai com as classes do link; a dos acórdãos, com as da busca.
    """
    html = load_sample_bytes("tjmg", "cjsg/categorizada.html").decode("iso-8859-1")
    html = html.replace(
        "&amp;&amp;listaClasse=600&linhasPorPagina=10",
        "&amp;listaClasse=8&amp;listaClasse=600&amp;listaClasse=600&linhasPorPagina=10",
    ).replace(
        "&amp;excluirRepetitivos=true&linhasPorPagina=10",
        "&amp;listaClasse=8&amp;listaClasse=600&amp;excluirRepetitivos=true&linhasPorPagina=10",
    )
    inp = InputCJSGTJMG(pesquisa="usucapiao", data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/12/2025")

    listas = _listas(html, _build_params(inp, 1, 1, {"listaClasse": ["8", "600"]}))

    assert [extra for _, extra in listas] == [{"listaClasse": ["8", "600", "600"]}, {"excluirRepetitivos": ["true"]}]
