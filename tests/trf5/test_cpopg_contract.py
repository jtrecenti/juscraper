"""Offline contract tests for TRF5 ``cpopg`` (PJe consulta pública).

Same shape as the TJPE contracts (``_trf`` family). Distinct from the TJPE
suite to keep sample fixtures and matchers independent — TRF5 ships
different form field IDs (``j_id162`` vs ``j_id165``).
"""
from __future__ import annotations

import re
import tempfile

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._trf import base as trf_base
from juscraper.courts._trf.base import _Consulta
from juscraper.courts._trf.parse import COLUNAS_DETALHE, parse_detail
from tests._helpers import assert_unknown_kwarg_raises, corpo_form_parcial_matcher, load_sample, load_sample_bytes
from tests.trf5._cpopg import (
    CNJ,
    CNJ_AUSENTE,
    CNJ_PAGINADO,
    DETAIL_URL,
    LIST_URL,
    PROCESSO,
    _busca,
    _buscas,
    _detalhe,
    _formulario,
    _pagina_2,
    _pedidos,
    registrar_ate_o_detalhe,
)


def _assert_detalhe_vazio(df: pd.DataFrame) -> None:
    """As colunas do detalhe sem valor: ``NaT`` na de data, que passou pelo conversor, e ``None`` nas demais."""
    for coluna in COLUNAS_DETALHE:
        vazio = pd.NaT if coluna.startswith("data") else None
        assert all(valor is vazio for valor in df[coluna]), coluna


@responses.activate
def test_cpopg_returns_dataframe_with_canonical_columns() -> None:
    """Happy path: one CNJ → one row with parties, movements and documents."""
    _formulario()
    _busca(
        content_type="text/xml; charset=utf-8",
        match=[
            corpo_form_parcial_matcher(
                {
                    "fPP:numProcesso-inputNumeroProcessoDecoration:"
                    "numProcesso-inputNumeroProcesso": PROCESSO,
                    "AJAXREQUEST": "_viewRoot",
                    "fPP:j_id244": "fPP:j_id244",
                    # Desde 11/2026 o TRF5 usa o autocomplete ``classeJudicial``
                    # e o bloco de datas, como o resto da família.
                    "fPP:j_id189:classeJudicial": "",
                    "fPP:j_id189:sgbClasseJudicial_selection": "",
                    "fPP:dataAutuacaoDecoration:dataAutuacaoInicioInputDate": "",
                    "fPP:dataAutuacaoDecoration:dataAutuacaoFimInputDate": "",
                },
            ),
        ],
    )
    _detalhe()

    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg(CNJ)

    assert isinstance(df, pd.DataFrame)
    assert len(df) == 1
    expected = {
        "id_cnj",
        "processo",
        "classe",
        "assunto",
        "data_distribuicao",
        "orgao_julgador",
        "polo_ativo",
        "polo_passivo",
        "outros_interessados",
        "movimentacoes",
        "documentos",
    }
    assert expected <= set(df.columns)
    row = df.iloc[0]
    assert row["id_cnj"] == CNJ
    assert row["processo"] == PROCESSO
    # Órgão e endereço vêm em negrito num painel de rótulo vazio.
    assert row["orgao_julgador"] == "Ambiente do Centro de Conciliação de Maceió"
    assert row["endereco_orgao"] == "Avenida Menino Marcelo, Serraria, MACEIó - AL - CEP: 57046-000"  # grafia da fonte
    # TRF5 sample has 2 active polo (party + lawyer) and 1 passive (defendant).
    assert isinstance(row["polo_ativo"], list)
    assert len(row["polo_ativo"]) >= 1
    assert isinstance(row["polo_passivo"], list)
    assert len(row["polo_passivo"]) >= 1


