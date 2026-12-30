"""PDF das decisões monocráticas do TJRR, baixado durante o ``cjsg`` com ``diretorio`` (#1326).

O portal só dá a URL do PDF pelo AJAX ``tabChange`` do acordeão "INTEIRO
TEOR", para a linha que está na página corrente da tabela no servidor, e a URL
expira. O download pede os PDFs de cada página logo depois dela, com o
ViewState da resposta que a trouxe, e confere o processo no nome do arquivo.
"""
from __future__ import annotations

import hashlib
import re
import warnings
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.download import ErroDeGravacaoError
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.html import anexar_json
from juscraper.courts.tjrr.download import _monocraticas as monocraticas_da_pagina
from juscraper.courts.tjrr.parse import ID_DOS_PDFS, cjsg_parse_manager
from tests._helpers import corpo_form_enviado, load_sample, trocar_todas, valor_oculto
from tests.tjrr._helpers import (
    DOCUMENTO_URL,
    get_datatable_id,
    pdf_da_linha,
    processos_das_monocraticas,
    registrar_portal_com_pdfs,
    tabchange,
)

pytestmark = pytest.mark.usefixtures("pausas")

_VIEWSTATE_RE = re.compile(r'ViewState:0"><!\[CDATA\[(.*?)\]\]>', re.DOTALL)
_VIEWSTATE_DA_PAGINA_1 = valor_oculto(load_sample("tjrr", "cjsg/step_02_search.html"), "javax.faces.ViewState")
[_VIEWSTATE_DA_PAGINA_2] = _VIEWSTATE_RE.findall(load_sample("tjrr", "cjsg/step_04_pagina_02_monocraticas.xml"))
[_VIEWSTATE_DO_TABCHANGE] = _VIEWSTATE_RE.findall(load_sample("tjrr", "cjsg/pdf_monocratica_tabchange.xml"))


def _cjsg(pasta: Path, paginas: int | range = range(1, 3), **extra) -> pd.DataFrame:
    df: pd.DataFrame = jus.scraper("tjrr", sleep_time=0).cjsg("dano moral", paginas=paginas, diretorio=pasta, **extra)
    return df


def _monocraticas(df: pd.DataFrame) -> pd.DataFrame:
    """As monocráticas, com o índice da linha na tabela do portal (0 a 19, nas duas páginas)."""
    return df[df["tipo_decisao"] == "monocratica"].reset_index(drop=True)


# As monocráticas dos samples fora de segredo de justiça (17 de 20), as que têm o acordeão do PDF.
_COM_PDF = processos_das_monocraticas()
_EM_SEGREDO = [1, 10, 12]


def _textos(serie: pd.Series) -> list[str | None]:
    return [valor if isinstance(valor, str) else None for valor in serie]


@responses.activate
def test_baixa_o_pdf_de_cada_monocratica_das_duas_paginas(tmp_path):
    registrar_portal_com_pdfs()

    df = _cjsg(tmp_path)

    monocraticas = _monocraticas(df)
    assert len(monocraticas) == 20
    assert sorted(set(range(20)) - {int(i) for i in _COM_PDF}) == _EM_SEGREDO
    for indice, linha in monocraticas.iterrows():
        if str(indice) not in _COM_PDF:  # segredo de justiça: sem acordeão, sem PDF e sem falha
            assert linha["caminho_inteiro_teor"] is None
            continue
        conteudo = pdf_da_linha(str(indice))
        digitos = re.sub(r"\D", "", linha["processo"])
        assert digitos == _COM_PDF[str(indice)]
        nome = f"{digitos}_{hashlib.sha256(conteudo).hexdigest()[:16]}.pdf"
        assert linha["caminho_inteiro_teor"] == str(tmp_path / "inteiro_teor" / nome)
        assert Path(linha["caminho_inteiro_teor"]).read_bytes() == conteudo
    assert monocraticas["motivo_falha"].isna().all()
    acordaos = df[df["tipo_decisao"] == "acordao"]
    assert acordaos[["caminho_inteiro_teor", "motivo_falha"]].isna().all().all()


