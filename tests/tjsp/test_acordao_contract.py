"""Contratos de ``baixar_acordao_por_processo`` no TJSP, pela movimentação do processo.

A rota pelo ``cd_acordao`` do cjsg, ``baixar_acordao``, está em
``test_acordao_cjsg_contract.py``.

Samples de ``tests/fixtures/capture/tjsp.py``, gravados em 29/11/2026. As
movimentações vêm do ``carregarMovimentacoesAjax.do``, paginado por cursor.

- ``modal_incidentes``: a busca de 1502870-48.2020.8.26.0161 devolve o modal
  de incidentes com três ``cdProcesso``: a apelação (``RI009HVDD0000``,
  julgada em 21/09/2026, documento 16), os embargos 50000
  (``RI009HVDD12KW``) e os embargos 50001 (``RI009HVDD12KX``, decisão
  monocrática). O acórdão dos embargos 50000 (o cjsg dá 28/10, registrado em
  30/10) saiu do incidente quando o eSAJ o unificou ao principal, em 05/11:
  hoje é o documento 31 da apelação, e os embargos ficaram sem documento.
- ``embargos_no_incidente``: a busca de 1041967-28.2025.8.26.0100 devolve a
  apelação (``RI009MBRJ0000``) e os embargos 50000 (``RI009MBRJ12KW``), com o
  acórdão ainda no incidente (o cjsg dá 25/11, registrado em 27/11, documento
  10).
"""

import itertools
import logging
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from bs4 import BeautifulSoup

import juscraper as jus
from juscraper.courts._esaj.acordao import RespostaInesperadaError
from tests._helpers import chamadas_para, load_sample, params_enviados, registrar_rota_acordao, rotas_enviadas

BASE = "https://esaj.tjsp.jus.br/"
CNJ = "1502870-48.2020.8.26.0161"
APELACAO, EMBARGOS, MONOCRATICA = "RI009HVDD0000", "RI009HVDD12KW", "RI009HVDD12KX"
CNJ_INCIDENTE = "1041967-28.2025.8.26.0100"
APELACAO_INCIDENTE, EMBARGOS_INCIDENTE = "RI009MBRJ0000", "RI009MBRJ12KW"
_HTML = "text/html;charset=UTF-8"


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    registrar_rota_acordao("tjsp", "modal_incidentes", BASE, "cposg/")
    return scraper


def _consultas(rota, *chaves):
    return [tuple(params_enviados(req).get(chave, "") for chave in chaves) for req in chamadas_para(rota)]


@responses.activate
def test_data_do_cjsg_escolhe_os_embargos_registrados_depois(tmp_path, mocker):
    mocker.patch("time.sleep")
    registrar_rota_acordao("tjsp", "embargos_no_incidente", BASE, "cposg/")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    caminho = tjsp.baixar_acordao_por_processo(CNJ_INCIDENTE, "25/11/2026")

    assert caminho.endswith(f"10419672820258260100_{EMBARGOS_INCIDENTE}_10.pdf")
    assert _consultas("show.do", "processo.codigo") == [(APELACAO_INCIDENTE,), (EMBARGOS_INCIDENTE,)]
    # A primeira página de cada processo já termina antes de 25/11: nenhum cursor seguido.
    assert _consultas("carregarMovimentacoesAjax.do", "cdProcesso", "cursor") == [
        (APELACAO_INCIDENTE, ""),
        (EMBARGOS_INCIDENTE, ""),
    ]
    assert _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento") == [(EMBARGOS_INCIDENTE, "10")]
    # Movimentações carregadas antes de qualquer verificação (o TJSP só libera documento já listado).
    rotas = rotas_enviadas()
    assert rotas.index("verificarAcessoMovimentacao.do") > max(
        i for i, rota in enumerate(rotas) if rota == "carregarMovimentacoesAjax.do"
    )


