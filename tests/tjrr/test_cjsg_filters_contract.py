"""Filter-propagation contract for TJRR cjsg.

TJRR's ``cjsg`` exposes ``orgao_julgador`` (list of body codes),
``especie`` (list of decision-type codes), the date range
``data_julgamento_inicio/fim`` and ``relator`` (list of regimental
names resolved via lookup no form GET inicial — refs #158). Match
case-sensitive exato; nomes desconhecidos levantam ``ValueError``
listando os disponiveis.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjrr.download import _resolve_relator_values
from tests._helpers import corpo_form_enviado, load_sample, urlencoded_body_subset_matcher
from tests.tjrr._helpers import INDEX_URL, add_get_initial

_SAMPLES_DIR = Path(__file__).parent / "samples" / "cjsg"
pytestmark = pytest.mark.skipif(
    not (_SAMPLES_DIR / "step_01_consulta.html").exists(),
    reason=(
        "TJRR samples ainda não capturados — rode "
        "`python -m tests.fixtures.capture.tjrr` para popular "
        "tests/tjrr/samples/cjsg/."
    ),
)


def _add_post_initial(expected_body_subset: dict[str, str | list[str]]):
    """Empty-result POST whose body the matcher inspects."""
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher(expected_body_subset)],
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_body(mocker):
    """Public filters (dates + lista orgao + lista especie) land in the body."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({
        "menuinicial:datainicial_input": "01/01/2024",
        "menuinicial:datafinal_input": "31/03/2024",
        "menuinicial:tipoOrgaoList": "PRIMEIRA_TURMA_CIVEL",
        "menuinicial:tipoEspecieList": "ACORDAO",
    })

    df = jus.scraper("tjrr").cjsg(
        "dano moral",
        paginas=1,
        orgao_julgador=["PRIMEIRA_TURMA_CIVEL"],
        especie=["ACORDAO"],
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


_RELATOR_ALMIRO_VALUE = (
    "br.jus.tjrr.bpu.domain.model.MagistradoBPU"
    "(matricula:3010559, nomeRegimental:ALMIRO PADILHA)"
)
_RELATOR_ERICK_VALUE = (
    "br.jus.tjrr.bpu.domain.model.MagistradoBPU"
    "(matricula:3010510, nomeRegimental:ERICK LINHARES)"
)
_RELATOR_CRISTOVAO_VALUE = (
    "br.jus.tjrr.bpu.domain.model.MagistradoBPU"
    "(matricula:3010222, nomeRegimental:CRISTÓVÃO SUTER)"
)


# ViewState que o servidor devolve ao confirmar a seleção; a busca segue com ele.
[_VIEWSTATE_DO_AJAX] = re.findall(
    r"ViewState:0\"><!\[CDATA\[(.*?)\]\]>", load_sample("tjrr", "cjsg/relator_ajax.xml")
)


def _add_ajax_relator(valores: list[str], body: str | None = None) -> None:
    """O AJAX do ``change`` de ``menuinicial:relatorList``, que guarda a seleção no servidor."""
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", "cjsg/relator_ajax.xml") if body is None else body,
        status=200,
        content_type="text/xml; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({
            "javax.faces.source": "menuinicial:relatorList",
            "javax.faces.behavior.event": "change",
            "menuinicial:relatorList": valores,
        })],
    )


def _add_busca_com_relator(valores: list[str]) -> None:
    _add_post_initial({"menuinicial:relatorList": valores, "javax.faces.ViewState": _VIEWSTATE_DO_AJAX})