@responses.activate
def test_cpopg_missing_process_keeps_detail_columns_empty() -> None:
    """CNJ ausente sai numa linha com ``id_cnj``, sem pedir o detalhe.

    As colunas do detalhe continuam no DataFrame, vazias, mesmo quando
    nenhum CNJ do lote foi lido (#442: o notebook selecionava
    ``df[["processo", "classe", "orgao_julgador"]]`` e caía em ``KeyError``).
    """
    _formulario()
    _busca("search_no_results.html")

    scraper = jus.scraper("trf5", sleep_time=0)
    with pytest.warns(UserWarning, match=rf"^TRF5Scraper\.cpopg: .*{CNJ_AUSENTE}: nao_encontrado"):
        df = scraper.cpopg(CNJ_AUSENTE)
    assert len(df) == 1
    assert df.iloc[0]["id_cnj"] == CNJ_AUSENTE
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj", "motivo_falha"]
    _assert_detalhe_vazio(df)
    assert df.iloc[0]["motivo_falha"] == "nao_encontrado"


@pytest.mark.parametrize("pasta", [None, "retomada"])
@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download", "vinculos"])
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate
def test_aviso_do_ausente_diz_se_o_pje_1x_foi_consultado(metodo: str, pasta: str | None, tmp_path) -> None:
    """O ``cpopg`` procura também no PJe 1.x, e o ``vinculos`` não: o aviso de cada um diz isso."""
    _formulario()
    _busca("search_no_results.html")

    onde = "o vinculos não consulta o 1.x" if metodo == "vinculos" else "nem a consulta do PJe 2.x nem a do PJe 1.x"
    with pytest.warns(UserWarning, match=rf"^TRF5Scraper\.{metodo}: .*: nao_encontrado\. .*{re.escape(onde)}"):
        getattr(jus.scraper("trf5", sleep_time=0), metodo)(CNJ_AUSENTE, retomada=pasta and tmp_path / pasta)


@responses.activate
def test_cpopg_lote_sem_nenhuma_resposta_mantem_colunas_do_detalhe() -> None:
    """Falha de requisição em todo o lote: colunas do detalhe vazias, motivo na linha."""
    responses.add(responses.GET, LIST_URL, status=404)

    scraper = jus.scraper("trf5", sleep_time=0)
    with pytest.warns(UserWarning, match="http_404"):
        df = scraper.cpopg([CNJ_AUSENTE, CNJ])
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj", "motivo_falha"]
    assert list(df["motivo_falha"]) == ["http_404", "http_404"]
    _assert_detalhe_vazio(df)


def test_cpopg_parse_sem_html_mantem_colunas_do_detalhe() -> None:
    """``cpopg_parse`` só com ``None`` sai com as colunas do detalhe vazias."""
    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg_parse([None], [CNJ_AUSENTE])
    assert len(df) == 1
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj"]
    _assert_detalhe_vazio(df)


