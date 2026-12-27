"""Contratos offline do ``cpopg`` do TJPE (PJe ConsultaPública + AWS WAF).

O fluxo de busca, detalhe e parse é o da família ``_trf``, também coberto
pelos contratos do TRF1/TRF5; aqui ficam o que o TJPE tem de próprio: o host,
os IDs JSF do formulário do TJPE e o cookie do AWS WAF obtido só quando o
desafio aparece. Todas as respostas são do PJe de 1º grau do TJPE, gravadas
por ``tests/fixtures/capture/tjpe_cpopg.py``: o processo encontrado é uma
execução fiscal pública de um município contra uma pessoa jurídica.
"""
from __future__ import annotations

import errno
import itertools
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning, ExtraAusenteError, NavegadorIndisponivelError
from juscraper.core.waf import USER_AGENT, WAF_COOKIE
from juscraper.courts._trf.download import extract_documento_urls, extract_form_field_ids
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper
from tests._helpers import (
    assert_unknown_kwarg_raises,
    chamadas_para,
    corpo_form_enviado,
    corpo_form_parcial_matcher,
    load_sample,
    load_sample_bytes,
    relogio_do_intervalo,
    urls_enviadas,
)
from tests.tjpe._cpopg_contract import (
    BASE,
    CNJ,
    DETAIL_URL,
    DOC_URL,
    DOCUMENTO,
    LIST_URL,
    registrar_busca,
    registrar_detalhe,
    registrar_form,
)

SEM_PLAYWRIGHT = ExtraAusenteError("playwright", "navegador", uso="a obtenção do cookie aws-waf-token", tribunal="TJPE")
CNJ_FORMATADO = "0014700-69.2021.8.17.2370"
# Segundo CNJ dos lotes; a busca devolve o mesmo sample.
OUTRO_CNJ = "00000021220248170001"
# O processo de ``detail_paginated.html`` e ``movs_page_2.html``
# (``PAGINATED_CNJ`` do script de captura): 16 movimentações, 15 no detalhe e
# 1 na página 2 do paginador.
CNJ_PAGINADO = "00450700820208172001"
CNJ_PAGINADO_FORMATADO = "0045070-08.2020.8.17.2001"
# O campo do slider das movimentações em ``detail_paginated.html``, com a página pedida.
SLIDER_PAGINA_2 = {"j_id147:j_id562:j_id563": "2"}


@pytest.fixture
def tjpe():
    """``TJPEScraper`` sem pausa entre requisições."""
    return jus.scraper("tjpe", sleep_time=0)


@pytest.fixture
def obter(mocker):
    return mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token", return_value="token-novo"
    )


def _desafio(method: str = responses.GET, url: str = LIST_URL, head_extra: str = ""):
    responses.add(
        method,
        url,
        body=load_sample("tjpe", "cpopg/waf_challenge.html").replace("<head>", "<head>" + head_extra, 1),
        status=202,
        content_type="text/html; charset=UTF-8",
    )


def _ate_o_detalhe_paginado():
    """Formulário, busca e o detalhe com o paginador das movimentações."""
    registrar_form()
    registrar_busca()
    registrar_detalhe("cpopg/detail_paginated.html")


def _pagina_2(sample: str = "cpopg/movs_page_2.html"):
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("tjpe", sample),
        content_type="text/xml;charset=UTF-8",
        match=[corpo_form_parcial_matcher(SLIDER_PAGINA_2)],
    )


@responses.activate
def test_cpopg_sem_desafio_nao_chama_o_playwright(tjpe, obter):
    registrar_form()
    registrar_busca()
    registrar_detalhe()

    df = tjpe.cpopg(CNJ)

    obter.assert_not_called()
    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ
    assert row["processo"] == CNJ_FORMATADO
    assert row["documentos"]
    assert {"classe", "polo_ativo", "movimentacoes", "documentos"} <= set(df.columns)
    enviado = corpo_form_enviado(responses.calls[1].request)
    assert enviado[
        "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso"
    ] == CNJ_FORMATADO
    # IDs JSF do formulário do TJPE, não os do TRF1; ao recapturar, conferir se mudaram.
    assert enviado["fPP:j_id245"] == "fPP:j_id245"
    assert "fPP:j_id163:processoReferenciaInput" in enviado


