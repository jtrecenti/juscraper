"""Contrato do teto de 1000 documentos do cjsg do TJPE e da divisão por data de julgamento.

O portal entrega no máximo 1000 documentos por busca, somados acórdãos e
monocráticas, e só depois separa os tipos (sondagem de 01/12/2026: os anos de
"dano moral" somam 16.691 acórdãos, contra 988 na busca sem data). A contagem
de um tipo só não mostra o corte; a escolha com os dois tipos marcados soma
exatamente 1000. Com ``paginas=None`` e ``auto_chunk`` (padrão), a busca que
chega ao teto é partida ao meio por data de julgamento até cada janela caber.

Amostras gravadas por ``tests/fixtures/capture/tjpe.py``: ``escolha_teto.html``
(1.000 acórdãos eletrônicos de "dano moral" em 2025, nenhuma monocrática) e,
de 13/01/2010 nos físicos, ``escolha_janela.html`` (4 acórdãos e 1
monocrática), ``janela_resultado.html`` e ``janela_monocraticas.html``.
"""
from __future__ import annotations

import re
import warnings
from datetime import date
from typing import Any

import lxml.html
import pytest
import requests
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjpe.download import (
    contagens_da_escolha,
    extract_escolha_button_id,
    is_escolha_page,
    is_sem_resultados_page,
)
from juscraper.courts.tjpe.schemas import TipoDecisao
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import load_sample, urlencoded_body_subset_matcher
from tests.tjpe.test_cjsg_contract import (
    BOTAO_ACORDAOS,
    BOTAO_MONOCRATICAS,
    CONSULTA_URL,
    DOIS_TIPOS,
    RESULTADO_URL,
    _add_get_consulta,
    _add_post_escolha,
)

FORM = "formPesquisaJurisprudencia"
ACORDAOS = ("acordaos", BOTAO_ACORDAOS, "cjsg/janela_resultado.html", 4)
MONOCRATICAS = ("monocraticas", BOTAO_MONOCRATICAS, "cjsg/janela_monocraticas.html", 1)


def _add_busca_com_datas(inicio: str, fim: str, escolha: str, meio: str = "FISICO") -> None:
    """GET da consulta e POST da busca com os dois tipos, as datas e o ``meio``, respondido com ``escolha``."""
    _add_get_consulta()
    corpo = {
        **DOIS_TIPOS,
        f"{FORM}:j_id59InputDate": inicio,
        f"{FORM}:periodoFimInputDate": fim,
        f"{FORM}:selectMeioTramitacao": meio,
    }
    responses.add(
        responses.POST,
        CONSULTA_URL,
        body=load_sample("tjpe", escolha),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher(corpo)],
    )


def _add_lista(botao: str, lista: str) -> None:
    """POST da escolha do ``botao``, respondido com a página 1 da ``lista``."""
    _add_post_escolha(lista, match=[urlencoded_body_subset_matcher({botao: botao})])


_FILTROS: dict[str, Any] = {
    "data_julgamento_inicio": "12/01/2010",
    "data_julgamento_fim": "13/01/2010",
    "meio_tramitacao": "FISICO",
}


def _cjsg(tipo_decisao: TipoDecisao = "acordaos", **kwargs):
    return jus.scraper("tjpe").cjsg("dano moral", tipo_decisao=tipo_decisao, **_FILTROS, **kwargs)


def _cjsg_download(tipo_decisao: TipoDecisao = "acordaos"):
    return jus.scraper("tjpe").cjsg_download("dano moral", tipo_decisao=tipo_decisao, **_FILTROS)


@pytest.mark.parametrize(("tipo_decisao", "botao", "lista", "n_linhas"), [ACORDAOS, MONOCRATICAS])
@responses.activate(registry=OrderedRegistry)
def test_busca_no_teto_e_dividida_por_data(mocker, tipo_decisao: TipoDecisao, botao, lista, n_linhas):
    """A escolha no teto parte a busca em dois dias, do mais recente ao mais antigo, e baixa cada um.

    Nas monocráticas, a escolha no teto as dá como zeradas (o teto foi
    preenchido por acórdãos), e a divisão as alcança na janela. O dia 12
    responde "Nenhum documento encontrado" e não pede a escolha do tipo.
    """
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(botao, lista)
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")

    # Além do aviso da divisão, o de que as janelas somam menos que o teto (a escolha no teto é de outra busca),
    # com a soma das listas baixadas, só do tipo pedido, separada da contagem da escolha.
    with (
        pytest.warns(UserWarning, match="pelo menos 1000 resultados.*dividida por data_julgamento"),
        pytest.warns(UserWarning, match=f"somaram 5.* as listas baixadas das janelas somaram {n_linhas} documentos"),
    ):
        df = _cjsg(tipo_decisao)

    assert len(df) == n_linhas
    assert set(df["meio_tramitacao"]) == {"FISICO"}
    if tipo_decisao == "acordaos":
        assert set(df["data_julgamento"]) == {date(2010, 1, 13)}
    assert len(responses.calls) == 7


