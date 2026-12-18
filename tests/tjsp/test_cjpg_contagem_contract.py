"""Contagem do ``cjpg`` do eSAJ na página real: ``cjpg_n_results``, ``cjpg_n_pags`` e ``cjpg_n_itens`` (#92, #740).

Os casos de borda que nenhuma página capturada traz são trocas pontuais num
sample real: o resumo "Resultados X a Y de N" com outro total, ou um trecho
no lugar do aviso de busca vazia de ``no_results.html`` (``tests/_esaj/_portal_cjpg.py::no_lugar_do_aviso``).
"""
import pytest

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._esaj.cjpg_parse import cjpg_n_itens, cjpg_n_pags, cjpg_n_results
from tests._esaj._portal_cjpg import no_lugar_do_aviso
from tests._helpers import load_sample, load_sample_bytes

TOTAL = "de 3565472"  # o total de ``results_normal_page_01.html``
AVISO_VAZIO = "Não foi encontrado nenhum resultado correspondente à busca realizada."


def _resultados(total: int) -> str:
    """``results_normal_page_01.html`` (10 linhas) com ``total`` no resumo."""
    html = load_sample("tjsp", "cjpg/results_normal_page_01.html")
    assert TOTAL in html
    return html.replace(TOTAL, f"de {total}")


def _linhas_de_resultado(quantidade: int) -> str:
    linhas = "".join(f'<tr class="fundocinza1"><td>processo {n}</td></tr>' for n in range(1, quantidade + 1))
    return f'<div id="divDadosResultado"><table>{linhas}</table></div>'


# Layouts que a página atual do eSAJ não traz, sem o resumo "Resultados X a Y
# de N" nem o aviso de busca vazia no ``div.aviso``: célula ``bgcolor`` sem a
# palavra "resultado", resumo "Página N, total X", texto em que só o maior
# número serviria, sentença que cita um marcador de busca vazia e linhas sem
# paginação. A cascata antiga tirava deles um total; agora a contagem levanta.
_SEM_CONTAGEM = {
    "bgcolor_legacy": '<table><tr><td bgcolor="#EEEEEE">Mostrando 1 a 10 de 25 ocorrências</td></tr></table>',
    "page_summary": "<table><tr><td>Página 1, total 31 registros encontrados</td></tr></table>",
    "max_number_fallback": "<table><tr><td>Resultados exibidos: itens 1 a 10; total = 47 ocorrências</td></tr></table>",
    "marcador_de_zero_na_sentenca": (
        '<div id="divDadosResultado"><table><tr class="fundocinza1">'
        "<td>Não foram encontrados bens penhoráveis.</td></tr></table></div>"
    ),
    "linhas_sem_paginacao": _linhas_de_resultado(3),
    "pagina_cheia_sem_paginacao": _linhas_de_resultado(10),
    "conteiner_vazio": '<div id="divDadosResultado"></div>',
    "resumo_sem_numero": "<table><tr><td>Resultados temporariamente indisponíveis</td></tr></table>",
}
# Das páginas sem contagem, as que não são página de resultados (sem ``#divDadosResultado``).
_FORA_DE_RESULTADOS = {nome: trecho for nome, trecho in _SEM_CONTAGEM.items() if "divDadosResultado" not in trecho}


def test_resumo_novo_da_o_total_e_as_paginas():
    """"Resultados 1 a 10 de N", e não mais "Mostrando 1 a 10 de N resultados", que a regex antiga exigia."""
    html = load_sample("tjsp", "cjpg/results_normal_page_01.html")
    assert cjpg_n_results(html) == 3565472
    assert cjpg_n_pags(html) == 356548


@pytest.mark.parametrize(
    ("n_results", "expected_pags"),
    [(10, 1), (11, 2), (20, 2), (25, 3), (39764, 3977)],
)
def test_paginas_arredondam_para_cima(n_results, expected_pags):
    """10 resultados por página: o múltiplo exato não ganha página vazia."""
    assert cjpg_n_pags(_resultados(n_results)) == expected_pags


def test_linhas_alem_da_contagem_levantam():
    """A página traz 10 linhas; a contagem 1 não é a desta página."""
    with pytest.raises(PaginaInesperadaError, match="contagem diz 1"):
        cjpg_n_pags(_resultados(1))


@pytest.mark.parametrize(("contar", "esperado"), [(cjpg_n_results, 3565472), (cjpg_n_pags, 356548)])
def test_aceita_o_content_da_resposta(contar, esperado):
    assert contar(load_sample_bytes("tjsp", "cjpg/results_normal_page_01.html")) == esperado


def test_pagina_unica_conta_os_dois_resultados():
    """"Resultados 1 a 2 de 2": conta 2, e não o link da página "1" (#740)."""
    html = load_sample("tjsp", "cjpg/single_page.html")
    assert cjpg_n_results(html) == 2
    assert cjpg_n_pags(html) == 1


def test_sentenca_com_marcador_de_zero_nao_zera_a_contagem():
    """Sentenças que citam "não foram encontrados" não viram busca sem resultado."""
    assert cjpg_n_results(load_sample("tjsp", "cjpg/sentenca_nao_foram_encontrados.html")) == 102853


def test_busca_vazia_conta_zero():
    html = load_sample("tjsp", "cjpg/no_results.html")
    assert cjpg_n_itens(html) == 0
    assert cjpg_n_pags(html) == 0


@pytest.mark.parametrize("sigla", ["tjsp", "tjms"])
def test_aviso_de_busca_vazia_so_no_conteiner(sigla):
    """A frase do aviso fora do ``div.aviso`` não é busca vazia (sample real de cada tribunal)."""
    html = load_sample(sigla, "cjpg/no_results.html")
    assert cjpg_n_results(html) == 0
    fora = html.replace('class="aviso ', 'class="outroBloco ')
    assert 'class="aviso' not in fora
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        cjpg_n_results(fora)


def test_formulario_sem_o_aviso_levanta():
    """O formulário do cjpg, que também aparece na página de resultados, com o ``div.aviso`` sem o texto."""
    html = load_sample("tjsp", "cjpg/no_results.html")
    assert AVISO_VAZIO in html
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        cjpg_n_results(html.replace(AVISO_VAZIO, ""))


@pytest.mark.parametrize("trecho", _SEM_CONTAGEM.values(), ids=_SEM_CONTAGEM.keys())
def test_pagina_sem_contagem_levanta_em_vez_de_estimar(trecho):
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        cjpg_n_results(no_lugar_do_aviso(trecho))


@pytest.mark.parametrize("trecho", _FORA_DE_RESULTADOS.values(), ids=_FORA_DE_RESULTADOS.keys())
def test_pagina_que_nao_e_de_resultados_nao_conta_linhas(trecho):
    """``None``, e não ``0``: a conferência do download distingue o formulário e o erro da busca vazia."""
    assert cjpg_n_itens(no_lugar_do_aviso(trecho)) is None


def test_captcha_vem_antes_do_marcador_de_zero():
    erro = '<div class="mensagemErro">Falha na verificação do captcha. Nenhum resultado encontrado.</div>'
    with pytest.raises(ValueError, match="Captcha não foi resolvido"):
        cjpg_n_results(no_lugar_do_aviso(erro))
