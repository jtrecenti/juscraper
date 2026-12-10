"""Offline contract tests for TJPE cjsg.

TJPE's cjsg flow is JSF/RichFaces-based and spans **three different
XHTML endpoints** under ``/consultajurisprudenciaweb/xhtml/consulta/``:

1. ``GET consulta.xhtml`` — extracts the JSF ``ViewState``.
2. ``POST consulta.xhtml`` — search submission. The response is either
   the *escolha* page (chooser between Acordaos and Decisoes
   Monocraticas, when ``tipo_decisao="todos"`` enables both checkboxes)
   or the results page directly (when a single ``tipo_decisao`` is
   selected).
3. ``POST escolhaResultado.xhtml`` — only used when escolha is shown:
   picks the result type and returns results page 1.
4. ``POST resultado.xhtml`` — RichFaces AJAX pagination
   (``AJAXREQUEST=_viewRoot``). Response is XML wrapping HTML inside a
   ``<![CDATA[...]]>`` block; the parser unwraps it.

Because the same URL (``consulta.xhtml``) serves both the GET and the
POST that returns either escolha or results, and the scraper threads
the ``ViewState`` between requests, the contract uses
``OrderedRegistry`` so each ``responses.add`` call matches the next
request in sequence.

Os testes daqui passam ``meio_tramitacao="FISICO"``, uma busca só, como as
amostras (buscas físicas). A busca sem meio, que faz a dos físicos e depois a
dos eletrônicos, fica em :mod:`tests.tjpe.test_cjsg_meios_contract`.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjpe.download import BASE_URL
from juscraper.courts.tjpe.parse import cjsg_parse
from tests._helpers import load_sample, relogio_do_intervalo, urlencoded_body_subset_matcher, urls_enviadas
from tests.tjpe.test_cjsg_pagination_unit import resultado_sem_cabecalho_com_aviso_na_ementa

CONSULTA_URL = f"{BASE_URL}/consulta.xhtml"
ESCOLHA_URL = f"{BASE_URL}/escolhaResultado.xhtml"
RESULTADO_URL = f"{BASE_URL}/resultado.xhtml"

CJSG_MIN_COLUMNS = {
    "processo", "classe", "assunto", "relator", "orgao_julgador",
    "data_julgamento", "data_publicacao", "ementa",
}

_SAMPLES_DIR = Path(__file__).parent / "samples" / "cjsg"
pytestmark = pytest.mark.skipif(
    not (_SAMPLES_DIR / "step_01_consulta.html").exists(),
    reason=(
        "TJPE samples ainda nao capturados — rode "
        "`python -m tests.fixtures.capture.tjpe` para popular "
        "tests/tjpe/samples/cjsg/."
    ),
)


def _add_get_consulta() -> None:
    """Initial GET on consulta.xhtml (carries ViewState the scraper extracts)."""
    responses.add(
        responses.GET,
        CONSULTA_URL,
        body=load_sample("tjpe", "cjsg/step_01_consulta.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def _add_post_consulta(sample_path: str) -> None:
    """POST on consulta.xhtml — returns escolha page, results page, or zero hits."""
    _add_post_consulta_html(load_sample("tjpe", sample_path))


def _add_post_consulta_html(body: str) -> None:
    """POST on consulta.xhtml answered with ``body`` (a sample changed by the test)."""
    responses.add(
        responses.POST,
        CONSULTA_URL,
        body=body,
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def _add_post_escolha(sample_path: str, *, match=None) -> None:
    """POST on escolhaResultado.xhtml — picks result type, returns results page 1."""
    responses.add(
        responses.POST,
        ESCOLHA_URL,
        body=load_sample("tjpe", sample_path),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=match or [],
    )


# Botões da escolha capturada (``escolha_janela.html`` e ``step_02_escolha.html``).
BOTAO_ACORDAOS = "resultadoForm:j_id27"
BOTAO_MONOCRATICAS = "resultadoForm:j_id37"
# A busca vai sempre com os dois tipos marcados, qualquer que seja o ``tipo_decisao``.
DOIS_TIPOS = {
    "formPesquisaJurisprudencia:tipoAcordao": "on",
    "formPesquisaJurisprudencia:tipoDecisaoMonocratica": "on",
    "formPesquisaJurisprudencia:tipoTodos": "on",
}


def _add_busca_html(lista: str, *, botao: str = BOTAO_ACORDAOS, escolha: str = "cjsg/escolha_janela.html") -> None:
    """POST da busca (com os dois tipos) respondido com ``escolha``, e o da escolha do ``botao`` com ``lista``.

    A escolha padrão, de um dia, fica abaixo do teto: a busca não é dividida
    nem avisa do teto, e a lista devolvida pode ser a de outra busca.
    """
    responses.add(
        responses.POST,
        CONSULTA_URL,
        body=load_sample("tjpe", escolha),
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher(DOIS_TIPOS)],
    )
    responses.add(
        responses.POST,
        ESCOLHA_URL,
        body=lista,
        status=200,
        content_type="text/html; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({"resultadoForm": "resultadoForm", botao: botao})],
    )


def _add_busca(sample_path: str, **kwargs) -> None:
    """:func:`_add_busca_html` com a lista de ``sample_path``."""
    _add_busca_html(load_sample("tjpe", sample_path), **kwargs)


def _add_post_ajax(sample_path: str) -> None:
    """POST on resultado.xhtml — AJAX pagination, returns RichFaces XML."""
    responses.add(
        responses.POST,
        RESULTADO_URL,
        body=load_sample("tjpe", sample_path),
        status=200,
        content_type="text/xml; charset=UTF-8",
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_escolha_typical(mocker):
    """``"todos"`` baixa os acórdãos e depois as monocráticas, as duas listas na sessão da escolha.

    6 chamadas: GET consulta + POST consulta=escolha (953 acórdãos e 47
    monocráticas) + POST escolha dos acórdãos + AJAX página 2 + POST escolha
    das monocráticas + AJAX página 2. A segunda escolha vai com o ViewState
    da página de escolha (``j_id2``), não com o da lista dos acórdãos.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/step_02_escolha.html")
    # Sem o matcher, um identificador errado no POST passaria despercebido.
    for botao, lista, pagina_2 in (
        (BOTAO_ACORDAOS, "cjsg/step_03_resultado.html", "cjsg/step_04_pagina_02.xml"),
        (BOTAO_MONOCRATICAS, "cjsg/monocraticas_resultado.html", "cjsg/monocraticas_pagina_02.xml"),
    ):
        corpo = {"resultadoForm": "resultadoForm", botao: botao, "javax.faces.ViewState": "j_id2"}
        _add_post_escolha(lista, match=[urlencoded_body_subset_matcher(corpo)])
        _add_post_ajax(pagina_2)

    df = jus.scraper("tjpe").cjsg(
        "dano moral", paginas=range(1, 3), tipo_decisao="todos", meio_tramitacao="FISICO"
    )

    assert len(responses.calls) == 6
    assert df["acordao"].notna().tolist() == [True] * 10 + [False] * 10
    assert df["decisao"].notna().tolist() == [False] * 10 + [True] * 10

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0
    assert df["processo"].notna().all(), "processo nulo em alguma linha"
    assert (df["processo"].astype(str).str.len() > 0).mean() >= 0.5, (
        "mais da metade dos processos vazios — parser provavelmente quebrado"
    )
    assert df["processo"].nunique() > 1, (
        "todos os processos iguais — paginacao suspeita"
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_simples_typical(mocker):
    """4-call flow: GET consulta + POST consulta=escolha + POST escolha + AJAX page 2.

    Com o ``tipo_decisao="acordaos"`` padrão, a busca marca os dois tipos e
    escolhe os acórdãos na escolha, que traz a contagem dos dois.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/simples_resultado.html")
    _add_post_ajax("cjsg/simples_pagina_02.xml")

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3), meio_tramitacao="FISICO")

    assert isinstance(df, pd.DataFrame)
    assert set(df.columns) >= CJSG_MIN_COLUMNS
    assert len(df) > 0
    assert df["processo"].notna().all(), "processo nulo em alguma linha"
    assert (df["processo"].astype(str).str.len() > 0).mean() >= 0.5, (
        "mais da metade dos processos vazios — parser provavelmente quebrado"
    )
    assert df["processo"].nunique() > 1, (
        "todos os processos iguais — paginacao suspeita"
    )


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pausa_de_sleep_time_entre_cada_passo(mocker):
    """Cada pedido depois do primeiro sai a ``sleep_time`` do anterior, inclusive a busca depois do GET da sessão.

    Quatro pedidos (GET da consulta, busca, escolha dos acórdãos e AJAX da
    página 2), três pausas: a da busca é a de ``_abrir_busca``; as da
    escolha e da página 2, as do laço de ``baixar_com_teto``.
    """
    pausas = relogio_do_intervalo(mocker)
    _add_get_consulta()
    _add_busca("cjsg/simples_resultado.html")
    _add_post_ajax("cjsg/simples_pagina_02.xml")

    brutos = jus.scraper("tjpe", sleep_time=0.25).cjsg_download(
        "dano moral", paginas=range(1, 3), meio_tramitacao="FISICO"
    )

    assert len(brutos) == 2
    assert len(responses.calls) == 4
    assert pausas == [0.25] * 3


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_repetida_uma_vez_e_alem_do_total_no_log(mocker, caplog):
    """A página 2 pedida duas vezes sai num POST só; a além do total (988 documentos, 198 páginas) vai para o log."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/simples_resultado.html")
    _add_post_ajax("cjsg/simples_pagina_02.xml")

    with caplog.at_level(logging.WARNING, logger="juscraper.tjpe"):
        brutos = jus.scraper("tjpe").cjsg_download("dano moral", paginas=[2, 2, 199], meio_tramitacao="FISICO")

    assert len(brutos) == 1
    assert urls_enviadas().count(RESULTADO_URL) == 1
    assert "TJPE: página 199 fora do intervalo" in caplog.text