@responses.activate
def test_pdfs_de_cada_pagina_saem_logo_depois_dela_com_o_viewstate_dela(tmp_path):
    """Página 1: os 10 AJAX com o ViewState da busca, antes da paginação. Página 2: depois da das monocráticas.

    O primeiro AJAX da página 2 vai com o ViewState da paginação das
    monocráticas; os seguintes, com o da resposta ao AJAX anterior.
    """
    registrar_portal_com_pdfs()

    _cjsg(tmp_path)

    pedidos = [(c.request.method, str(c.request.url), corpo_form_enviado(c.request)) for c in responses.calls]
    eventos = [
        "pdf" if url.startswith(DOCUMENTO_URL) else corpo.get("javax.faces.behavior.event", metodo)
        for metodo, url, corpo in pedidos
    ]
    assert eventos == ["GET", "POST", *["tabChange", "pdf"] * 9, "page", "page", *["tabChange", "pdf"] * 8]
    tabchanges = [corpo for _, _, corpo in pedidos if corpo.get("javax.faces.behavior.event") == "tabChange"]
    assert [corpo["javax.faces.ViewState"] for corpo in tabchanges] == (
        [_VIEWSTATE_DA_PAGINA_1] + [_VIEWSTATE_DO_TABCHANGE] * 8
        + [_VIEWSTATE_DA_PAGINA_2] + [_VIEWSTATE_DO_TABCHANGE] * 7
    )
    paginacoes = [corpo for _, _, corpo in pedidos if corpo.get("javax.faces.behavior.event") == "page"]
    assert [corpo["javax.faces.ViewState"] for corpo in paginacoes] == [_VIEWSTATE_DA_PAGINA_1] * 2


@responses.activate
def test_tabchange_manda_o_pedido_do_clique_no_acordeao(tmp_path):
    registrar_portal_com_pdfs()

    _cjsg(tmp_path, paginas=1)

    primeiro = next(
        corpo_form_enviado(c.request) for c in responses.calls
        if corpo_form_enviado(c.request).get("javax.faces.behavior.event") == "tabChange"
    )
    acordeao = f"{get_datatable_id('dataTablePesquisa2')}:0:j_idt260"
    assert {k: v for k, v in primeiro.items() if not k.startswith("formPesquisa:") or k.startswith(acordeao)} == {
        "javax.faces.partial.ajax": "true",
        "javax.faces.source": acordeao,
        "javax.faces.partial.execute": acordeao,
        "javax.faces.behavior.event": "tabChange",
        "javax.faces.partial.event": "tabChange",
        f"{acordeao}_newTab": f"{acordeao}:j_idt262",
        f"{acordeao}_tabindex": "0",
        f"{acordeao}_active": "0",
        "formPesquisa": "formPesquisa",
        "javax.faces.ViewState": _VIEWSTATE_DA_PAGINA_1,
    }
    assert primeiro["formPesquisa:consultaAtual"] == "dano moral"


@responses.activate
def test_pdf_de_outro_processo_nao_e_gravado(tmp_path):
    """O PDF cujo nome traz outro processo é recusado: depois de paginar, o portal já devolveu o de outra linha."""
    registrar_portal_com_pdfs(lambda indice: _COM_PDF["2"] if indice == "0" else _COM_PDF[indice])

    aviso = r"TJRRScraper\.cjsg: 1 .*PDF\(s\) de decisão monocrática.*resposta_inesperada"
    with pytest.warns(UserWarning, match=aviso):
        df = _cjsg(tmp_path)

    primeira = _monocraticas(df).iloc[0]
    assert primeira["caminho_inteiro_teor"] is None
    assert primeira["motivo_falha"] == "resposta_inesperada"
    assert not list((tmp_path / "inteiro_teor").glob(f"{_COM_PDF['0']}_*"))
    assert _monocraticas(df)["caminho_inteiro_teor"].notna().sum() == 16