@responses.activate
def test_acordao_dos_embargos_unificados_ao_principal_sai_da_apelacao(tjsp):
    """Depois da unificação, o acórdão dos embargos é documento da apelação, e os embargos ficam sem documento."""
    caminho = tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    assert caminho.endswith(f"15028704820208260161_{APELACAO}_31.pdf")
    assert _consultas("show.do", "processo.codigo") == [(APELACAO,), (EMBARGOS,), (MONOCRATICA,)]
    # A página 0 da apelação termina em 05/11, e a 1 passa de 28/10.
    assert [cd for cd, _ in _consultas("carregarMovimentacoesAjax.do", "cdProcesso", "cursor")] == [
        APELACAO, APELACAO, EMBARGOS, MONOCRATICA,
    ]
    assert _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento") == [(APELACAO, "31")]


@responses.activate
def test_pagina_ate_passar_da_data_e_baixa_a_apelacao(tjsp):
    caminho = tjsp.baixar_acordao_por_processo(CNJ, "21/09/2026")

    assert caminho.endswith(f"_{APELACAO}_16.pdf")
    paginas = [cd for cd, _ in _consultas("carregarMovimentacoesAjax.do", "cdProcesso", "cursor")]
    # Apelação: a página 3 ainda chega a 21/09 e a 4 passa dela; embargos até o fim.
    assert paginas.count(APELACAO) == 5
    assert paginas.count(EMBARGOS) == 3
    assert paginas.count(MONOCRATICA) == 2
    assert _consultas("verificarAcessoMovimentacao.do", "cdDocumento") == [("16",)]


@responses.activate
def test_pula_certidoes_despachos_e_monocratica_pelo_tipo_na_pasta(tjsp):
    caminho = tjsp.baixar_acordao_por_processo(CNJ, "22/09/2026")

    assert caminho.endswith(f"_{APELACAO}_31.pdf")
    verificados = _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento")
    assert verificados[-1] == (APELACAO, "31")
    # 27 é despacho; 4, a decisão monocrática terminativa dos embargos 50001.
    assert {(APELACAO, "27"), (MONOCRATICA, "4")} <= set(verificados)
    # 21 e 19 são do mesmo dia (23/09), um no fim da página 2 e o outro no começo
    # da 3: o deslocamento de ``ordem`` entre páginas põe o 19, mais antigo, antes.
    assert verificados[:2] == [(APELACAO, "19"), (APELACAO, "21")]


@responses.activate
def test_verificar_acesso_sem_url_para_em_vez_de_pular_para_outro_acordao(tmp_path, mocker):
    mocker.patch("time.sleep")
    responses.add(
        responses.GET,
        f"{BASE}cposg/verificarAcessoMovimentacao.do",
        body=load_sample("tjsp", "acordao/verificar_acesso_nao_listado.html"),
        content_type=_HTML,
        match=[responses.matchers.query_param_matcher({"cdDocumento": "16"}, strict_match=False)],
    )
    registrar_rota_acordao("tjsp", "modal_incidentes", BASE, "cposg/")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(RespostaInesperadaError, match="documento 16 não devolveu a URL") as erro:
        tjsp.baixar_acordao_por_processo(CNJ, "21/09/2026")

    assert erro.value.motivo == "resposta_inesperada"
    assert not list(tmp_path.rglob("*.pdf"))


def _sem_td_na_primeira_movimentacao(html: str) -> str:
    """A primeira linha da página (16/11/2026, sem documento) sem nenhum ``td``."""
    soup = BeautifulSoup(html, "html.parser")
    for celula in soup.select("tr.movimentacaoProcesso")[0].find_all("td"):
        celula.decompose()
    return str(soup)