@responses.activate(registry=OrderedRegistry)
def test_janela_sem_documento_do_tipo_nao_pausa_nem_pede_a_lista(mocker):
    """A janela cuja escolha zera o tipo pedido não pede a lista dele nem pausa antes dela.

    O dia 13 tem 4 acórdãos e nenhuma monocrática. Cada requisição depois da
    primeira tem uma pausa antes dela, e nenhuma pausa sobra: antes, a lista
    inexistente das monocráticas ganhava a sua.
    """
    pausa = mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_get_consulta()
    sem_monocraticas = re.sub(
        r"<a [^>]*>1 documento encontrado</a>",
        "Nenhum documento encontrado",
        load_sample("tjpe", "cjsg/escolha_janela.html"),
    )
    responses.add(responses.POST, CONSULTA_URL, body=sem_monocraticas)
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # a divisão, as janelas abaixo do teto e a busca vazia avisam
        df = _cjsg("monocraticas")

    assert df.empty
    assert len(responses.calls) == 6
    pausas = [chamada for chamada in pausa.call_args_list if chamada.args and chamada.args[0] > 0]
    assert len(pausas) == len(responses.calls) - 1


@responses.activate(registry=OrderedRegistry)
def test_divisao_le_cada_pagina_da_lista_uma_vez(mocker, monkeypatch):
    """Na divisão, cada página da lista é lida uma vez: documentos, índices e total saem da mesma árvore.

    Antes, a página era lida inteira, de novo em pedaços, um por documento, e
    outra vez para o total: seis leituras da página 1 de quatro acórdãos.
    """
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")
    # Toda leitura da página, inclusive a de um helper fora do TJPE (a contagem de ``utils.pagination``).
    leituras_da_lista = 0
    ler_html = lxml.html.document_fromstring

    def contar(markup, *args, **kwargs):
        nonlocal leituras_da_lista
        trecho = markup.decode("utf-8", errors="ignore") if isinstance(markup, bytes) else str(markup)
        leituras_da_lista += "resultadoDataTable" in trecho
        return ler_html(markup, *args, **kwargs)

    monkeypatch.setattr(lxml.html, "document_fromstring", contar)

    with pytest.warns(UserWarning, match="dividida por data_julgamento"), pytest.warns(UserWarning, match="somaram"):
        brutos = _cjsg_download()

    assert len(brutos) == 1
    assert leituras_da_lista == 1


@responses.activate(registry=OrderedRegistry)
def test_busca_abaixo_do_teto_nao_divide(mocker):
    """A escolha abaixo do teto baixa a lista pedida sem nova busca e sem aviso."""
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _cjsg()

    assert len(df) == 4
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_busca_abaixo_do_teto_sem_paginas_guarda_o_que_baixou(mocker):
    """Abaixo do teto, a busca vai ao laço comum: a página 2 que falha levanta ``ColetaParcialError`` com a 1."""
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/simples_resultado.html")
    responses.add(responses.POST, RESULTADO_URL, status=404)

    with pytest.raises(ColetaParcialError, match="a página 2 falhou") as erro:
        _cjsg()

    assert len(erro.value.resultado) == 5