@responses.activate
def test_resposta_sem_pdf_vira_nao_pdf(tmp_path):
    registrar_portal_com_pdfs()
    responses.replace(responses.GET, DOCUMENTO_URL, body="<html><title>Erro</title></html>", content_type="text/html")

    with pytest.warns(UserWarning, match=r"17 PDF\(s\).*nao_pdf"):
        df = _cjsg(tmp_path)

    monocraticas = _monocraticas(df)
    assert _textos(monocraticas["motivo_falha"]) == [None if i in _EM_SEGREDO else "nao_pdf" for i in range(20)]
    assert monocraticas["caminho_inteiro_teor"].isna().all()


@responses.activate
def test_acordeao_sem_url_do_pdf_vira_resposta_inesperada(tmp_path, mocker):
    sem_args = re.sub(r"<extension.*?</extension>", "", tabchange("0"), flags=re.DOTALL)
    registrar_portal_com_pdfs()
    mocker.patch("tests.tjrr._helpers.tabchange", return_value=sem_args)

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = _cjsg(tmp_path)

    assert not [c for c in responses.calls if str(c.request.url).startswith(DOCUMENTO_URL)]
    motivos = _textos(_monocraticas(df)["motivo_falha"])
    assert motivos == [None if i in _EM_SEGREDO else "resposta_inesperada" for i in range(20)]


def test_monocratica_fora_de_segredo_sem_acordeao_vira_resposta_inesperada():
    """Sem o acordeão, não há de onde pedir o PDF; a linha sai com motivo, e não em silêncio."""
    html = load_sample("tjrr", "cjsg/step_02_search.html")
    sem_acordeao = re.sub(r'class="ui-accordion ', 'class="outra-coisa ', html)
    linhas = monocraticas_da_pagina(sem_acordeao)
    assert [linha.indice for linha in linhas] == ["0", *map(str, range(2, 10))]  # a 1 é de segredo de justiça
    assert all(linha.acordeao is None for linha in linhas)


@responses.activate
def test_erro_de_gravacao_interrompe_a_busca(tmp_path):
    registrar_portal_com_pdfs()
    (tmp_path / "inteiro_teor").write_text("um arquivo no lugar da pasta", encoding="utf-8")

    with pytest.raises(ErroDeGravacaoError):
        _cjsg(tmp_path, paginas=1)


@responses.activate
def test_sem_diretorio_nada_de_pdf_nem_as_colunas():
    registrar_portal_com_pdfs()

    df = jus.scraper("tjrr", sleep_time=0).cjsg("dano moral", paginas=range(1, 3))

    assert not [c for c in responses.calls if str(c.request.url).startswith(DOCUMENTO_URL)]
    assert "caminho_inteiro_teor" not in df.columns
    assert "motivo_falha" not in df.columns


@responses.activate
def test_retomada_refaz_a_pagina_com_pdf_que_falhou(tmp_path):
    """A página gravada com um PDF que falhou é pedida de novo, e o PDF sai na coleta seguinte."""
    registrar_portal_com_pdfs(lambda indice: "0" * 20 if indice == "13" else _COM_PDF[indice])
    pasta = tmp_path / "pasta"
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        primeira = _cjsg(tmp_path, retomada=pasta)
    assert _monocraticas(primeira)["motivo_falha"].notna().sum() == 1
    responses.reset()
    registrar_portal_com_pdfs()

    segunda = _cjsg(tmp_path, retomada=pasta)

    pdfs = [c.request.url for c in responses.calls if str(c.request.url).startswith(DOCUMENTO_URL)]
    # Os 8 da página 2, a da falha, e os 9 da página 1: os dela saem antes de saber se o total mudou.
    assert len(pdfs) == 17
    assert _monocraticas(segunda)["motivo_falha"].isna().all()
    assert _monocraticas(segunda)["caminho_inteiro_teor"].notna().sum() == 17


