"""O TJGO conta decisões que não lista e só entrega os 10.000 primeiros resultados: a coleta diz as duas (#1460)."""
import warnings

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjgo.exceptions import AcervoIncompletoWarning, DecisoesNaoListadasWarning
from tests._helpers import load_sample_bytes, trocar
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, paginas_pedidas, responder

pytestmark = pytest.mark.usefixtures("pausas", "tokens")

FALTANDO = "faltando_na_lista.html"
PAGINA_1 = "results_normal_page_01.html"
PAGINA_2 = "results_normal_page_02.html"
SEM_LISTA = "total_sem_lista.html"


def _das_nao_listadas(avisos: pytest.WarningsRecorder) -> list[str]:
    """As mensagens de ``DecisoesNaoListadasWarning``, sem o ``AcervoIncompletoWarning`` de toda busca."""
    return [str(aviso.message) for aviso in avisos if aviso.category is DecisoesNaoListadasWarning]


def _com_total(sample: str, total: int) -> bytes:
    """O ``sample`` com outro ``total`` no ``legend``."""
    antes = b"1917 resultados" if sample == SEM_LISTA else b"37442 resultados"
    return trocar(load_sample_bytes("tjgo", f"cjsg/{sample}"), antes, f"{total} resultados".encode())


def _responder_com_total(total: int, *samples: str) -> None:
    """Uma busca montada: páginas de buscas diferentes, todas com o mesmo ``total``; o portal não foi visto assim."""
    responder(*(_com_total(sample, total) for sample in samples))


@responses.activate
def test_coleta_completa_menor_que_o_total_avisa():
    responder(FALTANDO)

    with pytest.warns(DecisoesNaoListadasWarning, match="trouxe 3 de 4 decisões que o portal conta") as avisos:
        df = jus.scraper("tjgo").cjsg("divórcio")

    assert len(df) == 3
    assert len(_das_nao_listadas(avisos)) == 1
    assert "10.000" not in _das_nao_listadas(avisos)[0]


@responses.activate
def test_a_pasta_de_retomada_avisa_tambem_quando_ja_esta_completa(tmp_path):
    """Repetir a chamada não pede nada ao portal, e a tabela continua menor que o total."""
    responder(FALTANDO)

    for _ in range(2):
        with pytest.warns(DecisoesNaoListadasWarning, match="trouxe 3 de 4 decisões"):
            df = jus.scraper("tjgo").cjsg("divórcio", retomada=tmp_path)
        assert len(df) == 3

    assert paginas_pedidas() == [1]


@pytest.mark.parametrize(
    ("samples", "extras"),
    [
        # Com ``paginas``, a tabela menor que o total é a que foi pedida.
        ([FALTANDO], {"paginas": 1}),
        # A coleta completa que traz tudo.
        ([_com_total(PAGINA_1, 20), _com_total(PAGINA_2, 20)], {"tamanho_pagina": TAMANHO_DOS_SAMPLES}),
    ],
)
@responses.activate
def test_sem_falta_ou_com_paginas_nao_avisa(samples, extras):
    responder(*samples)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        warnings.simplefilter("ignore", AcervoIncompletoWarning)  # sai em toda busca
        jus.scraper("tjgo").cjsg("divórcio", **extras)


@responses.activate
def test_a_busca_acima_do_teto_para_nele_e_diz_os_10_mil(mocker):
    """O teto é reduzido para 2 páginas; a terceira, que o portal nunca entrega, não é pedida."""
    mocker.patch("juscraper.courts.tjgo.download.MAX_RESULTS", 2 * TAMANHO_DOS_SAMPLES)
    responder(PAGINA_1, PAGINA_2)

    with (
        pytest.warns(DecisoesNaoListadasWarning, match=r"20 de 37442 .* os 10\.000 primeiros .*data_publicacao"),
        pytest.warns(UserWarning, match="o portal só entrega as 2 primeiras páginas"),
    ):
        df = jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20
    assert paginas_pedidas() == [1, 2]


