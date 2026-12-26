"""Filter-propagation contract for TJRR cjsg.

TJRR's ``cjsg`` exposes ``orgao_julgador`` (name or code of the form), the date
ranges ``data_julgamento_*`` and ``data_publicacao_*``, ``numero_processo``,
``classe`` and ``relator`` (regimental names of the three relator lists,
resolved via lookup no form GET inicial — refs #158), pela regra de
:class:`~juscraper.common.opcoes.Opcoes`. Nomes desconhecidos levantam
``ValueError`` com os mais parecidos.
"""
from __future__ import annotations

import re

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import corpo_form_enviado, load_sample, urlencoded_body_subset_matcher
from tests.tjrr._helpers import INDEX_URL, add_get_initial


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
    """Public filters (dates + lista orgao) land in the body."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({
        "menuinicial:datainicial_input": "01/01/2024",
        "menuinicial:datafinal_input": "31/03/2024",
        "menuinicial:tipoProcedimento": "JULGAMENTO",
        "menuinicial:tipoOrgaoList": "PRIMEIRA_TURMA_CIVEL",
        "menuinicial:tipoClasseList": "44",
        "menuinicial:numProcesso": "08545823120248230010",
    })

    df = jus.scraper("tjrr").cjsg(
        "dano moral",
        paginas=1,
        orgao_julgador=["PRIMEIRA_TURMA_CIVEL"],
        classe="Apelação Cível",
        numero_processo="0854582-31.2024.8.23.0010",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
    )

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@pytest.mark.parametrize(
    ("digitado", "codigos"),
    [
        (["Primeira Turma Cível"], "PRIMEIRA_TURMA_CIVEL"),
        ("primeira turma civel", "PRIMEIRA_TURMA_CIVEL"),
        ("camara_civel", "CAMARA_CIVEL"),
        (["Vice-Presidência", "CAMARA_CRIMINAL"], ["VICE_PRESIDENCIA", "CAMARA_CRIMINAL"]),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_orgao_julgador_vai_pelo_codigo(mocker, digitado, codigos):
    """O portal ignora o nome sem erro e devolve a busca inteira (#1452): ao corpo vai sempre o código."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({"menuinicial:tipoOrgaoList": codigos})

    jus.scraper("tjrr").cjsg("dano moral", paginas=1, orgao_julgador=digitado)

    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_orgao_julgador_pelo_nome_e_pelo_codigo_sao_a_mesma_retomada(mocker, tmp_path):
    """A pasta guarda o código: a coleta começada com ele continua com o nome, sem pedido, e não é recusada."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({"menuinicial:tipoOrgaoList": "CAMARA_CIVEL"})
    tjrr = jus.scraper("tjrr")

    tjrr.cjsg("dano moral", paginas=1, orgao_julgador="CAMARA_CIVEL", retomada=tmp_path)
    tjrr.cjsg("dano moral", paginas=1, orgao_julgador="Câmara Cível", retomada=tmp_path)

    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_orgao_julgador_fora_do_formulario_levanta_com_as_opcoes(mocker):
    """O órgão que não existe não chega à busca, e a mensagem lista os 12 do formulário."""
    mocker.patch("time.sleep")
    add_get_initial()

    with pytest.raises(ValueError, match=r"'QUINTA_TURMA' não está no formulário \(12 opções\)") as erro:
        jus.scraper("tjrr").cjsg("dano moral", paginas=1, orgao_julgador=["Quinta Turma"])

    assert "As opções: Primeira Turma Cível, " in str(erro.value)
    assert len(responses.calls) == 1  # só o formulário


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
# Turma Recursal (``relatorList2``) e aposentados e ex-convocados (``relatorList3``).
_RELATOR_CESAR_VALUE = (
    "br.jus.tjrr.bpu.domain.model.MagistradoBPU"
    "(matricula:3010221, nomeRegimental:CÉSAR HENRIQUE ALVES)"
)
_RELATOR_AIR_VALUE = (
    "br.jus.tjrr.bpu.domain.model.MagistradoBPU"
    "(matricula:3011455, nomeRegimental:AIR MARIN JÚNIOR)"
)


# ViewState que o servidor devolve ao confirmar a seleção; a busca segue com ele.
[_VIEWSTATE_DO_AJAX] = re.findall(
    r"ViewState:0\"><!\[CDATA\[(.*?)\]\]>", load_sample("tjrr", "cjsg/relator_ajax.xml")
)


def _add_ajax_relator(valores: list[str], body: str | None = None, lista: str = "relatorList") -> None:
    """O AJAX do ``change`` de ``menuinicial:<lista>``, que guarda a seleção no servidor."""
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", "cjsg/relator_ajax.xml") if body is None else body,
        status=200,
        content_type="text/xml; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({
            "javax.faces.source": f"menuinicial:{lista}",
            "javax.faces.partial.execute": f"menuinicial:{lista}",
            "javax.faces.behavior.event": "change",
            f"menuinicial:{lista}": valores,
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
def test_relatores_de_listas_diferentes_marcam_cada_lista_no_seu_ajax(mocker):
    """Cada lista de relatores tem o próprio AJAX; a seleção de uma soma-se à das outras.

    ``ALMIRO PADILHA`` (2º grau) com ``CÉSAR HENRIQUE ALVES`` (Turma Recursal)
    deixou no servidor "ALMIRO PADILHA OU CÉSAR HENRIQUE ALVES" (18/12/2026).
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE])
    _add_ajax_relator([_RELATOR_CESAR_VALUE], lista="relatorList2")
    _add_ajax_relator([_RELATOR_AIR_VALUE], lista="relatorList3")
    _add_post_initial({
        "menuinicial:relatorList": _RELATOR_ALMIRO_VALUE,
        "menuinicial:relatorList2": _RELATOR_CESAR_VALUE,
        "menuinicial:relatorList3": _RELATOR_AIR_VALUE,
        "javax.faces.ViewState": _VIEWSTATE_DO_AJAX,
    })

    jus.scraper("tjrr").cjsg(
        "dano moral", paginas=1, relator=["air marin junior", "César Henrique Alves", "ALMIRO PADILHA"],
    )

    assert len(responses.calls) == 5


