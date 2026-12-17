"""Offline contract tests for TRF5 ``cpopg`` (PJe consulta pública).

Same shape as the TJPE contracts (``_trf`` family). Distinct from the TJPE
suite to keep sample fixtures and matchers independent — TRF5 ships
different form field IDs (``j_id162`` vs ``j_id165``).
"""
from __future__ import annotations

import tempfile

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._trf.base import _Consulta
from juscraper.courts._trf.parse import COLUNAS_DETALHE, parse_detail
from tests._helpers import (
    assert_unknown_kwarg_raises,
    corpo_form_parcial_matcher,
    load_sample,
    load_sample_bytes,
    url_enviada,
)

# O TRF5 serve o formulário e o detalhe em latin-1, com este cabeçalho; os
# samples guardam os bytes crus.
HTML_LATIN1 = "text/html;charset=ISO-8859-1"
LIST_URL = "https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam"
DETAIL_URL = (
    "https://pje1g.trf5.jus.br/pjeconsulta/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
)


@responses.activate
def test_cpopg_returns_dataframe_with_canonical_columns() -> None:
    """Happy path: one CNJ → one row with parties, movements and documents."""
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/form_initial.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_one_result.html"),
        content_type="text/xml; charset=utf-8",
        match=[
            corpo_form_parcial_matcher(
                {
                    "fPP:numProcesso-inputNumeroProcessoDecoration:"
                    "numProcesso-inputNumeroProcesso": "0058457-31.2025.4.05.8000",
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
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )

    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg("00584573120254058000")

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
        "movimentacoes",
        "documentos",
    }
    assert expected <= set(df.columns)
    row = df.iloc[0]
    assert row["id_cnj"] == "00584573120254058000"
    assert row["processo"] == "0058457-31.2025.4.05.8000"
    # Órgão e endereço vêm em negrito num painel de rótulo vazio.
    assert row["orgao_julgador"] == "Ambiente do Centro de Conciliação de Maceió"
    assert row["endereco_orgao"] == "Avenida Menino Marcelo, Serraria, MACEIó - AL - CEP: 57046-000"  # grafia da fonte
    # TRF5 sample has 2 active polo (party + lawyer) and 1 passive (defendant).
    assert isinstance(row["polo_ativo"], list) and len(row["polo_ativo"]) >= 1
    assert isinstance(row["polo_passivo"], list) and len(row["polo_passivo"]) >= 1


@responses.activate
def test_cpopg_missing_process_keeps_detail_columns_empty() -> None:
    """CNJ ausente sai numa linha com ``id_cnj``, sem pedir o detalhe.

    As colunas do detalhe continuam no DataFrame, vazias, mesmo quando
    nenhum CNJ do lote foi lido (#442: o notebook selecionava
    ``df[["processo", "classe", "orgao_julgador"]]`` e caía em ``KeyError``).
    """
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/form_initial.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_no_results.html"),
    )

    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg("00000000020994050000")
    assert len(df) == 1
    assert df.iloc[0]["id_cnj"] == "00000000020994050000"
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj", "motivo_falha"]
    assert all(v is None for v in df[list(COLUNAS_DETALHE)].to_numpy().ravel())
    assert df.iloc[0]["motivo_falha"] is None


@responses.activate
def test_cpopg_lote_sem_nenhuma_resposta_mantem_colunas_do_detalhe() -> None:
    """Falha de requisição em todo o lote: colunas do detalhe vazias, motivo na linha."""
    responses.add(responses.GET, LIST_URL, status=404)

    scraper = jus.scraper("trf5", sleep_time=0)
    with pytest.warns(UserWarning, match="http_404"):
        df = scraper.cpopg(["00000000020994050000", "00584573120254058000"])
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj", "motivo_falha"]
    assert list(df["motivo_falha"]) == ["http_404", "http_404"]
    assert all(v is None for v in df[list(COLUNAS_DETALHE)].to_numpy().ravel())


def test_cpopg_parse_sem_html_mantem_colunas_do_detalhe() -> None:
    """``cpopg_parse`` só com ``None`` sai com as colunas do detalhe vazias."""
    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg_parse([None], ["00000000020994050000"])
    assert len(df) == 1
    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj"]
    assert all(v is None for v in df[list(COLUNAS_DETALHE)].to_numpy().ravel())