@pytest.mark.parametrize(("tamanho_pagina", "ultima"), [(50, 200), (30, 333), (10, 1000)])
@responses.activate
def test_a_pagina_alem_do_teto_levanta_antes_do_chrome(tokens, tamanho_pagina, ultima):
    """Com 30 por página, a 334ª passaria só em parte dos 10.000, e o portal a devolve vazia (26/12/2026)."""
    with pytest.raises(ValueError, match=f"só entrega as {ultima} primeiras páginas.*página {ultima + 1}"):
        jus.scraper("tjgo").cjsg("recurso", paginas=[1, ultima + 1], tamanho_pagina=tamanho_pagina)

    assert tokens == []
    assert len(responses.calls) == 0


@responses.activate
def test_a_ultima_pagina_do_teto_e_pedida():
    responder(PAGINA_1, PAGINA_2)

    jus.scraper("tjgo").cjsg("dano moral", paginas=[1000], tamanho_pagina=TAMANHO_DOS_SAMPLES)

    # A busca abre na página 1.
    assert paginas_pedidas() == [1, 1000]


# --- Página sem nenhuma decisão listada, em sequências montadas a partir dos samples ---


@responses.activate
def test_a_ultima_pagina_sem_lista_nao_derruba_a_coleta_completa():
    """Total 21, 10 por página: a única decisão da página 3 é uma das que o portal conta e não lista."""
    _responder_com_total(21, PAGINA_1, PAGINA_2, SEM_LISTA)

    with pytest.warns(DecisoesNaoListadasWarning, match="trouxe 20 de 21 decisões que o portal conta") as avisos:
        df = jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20
    assert len(_das_nao_listadas(avisos)) == 1
    assert paginas_pedidas() == [1, 2, 3]


@pytest.mark.parametrize("total_da_2", [21, 20])
@responses.activate
def test_a_pagina_do_meio_sem_lista_levanta(total_da_2):
    """A última é a da contagem da página 1: a 2 é a do meio de 3 mesmo quando o total dela cai para 20."""
    responder(_com_total(PAGINA_1, 21), _com_total(SEM_LISTA, total_da_2))

    with pytest.raises(ColetaParcialError) as exc_info:
        jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(exc_info.value.resultado) == 10
    assert isinstance(exc_info.value.__cause__, PaginaInesperadaError)
    assert exc_info.value.__cause__.pagina == 2


@pytest.mark.parametrize(("inicio", "cita"), [("2022-10-01", True), ("2022-10-28", False)])
@responses.activate
def test_o_aviso_da_ultima_vazia_cita_o_periodo_que_a_busca_alcanca(inicio, cita):
    _responder_com_total(11, PAGINA_1, SEM_LISTA)

    with pytest.warns(DecisoesNaoListadasWarning) as avisos:
        jus.scraper("tjgo").cjsg(
            "dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES,
            data_publicacao_inicio=inicio, data_publicacao_fim="2022-12-31",
        )

    assert ("a partir de 28/10/2022" in _das_nao_listadas(avisos)[0]) is cita


@responses.activate
def test_a_pagina_1_sem_lista_levanta_mesmo_quando_e_a_ultima():
    _responder_com_total(4, SEM_LISTA)

    with pytest.raises(PaginaInesperadaError, match="conta 4 resultados nesta busca, mas não listou nenhum"):
        jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)


@responses.activate
def test_a_ultima_pagina_do_teto_sem_lista_levanta(mocker):
    """No teto, a página é a última que o portal entrega, e não a última da busca."""
    mocker.patch("juscraper.courts.tjgo.download.MAX_RESULTS", 2 * TAMANHO_DOS_SAMPLES)
    _responder_com_total(37442, PAGINA_1, SEM_LISTA)

    with (
        pytest.warns(UserWarning, match="o portal só entrega as 2 primeiras páginas"),
        pytest.raises(ColetaParcialError),
    ):
        jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)