@responses.activate
def test_cpopg_paginado_junta_a_pagina_2_das_movimentacoes(tjpe, obter):
    """As 16 movimentações do detalhe paginado: 15 do detalhe e 1 da página 2 do paginador do TJPE."""
    _ate_o_detalhe_paginado()
    _pagina_2()

    df = tjpe.cpopg(CNJ_PAGINADO)

    obter.assert_not_called()
    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["processo"] == CNJ_PAGINADO_FORMATADO
    movimentacoes = row["movimentacoes"]
    assert len(movimentacoes) == 16
    assert len({(m["data"], m["descricao"]) for m in movimentacoes}) == 16
    # A linha da página 2 é a mais antiga, a distribuição.
    assert movimentacoes[-1]["descricao"] == "Distribuído por sorteio"


@responses.activate
def test_desafio_na_pagina_2_repete_o_mesmo_post_do_paginador(tjpe, obter):
    """O desafio do WAF no POST do paginador renova o cookie e repete o pedido da página 2, sem perder linhas."""
    _ate_o_detalhe_paginado()
    _desafio(responses.POST, DETAIL_URL)
    _pagina_2()

    df = tjpe.cpopg(CNJ_PAGINADO)

    obter.assert_called_once()
    assert df.iloc[0]["motivo_falha"] is None
    assert len(df.iloc[0]["movimentacoes"]) == 16
    paginas = [r for r in chamadas_para(DETAIL_URL) if r.method == "POST"]
    assert len(paginas) == 2
    assert paginas[0].body == paginas[1].body
    assert f"{WAF_COOKIE}=token-novo" in paginas[1].headers["Cookie"]


@responses.activate
def test_pagina_2_com_sessao_expirada_renova_a_sessao_sem_perder_o_cookie_do_waf(tjpe, obter):
    """A página 2 redirecionada para o login refaz o CNJ desde o formulário, com o ``aws-waf-token``."""
    _desafio()
    _ate_o_detalhe_paginado()
    _pagina_2("cpopg/movs_page_sessao_expirada.html")
    _pagina_2()

    df = tjpe.cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["motivo_falha"] is None
    assert len(df.iloc[0]["movimentacoes"]) == 16
    obter.assert_called_once()
    # O desafio; depois formulário, busca, detalhe e página 2, duas vezes.
    assert [c.request.method for c in responses.calls] == ["GET"] + ["GET", "POST", "GET", "POST"] * 2
    assert len(chamadas_para(DETAIL_URL)) == 4
    assert all(f"{WAF_COOKIE}=token-novo" in c.request.headers["Cookie"] for c in responses.calls[1:])


@responses.activate
def test_processo_ausente_ou_em_segredo_vira_linha_so_com_id_cnj(tjpe):
    registrar_form()
    registrar_busca("cpopg/search_no_results.html")

    with pytest.warns(UserWarning, match=rf"^TJPEScraper\.cpopg: .*{CNJ}: nao_encontrado"):
        df = tjpe.cpopg(CNJ)

    assert df[["id_cnj", "motivo_falha"]].to_numpy().tolist() == [[CNJ, "nao_encontrado"]]
    assert pd.isna(df.iloc[0].get("processo")) or df.iloc[0].get("processo") is None


# O desafio real tem 2,4 KB; o ``<head>`` alongado leva as marcas para além dos 4 KB.
@pytest.mark.parametrize("head_extra", ["", "<meta name='x' content='y'>" * 200], ids=["real", "head longo"])
@responses.activate
def test_desafio_renova_o_cookie_e_repete_a_requisicao(tjpe, obter, head_extra):
    _desafio(head_extra=head_extra)
    registrar_form()
    registrar_busca()
    registrar_detalhe()

    df = tjpe.cpopg(CNJ)

    obter.assert_called_once_with(LIST_URL, tribunal="TJPE")
    assert df.iloc[0]["processo"] is not None
    assert "Cookie" not in responses.calls[0].request.headers
    assert responses.calls[1].request.headers["Cookie"] == f"{WAF_COOKIE}=token-novo"
    assert responses.calls[1].request.url == LIST_URL


@responses.activate
def test_sessao_expirada_renova_a_sessao_sem_perder_o_cookie_do_waf(tjpe, obter):
    """A busca que volta como o redirecionamento para o login refaz o formulário e mantém o ``aws-waf-token``.

    A renovação não apaga os cookies: sem o do WAF, o desafio voltaria e o
    Playwright seria lançado de novo a cada sessão expirada.
    """
    _desafio()
    registrar_form()
    registrar_busca("cpopg/search_sessao_expirada.html")
    registrar_busca()
    registrar_detalhe()

    df = tjpe.cpopg(CNJ)

    assert df.iloc[0]["motivo_falha"] is None
    assert df.iloc[0]["processo"] == CNJ_FORMATADO
    obter.assert_called_once()
    assert [c.request.method for c in responses.calls] == ["GET", "GET", "POST", "GET", "POST", "GET"]
    assert responses.calls[3].request.headers["Cookie"] == f"{WAF_COOKIE}=token-novo"


