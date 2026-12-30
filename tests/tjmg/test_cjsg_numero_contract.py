"""Contrato da pesquisa por número do cjsg do TJMG, que é outro formulário: a lista, a página do acórdão e o vazio."""
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, PaginaInesperadaError
from juscraper.courts.tjmg.numero import NUMERO_URL
from tests._helpers import chamadas_para, load_sample_bytes, params_enviados, trocar
from tests.fixtures.capture.tjmg import NUMEROS
from tests.tjmg._helpers import add_sessao

pytestmark = pytest.mark.usefixtures("pausas", "txtcaptcha_falso")


def _add(nome: str, corpo: bytes | None = None) -> None:
    add_sessao()
    responses.add(
        responses.GET,
        NUMERO_URL,
        body=load_sample_bytes("tjmg", f"cjsg/numero_{nome}.html") if corpo is None else corpo,
        content_type="text/html; charset=ISO-8859-1",
    )


@pytest.mark.parametrize(
    ("nome", "ids"),
    [
        ("varios", ["17-1-331-221-1-0", "17-1-331-221-2-0", "17-1-331-221-2-1"]),
        ("um", ["26-1-0-408310-1-0"]),
        ("inexistente", []),
    ],
)
@responses.activate
def test_traz_todos_os_acordaos_do_processo_num_pedido(nome, ids):
    """O número vai com a máscara, que o portal exige, e as três respostas dão a mesma tabela."""
    _add(nome)

    df = jus.scraper("tjmg").cjsg("", numero_processo=NUMEROS[nome].replace("-", "").replace(".", ""))

    [pedido] = chamadas_para(NUMERO_URL)
    assert params_enviados(pedido)["numeroUnico"] == NUMEROS[nome]
    assert list(df["id_acordao"]) == ids
    assert set(df["processo"]) == ({NUMEROS[nome]} if ids else set())
    assert df[["relator", "data_julgamento", "data_publicacao", "ementa", "tipo_ato"]].notna().all(axis=None)


def test_pagina_do_acordao_da_a_mesma_linha_da_lista():
    """``espelho_acordao.html`` é a página do primeiro acórdão de ``results_normal_page_01.html``."""
    ler = jus.scraper("tjmg").cjsg_parse
    paginas = [
        load_sample_bytes("tjmg", f"cjsg/{nome}.html").decode("iso-8859-1")
        for nome in ("results_normal_page_01", "espelho_acordao")
    ]

    pd.testing.assert_frame_equal(ler(paginas[1:]), ler(paginas[:1]).head(1))


@pytest.mark.parametrize(
    ("de", "para"),
    [(b"totalLinhas=3", b"totalLinhas=4"), (b'<div class="caixa_processo"', b'<div class="caixa"')],
)
@responses.activate
def test_lista_que_nao_traz_todos_os_que_conta_levanta(de, para):
    """O portal não pagina esta pesquisa: a lista menor que o total perderia acórdãos em silêncio."""
    _add("varios", load_sample_bytes("tjmg", "cjsg/numero_varios.html").replace(de, para))

    with pytest.raises(PaginaInesperadaError, match="pesquisa por número"):
        jus.scraper("tjmg").cjsg("", numero_processo=NUMEROS["varios"])


@responses.activate
def test_recusa_do_formulario_chega_com_o_texto_do_portal():
    _add("um", '<p class="erro">Informe o(a) Número do processo.</p>'.encode("iso-8859-1"))

    with pytest.raises(BuscaRecusadaError, match="Informe o"):
        jus.scraper("tjmg").cjsg("", numero_processo=NUMEROS["um"])


@responses.activate
def test_count_only_conta_os_acordaos_do_processo():
    _add("varios")

    assert jus.scraper("tjmg").cjsg("", numero_processo=NUMEROS["varios"], count_only=True) == 3


@responses.activate
def test_pagina_do_acordao_sem_a_chave_levanta():
    _add("um", trocar(load_sample_bytes("tjmg", "cjsg/numero_um.html"), b"inteiroTeor=true", b"inteiroTeor=1"))

    with pytest.raises(PaginaInesperadaError, match="chave do acórdão"):
        jus.scraper("tjmg").cjsg("", numero_processo=NUMEROS["um"])


@responses.activate
def test_retomada_completa_nao_pede_nada(tmp_path):
    _add("varios")
    tjmg = jus.scraper("tjmg")
    antes = tjmg.cjsg("", numero_processo=NUMEROS["varios"], retomada=tmp_path)
    responses.calls.reset()

    pd.testing.assert_frame_equal(tjmg.cjsg("", numero_processo=NUMEROS["varios"], retomada=tmp_path), antes)
    assert len(antes) == 3
    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("filtros", "mensagem"),
    [
        ({"pesquisa": "dano moral"}, "não aceita pesquisa"),
        ({"classe": "Apelação Cível", "order_by": 1}, "não aceita classe, order_by"),
        (
            {"data_publicacao_inicio": "01/01/2024", "data_publicacao_fim": "31/01/2024"},
            "não aceita data_publicacao_inicio, data_publicacao_fim",
        ),
        ({"base": "monocraticas"}, "só vale na busca de acórdãos"),
        ({"numero_processo": "123"}, "20 dígitos"),
        ({"numero_processo": ""}, "20 dígitos"),
    ],
)
def test_recusa_antes_do_pedido_o_que_a_pesquisa_por_numero_ignoraria(filtros, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tjmg").cjsg(**{"pesquisa": "", "numero_processo": NUMEROS["um"], **filtros})