@responses.activate
def test_a_ultima_pagina_vazia_sem_o_total_levanta():
    """Sem o total, a resposta é a da busca vazia, e não a da decisão contada e não listada."""
    responder(_com_total(PAGINA_1, 11), "no_results.html")

    with pytest.raises(ColetaParcialError, match="deveria trazer resultados"):
        jus.scraper("tjgo").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)


@pytest.mark.parametrize(("paginas", "n_linhas"), [([2], 0), (range(1, 3), 10)])
@responses.activate
def test_a_ultima_pagina_pedida_sem_lista_avisa(paginas, n_linhas):
    """Com ``paginas``, o aviso é o da página vazia, e não o da tabela menor que o total."""
    _responder_com_total(12, PAGINA_1, SEM_LISTA)

    with pytest.warns(DecisoesNaoListadasWarning, match="a página 2, a última .* sem nenhuma das 2 ") as avisos:
        df = jus.scraper("tjgo").cjsg("dano moral", paginas=paginas, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == n_linhas
    assert "processo" in df.columns
    assert len(_das_nao_listadas(avisos)) == 1


@pytest.mark.parametrize(
    ("paginas", "mensagem"), [(None, "trouxe 10 de 11 decisões"), (range(1, 3), "a página 2, a última da busca")]
)
@responses.activate
def test_a_retomada_passa_da_ultima_pagina_sem_lista(tmp_path, paginas, mensagem):
    """A coleta que parou na última página termina, com a tabela da coleta direta; a pasta completa não pede nada."""
    tjgo = jus.scraper("tjgo")
    chamada = {"paginas": paginas, "tamanho_pagina": TAMANHO_DOS_SAMPLES}
    _responder_com_total(11, PAGINA_1, SEM_LISTA)
    with pytest.warns(DecisoesNaoListadasWarning, match=mensagem):
        direta = tjgo.cjsg("dano moral", **chamada)
    responses.reset()

    responder(_com_total(PAGINA_1, 11), b"<html>manuten\xe7\xe3o</html>")
    with pytest.raises(ColetaParcialError):
        tjgo.cjsg("dano moral", retomada=tmp_path, **chamada)
    responses.reset()

    _responder_com_total(11, PAGINA_1, SEM_LISTA)
    for _ in range(2):
        with pytest.warns(DecisoesNaoListadasWarning, match=mensagem):
            df = tjgo.cjsg("dano moral", retomada=tmp_path, **chamada)
        pd.testing.assert_frame_equal(df, direta)
    assert paginas_pedidas() == [1, 2]


@pytest.mark.parametrize(
    ("periodo", "cita"),
    [
        ({}, True),
        ({"data_publicacao_inicio": "2020-01-01", "data_publicacao_fim": "2023-12-31"}, True),
        ({"data_publicacao_inicio": "2022-10-27", "data_publicacao_fim": "2022-12-31"}, True),
        ({"data_publicacao_inicio": "2021-01-01", "data_publicacao_fim": "2021-03-22"}, True),
        ({"data_publicacao_inicio": "2022-10-28", "data_publicacao_fim": "2022-12-31"}, False),
        ({"data_publicacao_inicio": "2021-01-01", "data_publicacao_fim": "2021-03-21"}, False),
    ],
)
@responses.activate
def test_a_mensagem_so_cita_2021_e_2022_quando_o_periodo_os_alcanca(periodo, cita):
    responder(SEM_LISTA)

    with pytest.raises(PaginaInesperadaError, match="conta 1917 resultados") as exc_info:
        jus.scraper("tjgo").cjsg("recurso", paginas=1, **periodo)

    mensagem = str(exc_info.value)
    assert ("21/03/2021" in mensagem) is cita
    assert ("28/10/2022" in mensagem) is cita
    assert ("divida a busca por data_publicacao_*" in mensagem) is not cita