@responses.activate
def test_desafio_no_meio_da_conversa_repete_o_mesmo_post(tjpe, obter):
    registrar_form()
    _desafio(responses.POST)
    registrar_busca()
    registrar_detalhe()

    df = tjpe.cpopg(CNJ)

    obter.assert_called_once()
    assert df.iloc[0]["processo"] is not None
    posts = [c.request for c in responses.calls if c.request.method == "POST"]
    assert len(posts) == 2
    assert posts[0].body == posts[1].body


@responses.activate
def test_desafio_repetido_depois_da_renovacao_interrompe_o_lote(tjpe, obter):
    _desafio()
    _desafio()

    with pytest.warns(UserWarning, match=r"TJPEScraper\.cpopg: 2 consulta\(s\) de processo falharam"):
        df = tjpe.cpopg([CNJ, CNJ])

    assert list(df["motivo_falha"]) == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    obter.assert_called_once()
    assert len(responses.calls) == 2


@responses.activate
def test_desafio_no_meio_do_lote_preserva_as_linhas_anteriores(tjpe, obter):
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    _desafio(responses.POST)
    _desafio(responses.POST)

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = tjpe.cpopg([CNJ, OUTRO_CNJ, CNJ_PAGINADO])

    assert df.iloc[0]["processo"] is not None
    assert list(df["motivo_falha"]) == [None, "bloqueio_anti_bot", "bloqueio_anti_bot"]
    obter.assert_called_once()
    # form + busca + detalhe + busca desafiada + a mesma busca com o cookie novo.
    assert len(responses.calls) == 5


@responses.activate
def test_sem_playwright_o_erro_chega_ao_usuario(tjpe, mocker):
    mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token",
        side_effect=SEM_PLAYWRIGHT,
    )
    _desafio()

    # Sem a propagação, o ExtraAusenteError viraria linha só com id_cnj, como processo ausente.
    with pytest.raises(ExtraAusenteError, match=r"juscraper\[navegador\]"):
        tjpe.cpopg(CNJ)


@responses.activate
def test_sem_playwright_no_download_das_pecas_o_erro_chega_ao_usuario(tjpe, mocker, tmp_path):
    mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token",
        side_effect=SEM_PLAYWRIGHT,
    )
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    _desafio(url=DOC_URL)

    # Sem a propagação, cada peça viraria warning e ``pecas`` sairia vazia.
    with pytest.raises(ExtraAusenteError, match=r"juscraper\[navegador\]"):
        tjpe.cpopg(CNJ, download_pecas=True, diretorio=str(tmp_path))


@responses.activate
def test_sem_o_chromium_o_erro_chega_ao_usuario_e_nao_vira_bloqueio(tjpe, mocker):
    mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token",
        side_effect=NavegadorIndisponivelError("TJPE", "do Chromium", "playwright install chromium"),
    )
    _desafio()

    with pytest.raises(NavegadorIndisponivelError, match="playwright install chromium"):
        tjpe.cpopg([CNJ, OUTRO_CNJ])


@responses.activate
def test_falha_do_navegador_interrompe_o_lote_sem_relancar(tjpe, mocker):
    obter = mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token",
        side_effect=RuntimeError("O portal do TJPE nao emitiu o cookie aws-waf-token em 60s."),
    )
    _desafio()
    _desafio()

    with pytest.warns(UserWarning, match="bloqueio_anti_bot"):
        df = tjpe.cpopg([CNJ, CNJ])

    assert list(df["motivo_falha"]) == ["bloqueio_anti_bot", "bloqueio_anti_bot"]
    obter.assert_called_once()


@pytest.mark.usefixtures("obter")
@responses.activate
def test_cookie_fica_restrito_ao_host_do_pje(tjpe):
    _desafio()
    registrar_form()
    registrar_busca("cpopg/search_no_results.html")

    with pytest.warns(UserWarning, match="nao_encontrado"):
        tjpe.cpopg(CNJ)

    (cookie,) = [c for c in tjpe._consulta_publica.session.cookies if c.name == WAF_COOKIE]  # noqa: SLF001 - o cookie fica na sessão da consulta pública delegada
    assert cookie.domain == "pje.cloud.tjpe.jus.br"