@responses.activate(registry=OrderedRegistry)
def test_todos_no_teto_baixa_os_dois_tipos_de_cada_janela(mocker):
    """Em ``"todos"``, cada janela baixa os acórdãos e depois as monocráticas, na sessão da escolha da janela.

    O dia 13 tem 4 acórdãos e 1 monocrática; a escolha das monocráticas vai
    com o ViewState da escolha do dia (``j_id2``). A lista delas é a que o
    portal devolveu à segunda escolha na mesma sessão (cenário ``todos`` da
    captura, 07/12/2026). As janelas somam 5, as linhas baixadas.
    """
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    segunda = (BOTAO_MONOCRATICAS, "cjsg/todos_monocraticas_mesma_sessao.html")
    for botao, lista in ((BOTAO_ACORDAOS, "cjsg/janela_resultado.html"), segunda):
        corpo = {botao: botao, "javax.faces.ViewState": "j_id2"}
        _add_post_escolha(lista, match=[urlencoded_body_subset_matcher(corpo)])
    _add_busca_com_datas("12/01/2010", "12/01/2010", "cjsg/no_results_todos.html")

    with pytest.warns(UserWarning, match="dividida por data_julgamento"), pytest.warns(UserWarning, match="somaram 5"):
        df = _cjsg("todos")

    assert df["acordao"].notna().tolist() == [True] * 4 + [False]
    assert df["decisao"].notna().tolist() == [False] * 4 + [True]
    assert len(responses.calls) == 8