@responses.activate(registry=OrderedRegistry)
def test_cjsg_monocraticas_typical(mocker):
    """4-call flow com ``tipo_decisao="monocraticas"``, pelo botão das monocráticas na escolha.

    ``ementa`` sai ausente, e a data e a decisão, preenchidas.

    O bloco das monocráticas não traz o rótulo ``Ementa``; sem a coluna, a
    junção com a saída dos acórdãos (e de outros tribunais) perdia o campo.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/monocraticas_resultado.html", botao=BOTAO_MONOCRATICAS)
    _add_post_ajax("cjsg/monocraticas_pagina_02.xml")

    df = jus.scraper("tjpe").cjsg(
        "dano moral", paginas=range(1, 3), tipo_decisao="monocraticas", meio_tramitacao="FISICO"
    )

    assert len(df) == 10
    assert df["processo"].nunique() == 10
    assert df["ementa"].map(pd.isna).all()
    assert df["data_publicacao"].notna().all()
    assert df["decisao"].map(lambda texto: isinstance(texto, str) and bool(texto)).all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_no_results(mocker):
    """Zero-hit query: GET consulta + POST consulta=zero, no AJAX follow-up."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/no_results.html")

    with pytest.warns(UserWarning, match="Nenhum documento encontrado"):
        df = jus.scraper("tjpe").cjsg("juscraperprobeztzeroxyz", paginas=1, meio_tramitacao="FISICO")

    assert isinstance(df, pd.DataFrame)
    assert df.empty