def test_colunas_detalhe_sao_as_chaves_de_parse_detail() -> None:
    """``COLUNAS_DETALHE`` acompanha o registro de ``parse_detail``, na mesma ordem."""
    record = parse_detail(load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1"))
    assert tuple(record) == COLUNAS_DETALHE


@pytest.mark.parametrize("metodo", ["cpopg", "cpopg_download"])
def test_cpopg_rejects_unknown_kwargs(metodo: str) -> None:
    """Kwarg desconhecido vira ``TypeError`` que cita o método público chamado."""
    scraper = jus.scraper("trf5", sleep_time=0)
    assert_unknown_kwarg_raises(
        getattr(scraper, metodo), "magistrado", "00584573120254058000", rotulo=f"TRF5Scraper.{metodo}"
    )


@responses.activate
def test_cpopg_download_recusa_os_parametros_das_pecas() -> None:
    """``cpopg_download`` não baixa peças: pedir peças vira ``TypeError``, sem requisição."""
    scraper = jus.scraper("trf5", sleep_time=0)
    assert_unknown_kwarg_raises(
        scraper.cpopg_download, ["download_pecas", "diretorio"], "00584573120254058000",
        rotulo="TRF5Scraper.cpopg_download",
    )
    with pytest.raises(TypeError, match=r"\(para baixar as peças, use cpopg\(\.\.\., download_pecas=True\)\)$"):
        scraper.cpopg_download("00584573120254058000", download_pecas=True)


def test_cpopg_download_aceita_os_valores_padrao_das_pecas(mocker) -> None:
    """``download_pecas=False`` e ``diretorio=None`` não pedem nada e seguem aceitos."""
    scraper = jus.scraper("trf5", sleep_time=0)
    consultar = mocker.patch.object(scraper, "_consultar", return_value=_Consulta("<html/>", None, [], []))
    htmls = scraper.cpopg_download("00584573120254058000", download_pecas=False, diretorio=None)
    assert htmls == ["<html/>"]
    consultar.assert_called_once_with("00584573120254058000", None)


def test_cpopg_avisa_diretorio_sem_download_pecas(mocker, tmp_path) -> None:
    """``diretorio`` sem ``download_pecas=True`` não baixa peças: o pedido vira aviso, em vez de sumir."""
    scraper = jus.scraper("trf5", sleep_time=0)
    consultar = mocker.patch.object(scraper, "_consultar", return_value=_Consulta(None, None, [], []))
    diretorio = tmp_path / "pecas"
    mkdtemp = mocker.spy(tempfile, "mkdtemp")
    with pytest.warns(UserWarning, match=r"^TRF5Scraper\.cpopg: diretorio=.*passe download_pecas=True\.$") as avisos:
        df = scraper.cpopg("00584573120254058000", diretorio=str(diretorio))
    assert len(avisos) == 1, "o aviso vem só do schema; o client não repete a regra"
    assert avisos[0].filename == __file__
    consultar.assert_called_once_with("00584573120254058000", None)
    assert "pecas" not in df.columns
    assert not diretorio.exists()
    # Sem peças, o diretório temporário padrão não é criado.
    mkdtemp.assert_not_called()


@responses.activate
def test_cpopg_batch_continues_after_download_error() -> None:
    """Erro de rede num CNJ não derruba o batch — vira linha só com ``id_cnj``."""
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/form_initial.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(responses.POST, LIST_URL, body=ConnectionError("kaboom"))
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_one_result.html"),
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )

    scraper = jus.scraper("trf5", sleep_time=0)
    # ConnectionError nativo, e não o do requests: fora do vocabulário de motivos.
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = scraper.cpopg(["00000000020994050000", "00584573120254058000"])
    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert list(df["id_cnj"]) == ["00000000020994050000", "00584573120254058000"]
    assert pd.isna(df.iloc[0].get("processo")) or df.iloc[0].get("processo") is None
    assert df.iloc[1]["processo"] == "0058457-31.2025.4.05.8000"