@pytest.mark.parametrize(
    ("datas", "procedimento"),
    [
        ({"data_julgamento_inicio": "01/06/2025", "data_julgamento_fim": "30/06/2025"}, "JULGAMENTO"),
        ({"data_publicacao_inicio": "01/06/2025", "data_publicacao_fim": "30/06/2025"}, "PUBLICACAO"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_intervalo_de_datas_vai_com_o_procedimento_da_data(mocker, datas, procedimento):
    """O "Procedimento" diz a que data o intervalo se aplica.

    Com o padrão ("TODOS"), junho de 2025 trazia 58 páginas, contra 73 com
    ``JULGAMENTO`` e 70 com ``PUBLICACAO`` (18/12/2026).
    """
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({
        "menuinicial:datainicial_input": "01/06/2025",
        "menuinicial:datafinal_input": "30/06/2025",
        "menuinicial:tipoProcedimento": procedimento,
    })

    jus.scraper("tjrr").cjsg("", paginas=1, **datas)


@pytest.mark.parametrize(("campo", "procedimento"), [("julgamento", "JULGAMENTO"), ("publicacao", "PUBLICACAO")])
@responses.activate(registry=OrderedRegistry)
def test_so_o_fim_completa_o_inicio_com_a_data_minima_do_portal(mocker, campo, procedimento):
    """Antes, o início ia em 01/01/1990, e o portal devolvia o formulário no lugar da busca."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({
        "menuinicial:datainicial_input": "01/01/2006",
        "menuinicial:datafinal_input": "31/01/2006",
        "menuinicial:tipoProcedimento": procedimento,
    })

    with pytest.warns(UserWarning, match="assumindo '01/01/2006'"):
        jus.scraper("tjrr").cjsg("", paginas=1, **{f"data_{campo}_fim": "31/01/2006"})


@responses.activate(registry=OrderedRegistry)
def test_data_anterior_a_minima_do_portal_levanta_antes_da_rede(mocker):
    mocker.patch("time.sleep")

    with pytest.raises(ValidationError, match="anterior a 01/01/2006"):
        jus.scraper("tjrr").cjsg("", paginas=1, data_julgamento_inicio="30/12/1899", data_julgamento_fim="31/01/2006")

    assert len(responses.calls) == 0


@pytest.mark.parametrize("campo", ["julgamento", "publicacao"])
@responses.activate(registry=OrderedRegistry)
def test_so_o_fim_anterior_a_data_minima_levanta_por_ela(mocker, campo):
    """O fim sozinho antes de 2006 não ganha o início de 01/01/2006, que o deixaria invertido."""
    mocker.patch("time.sleep")

    with pytest.raises(ValidationError, match=rf"data_{campo}_fim \(31/12/2005\) é anterior a 01/01/2006"):
        jus.scraper("tjrr").cjsg("", paginas=1, **{f"data_{campo}_fim": "2005-12-31"})

    assert len(responses.calls) == 0


@responses.activate(registry=OrderedRegistry)
def test_sem_datas_o_procedimento_fica_o_do_formulario(mocker):
    mocker.patch("time.sleep")
    add_get_initial()
    _add_post_initial({
        "menuinicial:datainicial_input": "",
        "menuinicial:datafinal_input": "",
        "menuinicial:tipoProcedimento": "",
        "menuinicial:tipoClasseList": "0",
        "menuinicial:numProcesso": "",
    })

    jus.scraper("tjrr").cjsg("dano moral", paginas=1)


@responses.activate(registry=OrderedRegistry)
def test_classe_desconhecida_levanta_antes_da_busca(mocker):
    mocker.patch("time.sleep")
    add_get_initial()

    with pytest.raises(ValueError, match="TJRR cjsg: classe 'Apelação Cívil' não está no formulário"):
        jus.scraper("tjrr").cjsg("dano moral", paginas=1, classe="Apelação Cívil")

    assert len(responses.calls) == 1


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
    :func:`~juscraper.common.texto.chave_de_comparacao` dos dois lados traduz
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

    A mensagem cita o nome desconhecido e os mais parecidos do formulário —
    o usuario corrige sem precisar inspecionar o HTML manualmente.
    """
    mocker.patch("time.sleep")
    add_get_initial()

    with pytest.raises(ValueError, match="relator 'ALMIRO PADILA' não está no formulário") as erro:
        jus.scraper("tjrr").cjsg(
            "dano moral", paginas=1, relator=["ALMIRO PADILA"],
        )
    assert "'ALMIRO PADILHA'" in str(erro.value)
    assert len(responses.calls) == 1


@responses.activate(registry=OrderedRegistry)
def test_cjsg_relator_aceita_um_nome_solto(mocker):
    """``relator="ALMIRO PADILHA"`` filtra como ``["ALMIRO PADILHA"]``; antes, o schema recusava o texto."""
    mocker.patch("time.sleep")
    add_get_initial()
    _add_ajax_relator([_RELATOR_ALMIRO_VALUE])
    _add_busca_com_relator([_RELATOR_ALMIRO_VALUE])

    df = jus.scraper("tjrr").cjsg("dano moral", paginas=1, relator="ALMIRO PADILHA")

    assert isinstance(df, pd.DataFrame)
    assert len(responses.calls) == 3