@pytest.mark.parametrize(
    ("estragar", "mensagem"),
    [
        (_sem_td_na_primeira_movimentacao, "sem célula de data"),
        (lambda html: html.replace("16/11/2026", "16/13/2026", 1), "com data fora de DD/MM/AAAA ('16/13/2026')"),
    ],
    ids=["sem_td", "data_malformada"],
)
@responses.activate
def test_baixar_acordaos_por_processo_registra_movimentacao_fora_do_formato_e_segue(
    tmp_path, mocker, caplog, estragar, mensagem
):
    """Linha da página AJAX sem data legível vira ``resposta_inesperada`` naquela linha do lote; a seguinte baixa."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{BASE}cposg/carregarMovimentacoesAjax.do",
        body=estragar(load_sample("tjsp", _MOVIMENTACOES.format(0))),
        content_type=_HTML,
        match=[responses.matchers.query_param_matcher({"cdProcesso": APELACAO})],
    )
    registrar_rota_acordao("tjsp", "modal_incidentes", BASE, "cposg/")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))
    cjsg = pd.DataFrame({"processo": [CNJ, CNJ], "data_julgamento": ["28/10/2026", "28/10/2026"]})

    with caplog.at_level(logging.INFO, logger="juscraper._esaj.acordao"), pytest.warns(
        UserWarning, match=f"{CNJ}: resposta_inesperada"
    ):
        saida = tjsp.baixar_acordaos_por_processo(cjsg)

    assert saida["motivo_falha"].tolist() == ["resposta_inesperada", None]
    assert saida["caminho_acordao"][1].endswith(f"_{APELACAO}_31.pdf")
    assert f"movimentações do cdProcesso {APELACAO}: linha de movimentação {mensagem}" in caplog.text


_MOVIMENTACOES = "acordao/modal_incidentes/movimentacoes_RI009HVDD0000_{}.html"
_LIMITE_DE_PAGINAS = 10


def _registrar_paginacao(segunda_pagina: str) -> list[str]:
    """Processo único (a apelação), com a página 1 real e ``segunda_pagina`` no cursor dela.

    Devolve a lista em que cada pedido de movimentações deixa o cursor. Passado
    :data:`_LIMITE_DE_PAGINAS`, o mock levanta ``AssertionError``: sem a parada,
    o laço não terminaria.
    """
    primeira = load_sample("tjsp", _MOVIMENTACOES.format(0))
    link_mais = re.search(r'linkMaisRecolherMovimentacoes"[^>]*data-cursor="([^"]+)"', primeira)
    assert link_mais is not None
    cursor_inicial = link_mais.group(1)
    pedidos: list[str] = []

    def _responder(request):
        cursor = parse_qs(urlparse(request.url).query).get("cursor", [""])[0]
        pedidos.append(cursor)
        if len(pedidos) > _LIMITE_DE_PAGINAS:
            raise AssertionError("a paginação de movimentações não parou")
        corpo = primeira if not cursor else segunda_pagina.replace("CURSOR_INICIAL", cursor_inicial)
        return 200, {"Content-Type": _HTML}, corpo

    responses.add(
        responses.GET,
        f"{BASE}cposg/search.do",
        body=load_sample("tjsp", f"acordao/modal_incidentes/show_{APELACAO}.html"),
        content_type=_HTML,
    )
    responses.add_callback(responses.GET, f"{BASE}cposg/carregarMovimentacoesAjax.do", callback=_responder)
    return pedidos


@responses.activate
def test_cursor_repetido_para_a_paginacao(tmp_path, mocker):
    mocker.patch("time.sleep")
    segunda = re.sub(
        r'data-cursor="[^"]+"', 'data-cursor="CURSOR_INICIAL"', load_sample("tjsp", _MOVIMENTACOES.format(1))
    )
    pedidos = _registrar_paginacao(segunda)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(RespostaInesperadaError, match=f"cdProcesso {APELACAO} repetiu o cursor") as erro:
        tjsp.baixar_acordao_por_processo(CNJ, "01/01/2000")

    assert pedidos[1] in str(erro.value)
    assert len(pedidos) == 2


@responses.activate
def test_pagina_vazia_que_anuncia_outra_para_a_paginacao(tmp_path, mocker):
    mocker.patch("time.sleep")
    vazia = (
        '<table><tr id="metaPaginaMovimentacoes" style="display:none" '
        'data-tem-mais-paginas="true" data-cursor="CURSOR_SEGUINTE"></tr></table>'
    )
    pedidos = _registrar_paginacao(vazia)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(RespostaInesperadaError, match="veio sem movimentações e com cursor 'CURSOR_SEGUINTE'"):
        tjsp.baixar_acordao_por_processo(CNJ, "01/01/2000")

    assert len(pedidos) == 2


def _apelacao_com_o_acordao_dos_embargos(pagina: BeautifulSoup) -> None:
    """Registra ``pagina`` como as movimentações da apelação de ``embargos_no_incidente``.

    O ``verificarAcessoMovimentacao.do`` da apelação responde com o do
    acórdão dos embargos (documento 10). Registra também as rotas do cenário.
    """
    responses.add(
        responses.GET, f"{BASE}cposg/carregarMovimentacoesAjax.do", content_type=_HTML, body=str(pagina),
        match=[responses.matchers.query_param_matcher({"cdProcesso": APELACAO_INCIDENTE})],
    )
    responses.add(
        responses.GET, f"{BASE}cposg/verificarAcessoMovimentacao.do", content_type=_HTML,
        body=load_sample("tjsp", f"acordao/embargos_no_incidente/verificar_acesso_{EMBARGOS_INCIDENTE}_10.html"),
        match=[responses.matchers.query_param_matcher({"cdProcesso": APELACAO_INCIDENTE}, strict_match=False)],
    )
    registrar_rota_acordao("tjsp", "embargos_no_incidente", BASE, "cposg/")


def _pagina_dos_embargos_sem_a_primeira_linha() -> BeautifulSoup:
    pagina = BeautifulSoup(
        load_sample("tjsp", f"acordao/embargos_no_incidente/movimentacoes_{EMBARGOS_INCIDENTE}_0.html"), "html.parser"
    )
    pagina.select("tr.movimentacaoProcesso")[0].decompose()
    return pagina


@responses.activate
def test_empate_de_data_entre_incidentes_fica_com_o_primeiro_da_busca_e_avisa(tmp_path, mocker, caplog):
    # A apelação responde com a página real dos embargos sem a primeira linha:
    # os dois incidentes ficam com acórdão em 27/11, o empate que a data não
    # resolve. Sem a linha, o acórdão da apelação fica em ``ordem`` 0 e o dos
    # embargos em 1: comparar ``ordem`` entre incidentes escolheria os
    # embargos, e a regra escolhe a apelação, listada antes na busca.
    mocker.patch("time.sleep")
    _apelacao_com_o_acordao_dos_embargos(_pagina_dos_embargos_sem_a_primeira_linha())
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with caplog.at_level(logging.WARNING, logger="juscraper.courts._esaj.acordao"):
        caminho = tjsp.baixar_acordao_por_processo(CNJ_INCIDENTE, "25/11/2026")

    assert caminho.endswith(f"_{APELACAO_INCIDENTE}_10.pdf")
    assert _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento") == [
        (APELACAO_INCIDENTE, "10"), (EMBARGOS_INCIDENTE, "10"),
    ]
    assert f"o incidente {EMBARGOS_INCIDENTE} também tem acórdão em 27/11/2026" in caplog.text


@responses.activate
def test_empate_pula_outro_documento_do_dia_no_incidente_escolhido_e_avisa_do_seguinte(tmp_path, mocker, caplog):
    # A apelação ganha, acima do acórdão, uma cópia da linha com o documento
    # 11: na ordem das candidatas, ele vem logo depois do escolhido. Documento
    # do próprio incidente não é empate e não encerra a checagem: os embargos,
    # do mesmo dia, ainda são consultados.
    mocker.patch("time.sleep")
    pagina = _pagina_dos_embargos_sem_a_primeira_linha()
    acordao = pagina.select("tr.movimentacaoProcesso")[0]
    copia = BeautifulSoup(str(acordao), "html.parser").select_one("tr")
    assert copia is not None
    link = copia.select_one("a.linkMovVincProc")
    assert link is not None
    assert link["cddocumento"] == "10"
    link["cddocumento"], link["href"] = "11", "#?cdDocumento=11"
    acordao.insert_before(copia)
    _apelacao_com_o_acordao_dos_embargos(pagina)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with caplog.at_level(logging.WARNING, logger="juscraper.courts._esaj.acordao"):
        caminho = tjsp.baixar_acordao_por_processo(CNJ_INCIDENTE, "25/11/2026")

    assert caminho.endswith(f"_{APELACAO_INCIDENTE}_10.pdf")
    assert _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento") == [
        (APELACAO_INCIDENTE, "10"), (EMBARGOS_INCIDENTE, "10"),
    ]
    assert f"o incidente {EMBARGOS_INCIDENTE} também tem acórdão em 27/11/2026" in caplog.text


def _monocratica_com_o_acordao_da_apelacao(verificar_acesso: dict) -> None:
    """A monocrática responde com a própria página 0 e a linha do acórdão da apelação (30/10, documento 31).

    A linha entra depois da primeira (04/11), na ordem de data da página.

    ``verificar_acesso`` são os argumentos da resposta ao ``verificarAcessoMovimentacao.do``
    da monocrática. Registra também as rotas de ``modal_incidentes``, depois das trocas.
    """
    pagina = BeautifulSoup(
        load_sample("tjsp", f"acordao/modal_incidentes/movimentacoes_{MONOCRATICA}_0.html"), "html.parser"
    )
    acordao = BeautifulSoup(load_sample("tjsp", _MOVIMENTACOES.format(1)), "html.parser").select(
        "tr.movimentacaoProcesso"
    )[0]
    link = acordao.select_one("a.linkMovVincProc")
    assert link is not None
    assert link["cddocumento"] == "31"
    pagina.select("tr.movimentacaoProcesso")[0].insert_after(acordao)
    responses.add(
        responses.GET, f"{BASE}cposg/carregarMovimentacoesAjax.do", content_type=_HTML,
        body=str(pagina),
        match=[responses.matchers.query_param_matcher({"cdProcesso": MONOCRATICA})],
    )
    responses.add(
        responses.GET, f"{BASE}cposg/verificarAcessoMovimentacao.do", **verificar_acesso,
        match=[responses.matchers.query_param_matcher({"cdProcesso": MONOCRATICA}, strict_match=False)],
    )
    registrar_rota_acordao("tjsp", "modal_incidentes", BASE, "cposg/")


@responses.activate
def test_falha_de_rede_na_checagem_do_empate_nao_custa_o_acordao_escolhido(tmp_path, mocker):
    mocker.patch("time.sleep")
    _monocratica_com_o_acordao_da_apelacao({"body": requests.ConnectionError("sem rede")})
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    caminho = tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    assert caminho.endswith(f"_{APELACAO}_31.pdf")
    assert Path(caminho).exists()
    assert (MONOCRATICA, "31") in _consultas("verificarAcessoMovimentacao.do", "cdProcesso", "cdDocumento")


@responses.activate
def test_documento_com_senha_no_mesmo_dia_em_outro_incidente_avisa(tmp_path, mocker, caplog):
    mocker.patch("time.sleep")
    _monocratica_com_o_acordao_da_apelacao({
        "status": 403,
        "body": load_sample("tjac", "acordao/dois_acordaos/verificar_acesso_P0000213J0000_10.html"),
    })
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with caplog.at_level(logging.WARNING, logger="juscraper.courts._esaj.acordao"):
        caminho = tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    assert caminho.endswith(f"_{APELACAO}_31.pdf")
    assert f"o incidente {MONOCRATICA} tem documento com senha em 30/10/2026" in caplog.text


@responses.activate
def test_sleep_time_separa_cada_pedido_da_linha(tmp_path, mocker):
    dormir = mocker.patch("time.sleep")
    # Relógio que anda 0,1 s a cada leitura: entre o carimbo de um pedido e a
    # conferência do seguinte passam 0,1 s, e a espera só completa os 0,4 s restantes.
    relogio = itertools.count(100.0, 0.1)
    mocker.patch("juscraper.core.intervalo.time.monotonic", side_effect=lambda: next(relogio))
    registrar_rota_acordao("tjsp", "modal_incidentes", BASE, "cposg/")
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=0.5)

    tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    esperas = [c.args[0] for c in dormir.call_args_list]
    assert len(esperas) == len(responses.calls) - 1
    assert esperas == pytest.approx([0.4] * len(esperas))


def _trocar_busca(corpo: str) -> None:
    responses.replace(responses.GET, f"{BASE}cposg/search.do", body=corpo, content_type=_HTML)


@responses.activate
def test_listagem_de_processos_abre_cada_um_pelo_show_do(tjsp):
    """A listagem (``#listagemDeProcessos``) segue como o modal: um ``show.do`` por processo.

    Antes, só o ``cposg_download`` a tratava; o acórdão parava com
    ``resposta_inesperada``.
    """
    links = "".join(
        f'<a class="linkProcesso" href="/cposg/show.do?processo.codigo={cd}">{cd}</a>'
        for cd in (APELACAO, EMBARGOS, MONOCRATICA)
    )
    _trocar_busca(f'<html><body><div id="listagemDeProcessos">{links}</div></body></html>')

    caminho = tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    assert caminho.endswith(f"15028704820208260161_{APELACAO}_31.pdf")
    assert _consultas("show.do", "processo.codigo") == [(APELACAO,), (EMBARGOS,), (MONOCRATICA,)]


@responses.activate
def test_modal_sem_incidente_para_em_vez_de_dizer_que_nao_ha_acordao(tjsp):
    """O modal sem nenhum ``cdProcesso`` não vira processo sem movimentações (antes, ``sem_acordao``)."""
    _trocar_busca('<html><body><div id="modalIncidentes"></div></body></html>')

    with pytest.raises(RespostaInesperadaError, match="abriu o modal de incidentes sem nenhum processo") as erro:
        tjsp.baixar_acordao_por_processo(CNJ, "28/10/2026")

    assert erro.value.motivo == "resposta_inesperada"
    assert rotas_enviadas() == ["search.do"]


@responses.activate
def test_show_do_do_incidente_com_pagina_de_erro_para_em_vez_de_ler_incidente_vazio(tmp_path, mocker):
    """O ``show.do`` que responde 200 com a página de erro do eSAJ não vira incidente sem movimentações."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{BASE}cposg/search.do",
        body=load_sample("tjsp", "acordao/modal_incidentes/search.html"), content_type=_HTML,
    )
    responses.add(
        responses.GET, f"{BASE}cposg/show.do",
        body=load_sample("tjsp", "cposg/show.html"), content_type=_HTML,
    )
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(RespostaInesperadaError, match="não é a página do processo RI") as erro:
        tjsp.baixar_acordao_por_processo(CNJ, "01/01/2000")

    assert erro.value.motivo == "resposta_inesperada"
    assert rotas_enviadas() == ["search.do", "show.do"]