def test_sessao_usa_o_user_agent_do_navegador_que_resolve_o_desafio():
    scraper = TJPEConsultaPublicaScraper(sleep_time=0)
    assert scraper.session.headers["User-Agent"] == USER_AGENT


def test_cjsg_continua_em_sessao_propria(tjpe):
    consulta = tjpe._consulta_publica  # noqa: SLF001 - o teste confere a consulta pública delegada
    assert isinstance(consulta, TJPEConsultaPublicaScraper)
    assert tjpe.session is not consulta.session
    assert tjpe.session.headers["User-Agent"] != USER_AGENT


@pytest.mark.parametrize(
    "falha",
    [
        pytest.param(1, id="1a_peca-as-seguintes-nao-sao-pedidas"),
        pytest.param(2, id="2a_peca-a-anterior-fica"),
    ],
)
@responses.activate
def test_erro_ao_gravar_peca_encerra_o_lote(tjpe, mocker, tmp_path, caplog, falha):
    """Disco cheio na peça ``falha`` do 1º CNJ: ele sai com o detalhe, as peças já gravadas e o motivo.

    O erro de gravação encerra o lote (matriz de falhas de ``core/failures.py``):
    o 2º CNJ sai com o mesmo motivo, sem pedido. O processo do sample tem duas
    peças: falhar na 1ª mostra que a 2ª não é pedida; falhar na 2ª, que a 1ª
    continua em ``pecas``.
    """
    detalhe = load_sample_bytes("tjpe", "cpopg/detail_normal.html")
    ids = [doc_id for _, doc_id in extract_documento_urls(detalhe.decode("latin-1"))]
    assert len(ids) >= 2
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    for _ in range(falha):
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")
    # A peça vazia de uma coleta anterior conta como não baixada: é pedida, e a gravação que falha não a corta.
    anterior = tmp_path / CNJ / f"{ids[falha - 1]}.html"
    anterior.parent.mkdir()
    anterior.write_bytes(b"")

    gravar = Path.write_bytes
    gravacao = itertools.count(1)

    def disco_cheio(caminho, conteudo):
        if next(gravacao) == falha:
            gravar(caminho, conteudo[:10])  # o disco enche no meio da escrita
            raise OSError(errno.ENOSPC, "No space left on device")
        return gravar(caminho, conteudo)

    mocker.patch.object(Path, "write_bytes", autospec=True, side_effect=disco_cheio)

    with (
        caplog.at_level("WARNING", logger="juscraper._trf"),
        pytest.warns(UserWarning, match="erro_de_gravacao") as avisos,
    ):
        df = tjpe.cpopg([CNJ, OUTRO_CNJ], download_pecas=True, diretorio=str(tmp_path))

    primeiro, segundo = df.iloc[0], df.iloc[1]
    assert primeiro["processo"] is not None
    assert primeiro["motivo_falha"] == "erro_de_gravacao"
    assert [Path(p).stem for p in primeiro["pecas"]] == ids[: falha - 1]
    assert primeiro["pecas_falhas"] == [
        {"id": i, "motivo_falha": "erro_de_gravacao"} for i in ids[falha - 1 :]
    ]
    assert anterior.read_bytes() == b""
    assert not list(anterior.parent.glob("*.tmp"))
    assert segundo["motivo_falha"] == "erro_de_gravacao"
    # As peças seguintes do 1º CNJ e o 2º CNJ não são pedidos.
    assert sum(url.startswith(DOC_URL) for url in urls_enviadas()) == falha
    assert sum(chamada.request.method == "POST" for chamada in responses.calls) == 1  # uma busca só
    assert "No space left on device" in caplog.text
    # Um aviso só, o dos processos: as peças que o erro encerrou não se repetem no das peças.
    (aviso,) = avisos
    assert "consulta(s) de processo" in str(aviso.message)
    assert f"processo {CNJ}: erro_de_gravacao" in str(aviso.message)