@responses.activate
def test_cpopg_batch_continues_after_parse_error(monkeypatch) -> None:
    """Erro no parser de um item vira linha só com ``id_cnj`` e o batch segue."""
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/form_initial.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_one_result.html"),
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )
    responses.add(
        responses.POST,
        LIST_URL,
        body=load_sample("trf5", "cpopg/search_one_result.html"),
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )

    # ``parse_detail`` é resolvido no namespace de ``_trf.base`` (onde
    # ``cpopg_parse`` o chama).
    from juscraper.courts._trf import base as trf_base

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
        df = scraper.cpopg(["00584573120254058000", "00584573120254058001"])
    assert list(df["motivo_falha"]) == ["resposta_inesperada", None]
    assert list(df["id_cnj"]) == ["00584573120254058000", "00584573120254058001"]
    assert pd.isna(df.iloc[0].get("processo")) or df.iloc[0].get("processo") is None
    assert df.iloc[1]["processo"] == "0058457-31.2025.4.05.8000"


# Conferência de cada resposta (docs/_dev/contagem-e-conferencia.md > Conferência de cada resposta).
# Os samples de erro são o que o TRF5 devolveu com HTTP 200 em 28/11/2026
# (``tests/fixtures/capture/trf5.py``): o redirecionamento Ajax para o login
# numa sessão sem o cookie do formulário e o "Acesso negado!" do detalhe com
# um token ``ca`` que não é de nenhuma busca.

# O processo do detalhe paginado (24 movimentações, 2 páginas de 15).
CNJ_PAGINADO = "08102157820254058300"


def _registrar_ate_o_detalhe(detalhe: str, tribunal: str = "trf5") -> None:
    """Formulário e busca com um resultado do TRF5, e o sample ``detalhe`` de ``tribunal`` como detalhe."""
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(
        responses.GET, DETAIL_URL, body=load_sample_bytes(tribunal, f"cpopg/{detalhe}"), content_type=HTML_LATIN1
    )


def _pedidos() -> list[str]:
    """A etapa de cada pedido enviado, na ordem: ``formulario``, ``busca``, ``detalhe`` ou ``pagina``."""
    etapas = {
        ("GET", LIST_URL): "formulario",
        ("POST", LIST_URL): "busca",
        ("GET", DETAIL_URL): "detalhe",
        ("POST", DETAIL_URL): "pagina",
    }
    return [etapas[(str(c.request.method), url_enviada(c.request).split("?")[0])] for c in responses.calls]


def _motivo_do_cpopg(cnj: str) -> str | None:
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(cnj)
    assert all(v is None for v in df[list(COLUNAS_DETALHE)].to_numpy().ravel())
    motivo: str | None = df.iloc[0]["motivo_falha"]
    return motivo


@responses.activate
def test_cpopg_busca_com_sessao_expirada_nao_vira_processo_ausente() -> None:
    """O redirecionamento para o login sai ``resposta_inesperada`` se a sessão renovada também expira.

    Antes, a busca sem token ``ca`` era lida como processo ausente da
    consulta pública, com ``motivo_falha`` ``None``. A sessão é renovada uma
    vez só por CNJ: um formulário novo e uma segunda busca, sem terceira.
    """
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_sessao_expirada.html"))
    assert _motivo_do_cpopg("00584573120254058000") == "resposta_inesperada"
    assert _pedidos() == ["formulario", "busca", "formulario", "busca"]


@responses.activate
def test_cpopg_renova_a_sessao_expirada_na_busca_e_o_lote_segue() -> None:
    """A busca que volta como o redirecionamento para o login renova a sessão, e o CNJ e os seguintes saem lidos.

    Antes, o raspador guardava os ids do formulário da primeira sessão e não a
    reabria: expirada a sessão no meio do lote, todos os CNJs seguintes saíam
    ``resposta_inesperada``.
    """
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_sessao_expirada.html"))
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(
        responses.GET, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/detail_normal.html"), content_type=HTML_LATIN1
    )

    df = jus.scraper("trf5", sleep_time=0).cpopg(["00584573120254058000", "00584573120254058000"])

    assert list(df["motivo_falha"]) == [None, None]
    assert list(df["processo"]) == ["0058457-31.2025.4.05.8000"] * 2
    assert _pedidos() == ["formulario", "busca", "formulario", "busca", "detalhe", "busca", "detalhe"]


@responses.activate
def test_cpopg_detalhe_acesso_negado_nao_vira_linha_vazia() -> None:
    """O "Acesso negado!" do detalhe (token ``ca`` vencido), com HTTP 200, sai ``resposta_inesperada``.

    Antes, a página virava uma linha com o detalhe todo ``None`` e sem motivo.
    """
    _registrar_ate_o_detalhe("detail_acesso_negado.html")
    assert _motivo_do_cpopg("00584573120254058000") == "resposta_inesperada"


