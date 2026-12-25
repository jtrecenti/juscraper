"""Contratos offline do ``vinculos`` do TRF6, lido dos "Processos relacionados" da página do ``cpopg``."""
from __future__ import annotations

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.cnj import clean_cnj
from juscraper.schemas import OutputVinculos
from tests._helpers import linhas_com_none, trocar
from tests.trf6._mock import POST_URL, busca, buscados, detalhe, form

pytestmark = pytest.mark.usefixtures("pausas", "fake_captcha_solver")

COM_RELACIONADOS = "1005229-55.2023.4.06.3801"
SEM_RELACIONADOS = "1002345-87.2022.4.06.3801"
AUSENTE = "0000000-00.2099.4.06.0000"
AGRAVO = "1004217-60.2023.4.06.0000"
NO_SEGUNDO_GRAU = "Relacionado no 2o. grau"


def _responder(html: str) -> None:
    """Registra o formulário e a busca que responde com ``html``."""
    form()
    responses.add(responses.POST, POST_URL, body=html.encode("latin-1"))


def _linhas(tabela: pd.DataFrame, *colunas: str) -> list[list]:
    return [list(linha.values()) for linha in linhas_com_none(tabela[list(colunas)])]


@pytest.mark.parametrize("sample", ["detail_normal.html", "detail_cumprimento_sentenca.html"])
@responses.activate
def test_pagina_com_relacionados(sample):
    """O número sai sem o sistema de origem, e o próprio processo aparece pelo registro dele no 2º grau."""
    form()
    busca(f"cpopg/{sample}")

    df = jus.scraper("trf6").vinculos(COM_RELACIONADOS)

    fixo = [COM_RELACIONADOS, "TRF6", "cpopg", "vinculado", "relacionado", "outro"]
    assert list(df.columns) == list(OutputVinculos.model_fields)
    assert _linhas(df, *df.columns) == [
        [*fixo, AGRAVO, None, None, NO_SEGUNDO_GRAU, None, None],
        [*fixo, COM_RELACIONADOS, None, None, NO_SEGUNDO_GRAU, None, None],
        [*fixo, SEM_RELACIONADOS, None, None, "Dependente", None, None],
    ]
    assert buscados() == [clean_cnj(COM_RELACIONADOS)]


@responses.activate
def test_pagina_sem_relacionados_nao_declara_que_nao_ha():
    """A página omite a seção, sem dizer que não há: ``nao_informado``, sem motivo de falha nem aviso."""
    form()
    busca("cpopg/detail_sem_relacionados.html")

    df = jus.scraper("trf6").vinculos(SEM_RELACIONADOS)

    assert _linhas(df, *df.columns) == [[SEM_RELACIONADOS, "TRF6", "cpopg", "nao_informado", *[None] * 8]]


@pytest.mark.parametrize(
    ("numero", "esperado"),
    [(f"{AGRAVO}/MG", [AGRAVO, None]), ("2004.38.01.000123-4/MG", [None, "2004.38.01.000123-4/MG"])],
    ids=["pje", "numero_antigo"],
)
@responses.activate
def test_numero_do_relacionado(numero, esperado):
    """O relacionado que corre no PJe vem com "/MG" (visto ao vivo em 25/12/2026); o número antigo sai como veio."""
    _responder(trocar(detalhe("detail_normal.html"), f"{AGRAVO}/TRF", numero))

    df = jus.scraper("trf6").vinculos(COM_RELACIONADOS)

    assert _linhas(df, "processo_vinculado", "id_vinculado")[0] == esperado


@responses.activate
def test_numero_repetido_sai_uma_vez_com_todas_as_relacoes():
    _responder(trocar(detalhe("detail_normal.html"), SEM_RELACIONADOS, COM_RELACIONADOS))

    df = jus.scraper("trf6").vinculos(COM_RELACIONADOS)

    assert _linhas(df, "processo_vinculado", "relacao") == [
        [AGRAVO, NO_SEGUNDO_GRAU],
        [COM_RELACIONADOS, f"{NO_SEGUNDO_GRAU}; Dependente"],
    ]


@pytest.mark.parametrize(
    ("antes", "depois"),
    [
        (">Dependente</td>", ">Dependente</td><td>novo</td>"),
        ('<table id="tableRelacionado">', '<table id="outra">'),
    ],
    ids=["coluna_nova", "tabela_com_outro_id"],
)
@responses.activate
def test_secao_que_mudou_sai_com_o_motivo(antes, depois):
    _responder(trocar(detalhe("detail_normal.html"), antes, depois))

    with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.vinculos: .*{COM_RELACIONADOS}: resposta_inesperada"):
        df = jus.scraper("trf6").vinculos(COM_RELACIONADOS)

    assert _linhas(df, "id_cnj", "situacao", "motivo_falha") == [
        [COM_RELACIONADOS, "nao_informado", "resposta_inesperada"]
    ]


@responses.activate
def test_retomada_da_a_mesma_tabela_e_completa_nao_pede_nada(tmp_path):
    """Todo número pedido aparece, na ordem; o repetido é consultado uma vez, e o inválido, nenhuma."""
    pedidos: list = [AUSENTE, "123", None, COM_RELACIONADOS, SEM_RELACIONADOS, COM_RELACIONADOS]
    for _ in range(2):
        for sample in ("search_no_results.html", "detail_normal.html", "detail_sem_relacionados.html"):
            form()
            busca(f"cpopg/{sample}")
    trf6 = jus.scraper("trf6")

    tabelas = []
    for pasta in (None, tmp_path / "pasta", tmp_path / "pasta"):
        with pytest.warns(UserWarning, match=rf"^TRF6Scraper\.vinculos: .*{AUSENTE}: nao_encontrado"):
            tabelas.append(trf6.vinculos(pedidos, retomada=pasta))

    direta, *da_pasta = tabelas
    assert _linhas(direta, "id_cnj", "situacao", "motivo_falha") == [
        [AUSENTE, "nao_informado", "nao_encontrado"],
        ["123", "nao_informado", "entrada_invalida"],
        [None, "nao_informado", "entrada_invalida"],
        *[[COM_RELACIONADOS, "vinculado", None]] * 3,
        [SEM_RELACIONADOS, "nao_informado", None],
    ]
    for tabela in da_pasta:
        assert _linhas(tabela, *direta.columns) == _linhas(direta, *direta.columns)
    assert buscados() == [clean_cnj(cnj) for cnj in (AUSENTE, COM_RELACIONADOS, SEM_RELACIONADOS)] * 2


def test_lista_vazia_nao_pede_nada():
    df = jus.scraper("trf6").vinculos([])

    assert df.empty
    assert list(df.columns) == list(OutputVinculos.model_fields)