def test_colunas_detalhe_sao_as_chaves_de_parse_detail() -> None:
    """``COLUNAS_DETALHE`` acompanha o registro de ``parse_detail``, na mesma ordem."""
    record = parse_detail(load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1"))
    assert tuple(record) == COLUNAS_DETALHE


@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download"])
def test_cpopg_rejects_unknown_kwargs(metodo: str) -> None:
    """Kwarg desconhecido vira ``TypeError`` que cita o método público chamado."""
    scraper = jus.scraper("trf5", sleep_time=0)
    assert_unknown_kwarg_raises(
        getattr(scraper, metodo), "magistrado", CNJ, rotulo=f"TRF5Scraper.{metodo}"
    )


@responses.activate
def test_cpopg_download_recusa_os_parametros_das_pecas() -> None:
    """``cpopg_download`` não baixa peças: pedir peças vira ``TypeError``, sem requisição."""
    scraper = jus.scraper("trf5", sleep_time=0)
    assert_unknown_kwarg_raises(
        scraper.cpopg_download, ["download_pecas", "diretorio"], CNJ,
        rotulo="TRF5Scraper.cpopg_download",
    )
    with pytest.raises(TypeError, match=r"\(para baixar as peças, use cpopg\(\.\.\., download_pecas=True\)\)$"):
        scraper.cpopg_download(CNJ, download_pecas=True)


def test_cpopg_download_aceita_os_valores_padrao_das_pecas(mocker) -> None:
    """``download_pecas=False`` e ``diretorio=None`` não pedem nada e seguem aceitos."""
    scraper = jus.scraper("trf5", sleep_time=0)
    consultar = mocker.patch.object(scraper, "_consultar", return_value=_Consulta("<html/>", None, [], []))
    htmls = scraper.cpopg_download(CNJ, download_pecas=False, diretorio=None)
    assert htmls == ["<html/>"]
    consultar.assert_called_once_with(CNJ, None)


def test_cpopg_avisa_diretorio_sem_download_pecas(mocker, tmp_path) -> None:
    """``diretorio`` sem ``download_pecas=True`` não baixa peças: o pedido vira aviso, em vez de sumir."""
    scraper = jus.scraper("trf5", sleep_time=0)
    consultar = mocker.patch.object(scraper, "_consultar", return_value=_Consulta(None, None, [], []))
    diretorio = tmp_path / "pecas"
    mkdtemp = mocker.spy(tempfile, "mkdtemp")
    with pytest.warns(UserWarning, match=r"^TRF5Scraper\.cpopg: diretorio=.*passe download_pecas=True\.$") as avisos:
        df = scraper.cpopg(CNJ, diretorio=str(diretorio))
    assert len(avisos) == 1, "o aviso vem só do schema; o client não repete a regra"
    assert avisos[0].filename == __file__
    consultar.assert_called_once_with(CNJ, None)
    assert "pecas" not in df.columns
    assert not diretorio.exists()
    # Sem peças, o diretório temporário padrão não é criado.
    mkdtemp.assert_not_called()


@responses.activate
def test_cpopg_batch_continues_after_download_error() -> None:
    """Erro de rede num CNJ não derruba o batch — vira linha só com ``id_cnj``."""
    _formulario()
    responses.add(responses.POST, LIST_URL, body=ConnectionError("kaboom"))
    _busca()
    _detalhe()

    scraper = jus.scraper("trf5", sleep_time=0)
    # ConnectionError nativo, e não o do requests: fora do vocabulário de motivos.
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.cpopg([CNJ_AUSENTE, CNJ])
    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert list(df["id_cnj"]) == [CNJ_AUSENTE, CNJ]
    assert pd.isna(df.iloc[0].get("processo")) or df.iloc[0].get("processo") is None
    assert df.iloc[1]["processo"] == PROCESSO


@responses.activate
def test_cpopg_batch_continues_after_parse_error(monkeypatch) -> None:
    """Erro no parser de um item vira linha só com ``id_cnj`` e o batch segue."""
    registrar_ate_o_detalhe()

    # ``parse_detail`` é resolvido no namespace de ``_trf.base`` (onde
    # ``cpopg_parse`` o chama).
    real_parse = trf_base.parse_detail
    calls = {"n": 0}

    def flaky_parse(html):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("HTML inesperado")
        return real_parse(html)

    monkeypatch.setattr(trf_base, "parse_detail", flaky_parse)

    scraper = jus.scraper("trf5", sleep_time=0)
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.cpopg([CNJ, "00584573120254058001"])
    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert list(df["id_cnj"]) == [CNJ, "00584573120254058001"]
    assert pd.isna(df.iloc[0].get("processo")) or df.iloc[0].get("processo") is None
    assert df.iloc[1]["processo"] == PROCESSO


# Conferência de cada resposta.
# Os samples de erro são o que o TRF5 devolveu com HTTP 200 em 28/11/2026
# (``tests/fixtures/capture/trf5.py``): o redirecionamento Ajax para o login
# numa sessão sem o cookie do formulário e o "Acesso negado!" do detalhe com
# um token ``ca`` que não é de nenhuma busca.


def _motivo_do_cpopg(cnj: str) -> str | None:
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(cnj)
    _assert_detalhe_vazio(df)
    motivo: str | None = df.iloc[0]["motivo_falha"]
    return motivo


@responses.activate
def test_cpopg_busca_com_sessao_expirada_nao_vira_processo_ausente() -> None:
    """O redirecionamento para o login sai ``resposta_inesperada`` se a sessão renovada também expira.

    Antes, a busca sem token ``ca`` era lida como processo ausente da
    consulta pública, com ``motivo_falha`` ``None``. A sessão é renovada uma
    vez só por CNJ: um formulário novo e uma segunda busca, sem terceira.
    """
    _buscas("sessao_expirada")
    assert _motivo_do_cpopg(CNJ) == "resposta_inesperada"
    assert _pedidos() == ["formulario", "busca", "formulario", "busca"]


@responses.activate
def test_cpopg_renova_a_sessao_expirada_na_busca_e_o_lote_segue() -> None:
    """A busca que volta como o redirecionamento para o login renova a sessão, e o CNJ e os seguintes saem lidos.

    Antes, o raspador guardava os ids do formulário da primeira sessão e não a
    reabria: expirada a sessão no meio do lote, todos os CNJs seguintes saíam
    ``resposta_inesperada``.
    """
    _buscas("sessao_expirada", "one_result")

    df = jus.scraper("trf5", sleep_time=0).cpopg([CNJ, CNJ_PAGINADO])

    assert list(df["motivo_falha"]) == [None, None]
    assert list(df["processo"]) == [PROCESSO] * 2
    assert _pedidos() == ["formulario", "busca", "formulario", "busca", "detalhe", "busca", "detalhe"]


@responses.activate
def test_cpopg_detalhe_acesso_negado_nao_vira_linha_vazia() -> None:
    """O "Acesso negado!" do detalhe (token ``ca`` vencido), com HTTP 200, sai ``resposta_inesperada``.

    Antes, a página virava uma linha com o detalhe todo ``None`` e sem motivo.
    """
    registrar_ate_o_detalhe("detail_acesso_negado.html")
    assert _motivo_do_cpopg(CNJ) == "resposta_inesperada"


@responses.activate
def test_cpopg_paginado_junta_a_pagina_2_das_movimentacoes() -> None:
    """As 24 movimentações do detalhe paginado: 15 do detalhe e 9 da página 2 do paginador."""
    registrar_ate_o_detalhe("detail_paginated.html")
    _pagina_2(match=[corpo_form_parcial_matcher({"j_id146:j_id561:j_id562": "2"})])

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO)

    movimentacoes = df.iloc[0]["movimentacoes"]
    assert len(movimentacoes) == 24
    assert len({(m["data_hora"], m["descricao"]) for m in movimentacoes}) == 24
    assert df.iloc[0]["motivo_falha"] is None