@responses.activate
def test_cpopg_paginado_junta_a_pagina_2_das_movimentacoes() -> None:
    """As 24 movimentações do detalhe paginado: 15 do detalhe e 9 da página 2 do paginador."""
    _registrar_ate_o_detalhe("detail_paginated.html")
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"),
        content_type="text/xml;charset=UTF-8",
        match=[corpo_form_parcial_matcher({"j_id146:j_id561:j_id562": "2"})],
    )

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO)

    movimentacoes = df.iloc[0]["movimentacoes"]
    assert len(movimentacoes) == 24
    assert len({(m["data"], m["descricao"]) for m in movimentacoes}) == 24
    assert df.iloc[0]["motivo_falha"] is None


@responses.activate
def test_cpopg_pagina_2_com_sessao_expirada_nao_vira_detalhe_menor() -> None:
    """A página 2 que volta como redirecionamento para o login derruba o processo.

    Antes, o fragmento sem linhas era juntado ao detalhe, que saía com as 15
    movimentações da página 1 das 24, sem aviso.
    """
    _registrar_ate_o_detalhe("detail_paginated.html")
    responses.add(responses.POST, DETAIL_URL, body=load_sample("trf5", "cpopg/movs_page_sessao_expirada.html"))
    assert _motivo_do_cpopg(CNJ_PAGINADO) == "resposta_inesperada"
    assert _pedidos() == ["formulario", "busca", "detalhe", "pagina"] * 2


@responses.activate
def test_cpopg_renova_a_sessao_expirada_na_pagina_2() -> None:
    """A página 2 que volta como o redirecionamento para o login renova a sessão e refaz o CNJ desde a busca."""
    _registrar_ate_o_detalhe("detail_paginated.html")
    responses.add(responses.POST, DETAIL_URL, body=load_sample("trf5", "cpopg/movs_page_sessao_expirada.html"))
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"),
        content_type="text/xml;charset=UTF-8",
    )

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO)

    assert df.iloc[0]["motivo_falha"] is None
    assert len(df.iloc[0]["movimentacoes"]) == 24
    assert _pedidos() == ["formulario", "busca", "detalhe", "pagina"] * 2


def _buscas(*samples: str) -> None:
    """O formulário (em toda sessão), o detalhe e as buscas, na ordem, cada uma com ``search_<sample>.html``."""
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(
        responses.GET, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/detail_normal.html"), content_type=HTML_LATIN1
    )
    for sample in samples:
        responses.add(responses.POST, LIST_URL, body=load_sample("trf5", f"cpopg/search_{sample}.html"))


CNJS = ["00584573120254058000"] * 4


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


CNJ_AUSENTE = "00000000020994050000"


def _interromper(_request):
    raise KeyboardInterrupt


def _formulario() -> None:
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )


@responses.activate
def test_cpopg_com_retomada_interrompido_retoma_sem_pedir_de_novo(tmp_path) -> None:
    """Família ``_trf``: cada CNJ vai para a pasta como a linha do ``cpopg``; a retomada pede só o que falta."""
    cnjs = [CNJ_AUSENTE, CNJS[0]]
    trf5 = jus.scraper("trf5", sleep_time=0)
    _formulario()
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_no_results.html"))
    responses.add_callback(responses.POST, LIST_URL, callback=_interromper)
    pasta = tmp_path / "retomada"
    with pytest.raises(KeyboardInterrupt):
        trf5.cpopg(cnjs, retomada=pasta)
    assert trf5.cpopg_parse(str(pasta))["id_cnj"].tolist() == [CNJ_AUSENTE]

    responses.reset()
    _registrar_ate_o_detalhe("detail_normal.html")
    resultado = trf5.cpopg(cnjs, retomada=pasta)
    assert _pedidos().count("busca") == 1

    responses.reset()
    _formulario()
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_no_results.html"))
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(
        responses.GET, DETAIL_URL, body=load_sample_bytes("trf5", "cpopg/detail_normal.html"), content_type=HTML_LATIN1
    )
    sem_pasta = jus.scraper("trf5", sleep_time=0).cpopg(cnjs)
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)
    assert resultado["processo"].tolist()[1] == "0058457-31.2025.4.05.8000"