@responses.activate
def test_cpopg_download_devolve_o_html_e_cpopg_parse_monta_a_linha_do_cpopg(tjpe, obter):
    """Baixar e parsear em duas etapas dá a mesma tabela do ``cpopg``, sem ``motivo_falha``."""

    def _encontrado_e_ausente():
        registrar_form()
        registrar_busca()
        registrar_detalhe()
        registrar_busca("cpopg/search_no_results.html")

    _encontrado_e_ausente()
    with pytest.warns(UserWarning, match=rf"^TJPEScraper\.cpopg_download: .*{OUTRO_CNJ}: nao_encontrado"):
        htmls = tjpe.cpopg_download([CNJ, OUTRO_CNJ])

    obter.assert_not_called()
    assert htmls == [load_sample_bytes("tjpe", "cpopg/detail_normal.html").decode("latin-1"), None]
    df = tjpe.cpopg_parse(htmls, [CNJ, OUTRO_CNJ])
    assert df.iloc[0]["documentos"]

    responses.reset()
    _encontrado_e_ausente()
    with pytest.warns(UserWarning, match=f"{OUTRO_CNJ}: nao_encontrado"):
        completo = tjpe.cpopg([CNJ, OUTRO_CNJ])
    pd.testing.assert_frame_equal(df, completo.drop(columns="motivo_falha"))


@responses.activate
def test_cpopg_download_bloqueado_pelo_waf_sai_none_com_aviso_do_metodo(tjpe, obter):
    _desafio()
    _desafio()

    with pytest.warns(BloqueioAntiBotWarning, match=r"TJPEScraper\.cpopg_download: 2 consulta"):
        htmls = tjpe.cpopg_download([CNJ, OUTRO_CNJ])

    assert htmls == [None, None]
    obter.assert_called_once()


@responses.activate
def test_cpopg_download_sem_playwright_o_erro_chega_ao_usuario(tjpe, mocker):
    mocker.patch(
        "juscraper.courts.tjpe.consulta_publica.obter_waf_token",
        side_effect=SEM_PLAYWRIGHT,
    )
    _desafio()

    with pytest.raises(ExtraAusenteError, match=r"juscraper\[navegador\]"):
        tjpe.cpopg_download(CNJ)


@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download"])
def test_rejeita_kwarg_desconhecido_citando_o_metodo_publico(tjpe, metodo):
    assert_unknown_kwarg_raises(
        getattr(tjpe, metodo), "filtro_inexistente", CNJ, rotulo=f"TJPEScraper.{metodo}"
    )


def test_cpopg_download_recusa_os_parametros_das_pecas(tjpe):
    """``cpopg_download`` não baixa peças: o pedido vira ``TypeError``, em vez de sumir."""
    assert_unknown_kwarg_raises(
        tjpe.cpopg_download, ["download_pecas", "diretorio"], CNJ, rotulo="TJPEScraper.cpopg_download"
    )
    with pytest.raises(TypeError, match=r"use cpopg\(\.\.\., download_pecas=True\)"):
        tjpe.cpopg_download(CNJ, download_pecas=True)


@responses.activate
def test_cpopg_avisa_diretorio_sem_download_pecas(tjpe, tmp_path):
    """``diretorio`` sem ``download_pecas=True`` vira aviso que cita o ``TJPEScraper``, sem baixar peças."""
    registrar_form()
    registrar_busca()
    registrar_detalhe()  # com peças, que só o download_pecas=True pede
    diretorio = tmp_path / "pecas"
    with pytest.warns(UserWarning, match=r"^TJPEScraper\.cpopg: diretorio=.*passe download_pecas=True\.$") as avisos:
        df = tjpe.cpopg(CNJ, diretorio=str(diretorio))
    # A delegação à consulta pública não desloca o aviso para dentro do juscraper.
    assert len(avisos) == 1, "o aviso vem só do schema; o client não repete a regra"
    assert avisos[0].filename == __file__
    assert chamadas_para(DETAIL_URL)
    assert not chamadas_para(DOC_URL), "nenhuma peça pedida"
    assert "pecas" not in df.columns
    assert not diretorio.exists()


def test_cpopg_parse_recusa_listas_de_tamanhos_diferentes(tjpe):
    with pytest.raises(ValueError, match="same length"):
        tjpe.cpopg_parse([None], [CNJ, OUTRO_CNJ])


def test_mensagem_de_formulario_inesperado_cita_o_tribunal():
    with pytest.raises(RuntimeError, match=r"^TJPE: could not locate"):
        extract_form_field_ids("<html></html>", tribunal="TJPE")


@responses.activate
def test_teto_de_renovacoes_da_sessao_chega_a_consulta_publica(mocker):
    """``max_renovacoes_falhas_seguidas`` do ``TJPEScraper`` vale para a consulta pública que ele cria."""
    relogio_do_intervalo(mocker)
    registrar_form()
    registrar_busca("cpopg/search_sessao_expirada.html")

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("tjpe", max_renovacoes_falhas_seguidas=1).cpopg([CNJ, OUTRO_CNJ])

    assert list(df["motivo_falha"]) == ["resposta_inesperada"] * 2
    # A renovação do 1º CNJ volta expirada e encerra o lote: o 2º não é pedido.
    assert [c.request.method for c in responses.calls] == ["GET", "POST", "GET", "POST"]


