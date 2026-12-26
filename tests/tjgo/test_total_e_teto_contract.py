"""O TJGO conta decisões que não lista e só entrega os 10.000 primeiros resultados: a coleta diz as duas (#1460)."""
import warnings

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjgo.exceptions import DecisoesNaoListadasWarning
from tests._helpers import load_sample_bytes, trocar
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, paginas_pedidas, responder

pytestmark = pytest.mark.usefixtures("pausas", "tokens")

FALTANDO = "faltando_na_lista.html"
PAGINA_1 = "results_normal_page_01.html"
PAGINA_2 = "results_normal_page_02.html"


def _com_total(sample: str, total: int) -> bytes:
    """O ``sample`` das buscas de 37.442 resultados com outro ``total`` no ``legend``."""
    return trocar(load_sample_bytes("tjgo", f"cjsg/{sample}"), b"37442 resultados", f"{total} resultados".encode())


@responses.activate
def test_coleta_completa_menor_que_o_total_avisa():
    responder(FALTANDO)

    with pytest.warns(DecisoesNaoListadasWarning, match="trouxe 3 de 4 decisões que o portal conta") as avisos:
        df = jus.scraper("tjgo").cjsg("divórcio")

    assert len(df) == 3
    assert len(avisos) == 1
    assert "10.000" not in str(avisos[0].message)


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