@responses.activate(registry=OrderedRegistry)
@pytest.mark.parametrize(
    ("tipo_decisao", "com_resultados"),
    [
        ("acordaos", ["cjsg/simples_resultado.html"]),
        ("monocraticas", ["cjsg/monocraticas_resultado.html"]),
        ("todos", ["cjsg/simples_resultado.html", "cjsg/monocraticas_resultado.html"]),
    ],
)
def test_cjsg_busca_vazia_traz_as_colunas_do_tipo_pedido(mocker, tipo_decisao, com_resultados):
    """A página vazia não diz o tipo pedido: as colunas vêm do ``tipo_decisao`` da chamada."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/no_results.html")

    with pytest.warns(UserWarning, match="Nenhum documento encontrado"):
        df = jus.scraper("tjpe").cjsg(
            "juscraperprobeztzeroxyz", paginas=1, tipo_decisao=tipo_decisao, meio_tramitacao="FISICO"
        )

    cheia = cjsg_parse([load_sample("tjpe", caminho) for caminho in com_resultados])
    assert df.empty
    assert list(df.columns) == list(cheia.columns)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_sem_resultados_em_todos_os_tipos_avisa(mocker):
    """Escolha com 'Nenhum documento encontrado' nos dois tipos: vazio com aviso.

    Sample capturado ao vivo em 15/11/2026, quando o portal respondia assim a
    qualquer busca, inclusive no navegador.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/no_results_todos.html")

    with pytest.warns(UserWarning, match="Nenhum documento.*'dano moral'"):
        df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")

    assert df.empty


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_desconhecida_levanta_erro(mocker):
    """Página fora dos formatos conhecidos levanta erro em vez de sair vazia."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/step_01_consulta.html")

    with pytest.raises(PaginaInesperadaError, match=r"TJPE passo 2: busca: .* não é a lista de resultados") as info:
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, meio_tramitacao="FISICO")
    assert info.value.etapa == "passo 2: busca"


@responses.activate(registry=OrderedRegistry)
def test_cjsg_passo_1_sem_o_formulario_levanta(mocker):
    """O GET da consulta que devolve a lista de uma busca anterior, no lugar do formulário, levanta.

    Antes, o ViewState dessa página seguia para o POST da busca.
    """
    mocker.patch("time.sleep")
    responses.add(responses.GET, CONSULTA_URL, body=load_sample("tjpe", "cjsg/simples_resultado.html"), status=200)

    with pytest.raises(PaginaInesperadaError, match="não é o formulário de busca") as info:
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, meio_tramitacao="FISICO")
    assert info.value.etapa == "passo 1: formulário de busca"


@responses.activate(registry=OrderedRegistry)
def test_cjsg_passo_3_que_devolve_a_escolha_de_novo_levanta(mocker):
    """O POST da escolha que devolve a própria escolha, e não a lista, levanta.

    Antes, a contagem saía das células da escolha (953) e a busca devolvia a
    escolha como página 1, que o parser lia como tabela vazia.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/step_02_escolha.html")
    _add_post_escolha("cjsg/step_02_escolha.html")

    with pytest.raises(PaginaInesperadaError, match="não é a lista de resultados") as info:
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")
    assert (info.value.etapa, info.value.pagina) == ("passo 3: escolha do tipo", 1)


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_2_sem_a_lista_levanta_com_a_pagina_1(mocker):
    """A resposta AJAX da página 2 que traz o formulário (sessão expirada) levanta, com a página 1 lida.

    Antes, a página 2 entrava no resultado e o parser não achava documento nela.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/simples_resultado.html")
    _add_post_ajax("cjsg/step_01_consulta.html")

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3), meio_tramitacao="FISICO")
    causa = info.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert (causa.etapa, causa.pagina) == ("paginação", 2)
    assert len(info.value.resultado) == 5


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_que_repete_outra_levanta(mocker):
    """A página 3 com os documentos 6 a 10 da página 2 (o portal ignorou o pedido) levanta."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/simples_resultado.html")
    _add_post_ajax("cjsg/simples_pagina_02.xml")
    _add_post_ajax("cjsg/simples_pagina_02.xml")

    with pytest.raises(ColetaParcialError) as info:
        jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 4), meio_tramitacao="FISICO")
    assert "repete os itens da página 2" in str(info.value.__cause__)
    assert len(info.value.resultado) == 10


