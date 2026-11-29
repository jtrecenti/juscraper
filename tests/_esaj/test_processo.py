"""A conferência da página do processo e das de movimentações do eSAJ (``_esaj/processo.py``).

Os samples ficam nas pastas dos tribunais: o cpopg e o cposg do TJSP e o
acórdão por processo do TJAC e do TJSP.
"""
import pytest

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._esaj.processo import pagina_de_movimentacoes, pagina_do_processo
from juscraper.utils.pagination import exigir_pagina
from tests._helpers import load_sample

PAGINAS_DO_PROCESSO = [
    ("tjsp", "cposg/show_com_incidentes.html"),
    ("tjsp", "cposg/show_incidente.html"),
    ("tjsp", "cposg/search_listagem.html"),
    ("tjsp", "cpopg/search.html"),
    ("tjsp", "cpopg/show_incidente.html"),
    ("tjsp", "cpopg/show_outros_assuntos.html"),
    ("tjsp", "cpopg/show_principal.html"),
    ("tjsp", "cpopg/show_sociedade_advogados.html"),
    ("tjsp", "acordao/modal_incidentes/show_RI009HVDD0000.html"),
    ("tjac", "acordao/dois_acordaos/search.html"),
]

# A página de erro que o show.do devolve com HTTP 200, e a pasta digital e o
# verificarAcessoMovimentacao.do, que trazem input[name=cdProcesso] sem ser a
# página do processo.
OUTRAS_PAGINAS = [
    ("tjsp", "cposg/show.html"),
    ("tjsp", "cposg/open.html"),
    ("tjsp", "acordao/modal_incidentes/search.html"),
    ("tjac", "acordao/dois_acordaos/pasta_P0000213J0000_8.html"),
    ("tjac", "acordao/dois_acordaos/verificar_acesso_P0000213J0000_10.html"),
]


@pytest.mark.parametrize(("tribunal", "sample"), PAGINAS_DO_PROCESSO)
def test_pagina_do_processo_reconhece_os_samples_de_processo(tribunal, sample):
    html = load_sample(tribunal, sample)

    assert exigir_pagina(html, pagina_do_processo(tribunal.upper(), "show.do")) is html


@pytest.mark.parametrize(("tribunal", "sample"), OUTRAS_PAGINAS)
def test_pagina_do_processo_recusa_erro_formulario_e_pasta(tribunal, sample):
    with pytest.raises(PaginaInesperadaError, match=r"show\.do: a resposta de u não é a página do processo"):
        exigir_pagina(load_sample(tribunal, sample), pagina_do_processo(tribunal.upper(), "show.do"), url="u")


def test_pagina_do_processo_com_cd_processo_confere_que_e_o_processo_pedido():
    html = load_sample("tjsp", "acordao/modal_incidentes/show_RI009HVDD0000.html")

    assert exigir_pagina(html, pagina_do_processo("TJSP", "cposg show.do", "RI009HVDD0000")) is html
    with pytest.raises(PaginaInesperadaError, match="não é a página do processo RI009HVDD12KW"):
        exigir_pagina(html, pagina_do_processo("TJSP", "cposg show.do", "RI009HVDD12KW"))


def test_pagina_do_processo_com_cd_processo_exige_tambem_o_cabecalho():
    """A pasta digital traz o mesmo ``cdProcesso``, mas não é a página do processo."""
    pasta = load_sample("tjac", "acordao/dois_acordaos/pasta_P0000213J0000_8.html")

    with pytest.raises(PaginaInesperadaError, match=r"unj-entity-header"):
        exigir_pagina(pasta, pagina_do_processo("TJAC", "cposg show.do", "P0000213J0000"))


@pytest.mark.parametrize(
    ("numero", "sample", "aceita"),
    [
        (1, "cposg/movimentacoes_pagina_1.html", True),
        (2, "cposg/movimentacoes_pagina_2.html", True),
        (5, "cposg/movimentacoes_pagina_5.html", True),
        # A primeira página não traz a linha de metadados, e as seguintes, a tabela.
        (2, "cposg/movimentacoes_pagina_1.html", False),
        (1, "cposg/movimentacoes_pagina_2.html", False),
        (1, "cposg/show.html", False),
        (1, "cposg/show_com_incidentes.html", False),
    ],
)
def test_pagina_de_movimentacoes_pela_marca_de_cada_pagina(numero, sample, aceita):
    html = load_sample("tjsp", sample)
    esperada = pagina_de_movimentacoes("TJSP", "carregarMovimentacoesAjax.do", numero)

    if aceita:
        assert exigir_pagina(html, esperada) is html
    else:
        with pytest.raises(PaginaInesperadaError, match=f"a página {numero} veio sem #"):
            exigir_pagina(html, esperada)
