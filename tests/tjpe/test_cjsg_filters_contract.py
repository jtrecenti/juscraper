"""Filter-propagation contract for TJPE cjsg.

TJPE e JSF/RichFaces: filtros viajam como campos form-urlencoded no corpo do
``POST consulta.xhtml``. O scraper carrega o ``ViewState`` do GET inicial, entao
a suite usa ``OrderedRegistry`` (mesmo padrao do
:mod:`tests.tjpe.test_cjsg_contract`) e cada teste registra GET + POST em ordem.

Cada teste responde o POST com ``no_results.html`` ("Nenhum documento
encontrado"). O scraper reconhece a pagina por :func:`is_sem_resultados_page`
e retorna lista vazia, com ``UserWarning``, antes de qualquer AJAX de
paginacao — duas chamadas HTTP bastam para fechar o contrato dos campos do
form, sem precisar fixar pagina seguinte. O aviso de busca vazia e
verificado em ``test_cjsg_contract.py``; aqui ele e ignorado.

Wiring de :class:`InputCJSGTJPE` (etapa 2 da #197) ligou o pydantic ao
``cjsg_download`` — kwargs desconhecidos viram ``TypeError``, verificado
em :func:`test_cjsg_unknown_kwarg_raises`.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_enviado, load_sample, urlencoded_body_subset_matcher
from tests.tjpe.test_cjsg_contract import CONSULTA_URL

FORM = "formPesquisaJurisprudencia"


pytestmark = pytest.mark.filterwarnings("ignore:TJPE cjsg.*Nenhum documento encontrado:UserWarning")


def _add_get_consulta() -> None:
    responses.add(
        responses.GET,
        CONSULTA_URL,
        body=load_sample("tjpe", "cjsg/step_01_consulta.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def _add_post_no_results(*, match=None) -> None:
    responses.add(
        responses.POST,
        CONSULTA_URL,
        body=load_sample("tjpe", "cjsg/no_results.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=match or [],
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Todos os filtros publicos chegam ao corpo do POST consulta.xhtml."""
    mocker.patch("time.sleep")
    expected = {
        f"{FORM}:inputBuscaSimples": "dano moral",
        f"{FORM}:j_id59InputDate": "01/01/2024",
        f"{FORM}:periodoFimInputDate": "31/03/2024",
        f"{FORM}:selectRelator": "REL-123",
        f"{FORM}:selectClasseCNJ": "100",
        f"{FORM}:selectAssuntoCNJ": "200",
        f"{FORM}:selectMeioTramitacao": "ELETRONICO",
        f"{FORM}:tipoAcordao": "on",
    }
    _add_get_consulta()
    _add_post_no_results(match=[urlencoded_body_subset_matcher(expected)])

    df = jus.scraper("tjpe").cjsg(
        "dano moral",
        paginas=1,
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        relator="REL-123",
        classe="100",
        assunto="200",
        meio_tramitacao="ELETRONICO",
        tipo_decisao="acordaos",
    )
    assert isinstance(df, pd.DataFrame)
    assert df.empty


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate(registry=OrderedRegistry)
def test_cjsg_date_e_datetime_geram_o_mesmo_body_que_a_string(mocker, metodo):
    """``date`` e ``datetime`` chegam ao formulario como a string ``DD/MM/AAAA`` equivalente."""
    mocker.patch("time.sleep")
    expected = {
        f"{FORM}:j_id59InputDate": "01/01/2024",
        f"{FORM}:periodoFimInputDate": "31/03/2024",
    }
    _add_get_consulta()
    _add_post_no_results(match=[urlencoded_body_subset_matcher(expected)])

    resultado = getattr(jus.scraper("tjpe"), metodo)(
        "dano moral",
        paginas=1,
        data_julgamento_inicio=date(2024, 1, 1),
        data_julgamento_fim=datetime(2024, 3, 31, 15, 30, tzinfo=timezone.utc),
    )
    assert len(resultado) == 0


@responses.activate(registry=OrderedRegistry)
def test_cjsg_tipo_decisao_monocraticas_marks_only_monocratica_checkbox(mocker):
    """``tipo_decisao='monocraticas'`` ativa so o checkbox tipoDecisaoMonocratica."""
    mocker.patch("time.sleep")

    monocratica = f"{FORM}:tipoDecisaoMonocratica"
    acordao = f"{FORM}:tipoAcordao"
    todos = f"{FORM}:tipoTodos"

    def assert_only_monocratica(request):
        parsed = corpo_form_enviado(request)
        if parsed.get(monocratica) != "on":
            return False, "tipoDecisaoMonocratica ausente"
        if acordao in parsed:
            return False, "tipoAcordao nao deveria estar presente"
        if todos in parsed:
            return False, "tipoTodos nao deveria estar presente"
        return True, ""

    _add_get_consulta()
    _add_post_no_results(match=[assert_only_monocratica])

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="monocraticas")
    assert df.empty


@responses.activate(registry=OrderedRegistry)
def test_cjsg_tipo_decisao_todos_marks_all_three_checkboxes(mocker):
    """``tipo_decisao='todos'`` ativa tipoAcordao + tipoDecisaoMonocratica + tipoTodos."""
    mocker.patch("time.sleep")
    expected = {
        f"{FORM}:tipoAcordao": "on",
        f"{FORM}:tipoDecisaoMonocratica": "on",
        f"{FORM}:tipoTodos": "on",
    }
    _add_get_consulta()
    _add_post_no_results(match=[urlencoded_body_subset_matcher(expected)])

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos")
    assert df.empty


def test_cjsg_unknown_kwarg_raises():
    """Kwargs nao declarados em :class:`InputCJSGTJPE` levantam ``TypeError``
    com o nome do campo, em vez de serem silenciosamente descartados pelo
    ``**kwargs`` (refs #93, #197).
    """
    assert_unknown_kwarg_raises(
        jus.scraper("tjpe").cjsg,
        "kwarg_inventado",
        "dano moral",
        paginas=1,
    )


#: Aliases deprecados que saíram na 0.6.0: os filtros renomeados na 0.3.0, os
#: de ``pesquisa`` e os de datas.
_ALIASES_REMOVIDOS = (
    "classe_cnj", "assunto_cnj", "query", "termo", "data_inicio", "data_fim",
    "data_julgamento_de", "data_julgamento_ate", "data_publicacao_de", "data_publicacao_ate",
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("nome_antigo", _ALIASES_REMOVIDOS)
def test_aliases_removidos_levantam_typeerror(metodo, nome_antigo):
    """O alias que saiu na 0.6.0 chega ao schema e levanta ``TypeError``, em vez de ser ignorado."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpe"), metodo),
        nome_antigo,
        "dano moral",
        paginas=1,
        rotulo=f"TJPEScraper.{metodo}()",
    )