@responses.activate(registry=OrderedRegistry)
def test_falha_depois_da_divisao_levanta_coleta_parcial(mocker):
    """A busca do dia 12 que falha depois do dia 13 baixado vira ``ColetaParcialError`` com os acórdãos do 13."""
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_busca_com_datas("13/01/2010", "13/01/2010", "cjsg/escolha_janela.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
    responses.add(responses.GET, CONSULTA_URL, status=404)

    with pytest.warns(UserWarning, match="dividida por data_julgamento"), pytest.raises(ColetaParcialError) as erro:
        _cjsg()

    assert len(erro.value.resultado) == 4
    assert "Falta o intervalo de 2010-01-12 a 2010-01-12" in str(erro.value)
    assert isinstance(erro.value.__cause__, requests.HTTPError)


@responses.activate(registry=OrderedRegistry)
def test_lista_com_documento_fora_da_janela_interrompe(mocker):
    """A lista da janela do dia 14 com acórdãos do dia 13: o portal ignorou a data, e a divisão para."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    responses.add(responses.POST, CONSULTA_URL, body=load_sample("tjpe", "cjsg/escolha_teto.html"), status=200)
    _add_get_consulta()
    responses.add(responses.POST, CONSULTA_URL, body=load_sample("tjpe", "cjsg/escolha_janela.html"), status=200)
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")

    with (
        pytest.warns(UserWarning, match="dividida por data_julgamento"),
        pytest.raises(RespostaInesperadaDaDivisaoError, match="trouxe um resultado de 2010-01-13"),
    ):
        jus.scraper("tjpe").cjsg(
            "dano moral",
            data_julgamento_inicio="13/01/2010",
            data_julgamento_fim="14/01/2010",
            meio_tramitacao="FISICO",
        )


@responses.activate(registry=OrderedRegistry)
def test_documento_repetido_em_outra_janela_sai_uma_vez(mocker):
    """A mesma monocrática nas janelas dos dias 13 e 12 sai uma vez; a página repetida perde o documento."""
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    for dia in ("13/01/2010", "12/01/2010"):
        _add_busca_com_datas(dia, dia, "cjsg/escolha_janela.html")
        _add_lista(BOTAO_MONOCRATICAS, "cjsg/janela_monocraticas.html")

    # Além do aviso da divisão, o de que as janelas (5 + 5) somam menos que o teto.
    with pytest.warns(UserWarning, match="dividida por data_julgamento"), pytest.warns(UserWarning, match="somaram 10"):
        brutos = jus.scraper("tjpe").cjsg_download(
            "dano moral",
            data_julgamento_inicio="12/01/2010",
            data_julgamento_fim="13/01/2010",
            meio_tramitacao="FISICO",
            tipo_decisao="monocraticas",
        )

    df = jus.scraper("tjpe").cjsg_parse(brutos, tipo_decisao="monocraticas")
    assert len(brutos) == 2
    assert len(df) == 1


@responses.activate(registry=OrderedRegistry)
def test_auto_chunk_false_para_no_teto_com_aviso(mocker):
    """Com ``auto_chunk=False``, a busca no teto baixa a lista como veio e avisa que pode estar incompleta."""
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")

    with pytest.warns(UserWarning, match="parou no teto de 1000 resultados"):
        df = _cjsg(auto_chunk=False)

    assert len(df) == 4
    assert len(responses.calls) == 3


@responses.activate(registry=OrderedRegistry)
def test_auto_chunk_false_com_o_tipo_zerado_no_teto_avisa_do_teto(mocker):
    """As monocráticas zeradas na escolha no teto não são "Nenhum documento encontrado": o aviso é o do teto.

    Sem lista a pedir, nada é pedido depois da escolha.
    """
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")

    with pytest.warns(UserWarning, match="pelo menos 1000 resultados.*nenhum deles está nas listas") as avisos:
        df = _cjsg("monocraticas", auto_chunk=False)

    assert df.empty
    assert not any("Nenhum documento encontrado" in str(aviso.message) for aviso in avisos)


@responses.activate(registry=OrderedRegistry)
def test_todos_no_teto_com_um_tipo_zerado_avisa_do_tipo_que_fica_fora(mocker):
    """Em ``"todos"`` com ``paginas``, a escolha no teto sem monocráticas baixa os acórdãos e avisa delas.

    Zerado no teto não diz que a busca não tem monocráticas: o teto pode ter
    sido preenchido pelos acórdãos.
    """
    mocker.patch("time.sleep")
    _add_busca_com_datas("12/01/2010", "13/01/2010", "cjsg/escolha_teto.html")
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")

    with pytest.warns(UserWarning, match="nenhum dos que o portal entrega é de Decisões Monocráticas"):
        df = _cjsg("todos", paginas=1)

    assert len(df) == 4


@responses.activate(registry=OrderedRegistry)
def test_todos_no_teto_sem_divisao_avisa_do_teto_uma_vez(mocker):
    """Com ``auto_chunk=False``, as duas listas da busca no teto dão um aviso de teto só, e não um por tipo."""
    mocker.patch("time.sleep")
    escolha = load_sample("tjpe", "cjsg/escolha_janela.html")
    assert escolha.count("4 documentos encontrados") == 1
    _add_get_consulta()
    no_teto = escolha.replace("4 documentos encontrados", "999 documentos encontrados")
    responses.add(responses.POST, CONSULTA_URL, body=no_teto)
    _add_lista(BOTAO_ACORDAOS, "cjsg/janela_resultado.html")
    _add_lista(BOTAO_MONOCRATICAS, "cjsg/janela_monocraticas.html")

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = _cjsg("todos", auto_chunk=False)

    assert len(df) == 5
    assert sum("parou no teto" in str(aviso.message) for aviso in avisos) == 1


@pytest.mark.parametrize("auto_chunk", [True, False])
@responses.activate(registry=OrderedRegistry)
def test_pagina_alem_do_teto_levanta_antes_da_requisicao(auto_chunk):
    """A página 201 passa dos 1000 documentos que o portal entrega: ``ValueError`` sem requisição."""
    with pytest.raises(ValueError, match="só entrega as 200 primeiras páginas"):
        _cjsg(paginas=[1, 201], auto_chunk=auto_chunk)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("amostra", "esperado"),
    [
        ("cjsg/escolha_teto.html", {"Acórdãos": 1000, "Decisões Monocráticas": 0}),
        ("cjsg/escolha_janela.html", {"Acórdãos": 4, "Decisões Monocráticas": 1}),
        ("cjsg/step_02_escolha.html", {"Acórdãos": 953, "Decisões Monocráticas": 47}),
    ],
)
def test_contagens_da_escolha(amostra, esperado):
    """O ponto de milhar ("1.000") e o singular ("1 documento encontrado") entram na contagem."""
    assert contagens_da_escolha(load_sample("tjpe", amostra)) == esperado


def test_escolha_so_com_o_singular_e_escolha():
    """Com um tipo só, de um documento, a página é a escolha, e não a busca vazia.

    Antes, o link "1 documento encontrado" não contava, e a página com o outro
    tipo zerado saía como "Nenhum documento encontrado".
    """
    teto = load_sample("tjpe", "cjsg/escolha_teto.html")
    assert teto.count("1.000 documentos encontrados") == 1
    escolha = teto.replace("1.000 documentos encontrados", "1 documento encontrado")

    assert is_escolha_page(escolha)
    assert not is_sem_resultados_page(escolha)
    assert extract_escolha_button_id(escolha, "Acórdãos") == BOTAO_ACORDAOS
    assert extract_escolha_button_id(load_sample("tjpe", "cjsg/escolha_janela.html"), "Decisões Monocráticas") == (
        BOTAO_MONOCRATICAS
    )
