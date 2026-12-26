"""Filter-propagation contract for TRF3 ``cjsg``.

Every public filter must reach the POST body of ``Home/ResultadoTotais``. The
expected bodies below are literal dicts, not calls to ``build_cjsg_payload``,
so a regression in the builder itself also fails here. Field shapes follow
the portal's own form: the ``hdn*`` fields carry the filter text
(``((NOME)).rel.``, ``(CLASSE).dclas.``, ``(ORGAO).org.``) and the dropdown IDs
stay ``"0"``, because the server ignores them. The órgão goes as the pair
the browser sends for the chosen dropdown option: its label in ``hdnOrgao``
and its indexed name (``data-val-jef``) in ``hdnOrgaoJef``, which the server
ORs together. The dropdown comes from the tab sample served on the opening
GET.
"""
from __future__ import annotations

import logging
import re
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from juscraper.schemas.mixins import MENSAGEM_UMA_DATA_SO
from tests._helpers import assert_unknown_kwarg_raises, params_enviados, trocar, url_enviada
from tests.trf3._cjsg_contract import filtros_da_base
from tests.trf3._cjsg_mock import TAMANHO_DOS_SAMPLES, add_page, add_search, sample
from tests.trf3._cjsg_mock import corpo_busca as _body

#: Bases cujo formulário não tem os filtros só de acórdãos.
BASES_SEM_ACORDAOS = ["turmas_recursais", "monocraticas", "monocraticas_turmas_recursais"]


