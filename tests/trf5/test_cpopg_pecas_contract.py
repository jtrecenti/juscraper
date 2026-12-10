"""Offline contract tests for ``TRF5Scraper.cpopg(download_pecas=True, ...)``.

Mirrors the other PJe JSF suite: TRF1 and TRF5 share the same
``documentoSemLoginHTML.seam?ca=...&idProcessoDoc=...`` URL shape.
"""
from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.courts._trf.download import extract_documento_urls
from tests._helpers import chamadas_para, load_sample, load_sample_bytes, params_enviados, url_enviada

# O TRF5 serve o formulário e o detalhe em latin-1, com este cabeçalho; os
# samples guardam os bytes crus.
HTML_LATIN1 = "text/html;charset=ISO-8859-1"
LIST_URL = "https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/listView.seam"
DETAIL_URL = (
    "https://pje1g.trf5.jus.br/pjeconsulta/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/listView.seam"
)
DOC_URL = (
    "https://pje1g.trf5.jus.br/pjeconsulta/"
    "ConsultaPublica/DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
)
# Corpo da peça: o visualizador real (``peca.html``, gravado por
# ``tests/fixtures/capture/trf5.py``), que o download confere pelo link
# "Gerar PDF" e grava sem mudar um byte.
DOCUMENTO = load_sample_bytes("trf5", "cpopg/peca.html")


def test_extract_documento_urls_finds_all_pecas_in_detail() -> None:

    detail = load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1")
    urls = extract_documento_urls(detail)
    assert len(urls) >= 1
    ids = [d for _, d in urls]
    assert len(ids) == len(set(ids))


def test_extract_documento_urls_empty_when_no_pecas() -> None:

    assert extract_documento_urls("<html><body>nada</body></html>") == []


def test_cpopg_default_does_not_download_pecas(tmp_path) -> None:
    scraper = jus.scraper("trf5", sleep_time=0, download_path=str(tmp_path))
    import inspect

    sig = inspect.signature(scraper.cpopg)
    assert sig.parameters["download_pecas"].default is False


@responses.activate
def test_cpopg_with_download_pecas_writes_files_and_adds_column(tmp_path) -> None:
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
    )
    responses.add(
        responses.GET,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/detail_normal.html"),
        content_type=HTML_LATIN1,
    )

    n_pecas = len(
        extract_documento_urls(
            load_sample_bytes("trf5", "cpopg/detail_normal.html").decode("latin-1")
        )
    )
    for _ in range(n_pecas):
        _peca()

    scraper = jus.scraper("trf5", sleep_time=0)
    df = scraper.cpopg(
        "08000350720234058000", download_pecas=True, diretorio=tmp_path
    )
    assert "pecas" in df.columns
    saved = df.iloc[0]["pecas"]
    assert len(saved) == n_pecas
    for p in saved:
        assert Path(p).is_file()