@responses.activate
def test_cpopg_pagina_2_com_sessao_expirada_nao_vira_detalhe_menor() -> None:
    """A página 2 que volta como redirecionamento para o login derruba o processo.

    Antes, o fragmento sem linhas era juntado ao detalhe, que saía com as 15
    movimentações da página 1 das 24, sem aviso.
    """
    registrar_ate_o_detalhe("detail_paginated.html")
    responses.add(responses.POST, DETAIL_URL, body=load_sample("trf5", "cpopg/movs_page_sessao_expirada.html"))
    assert _motivo_do_cpopg(CNJ_PAGINADO) == "resposta_inesperada"
    assert _pedidos() == ["formulario", "busca", "detalhe", "pagina"] * 2


@responses.activate
def test_cpopg_renova_a_sessao_expirada_na_pagina_2() -> None:
    """A página 2 que volta como o redirecionamento para o login renova a sessão e refaz o CNJ desde a busca."""
    registrar_ate_o_detalhe("detail_paginated.html")
    responses.add(responses.POST, DETAIL_URL, body=load_sample("trf5", "cpopg/movs_page_sessao_expirada.html"))
    _pagina_2()

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["motivo_falha"] is None
    assert len(df.iloc[0]["movimentacoes"]) == 24
    assert _pedidos() == ["formulario", "busca", "detalhe", "pagina"] * 2


CNJS = [CNJ, CNJ_PAGINADO, CNJ_AUSENTE, "0031394-13.2025.4.05.8103"]