@responses.activate(registry=OrderedRegistry)
def test_relator_marca_a_selecao_no_servidor_antes_da_busca(mocker):
    """O servidor só guarda o relator pelo AJAX do checkbox; no POST da busca, o campo era ignorado.

    Sem o AJAX, ``ALMIRO PADILHA`` no 1º semestre de 2025 trazia as 54 páginas
    da busca sem filtro, com 3 de 20 linhas dele; com ele, 20 de 20 (17/12/2026).
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE])
    _add_busca_com_relator([_RELATOR_ALMIRO_VALUE])

    jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator=["ALMIRO PADILHA"])

    ajax, busca = responses.calls[1].request, responses.calls[2].request
    assert ajax.headers["Faces-Request"] == "partial/ajax"
    corpo = corpo_form_enviado(ajax)
    assert {campo: corpo[campo] for campo in (
        "javax.faces.partial.ajax", "javax.faces.source", "javax.faces.partial.execute",
        "javax.faces.behavior.event", "menuinicial:relatorList",
    )} == {
        "javax.faces.partial.ajax": "true",
        "javax.faces.source": "menuinicial:relatorList",
        "javax.faces.partial.execute": "menuinicial:relatorList",
        "javax.faces.behavior.event": "change",
        "menuinicial:relatorList": _RELATOR_ALMIRO_VALUE,
    }
    assert corpo_form_enviado(busca)["javax.faces.ViewState"] == _VIEWSTATE_DO_AJAX


@responses.activate(registry=OrderedRegistry)
def test_relator_sem_confirmacao_do_servidor_levanta_antes_da_busca(mocker):
    """Sem a confirmação da seleção, a busca viria sem o filtro; o download para antes dela."""
    mocker.patch("time.sleep")
    add_get_initial()
    sem_confirmacao = "<?xml version='1.0'?><partial-response><changes/></partial-response>"
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE], body=sem_confirmacao)

    with pytest.raises(PaginaInesperadaError, match="relator"):
        jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator=["ALMIRO PADILHA"])

    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_lands_in_body(mocker):
    """``relator=[nomeRegimental]`` resolve para o bean opaco no body (refs #158).

    O scraper consulta ``relator_map`` (extraido do GET inicial em
    ``_collect_relator_map``) e injeta o value bean Java em
    ``menuinicial:relatorList``. Quem chama ``cjsg(relator=["ALMIRO PADILHA"])``
    nao precisa saber do bean.
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE])
    _add_busca_com_relator([_RELATOR_ALMIRO_VALUE])

    df = jus.scraper("tjrr").cjsg(
        "dano moral", paginas=1, relator=["ALMIRO PADILHA"],
    )
    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(
    "user_input",
    [
        "cristovao suter",      # caixa baixa + sem acento
        "Cristóvão Suter",      # caixa mista + com acento
        "CRISTÓVÃO SUTER",      # forma canonica
        "CRISTOVAO SUTER",      # UPPERCASE sem acento
        "  Cristóvão   SUTER ",  # espaço duplo e nas pontas + acento + caixa mista
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_lookup_ignora_caixa_acento_e_espacos(mocker, user_input):
    """Variantes de caixa, acento e espaços resolvem para o mesmo bean (refs #158 follow-up).

    O backend so reconhece o bean opaco serializado; a
    :func:`~juscraper.utils.texto.chave_de_comparacao` dos dois lados traduz
    o input do usuario para o canonical e injeta sempre o mesmo value.
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_CRISTOVAO_VALUE])
    _add_busca_com_relator([_RELATOR_CRISTOVAO_VALUE])

    df = jus.scraper("tjrr").cjsg(
        "dano moral", paginas=1, relator=[user_input],
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_multi_lands_in_body(mocker):
    """Multi-relator: os dois beans saem no body como multi-value (refs #158 follow-up).

    O backend espera ``menuinicial:relatorList=<v1>&menuinicial:relatorList=<v2>``;
    o matcher recebe ``list[str]`` em ``expected`` e compara as
    ocorrencias do campo como conjunto.
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE, _RELATOR_ERICK_VALUE])
    _add_busca_com_relator([_RELATOR_ALMIRO_VALUE, _RELATOR_ERICK_VALUE])

    df = jus.scraper("tjrr").cjsg(
        "dano moral", paginas=1, relator=["ALMIRO PADILHA", "ERICK LINHARES"],
    )
    assert isinstance(df, pd.DataFrame)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_unknown_name_raises_value_error(mocker):
    """``relator`` com nome fora do form GET inicial dispara ``ValueError`` (refs #158).

    A mensagem cita o nome desconhecido e lista os nomes disponiveis —
    o usuario corrige sem precisar inspecionar o HTML manualmente.
    """
    mocker.patch("time.sleep")
    add_get_initial()

    with pytest.raises(ValueError, match="NOME INEXISTENTE"):
        jus.scraper("tjrr").cjsg(
            "dano moral", paginas=1, relator=["NOME INEXISTENTE"],
        )


def test_relator_com_chave_repetida_no_form_levanta_ou_casa_o_nome_exato():
    """Dois nomes do form com a mesma chave não resolvem em silêncio para o último.

    O nome digitado exatamente como no form escolhe o seu; as outras grafias
    levantam ``ValueError`` com os dois candidatos.
    """
    relator_map = {"JOSÉ SILVA": "bean-1", "JOSE  SILVA": "bean-2"}

    assert _resolve_relator_values(["JOSE  SILVA"], relator_map) == ["bean-2"]
    with pytest.raises(ValueError, match="ambiguo"):
        _resolve_relator_values(["jose silva"], relator_map)