@responses.activate
def test_peca_redirecionada_ao_formulario_nao_vira_arquivo(tmp_path) -> None:
    """Com o token ``ca`` vencido, o PJe redireciona a peça ao formulário de busca (visto no TRF5 em 28/11/2026).

    Antes, o formulário era gravado como a peça; agora a peça vai para
    ``pecas_falhas`` com ``resposta_inesperada`` e o processo segue com o detalhe.
    """
    detail = load_sample_bytes("trf5", "cpopg/detail_normal.html")
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", "cpopg/search_one_result.html"))
    responses.add(responses.GET, DETAIL_URL, body=detail, content_type=HTML_LATIN1)
    responses.add(responses.GET, DOC_URL, status=302, headers={"Location": LIST_URL})
    (id_peca,) = [doc_id for _, doc_id in extract_documento_urls(detail.decode("latin-1"))]

    with pytest.warns(UserWarning, match="pecas_falhas"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(
            "00584573120254058000", download_pecas=True, diretorio=str(tmp_path)
        )

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["processo"] == "0058457-31.2025.4.05.8000"
    assert row["pecas"] == []
    assert row["pecas_falhas"] == [{"id": id_peca, "motivo_falha": "resposta_inesperada"}]
    assert not any(tmp_path.rglob("*.html"))


# Sessão expirada no meio das peças. Visto no TRF5 em 28/11/2026: com a sessão
# expirada (ou o token ``ca`` de outra sessão), a peça volta 302 para
# ``login.seam?cid=...``, que volta 302 para o formulário de busca
# (``peca_sessao_expirada.html``, gravado por ``tests/fixtures/capture/trf5.py``).
# Na sessão nova, o ``ca`` antigo continua redirecionado: o detalhe refeito dá
# outro ``ca`` à mesma peça (o mesmo ``idProcessoDoc``).
LOGIN_URL = "https://pje1g.trf5.jus.br/pjeconsulta/login.seam"
# O processo do detalhe paginado (24 movimentações em 2 páginas, 2 peças).
CNJ_PAGINADO = "08102157820254058300"


def _pedidos() -> list[str]:
    """A etapa de cada pedido enviado, na ordem, com os saltos dos redirecionamentos."""
    etapas = {
        ("GET", LIST_URL): "formulario",
        ("POST", LIST_URL): "busca",
        ("GET", DETAIL_URL): "detalhe",
        ("POST", DETAIL_URL): "pagina",
        ("GET", DOC_URL): "peca",
        ("GET", LOGIN_URL): "login",
    }
    return [etapas[(str(c.request.method), url_enviada(c.request).split("?")[0])] for c in responses.calls]


def _formulario() -> None:
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )


def _busca(sample: str = "search_one_result.html") -> None:
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", f"cpopg/{sample}"))


def _detalhe_paginado(detalhe: bytes) -> None:
    """O detalhe com o paginador das movimentações e a página 2 dele."""
    responses.add(responses.GET, DETAIL_URL, body=detalhe, content_type=HTML_LATIN1)
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"),
        content_type="text/xml;charset=UTF-8",
    )


def _peca(status: int = 200, body: bytes = DOCUMENTO) -> None:
    responses.add(responses.GET, DOC_URL, status=status, body=body, content_type="text/html")


def _peca_redirecionada_ao_login() -> None:
    """A peça com a sessão expirada: 302 para o login, 302 para o formulário de busca."""
    responses.add(responses.GET, DOC_URL, status=302, headers={"Location": f"{LOGIN_URL}?cid=1015723"})
    responses.add(responses.GET, LOGIN_URL, status=302, headers={"Location": LIST_URL})
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/peca_sessao_expirada.html"),
        content_type=HTML_LATIN1,
    )