@responses.activate
def test_sleep_time_do_construtor_chega_ao_cpopg(mocker):
    """Antes, o ``cpopg`` pausava 1 s entre os CNJs, o default da consulta pública, qualquer que fosse o ``sleep_time``.

    O mesmo valor vale entre as peças; a consulta pública é a dos TRFs.
    """
    pausas = relogio_do_intervalo(mocker)
    for _ in range(2):
        registrar_form()
        registrar_busca()
        registrar_detalhe()

    jus.scraper("tjpe", sleep_time=0.25).cpopg([CNJ, OUTRO_CNJ])

    assert pausas == [0.25]


@responses.activate
def test_download_path_do_construtor_recebe_as_pecas(tmp_path):
    """Sem ``diretorio``, as peças vão para o ``download_path`` do construtor, como nos TRFs."""
    detalhe = load_sample_bytes("tjpe", "cpopg/detail_normal.html").decode("latin-1")
    ids = [d for _, d in extract_documento_urls(detalhe)]
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    for _ in ids:
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")

    df = jus.scraper("tjpe", sleep_time=0, download_path=str(tmp_path)).cpopg(CNJ, download_pecas=True)

    assert df.iloc[0]["pecas"] == [str(tmp_path / CNJ / f"{d}.html") for d in ids]


def test_sleep_time_e_pasta_mudados_depois_da_construcao_valem_no_cpopg(tmp_path):
    """Como nos raspadores sem delegação, ``tjpe.sleep_time = x`` e ``set_download_path`` valem também no ``cpopg``."""
    tjpe = jus.scraper("tjpe")

    tjpe.sleep_time = 0.25
    tjpe.set_download_path(str(tmp_path))

    assert tjpe._consulta_publica.sleep_time == 0.25  # noqa: SLF001 - o ponto é chegar à consulta pública delegada
    assert tjpe._consulta_publica.download_path == str(tmp_path)  # noqa: SLF001 - o ponto é chegar à consulta pública delegada


def test_teto_invalido_levanta_antes_de_criar_a_pasta(tmp_path):
    pasta = tmp_path / "novo"
    with pytest.raises(ValueError, match="max_renovacoes_falhas_seguidas"):
        jus.scraper("tjpe", download_path=str(pasta), max_renovacoes_falhas_seguidas=0)
    assert not pasta.exists()


@responses.activate
def test_peca_com_sessao_expirada_renova_a_sessao_e_baixa_as_que_faltam(tjpe, tmp_path):
    """A peça que o PJe leva ao login do SSO renova a sessão, refaz busca e detalhe e é pedida de novo.

    No TJPE, a peça com a sessão expirada vai 302 para ``login.seam`` e dali
    302 para a página de login do SSO (``peca_sessao_expirada.html``, vista
    em 28/11/2026), e não para o formulário, como no TRF5. Antes, essa peça e
    as seguintes iam para ``pecas_falhas`` com ``resposta_inesperada``.
    """
    sso = "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/auth"
    login = BASE + "login.seam;jsessionid=x.pje-1g-62"
    detalhe = load_sample_bytes("tjpe", "cpopg/detail_normal.html").decode("latin-1")
    ids = [d for _, d in extract_documento_urls(detalhe)]
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")
    responses.add(responses.GET, DOC_URL, status=302, headers={"Location": f"{login}?cid=41028"})
    responses.add(responses.GET, login, status=302, headers={"Location": f"{sso}?client_id=pje-tjpe-1g-cloud"})
    responses.add(
        responses.GET,
        sso,
        body=load_sample_bytes("tjpe", "cpopg/peca_sessao_expirada.html"),
        content_type="text/html;charset=UTF-8",
    )
    registrar_form()
    registrar_busca()
    registrar_detalhe()
    for _ in ids[1:]:
        responses.add(responses.GET, DOC_URL, body=DOCUMENTO, content_type="text/html")

    df = tjpe.cpopg(CNJ, download_pecas=True, diretorio=tmp_path)

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["pecas_falhas"] == []
    assert [Path(p).name for p in row["pecas"]] == [f"{d}.html" for d in ids]
    assert len(chamadas_para(LIST_URL)) == 4  # 2 formulários e 2 buscas