@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_post_body(mocker):
    """All filters of the acórdãos base at once, each in its form field."""
    mocker.patch("time.sleep")
    add_search(
        _body(
            txtPesquisaLivre="medicamento",
            opcaoQtdePagina="50",
            numero="5007975-05.2023.4.03.6000",
            data_inicial="01/01/2026",
            data_final="30/06/2026",
            data_tipo="1",
            ementa="fornecimento",
            indexacao="SAÚDE",
            hdnMagistrado="((NERY JUNIOR)).rel.",
            hdnClasse="(ApCiv - APELAÇÃO CÍVEL).dclas.",
            hdnOrgao="(3ª Turma).org.",
            hdnOrgaoJef="(TERCEIRA TURMA).org.",
            numclasse="1708075",
            tema="1",
            legislacao="LEI-8080",
        ),
        "no_results.html",
    )

    df = jus.scraper("trf3").cjsg(
        "medicamento",
        paginas=1,
        base="acordaos",
        numero_processo="5007975-05.2023.4.03.6000",
        relator="NERY JUNIOR",
        classe="ApCiv - APELAÇÃO CÍVEL",
        orgao_julgador="3ª Turma",
        ementa="fornecimento",
        indexacao="SAÚDE",
        numero_classe="1708075",
        sistema_interamericano=1,
        legislacao="LEI-8080",
        data_julgamento_inicio="2026-01-01",
        data_julgamento_fim="2026-06-30",
        tamanho_pagina=50,
    )

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize(
    ("filtro", "valor", "campo"),
    [
        ("numero_classe", " 1708075 ", {"numclasse": "1708075"}),
        ("sistema_interamericano", 2, {"tema": "2"}),
        ("legislacao", "LEI PELÉ FED LEI 9615 1998", {"legislacao": "LEI PELÉ FED LEI 9615 1998"}),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_filtros_so_de_acordaos_sozinhos_sao_criterio(mocker, filtro, valor, campo):
    """Each of these fields alone is a search criterion, as in the form.

    Measured on the portal on 2026-11-15, with no free text: ``numclasse``
    1708075 finds 2 documents, ``tema`` 2 finds 24 and ``legislacao`` with the
    text the form's legislation panel writes finds 4. Only ``legislacao`` is
    read: ``hdnLegislacao`` changes nothing, and the old ``(...).ref.`` mold in
    the free text finds 0, so neither is sent.
    """
    mocker.patch("time.sleep")
    add_search(_body(**campo), "no_results.html")

    jus.scraper("trf3").cjsg(paginas=1, **{filtro: valor}, tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False)


@pytest.mark.parametrize(
    ("filtro", "valor"),
    [("numero_classe", "1708075"), ("sistema_interamericano", 1), ("legislacao", "LEI-8080")],
)
@pytest.mark.parametrize("base", BASES_SEM_ACORDAOS)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_filtros_so_de_acordaos_recusados_nas_outras_bases(filtro, valor, base):
    """Only the acórdãos form has these fields; elsewhere the portal fails or drops them.

    Measured on 2026-11-15 with "medicamento": in the Turmas Recursais,
    ``numclasse`` and ``tema`` answer "Pesquisa Incorreta" and ``legislacao``
    turns 7,921 documents into 0; in the monocráticas all three answer
    "Pesquisa Incorreta".
    """
    with pytest.raises(ValueError, match=filtro):
        jus.scraper("trf3").cjsg("medicamento", paginas=1, **filtros_da_base(base), **{filtro: valor})

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("nome", "tema"),
    [
        ("Gomes Lund", "2"),
        ("  gomes   LUND ", "2"),
        ("CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL", "3"),
        ("Xucuru", "6"),
        ("favela nova brasilia", "4"),
        ("  FAVELA   Nova Brasília ", "4"),
        # The misspelled option 10 reads "LA CATUNTA", so "Cantuta" is unique.
        ("Cantuta", "12"),
        # Typographic quotes and dashes of the labels match the typed ones.
        ('Gomes Lund e outros ("Guerrilha do Araguaia")', "2"),
        ("casos brasileiros - providencias cautelares", "8"),
        # A digits-only string is the option ID, not a piece of the name.
        ("13", "13"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_sistema_interamericano_por_nome_vira_id_da_opcao(mocker, nome, tema):
    """A piece of the case name selects one option of the tab's ``select#tema``; its ID goes in ``tema``.

    Matching ignores accents, case and spacing (the portal labels read
    ``CORTE  IDH`` and ``BRASÍLIA``). A full label wins even when it is part
    of another one.
    """
    mocker.patch("time.sleep")
    add_search(_body(tema=tema), "no_results.html")

    jus.scraper("trf3").cjsg(
        paginas=1, sistema_interamericano=nome, tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False
    )


_OPCAO_HERZOG = '<option value="3" >CORTE  IDH - CASO HERZOG E OUTROS VS. BRASIL </option>'
_OPCAO_QUE_CONTEM_HERZOG = (
    '<option value="99" >CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL - SUPERVISÃO DE CUMPRIMENTO</option>'
)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_sistema_interamericano_nome_completo_contido_em_outra_opcao(mocker):
    """``"CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL"`` vai como ``tema=3``, sem erro de ambiguidade.

    O dropdown capturado não tem um caso cujo nome contenha o de outro; o teste
    acrescenta ao formulário real da aba de acórdãos uma opção que contém o
    nome inteiro do caso Herzog (ID 3), como seria uma supervisão de
    cumprimento do mesmo caso.
    """
    mocker.patch("time.sleep")
    formulario = sample("index_acordaos.html").decode("utf-8")
    formulario = trocar(formulario, _OPCAO_HERZOG, _OPCAO_HERZOG + _OPCAO_QUE_CONTEM_HERZOG)
    add_search(_body(tema="3"), "no_results.html", aba=formulario.encode("utf-8"))

    df = jus.scraper("trf3").cjsg(
        paginas=1, sistema_interamericano="CORTE IDH - CASO HERZOG E OUTROS VS. BRASIL",
        tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False,
    )

    assert df.empty
    assert len(responses.calls) == 3


@pytest.mark.parametrize(
    ("nome", "mensagem", "candidatas"),
    [
        (
            "Peru",
            "casa com mais de uma opção",
            ["'10: CORTE IDH  - CASO LA CATUNTA VS PERU'", "'13: CORTE IDH - CASO BARRIOS ALTOS VS. PERU'", "o valor"],
        ),
        (
            "Cantuta vs Peru",
            "não está no dropdown",
            ["'12: CORTE IDH - CASO LA CANTUTA VS. PERU'", "Passe o ID", "3: 'CORTE  IDH - CASO HERZOG"],
        ),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_sistema_interamericano_nome_sem_opcao_unica_levanta_sem_buscar(mocker, nome, mensagem, candidatas):
    """A name in no option (with the closest ones), or in several (with them), raises before the POST."""
    mocker.patch("time.sleep")
    add_search(_body(), "no_results.html")

    with pytest.raises(ValueError, match=mensagem) as exc_info:
        jus.scraper("trf3").cjsg(paginas=1, sistema_interamericano=nome, turmas_recursais=False)

    for candidata in candidatas:
        assert candidata in str(exc_info.value)
    assert len(responses.calls) == 1


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate(registry=OrderedRegistry)
def test_cjsg_sistema_interamericano_sem_letra_nem_numero_levanta_sem_rede(metodo):
    """O trecho vazio em ASCII estaria em toda opção: o schema o recusa antes de qualquer requisição."""
    with pytest.raises(ValidationError, match="não tem letra nem número"):
        getattr(jus.scraper("trf3"), metodo)(paginas=1, sistema_interamericano="☃")

    assert len(responses.calls) == 0


@responses.activate(registry=OrderedRegistry)
def test_cjsg_sistema_interamericano_nome_sem_dropdown_levanta(mocker):
    """A tab without ``select#tema`` (changed layout) cannot resolve the name; the error says to pass the ID."""
    mocker.patch("time.sleep")
    add_search(_body(), "no_results.html", aba="no_results.html")

    with pytest.raises(RuntimeError, match="Passe o ID"):
        jus.scraper("trf3").cjsg(paginas=1, sistema_interamericano="Gomes Lund", turmas_recursais=False)

    assert len(responses.calls) == 1


@responses.activate(registry=OrderedRegistry)
def test_cjsg_data_publicacao_usa_data_tipo_zero(mocker):
    """``data_publicacao_*`` fills the same date pair with ``data_tipo=0``."""
    mocker.patch("time.sleep")
    add_search(
        _body(txtPesquisaLivre="medicamento", data_inicial="01/01/2026", data_final="30/06/2026", data_tipo="0"),
        "no_results.html",
    )

    jus.scraper("trf3").cjsg(
        "medicamento", paginas=1,
        data_publicacao_inicio="01/01/2026", data_publicacao_fim="30/06/2026",
        tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False,
    )


@pytest.mark.parametrize(
    ("base", "indice", "caixas"),
    [
        ("turmas_recursais", 1, {}),
        ("monocraticas", 2, {"in_juizado_trf3": "on"}),
        ("monocraticas_turmas_recursais", 2, {"in_juizado_recursal": "on"}),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_base_escolhe_aba_e_caixas(mocker, base, indice, caixas):
    """The base opens ``home/index/{n}``; monocráticas add exactly one origin box."""
    mocker.patch("time.sleep")
    body = _body(txtPesquisaLivre="medicamento", hdnMagistrado="((FULANO)).rel.", **caixas)
    add_search(body, "no_results.html", base=base)

    jus.scraper("trf3").cjsg(
        "medicamento", paginas=1, relator="FULANO", tamanho_pagina=TAMANHO_DOS_SAMPLES, **filtros_da_base(base)
    )

    assert url_enviada(responses.calls[0].request).endswith(f"/jurisprudencia/home/index/{indice}")


def test_cjsg_datas_de_julgamento_e_publicacao_juntas_levanta():
    with pytest.raises(ValueError, match=re.escape(MENSAGEM_UMA_DATA_SO)):
        jus.scraper("trf3").cjsg(
            "medicamento",
            data_julgamento_inicio="2026-01-01", data_julgamento_fim="2026-06-30",
            data_publicacao_inicio="2026-01-01", data_publicacao_fim="2026-06-30",
        )


@pytest.mark.parametrize("filtro", ["orgao_julgador", "ementa", "indexacao"])
@pytest.mark.parametrize("base", ["monocraticas", "monocraticas_turmas_recursais"])
def test_cjsg_monocraticas_recusam_filtros_sem_campo(filtro, base):
    filtros: dict[str, Any] = {filtro: "x"}
    with pytest.raises(ValueError, match=filtro):
        jus.scraper("trf3").cjsg("medicamento", **filtros_da_base(base), **filtros)


@pytest.mark.parametrize(
    ("filtro", "valor"),
    [
        ("orgao_julgador", "   "),
        ("relator", "  "),
        ("classe", " \t "),
        ("numero_processo", "   "),
        ("ementa", "   "),
        ("indexacao", "   "),
        ("numero_classe", "   "),
        ("legislacao", "   "),
        ("sistema_interamericano", "   "),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_filtro_so_com_espacos_nao_conta_como_criterio(filtro, valor):
    """Whitespace is not a criterion: without it the portal gets a search with none."""
    with pytest.raises(ValueError, match="informe ao menos um de: pesquisa"):
        jus.scraper("trf3").cjsg(paginas=1, **{filtro: valor})

    assert len(responses.calls) == 0


@pytest.mark.parametrize("filtro", ["orgao_julgador", "ementa", "indexacao"])
@pytest.mark.parametrize("base", ["monocraticas", "monocraticas_turmas_recursais"])
def test_cjsg_monocraticas_nao_recusam_filtro_so_com_espacos(filtro, base):
    """A whitespace-only filter counts as absent, so the monocráticas do not refuse it."""
    InputCJSGTRF3.model_validate({"pesquisa": "medicamento", **filtros_da_base(base), filtro: "   "})


@pytest.mark.parametrize("filtro", ["numero_classe", "legislacao"])
@pytest.mark.parametrize("base", BASES_SEM_ACORDAOS)
def test_cjsg_outras_bases_nao_recusam_filtro_de_acordaos_so_com_espacos(filtro, base):
    """A whitespace-only acórdãos filter counts as absent, so the other bases do not refuse it."""
    InputCJSGTRF3.model_validate({"pesquisa": "medicamento", **filtros_da_base(base), filtro: "   "})


@pytest.mark.parametrize("valor", [0, -3, True])
def test_cjsg_sistema_interamericano_nao_positivo_levanta_validation_error(valor):
    """Dropdown IDs start at 1; the portal answers 0 documents to any other ID, without error.

    ``True`` is refused too, instead of being coerced to case 1.
    """
    with pytest.raises(ValidationError, match="sistema_interamericano"):
        jus.scraper("trf3").cjsg("medicamento", sistema_interamericano=valor)


def test_cjsg_base_invalida_levanta_validation_error():
    with pytest.raises(ValidationError, match="base"):
        jus.scraper("trf3").cjsg("medicamento", base="sumulas")


def test_cjsg_tamanho_pagina_invalido_levanta_validation_error():
    with pytest.raises(ValidationError, match="tamanho_pagina"):
        jus.scraper("trf3").cjsg("medicamento", tamanho_pagina=20)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_alias_de_pesquisa_sem_pesquisa_levanta_typeerror(metodo):
    """Sem ``pesquisa`` (opcional no TRF3), ``query``/``termo`` não viram o termo da busca: levantam ``TypeError``."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("trf3"), metodo),
        ["query", "termo"],
        valor="medicamento",
        paginas=1,
        rotulo=f"TRF3Scraper.{metodo}()",
    )
    assert not responses.calls


@pytest.mark.parametrize(
    ("base", "orgao", "rotulo", "nome_indexado"),
    [
        ("acordaos", "3ª Turma", "3ª Turma", "TERCEIRA TURMA"),
        ("acordaos", "TERCEIRA TURMA", "3ª Turma", "TERCEIRA TURMA"),
        ("acordaos", "  terceira   turma ", "3ª Turma", "TERCEIRA TURMA"),
        ("acordaos", "QUINTA TURMA", "5ª Turma", "QUINTA TURMA"),
        ("acordaos", "QUINTA TURMA - 1A. SEÇÃO", "5ª Turma", "QUINTA TURMA - 1A"),
        ("acordaos", "QUINTA TURMA - 1a.  seção", "5ª Turma", "QUINTA TURMA - 1A"),
        ("acordaos", "QUINTA TURMA - 1ª. SEÇÃO", "5ª Turma", "QUINTA TURMA - 1A"),
        ("acordaos", "QUINTA TURMA - 1A", "5ª Turma", "QUINTA TURMA - 1A"),
        ("acordaos", "TURMA SUPLEMENTAR DA PRIMEIRA SEÇÃO", "TURMA SUPLEMENTAR DA PRIMEIRA SEÇÃO",
         "TURMA SUPLEMENTAR DA PRIMEIRA SEÇÃO"),
        ("turmas_recursais", "11ª Turma Recursal da Seção Judiciária de São Paulo",
         "11ª Turma Recursal da Seção Judiciária de São Paulo", "11ª TURMA RECURSAL DE SÃO PAULO"),
        ("turmas_recursais", "11ª turma recursal de são paulo",
         "11ª Turma Recursal da Seção Judiciária de São Paulo", "11ª TURMA RECURSAL DE SÃO PAULO"),
        # Accents, "ª" typed as "a", double spaces and mixed case reach the same key.
        ("acordaos", "  turma suplementar da primeira  SECAO ", "TURMA SUPLEMENTAR DA PRIMEIRA SEÇÃO",
         "TURMA SUPLEMENTAR DA PRIMEIRA SEÇÃO"),
        ("turmas_recursais", "11a  Turma Recursal de SAO PAULO",
         "11ª Turma Recursal da Seção Judiciária de São Paulo", "11ª TURMA RECURSAL DE SÃO PAULO"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_orgao_manda_o_par_da_opcao_do_dropdown(mocker, base, orgao, rotulo, nome_indexado):
    """Label or indexed name selects one dropdown option; both fields come from it.

    Matching ignores accents, case and spacing and applies the form's ``1a. seção`` ->
    ``1A`` rewrite on both sides, so the column value of old acórdãos
    (``QUINTA TURMA - 1A. SEÇÃO``) and the indexed form (``QUINTA TURMA - 1A``)
    select the option whose ``data-val-jef`` is ``QUINTA TURMA - 1a. SEÇÃO``.
    Measured on the portal with "medicamento": the pair finds 576 documents
    for ``QUINTA TURMA``, the label alone 443, the indexed name alone 133.
    """
    mocker.patch("time.sleep")
    add_search(
        _body(txtPesquisaLivre="medicamento", hdnOrgao=f"({rotulo}).org.", hdnOrgaoJef=f"({nome_indexado}).org."),
        "no_results.html",
        base=base,
    )

    jus.scraper("trf3").cjsg(
        "medicamento",
        paginas=1,
        base=filtros_da_base(base)["base"],
        orgao_julgador=orgao,
        tamanho_pagina=TAMANHO_DOS_SAMPLES,
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_orgao_rotulo_ambiguo_levanta_sem_buscar(mocker):
    """``5ª Turma`` labels two options; the error lists the indexed names to pick from."""
    mocker.patch("time.sleep")
    add_search(_body(txtPesquisaLivre="medicamento"), "no_results.html")

    with pytest.raises(ValueError, match="casa com mais de uma opção") as exc_info:
        jus.scraper("trf3").cjsg("medicamento", paginas=1, orgao_julgador="5ª Turma")

    mensagem = str(exc_info.value)
    assert "'QUINTA TURMA'" in mensagem
    assert "'QUINTA TURMA - 1a. SEÇÃO'" in mensagem
    assert len(responses.calls) == 1


@responses.activate(registry=OrderedRegistry)
def test_cjsg_orgao_sem_opcao_vai_como_esta_e_avisa(mocker, caplog):
    """Text that matches no option keeps going in both fields, with an info log."""
    mocker.patch("time.sleep")
    esperado = "(TURMA QUE NAO EXISTE).org."
    add_search(_body(txtPesquisaLivre="medicamento", hdnOrgao=esperado, hdnOrgaoJef=esperado), "no_results.html")

    with caplog.at_level("INFO", logger="juscraper.trf3.cjsg"):
        jus.scraper("trf3").cjsg(
            "medicamento", paginas=1, orgao_julgador="TURMA QUE NAO EXISTE", tamanho_pagina=TAMANHO_DOS_SAMPLES
        )

    avisos = [r for r in caplog.records if "não corresponde a nenhuma opção do formulário" in r.getMessage()]
    assert [r.levelname for r in avisos] == ["INFO"]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


@responses.activate(registry=OrderedRegistry)
def test_cjsg_orgao_aba_sem_dropdown_avisa_em_warning(mocker, caplog):
    """A tab without ``select#orgao`` (changed layout) is not text that matches nothing.

    The text still goes in both fields and the search runs, but without the
    form's label/indexed-name pair it finds fewer documents than the site, and
    the ambiguous ``5ª Turma`` no longer raises. That warrants a WARNING, not
    the INFO of the no-match case.
    """
    mocker.patch("time.sleep")
    esperado = "(5ª Turma).org."
    add_search(
        _body(txtPesquisaLivre="medicamento", hdnOrgao=esperado, hdnOrgaoJef=esperado),
        "no_results.html",
        aba="no_results.html",
    )

    with caplog.at_level("INFO", logger="juscraper.trf3.cjsg"):
        jus.scraper("trf3").cjsg(
            "medicamento", paginas=1, orgao_julgador="5ª Turma", tamanho_pagina=TAMANHO_DOS_SAMPLES
        )

    avisos = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(avisos) == 1
    assert avisos[0].levelname == "WARNING"
    assert "não trouxe o dropdown de órgão" in avisos[0].getMessage()
    assert "pode trazer menos resultados que o site" in avisos[0].getMessage()
    assert "não corresponde a nenhuma opção" not in caplog.text


@pytest.mark.parametrize(
    ("datas", "data_tipo"),
    [
        ({"data_julgamento_inicio": "2026-01-01", "data_julgamento_fim": "2026-06-30"}, "1"),
        ({"data_publicacao_inicio": "2026-01-01", "data_publicacao_fim": "2026-06-30"}, "0"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_so_datas_sem_pesquisa_e_criterio_valido(mocker, datas, data_tipo):
    """A date range alone is a search criterion, as in the portal's form."""
    mocker.patch("time.sleep")
    add_search(_body(data_inicial="01/01/2026", data_final="30/06/2026", data_tipo=data_tipo), "no_results.html")

    df = jus.scraper("trf3").cjsg(
        paginas=1, **datas, tamanho_pagina=TAMANHO_DOS_SAMPLES, turmas_recursais=False
    )

    assert df.empty
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_cjsg_tamanho_pagina_chega_ao_payload_e_a_conta_de_paginas(mocker):
    """``tamanho_pagina=50`` with 591 hits is 12 pages: 11 GETs after the POST.

    The total (591) comes from the sample; with 10 per page the client would
    ask for 60 pages, so a client that forwards the default instead of the
    chosen size requests ``np=13`` and finds no mock.
    """
    mocker.patch("time.sleep")
    add_search(
        _body(txtPesquisaLivre="medicamento", opcaoQtdePagina="50"), "results_normal_page_01.html", documentos=50
    )
    for pagina in range(2, 13):
        add_page(pagina, "results_normal_page_02.html", distinta=True)

    brutos = jus.scraper("trf3").cjsg_download(
        "medicamento", tamanho_pagina=50, paginas=None, turmas_recursais=False
    )

    assert len(brutos) == 12
    pedidas = [
        params_enviados(c.request).get("np") for c in responses.calls if "ListaResumida/2" in url_enviada(c.request)
    ]
    assert pedidas == [str(n) for n in range(2, 13)]