@responses.activate
def test_primeira_pagina_de_movimentacoes_de_outro_tipo_para(tmp_path, mocker):
    """A página de erro no lugar da primeira página de movimentações não vira processo sem movimentações."""
    mocker.patch("time.sleep")
    responses.add(
        responses.GET, f"{BASE}cposg/search.do",
        body=load_sample("tjsp", f"acordao/modal_incidentes/show_{APELACAO}.html"),
        content_type=_HTML,
    )
    responses.add(
        responses.GET, f"{BASE}cposg/carregarMovimentacoesAjax.do",
        body=load_sample("tjsp", "cposg/show.html"), content_type=_HTML,
    )
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.raises(RespostaInesperadaError, match="a página 1 veio sem #tabelaMovimentacoesAjax"):
        tjsp.baixar_acordao_por_processo(CNJ, "01/01/2000")


@pytest.mark.integration
def test_baixar_acordao_por_processo_ao_vivo(tmp_path):
    """O acórdão dos embargos ainda no incidente, como no sample ``embargos_no_incidente``."""
    caminho = jus.scraper("tjsp").baixar_acordao_por_processo(CNJ_INCIDENTE, "25/11/2026", diretorio=str(tmp_path))

    assert Path(caminho).read_bytes().startswith(b"%PDF")


@pytest.mark.integration
def test_baixar_acordaos_por_processo_ao_vivo(tmp_path):
    """O acórdão da apelação, como no sample ``modal_incidentes``."""
    cjsg = pd.DataFrame({"processo": [CNJ], "data_julgamento": ["21/09/2026"]})

    resultado = jus.scraper("tjsp").baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