@responses.activate
def test_portal_que_cai_ao_refazer_a_pagina_deixa_a_gravada(tmp_path):
    """A página com um PDF apagado só sai da pasta quando a nova é gravada.

    Antes, ela saía antes do pedido, e o portal que caía a tirava do resultado parcial.
    """
    registrar_portal_com_pdfs()
    pasta = tmp_path / "pasta"
    gravada = _cjsg(tmp_path, retomada=pasta)
    caminho = _monocraticas(gravada)["caminho_inteiro_teor"].dropna().iloc[-1]
    Path(caminho).unlink()
    responses.reset()  # sem rota registrada, todo pedido falha por conexão

    with pytest.raises(ColetaParcialError) as erro:
        _cjsg(tmp_path, retomada=pasta)

    assert len(erro.value.resultado) == len(gravada)
    registrar_portal_com_pdfs()
    pd.testing.assert_frame_equal(_cjsg(tmp_path, retomada=pasta), gravada)
    assert Path(caminho).exists()


def test_parser_le_o_caminho_e_o_motivo_pelo_indice_da_linha():
    html = load_sample("tjrr", "cjsg/step_02_search.html")
    pdfs = {"0": {"caminho": "a/b</script>.pdf", "motivo": None}, "3": {"caminho": None, "motivo": "nao_pdf"}}
    anotada = anexar_json(html, ID_DOS_PDFS, pdfs)

    df = cjsg_parse_manager([anotada])  # o aviso das falhas é do download, um só no fim

    monocraticas = _monocraticas(df)
    assert _textos(monocraticas["caminho_inteiro_teor"])[:4] == ["a/b</script>.pdf", None, None, None]
    assert _textos(monocraticas["motivo_falha"])[:4] == [None, None, None, "nao_pdf"]
    assert df[df["tipo_decisao"] == "acordao"]["caminho_inteiro_teor"].isna().all()


def test_busca_sem_resultado_traz_as_colunas_do_pdf():
    vazia = anexar_json(load_sample("tjrr", "cjsg/no_results.html"), ID_DOS_PDFS, {})

    df = cjsg_parse_manager([vazia])

    assert df.empty
    assert {"caminho_inteiro_teor", "motivo_falha"} <= set(df.columns)


@responses.activate
def test_retomada_com_falhas_em_duas_paginas_avisa_uma_vez_no_fim(tmp_path):
    """Com ``retomada``, o laço lê cada página sozinha; o aviso sai do download, depois de gravadas as duas."""
    registrar_portal_com_pdfs(lambda indice: "0" * 20 if indice in ("0", "13") else _COM_PDF[indice])

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        _cjsg(tmp_path, retomada=tmp_path / "pasta")

    mensagens = [str(aviso.message) for aviso in avisos if "PDF(s) de decisão monocrática" in str(aviso.message)]
    assert len(mensagens) == 1
    assert "2 " in mensagens[0]


@responses.activate
def test_retomada_com_o_total_mudado_grava_a_pagina_1_de_novo_com_os_pdfs(tmp_path):
    """A página 1 já gravada volta a ser gravada quando o total muda, e os PDFs dela vêm junto.

    Antes, com a página 1 na pasta, os PDFs dela não eram pedidos, e a página
    1 regravada pelo total mudado saía sem caminho e sem motivo.
    """
    pasta = tmp_path / "pasta"
    # A falha na página 2 deixa a pasta incompleta, e a coleta seguinte refaz a busca.
    registrar_portal_com_pdfs(lambda indice: "0" * 20 if indice == "13" else _COM_PDF[indice])
    with pytest.warns(UserWarning, match="resposta_inesperada"):
        _cjsg(tmp_path, retomada=pasta)
    responses.reset()
    mais_uma = trocar_todas(load_sample("tjrr", "cjsg/step_02_search.html"), "(1 of 1383)", "(1 of 1384)")
    registrar_portal_com_pdfs(busca=mais_uma)

    with pytest.warns(UserWarning, match="total"):
        df = _cjsg(tmp_path, retomada=pasta)

    assert _monocraticas(df)["caminho_inteiro_teor"].notna().sum() == 17