@responses.activate
def test_cpopg_encerra_o_lote_quando_a_sessao_renovada_volta_expirada_duas_vezes_seguidas() -> None:
    """Depois de 2 renovações seguidas que voltam expiradas, os CNJs restantes saem sem pedido.

    Antes, cada CNJ do lote custava dois formulários e duas buscas, e saía
    ``resposta_inesperada`` do mesmo jeito.
    """
    _buscas("sessao_expirada")

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJS)

    assert list(df["motivo_falha"]) == ["resposta_inesperada"] * 4
    # O 2º CNJ vai direto à busca, na sessão aberta pela renovação do 1º.
    assert _pedidos() == ["formulario", "busca", "formulario", "busca", "busca", "formulario", "busca"]


@responses.activate
def test_cpopg_renovacao_que_da_certo_zera_a_conta() -> None:
    """Entre duas renovações que falham, uma que dá certo recomeça a conta, e o lote segue."""
    _buscas(
        "sessao_expirada", "sessao_expirada",  # CNJ 1: a renovação falha (1)
        "sessao_expirada", "one_result",  # CNJ 2: a renovação dá certo (0)
        "sessao_expirada", "sessao_expirada",  # CNJ 3: falha (1)
        "sessao_expirada", "sessao_expirada",  # CNJ 4: falha (2), sem CNJ depois
    )

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJS)

    assert list(df["motivo_falha"]) == ["resposta_inesperada", None, "resposta_inesperada", "resposta_inesperada"]
    assert _pedidos().count("busca") == 8


@responses.activate
def test_cpopg_sem_teto_de_renovacoes_consulta_todos_os_cnjs() -> None:
    """``max_renovacoes_falhas_seguidas=None`` não encerra o lote."""
    _buscas("sessao_expirada")

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0, max_renovacoes_falhas_seguidas=None).cpopg(CNJS)

    assert list(df["motivo_falha"]) == ["resposta_inesperada"] * 4
    assert _pedidos() == ["formulario", "busca"] * 2 + ["busca", "formulario", "busca"] * 3


@pytest.mark.parametrize(("valor", "erro"), [(0, ValueError), ("2", TypeError), (2.0, TypeError), (True, TypeError)])
def test_max_renovacoes_falhas_seguidas_invalido(valor: object, erro: type[Exception]) -> None:
    """O teto inválido levanta exatamente ``erro``, com a mensagem começando pelo nome do parâmetro."""
    with pytest.raises(erro, match=r"^max_renovacoes_falhas_seguidas deve ser None ou um inteiro") as exc_info:
        jus.scraper("trf5", max_renovacoes_falhas_seguidas=valor)
    assert type(exc_info.value) is erro


def _interromper(_request):
    raise KeyboardInterrupt


@responses.activate
def test_cpopg_com_retomada_interrompido_retoma_sem_pedir_de_novo(tmp_path) -> None:
    """Família ``_trf``: cada CNJ vai para a pasta como a linha do ``cpopg``; a retomada pede só o que falta."""
    cnjs = [CNJ_AUSENTE, CNJS[0]]
    trf5 = jus.scraper("trf5", sleep_time=0)
    _formulario()
    _busca("search_no_results.html")
    responses.add_callback(responses.POST, LIST_URL, callback=_interromper)
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        trf5.cpopg(cnjs, retomada=pasta)
    assert trf5.cpopg_parse(str(pasta))["id_cnj"].tolist() == [CNJ_AUSENTE]

    responses.reset()
    registrar_ate_o_detalhe()
    with pytest.warns(UserWarning, match=f"{CNJ_AUSENTE}: nao_encontrado"):
        resultado = trf5.cpopg(cnjs, retomada=pasta)
    assert _pedidos().count("busca") == 1  # o ausente é resposta definitiva: não é pedido de novo

    responses.reset()
    _formulario()
    _busca("search_no_results.html")
    _busca()
    _detalhe()
    with pytest.warns(UserWarning, match=f"{CNJ_AUSENTE}: nao_encontrado"):
        sem_pasta = jus.scraper("trf5", sleep_time=0).cpopg(cnjs)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)
    assert resultado["processo"].tolist()[1] == PROCESSO