def _resultado_com_contagem(n: int) -> str:
    """``simples_resultado.html`` com "Documentos encontrados: n"."""
    html = load_sample("tjpe", "cjsg/simples_resultado.html")
    assert html.count("<span>988</span>") == 1
    return html.replace("<span>988</span>", f"<span>{n}</span>")


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_1_com_mais_documentos_que_a_contagem_levanta(mocker):
    """Cinco documentos na página 1 e contagem 3: a contagem não é a desta página."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca_html(_resultado_com_contagem(3))

    with pytest.raises(PaginaInesperadaError, match="traz 5 resultado"):
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, meio_tramitacao="FISICO")


@responses.activate(registry=OrderedRegistry)
def test_cjsg_busca_de_pagina_unica_sem_documentos_levanta(mocker):
    """Contagem 3 (uma página) e lista sem documentos: a página 1 deveria trazê-los."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca_html(_resultado_com_contagem(3).replace("Processo</label>", "Outro</label>"))

    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos"):
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, meio_tramitacao="FISICO")


@responses.activate(registry=OrderedRegistry)
def test_cjsg_resultado_sem_contagem_levanta_erro(mocker):
    """Resultado sem "Documentos encontrados: N" levanta, mesmo com o aviso numa ementa.

    Antes, a contagem virava 0 e a busca saía vazia sem aviso.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/step_02_escolha.html")
    responses.add(
        responses.POST,
        ESCOLHA_URL,
        body=resultado_sem_cabecalho_com_aviso_na_ementa(),
        status=200,
        content_type="text/html; charset=UTF-8",
    )

    with pytest.raises(ValueError, match="TJPE: a página lida não traz a contagem"):
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")


def _escolha_com_tipo_zerado(botao_zerado: str) -> str:
    """Escolha capturada com um dos tipos trocado por 'Nenhum documento encontrado'.

    As duas capturas de escolha (``step_02_escolha.html``, com os dois tipos
    com documentos, e ``no_results_todos.html``, com os dois zerados) só
    diferem na célula do link de cada tipo: o portal monta a linha zerada com
    o texto no lugar do ``<a>``. A página mista junta as duas, linha a linha.
    """
    com_documentos = load_sample("tjpe", "cjsg/step_02_escolha.html").splitlines(keepends=True)
    zerada = load_sample("tjpe", "cjsg/no_results_todos.html").splitlines(keepends=True)
    linhas = [z if botao_zerado in c else c for c, z in zip(com_documentos, zerada, strict=True)]
    assert linhas != com_documentos, f"a captura deixou de ter a linha do botão {botao_zerado}"
    return "".join(linhas)


@pytest.mark.parametrize(
    ("botao_zerado", "botao_escolhido", "lista"),
    [
        pytest.param(BOTAO_ACORDAOS, BOTAO_MONOCRATICAS, "cjsg/monocraticas_resultado.html", id="acordaos_zerados"),
        pytest.param(BOTAO_MONOCRATICAS, BOTAO_ACORDAOS, "cjsg/step_03_resultado.html", id="monocraticas_zeradas"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_todos_escolhe_o_tipo_com_documentos(mocker, botao_zerado, botao_escolhido, lista):
    """Em ``"todos"``, com um tipo zerado na escolha, só o tipo que tem documentos é escolhido."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta_html(_escolha_com_tipo_zerado(botao_zerado))
    _add_post_escolha(
        lista,
        match=[urlencoded_body_subset_matcher({"resultadoForm": "resultadoForm", botao_escolhido: botao_escolhido})],
    )

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")

    assert len(df) == 5
    assert len(responses.calls) == 3


