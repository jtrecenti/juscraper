"""Filter-propagation contract for TJPE cjsg.

TJPE e JSF/RichFaces: filtros viajam como campos form-urlencoded no corpo do
``POST consulta.xhtml``. O scraper carrega o ``ViewState`` do GET inicial, entao
a suite usa ``OrderedRegistry`` (mesmo padrao do
:mod:`tests.tjpe.test_cjsg_contract`) e cada teste registra GET + POST em ordem.

Os testes passam ``meio_tramitacao``, para uma busca só, salvo o da data de
julgamento, que faz as duas e usa a amostra dessa busca. Cada teste
responde o POST com ``no_results.html`` ("Nenhum documento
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
from responses.matchers import urlencoded_params_matcher
from responses.registries import OrderedRegistry

import juscraper as jus
from tests._helpers import (
    ALIASES_REMOVIDOS,
    assert_unknown_kwarg_raises,
    corpo_form_enviado,
    load_sample,
    urlencoded_body_subset_matcher,
)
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


def _add_post_consulta(sample: str = "cjsg/no_results.html", *, match=None) -> None:
    responses.add(
        responses.POST,
        CONSULTA_URL,
        body=load_sample("tjpe", sample),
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
    _add_post_consulta(match=[urlencoded_body_subset_matcher(expected)])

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


#: Corpo do POST que o navegador mandou ao clicar em "Pesquisar" (Chrome,
#: 01/12/2026): "dano", 15/01/2025 nas duas datas do calendário e só
#: "Acórdãos" marcado. ViewState e id do botão trocados pelos da
#: ``step_01_consulta.html``. O portal trouxe 27 acórdãos, os mesmos do raspador.
CORPO_DO_NAVEGADOR = {
    FORM: FORM,
    f"{FORM}:inputBuscaSimples": "dano",
    f"{FORM}:checkAtivarExplicacoes": "on",
    "tipo_processo": "NPU",
    f"{FORM}:j_id46": "",
    f"{FORM}:j_id48": "",
    f"{FORM}:numeroAntigoDigito": "",
    f"{FORM}:numeroAntigoBarramento": "",
    f"{FORM}:j_id59InputDate": "15/01/2025",
    f"{FORM}:j_id59InputCurrentDate": "01/2025",
    f"{FORM}:periodoFimInputDate": "15/01/2025",
    f"{FORM}:periodoFimInputCurrentDate": "01/2025",
    f"{FORM}:selectRelator": "",
    f"{FORM}:selectClasseCNJ": "",
    f"{FORM}:selectAssuntoCNJ": "",
    f"{FORM}:selectMeioTramitacao": "",
    f"{FORM}:tipoAcordao": "on",
    "javax.faces.ViewState": "j_id1",
    f"{FORM}:j_id101": f"{FORM}:j_id101",
}


@responses.activate(registry=OrderedRegistry)
def test_cjsg_data_de_julgamento_vai_como_no_navegador(mocker):
    """A busca com data manda o corpo do navegador, salvo três campos.

    O raspador não manda a caixa "ativar explicações" (só muda a tela), manda
    o mês do calendário congelado (com ele, a busca trouxe os mesmos 27
    acórdãos, 01/12/2026) e, no lugar do meio vazio ("Ambos"), faz a busca com
    ``"FISICO"`` e depois com ``"ELETRONICO"``. A primeira responde "Nenhum
    documento encontrado", sem aviso, porque a segunda traz a amostra dessa
    busca, conferida antes de gravada; cada linha sai com a data pedida.
    """
    mocker.patch("time.sleep")
    esperado = {
        **CORPO_DO_NAVEGADOR,
        f"{FORM}:j_id59InputCurrentDate": "04/2026",
        f"{FORM}:periodoFimInputCurrentDate": "04/2026",
    }
    del esperado[f"{FORM}:checkAtivarExplicacoes"]
    _add_get_consulta()
    _add_post_consulta(
        match=[urlencoded_params_matcher({**esperado, f"{FORM}:selectMeioTramitacao": "FISICO"}, allow_blank=True)]
    )
    _add_get_consulta()
    _add_post_consulta(
        "cjsg/data_julgamento_resultado.html",
        match=[
            urlencoded_params_matcher({**esperado, f"{FORM}:selectMeioTramitacao": "ELETRONICO"}, allow_blank=True)
        ],
    )

    df = jus.scraper("tjpe").cjsg(
        "dano", paginas=1, data_julgamento_inicio="15/01/2025", data_julgamento_fim="15/01/2025"
    )

    assert len(df) == 5
    assert set(df["data_julgamento"]) == {date(2025, 1, 15)}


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
    _add_post_consulta(match=[urlencoded_body_subset_matcher(expected)])

    resultado = getattr(jus.scraper("tjpe"), metodo)(
        "dano moral",
        paginas=1,
        data_julgamento_inicio=date(2024, 1, 1),
        data_julgamento_fim=datetime(2024, 3, 31, 15, 30, tzinfo=timezone.utc),
        meio_tramitacao="FISICO",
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
    _add_post_consulta(match=[assert_only_monocratica])

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="monocraticas", meio_tramitacao="FISICO")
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
    _add_post_consulta(match=[urlencoded_body_subset_matcher(expected)])

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")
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


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
def test_aliases_removidos_levantam_typeerror(metodo):
    """Os aliases que saíram na 0.7.0 chegam ao schema e levantam ``TypeError``, em vez de serem ignorados."""
    assert_unknown_kwarg_raises(
        getattr(jus.scraper("tjpe"), metodo),
        [*ALIASES_REMOVIDOS, "classe_cnj", "assunto_cnj"],
        "dano moral",
        paginas=1,
        rotulo=f"TJPEScraper.{metodo}()",
    )