@responses.activate
def test_peca_com_sessao_expirada_renova_a_sessao_e_baixa_as_que_faltam(tmp_path) -> None:
    """A peça redirecionada ao login renova a sessão, refaz busca e detalhe e é pedida com o ``ca`` novo.

    Antes, a peça redirecionada e as seguintes iam para ``pecas_falhas`` com
    ``resposta_inesperada``, e só o CNJ seguinte renovava a sessão. A peça já
    baixada não é pedida de novo.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (ca_1, id_1), (ca_2, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    # O detalhe da sessão nova dá outro ``ca`` a cada peça.
    ca_novo = "f" * len(ca_2)
    detalhe_novo = detalhe.replace(ca_1.encode(), b"e" * len(ca_1)).replace(ca_2.encode(), ca_novo.encode())
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca()
    _peca_redirecionada_ao_login()
    _formulario()
    _busca()
    _detalhe_paginado(detalhe_novo)
    _peca()

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["pecas_falhas"] == []
    assert [Path(p).name for p in row["pecas"]] == [f"{id_1}.html", f"{id_2}.html"]
    assert _pedidos() == [
        "formulario", "busca", "detalhe", "pagina", "peca",
        "peca", "login", "formulario",
        "formulario", "busca", "detalhe", "pagina", "peca",
    ]
    assert [params_enviados(r)["ca"] for r in chamadas_para(DOC_URL)] == [ca_1, ca_2, ca_novo]


@responses.activate
def test_peca_com_sessao_expirada_de_novo_vai_para_pecas_falhas(tmp_path) -> None:
    """Se a sessão renovada também volta expirada, a peça e as seguintes vão para ``pecas_falhas``.

    As seguintes não são pedidas, e não há segunda renovação. Antes, cada
    peça seguinte era pedida com o ``ca`` antigo, que não vale em sessão
    nenhuma, e voltava redirecionada ao login: 3 pedidos certos de falhar
    por peça.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (_, id_1), (_, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca_redirecionada_ao_login()
    _formulario()
    _busca("search_sessao_expirada.html")

    with pytest.warns(UserWarning, match=f"peça {id_2}: resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert len(row["movimentacoes"]) == 24
    assert row["pecas"] == []
    assert row["pecas_falhas"] == [
        {"id": id_1, "motivo_falha": "resposta_inesperada"},
        {"id": id_2, "motivo_falha": "resposta_inesperada"},
    ]
    assert _pedidos() == [
        "formulario", "busca", "detalhe", "pagina",
        "peca", "login", "formulario",
        "formulario", "busca",
    ]
    assert not any(tmp_path.rglob("*.html"))


@responses.activate
def test_peca_fora_do_detalhe_refeito_vai_para_pecas_falhas_sem_pedido(tmp_path) -> None:
    """A peça que o detalhe da sessão renovada não traz sai sem pedido; as outras são baixadas com o ``ca`` novo.

    Antes, ela era pedida de novo com o ``ca`` antigo, que não vale na sessão
    nova.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (ca_1, id_1), (ca_2, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    ca_novo = "f" * len(ca_2)
    # O detalhe da sessão nova não tem o link da 1ª peça e dá outro ``ca`` à 2ª.
    link_1 = f"documentoSemLoginHTML.seam?ca={ca_1}&amp;idProcessoDoc={id_1}".encode()
    assert link_1 in detalhe
    detalhe_novo = detalhe.replace(link_1, b"").replace(ca_2.encode(), ca_novo.encode())
    assert extract_documento_urls(detalhe_novo.decode("latin-1")) == [(ca_novo, id_2)]
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca_redirecionada_ao_login()
    _formulario()
    _busca()
    _detalhe_paginado(detalhe_novo)
    _peca()

    with pytest.warns(UserWarning, match=f"peça {id_1}: resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert row["pecas_falhas"] == [{"id": id_1, "motivo_falha": "resposta_inesperada"}]
    assert [Path(p).name for p in row["pecas"]] == [f"{id_2}.html"]
    assert _pedidos() == [
        "formulario", "busca", "detalhe", "pagina",
        "peca", "login", "formulario",
        "formulario", "busca", "detalhe", "pagina", "peca",
    ]
    assert [params_enviados(r)["ca"] for r in chamadas_para(DOC_URL)] == [ca_1, ca_novo]


@responses.activate
def test_pecas_sem_ca_na_sessao_renovada_avisam_uma_vez_no_log(tmp_path, caplog) -> None:
    """Sem ``ca`` de nenhuma peça no detalhe refeito, o log avisa uma vez, na primeira, e nenhuma é pedida de novo."""
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    documentos = extract_documento_urls(detalhe.decode("latin-1"))
    (_, id_1), (_, id_2) = documentos
    detalhe_novo = detalhe
    for ca, doc_id in documentos:
        link = f"documentoSemLoginHTML.seam?ca={ca}&amp;idProcessoDoc={doc_id}".encode()
        assert link in detalhe
        detalhe_novo = detalhe_novo.replace(link, b"")
    assert extract_documento_urls(detalhe_novo.decode("latin-1")) == []
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca_redirecionada_ao_login()
    _formulario()
    _busca()
    _detalhe_paginado(detalhe_novo)

    with (
        caplog.at_level(logging.WARNING, logger="juscraper._trf"),
        pytest.warns(UserWarning, match=f"peça {id_2}: resposta_inesperada"),
    ):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    assert df.iloc[0]["pecas_falhas"] == [
        {"id": id_1, "motivo_falha": "resposta_inesperada"},
        {"id": id_2, "motivo_falha": "resposta_inesperada"},
    ]
    assert len(chamadas_para(DOC_URL)) == 1
    sem_ca = [r.getMessage() for r in caplog.records if "sem ca da peça" in r.getMessage()]
    assert len(sem_ca) == 1
    assert sem_ca[0].startswith(f"TRF5: sem ca da peça {id_1} do {CNJ_PAGINADO} ")


@responses.activate
def test_retomada_pede_de_novo_o_processo_com_peca_que_falhou_e_so_a_peca_que_falta(tmp_path) -> None:
    """A peça de falha passageira deixa o processo para a retomada, que baixa só ela; a já gravada não é pedida.

    Antes, o processo ficava na pasta como pronto, e a peça nunca era pedida
    de novo. Na terceira chamada, com tudo gravado, nada é pedido.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (_, id_1), (_, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    pasta, diretorio = tmp_path / "retomada", tmp_path / "pecas"
    trf5 = jus.scraper("trf5", sleep_time=0)

    def consultar():
        return trf5.cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(diretorio), retomada=pasta)

    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca()
    responses.add(responses.GET, DOC_URL, body=requests.ConnectionError("caiu"))
    with pytest.warns(UserWarning, match=rf"peça {id_2}: conexao"):
        primeira = consultar()
    assert primeira.iloc[0]["pecas_falhas"] == [{"id": id_2, "motivo_falha": "conexao"}]
    assert primeira.iloc[0]["motivo_falha"] is None

    responses.reset()
    _busca()  # a sessão já tem o formulário
    _detalhe_paginado(detalhe)
    _peca(body=DOCUMENTO + b"<!-- segunda -->")
    segunda = consultar()

    assert _pedidos() == ["busca", "detalhe", "pagina", "peca"]
    assert params_enviados(chamadas_para(DOC_URL)[0])["idProcessoDoc"] == id_2
    assert segunda.iloc[0]["pecas"] == [str(diretorio / CNJ_PAGINADO / f"{i}.html") for i in (id_1, id_2)]
    assert segunda.iloc[0]["pecas_falhas"] == []
    assert (diretorio / CNJ_PAGINADO / f"{id_1}.html").read_bytes() == DOCUMENTO

    responses.reset()
    pd.testing.assert_frame_equal(consultar(), segunda)
    assert not responses.calls


@responses.activate
def test_peca_ja_baixada_nao_e_pedida_de_novo_sem_retomada(tmp_path) -> None:
    """Repetir a chamada no mesmo ``diretorio`` pede o processo, mas não a peça já gravada (arquivo não vazio)."""
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (_, id_1), (_, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    (tmp_path / CNJ_PAGINADO).mkdir()
    (tmp_path / CNJ_PAGINADO / f"{id_1}.html").write_bytes(b"<html>anterior</html>")
    (tmp_path / CNJ_PAGINADO / f"{id_2}.html").write_bytes(b"")
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca()

    df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    assert [params_enviados(r)["idProcessoDoc"] for r in chamadas_para(DOC_URL)] == [id_2]
    assert df.iloc[0]["pecas"] == [str(tmp_path / CNJ_PAGINADO / f"{i}.html") for i in (id_1, id_2)]
    assert (tmp_path / CNJ_PAGINADO / f"{id_1}.html").read_bytes() == b"<html>anterior</html>"
    assert (tmp_path / CNJ_PAGINADO / f"{id_2}.html").read_bytes() == DOCUMENTO


@responses.activate
def test_pagina_de_erro_no_endereco_da_peca_nao_e_gravada_e_e_pedida_de_novo(tmp_path) -> None:
    """A página de erro do PJe servida no endereço da peça vai para ``pecas_falhas``, sem arquivo.

    Antes, a peça era conferida só pelo endereço final: a página de erro
    (``peca_erro.html``) virava o arquivo da peça e, por não estar vazia,
    nunca mais era pedida (``arquivo_ja_baixado``). Agora a chamada seguinte
    pede a peça de novo e grava o visualizador.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    (_, id_1), (_, id_2) = extract_documento_urls(detalhe.decode("latin-1"))
    trf5 = jus.scraper("trf5", sleep_time=0)
    _formulario()
    _busca()
    _detalhe_paginado(detalhe)
    _peca()
    _peca(body=load_sample_bytes("trf5", "cpopg/peca_erro.html"))

    with pytest.warns(UserWarning, match=f"peça {id_2}: resposta_inesperada"):
        primeira = trf5.cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    assert primeira.iloc[0]["pecas_falhas"] == [{"id": id_2, "motivo_falha": "resposta_inesperada"}]
    assert not (tmp_path / CNJ_PAGINADO / f"{id_2}.html").exists()

    responses.reset()
    _busca()  # a sessão já tem o formulário
    _detalhe_paginado(detalhe)
    _peca()
    segunda = trf5.cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    assert [params_enviados(r)["idProcessoDoc"] for r in chamadas_para(DOC_URL)] == [id_2]
    assert segunda.iloc[0]["pecas"] == [str(tmp_path / CNJ_PAGINADO / f"{i}.html") for i in (id_1, id_2)]
    assert (tmp_path / CNJ_PAGINADO / f"{id_2}.html").read_bytes() == DOCUMENTO


# Sessão renovada que expira de novo (#859). O ``detail_paginated.html`` do
# TRF5 tem 2 peças; os contratos abaixo precisam de 4, e as 2 a mais entram
# como links do visualizador num comentário antes do ``</body>``, que é onde
# ``extract_documento_urls`` as acha.


def _com_mais_duas_pecas(detalhe: bytes, ca_base: str) -> tuple[bytes, list[tuple[str, str]]]:
    """O detalhe com 2 links de peça a mais, e o ``(ca, idProcessoDoc)`` das 4 peças, na ordem."""
    (_, id_2) = extract_documento_urls(detalhe.decode("latin-1"))[-1]
    extras = [(ca_base[:-1] + str(k), str(int(id_2) + k)) for k in (1, 2)]
    links = "".join(f"documentoSemLoginHTML.seam?ca={ca}&amp;idProcessoDoc={doc_id} " for ca, doc_id in extras)
    novo = detalhe.replace(b"</body>", f"<!-- {links}--></body>".encode(), 1)
    documentos = extract_documento_urls(novo.decode("latin-1"))
    assert len(documentos) == 4
    return novo, documentos


def _renovacao_que_da_certo(detalhe: bytes) -> tuple[list[str], list[str]]:
    """A 1ª peça redirecionada ao login, a sessão renovada e a 1ª peça baixada com o ``ca`` novo.

    Devolve os ``ca`` da sessão nova e os ids das 4 peças.
    """
    antigo, documentos = _com_mais_duas_pecas(detalhe, "a" * 48)
    # O detalhe da sessão nova dá outro ``ca`` a cada peça.
    (ca_1, _), (ca_2, _) = documentos[:2]
    novo, documentos_novos = _com_mais_duas_pecas(
        detalhe.replace(ca_1.encode(), b"e" * len(ca_1)).replace(ca_2.encode(), b"f" * len(ca_2)), "b" * 48
    )
    _formulario()
    _busca()
    _detalhe_paginado(antigo)
    _peca_redirecionada_ao_login()
    _formulario()
    _busca()
    _detalhe_paginado(novo)
    _peca()
    cas_novos = [ca for ca, _ in documentos_novos]
    assert [d for _, d in documentos_novos] == [d for _, d in documentos]
    assert not set(cas_novos) & {ca for ca, _ in documentos}
    return cas_novos, [d for _, d in documentos]


@responses.activate
def test_duas_pecas_seguidas_redirecionadas_depois_da_renovacao_encerram_as_restantes(tmp_path, caplog) -> None:
    """Depois de uma renovação certa, a 2ª peça seguida redirecionada ao login encerra as peças do processo.

    Ela e as restantes vão para ``pecas_falhas`` com ``resposta_inesperada``,
    sem pedido, com uma linha de log, e o processo sai
    ``resposta_inesperada``, motivo passageiro: a ``retomada`` pede o
    processo de novo, só com as peças que faltam. Antes, cada peça restante
    era pedida e custava 3 pedidos certos de falhar (peça, ``login.seam`` e
    formulário).
    """
    pasta, diretorio = tmp_path / "retomada", tmp_path / "pecas"
    trf5 = jus.scraper("trf5", sleep_time=0)
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    cas_novos, (id_1, id_2, id_3, id_4) = _renovacao_que_da_certo(detalhe)
    _peca_redirecionada_ao_login()
    _peca_redirecionada_ao_login()

    with (
        caplog.at_level(logging.WARNING, logger="juscraper"),
        pytest.warns(UserWarning, match="resposta_inesperada"),
    ):
        df = trf5.cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(diretorio), retomada=pasta)

    row = df.iloc[0]
    assert row["motivo_falha"] == "resposta_inesperada"
    assert row["processo"] == "0810215-78.2025.4.05.8300"
    assert row["pecas"] == [str(diretorio / CNJ_PAGINADO / f"{id_1}.html")]
    assert row["pecas_falhas"] == [{"id": i, "motivo_falha": "resposta_inesperada"} for i in (id_2, id_3, id_4)]
    assert _pedidos() == [
        "formulario", "busca", "detalhe", "pagina",
        "peca", "login", "formulario",
        "formulario", "busca", "detalhe", "pagina", "peca",
        "peca", "login", "formulario",
        "peca", "login", "formulario",
    ]
    assert [params_enviados(r)["ca"] for r in chamadas_para(DOC_URL)][1:] == cas_novos[:3]
    encerramento = [r.getMessage() for r in caplog.records if "as peças do processo param aqui" in r.getMessage()]
    assert len(encerramento) == 1
    assert f"peça {id_3} do {CNJ_PAGINADO} é a 2ª seguida redirecionada ao login" in encerramento[0]

    responses.reset()
    _busca()  # a sessão renovada já tem o formulário
    _detalhe_paginado(_com_mais_duas_pecas(detalhe, "c" * 48)[0])
    for _ in range(3):
        _peca()
    segunda = trf5.cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(diretorio), retomada=pasta)

    assert [params_enviados(r)["idProcessoDoc"] for r in chamadas_para(DOC_URL)] == [id_2, id_3, id_4]
    assert segunda.iloc[0]["motivo_falha"] is None
    assert segunda.iloc[0]["pecas_falhas"] == []
    assert len(segunda.iloc[0]["pecas"]) == 4


@responses.activate
def test_peca_redirecionada_isolada_depois_da_renovacao_nao_encerra_as_boas(tmp_path) -> None:
    """Uma peça redirecionada ao login entre peças boas, depois da renovação, falha sozinha.

    A conta das seguidas zera a cada peça baixada: a 2ª e a 4ª peça,
    redirecionadas com a 3ª baixada entre elas, vão para ``pecas_falhas``, e
    a 3ª é baixada. A peça redirecionada pode ser a própria peça (sob
    sigilo, por exemplo), e não a sessão.
    """
    detalhe = load_sample_bytes("trf5", "cpopg/detail_paginated.html")
    _, (id_1, id_2, id_3, id_4) = _renovacao_que_da_certo(detalhe)
    _peca_redirecionada_ao_login()
    _peca()
    _peca_redirecionada_ao_login()

    with pytest.warns(UserWarning, match=f"peça {id_4}: resposta_inesperada"):
        df = jus.scraper("trf5", sleep_time=0).cpopg(CNJ_PAGINADO, download_pecas=True, diretorio=str(tmp_path))

    row = df.iloc[0]
    assert row["motivo_falha"] is None
    assert [Path(p).name for p in row["pecas"]] == [f"{id_1}.html", f"{id_3}.html"]
    assert row["pecas_falhas"] == [{"id": i, "motivo_falha": "resposta_inesperada"} for i in (id_2, id_4)]
    assert [params_enviados(r)["idProcessoDoc"] for r in chamadas_para(DOC_URL)] == [id_1, id_1, id_2, id_3, id_4]