@pytest.mark.parametrize(
    "resposta",
    [
        pytest.param({"status": 404}, id="falha_http"),
        pytest.param({"body": load_sample("tjpe", "cjsg/step_03_resultado.html")}, id="lista_do_outro_tipo"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_cjsg_todos_monocraticas_que_falham_guardam_os_acordaos(mocker, resposta):
    """Em ``"todos"``, a lista das monocráticas que falha depois da dos acórdãos levanta ``ColetaParcialError``.

    A escolha das monocráticas que devolve a lista dos acórdãos (a sessão
    que não aceitasse a segunda escolha) também é falha: sem a conferência
    do tipo, os acórdãos viriam duas vezes como se fossem as monocráticas.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/step_02_escolha.html")
    _add_post_escolha("cjsg/step_03_resultado.html")
    responses.add(responses.POST, ESCOLHA_URL, **resposta)

    with pytest.raises(ColetaParcialError, match="da lista 'Decisões Monocráticas'") as erro:
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")

    assert len(erro.value.resultado) == 5
    assert erro.value.resultado["acordao"].notna().all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_todos_com_um_documento_no_singular(mocker):
    """A escolha com "1 documento encontrado" nas monocráticas e os acórdãos zerados traz a decisão.

    Captura de 01/12/2026: o portal escreve o link no singular quando o tipo
    tem 1 documento. Lida como busca vazia, a decisão sumia com o aviso de
    "Nenhum documento encontrado".
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/um_documento_escolha.html")
    botao = "resultadoForm:j_id37"  # o link das monocráticas na escolha capturada
    _add_post_escolha(
        "cjsg/um_documento_resultado.html",
        match=[urlencoded_body_subset_matcher({"resultadoForm": "resultadoForm", botao: botao})],
    )

    df = jus.scraper("tjpe").cjsg(
        "inventário",
        tipo_decisao="todos",
        meio_tramitacao="ELETRONICO",
        data_julgamento_inicio="15/01/2025",
        data_julgamento_fim="15/01/2025",
    )

    assert len(df) == 1
    assert df["processo"].notna().all()


@responses.activate(registry=OrderedRegistry)
def test_cjsg_todos_com_linha_de_acordaos_fora_do_formato_levanta_erro(mocker):
    """A linha de acórdãos que não diz 'Nenhum documento encontrado' não cede a vez às monocráticas.

    Só o texto do link muda: sem o 'documentos encontrados' que o
    identifica, a linha sai do formato conhecido, mas não está zerada. A
    leitura da contagem de cada tipo, que decide o teto, levanta antes da
    escolha do botão.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    escolha = load_sample("tjpe", "cjsg/step_02_escolha.html")
    assert escolha.count("953 documentos encontrados") == 1
    _add_post_consulta_html(escolha.replace("953 documentos encontrados", "953 documentos listados"))

    with pytest.raises(PaginaInesperadaError, match="não traz a contagem de documentos de cada tipo"):
        jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao="todos", meio_tramitacao="FISICO")


@responses.activate(registry=OrderedRegistry)
def test_cjsg_pagina_da_lista_com_blocos_do_outro_tipo_levanta(mocker):
    """A página 2 das monocráticas que vem com acórdãos (a sessão que voltou à outra lista) levanta.

    Vem dentro do ``ColetaParcialError``, com a página 1 das monocráticas.
    """
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_busca("cjsg/monocraticas_resultado.html", botao=BOTAO_MONOCRATICAS, escolha="cjsg/step_02_escolha.html")
    _add_post_ajax("cjsg/step_04_pagina_02.xml")

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tjpe").cjsg(
            "dano moral", paginas=[1, 2], tipo_decisao="monocraticas", meio_tramitacao="FISICO"
        )

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert "veio com blocos de 'Acórdãos'" in str(erro.value.__cause__)
    assert len(erro.value.resultado) == 5


@responses.activate(registry=OrderedRegistry)
def test_cjsg_recusa_do_formulario_traz_a_mensagem_do_portal(mocker):
    """Relator fora do dropdown: o POST devolve o formulário com a mensagem de validação do JSF (01/12/2026)."""
    mocker.patch("time.sleep")
    _add_get_consulta()
    _add_post_consulta("cjsg/relator_invalido.html")

    with pytest.raises(BuscaRecusadaError) as erro:
        jus.scraper("tjpe").cjsg("", relator="Relator Inexistente", paginas=1)

    assert erro.value.mensagem_do_portal == (
        "formPesquisaJurisprudencia:selectRelator: Erro de validação: informação inválida."
    )
    assert erro.value.mensagem_do_portal in str(erro.value)
    assert len(responses.calls) == 2


def test_cjsg_parse_da_recusa_do_formulario_levanta_como_o_download():
    """O ``cjsg_parse`` sobre o formulário com a mensagem de validação levanta, e não lê o formulário como linha."""
    with pytest.raises(BuscaRecusadaError, match="Erro de validação: informação inválida"):
        cjsg_parse([load_sample("tjpe", "cjsg/relator_invalido.html")])


def test_cjsg_parse_mensagem_do_jsf_na_pagina_de_resultados_nao_e_recusa():
    """Uma mensagem do JSF ao lado das decisões não é recusa: o download só a lê fora da página de resultados."""
    base = load_sample("tjpe", "cjsg/simples_resultado.html")
    pagina = base.replace("</body>", '<span class="rich-messages-label">Aviso do portal.</span></body>', 1)

    assert len(cjsg_parse([pagina])) == len(cjsg_parse([base])) > 0
