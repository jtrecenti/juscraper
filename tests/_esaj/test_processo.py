"""A conferência da página do processo e das de movimentações do eSAJ (``_esaj/processo.py``).

Os samples ficam nas pastas dos tribunais: o cpopg e o cposg do TJSP, o cpopg
do TJAC, do TJAL, do TJAM e do TJCE e o acórdão por processo do TJAC, do TJAL, do TJAM e do TJSP.
"""
import re
from types import SimpleNamespace

import pytest

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._esaj.processo import (
    MarcacaoInesperadaError,
    codigos_dos_links,
    conferir_busca_refeita,
    pagina_de_movimentacoes,
    pagina_do_processo,
    processos_da_busca,
    rota_das_movimentacoes,
)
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
    ("tjsp", "cpopg/search_reu_preso.html"),
    ("tjsp", "cpopg/search_reu_oculto.html"),
    ("tjal", "cpopg/search_reu_preso.html"),
    ("tjac", "cpopg/search_todas_as_partes.html"),
    ("tjam", "cpopg/search_todas_as_partes.html"),
    ("tjce", "cpopg/search_todas_as_partes.html"),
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


# ---------- processos_da_busca ----------------------------------------------

CNJ = "1502870-48.2020.8.26.0161"
URL_CPOSG = "https://esaj.tjsp.jus.br/cposg/"
APELACAO = "RI009HVDD0000"


def _buscar(busca: str, show: dict[str, str] | None = None, pedidos: list | None = None):
    """``processos_da_busca`` com ``busca`` no ``search.do`` e ``show[codigo]`` no ``show.do``.

    Cada pedido entra em ``pedidos`` como ``(rota, processo.codigo)``.
    """
    pedidos = [] if pedidos is None else pedidos

    def get(url, params):
        pedidos.append((url.removeprefix(URL_CPOSG), params.get("processo.codigo")))
        texto = busca if url.endswith("search.do") else (show or {})[params["processo.codigo"]]
        return SimpleNamespace(text=texto, url=url)

    return processos_da_busca(get, URL_CPOSG, CNJ, "TJSP"), pedidos


def _listagem(*hrefs: str) -> str:
    links = "".join(f'<a class="linkProcesso" href="{href}">p</a>' for href in hrefs)
    return f'<html><body><div id="listagemDeProcessos">{links}</div></body></html>'


def test_processos_da_busca_aceita_a_pagina_do_processo_com_aviso_do_esaj():
    """O ``#mensagemRetorno`` só recusa a busca quando ela não abre o processo."""
    pagina = load_sample("tjsp", f"acordao/modal_incidentes/show_{APELACAO}.html")
    com_aviso = pagina.replace("<body", '<body><td id="mensagemRetorno">Aviso do tribunal</td', 1)
    assert com_aviso != pagina

    processos, pedidos = _buscar(com_aviso)

    assert processos == [(APELACAO, com_aviso)]
    assert pedidos == [("search.do", None)]


def test_processos_da_busca_abre_uma_vez_o_codigo_repetido_na_listagem():
    pagina = load_sample("tjsp", f"acordao/modal_incidentes/show_{APELACAO}.html")
    href = f"/cposg/show.do?processo.codigo={APELACAO}"

    processos, pedidos = _buscar(_listagem(href, href), {APELACAO: pagina})

    assert processos == [(APELACAO, pagina)]
    assert pedidos == [("search.do", None), ("show.do", APELACAO)]


_INCIDENTE = '<input id="processoSelecionado" value="{}"/>'


@pytest.mark.parametrize(
    ("busca", "mensagem"),
    [
        (
            _listagem(f"/cposg/show.do?processo.codigo={APELACAO}", "/cposg/show.do?outro=1"),
            r"listou processos, mas sem o código \(processo\.codigo\) do link '/cposg/show\.do\?outro=1'",
        ),
        (
            ('<html><body><div id="modalIncidentes">'
            f'{_INCIDENTE.format(APELACAO)}<input id="processoSelecionado"/></div></body></html>'),
            r"listou processos, mas sem o código \(value\) do 2º incidente do modal",
        ),
        (_listagem(), r"abriu a listagem sem nenhum processo \(nenhum a\.linkProcesso\)"),
        (
            '<html><body><div id="modalIncidentes"></div></body></html>',
            r"abriu o modal de incidentes sem nenhum processo \(nenhum input#processoSelecionado\)",
        ),
    ],
    ids=["link-sem-codigo", "incidente-sem-valor", "listagem-vazia", "modal-vazio"],
)
def test_processos_da_busca_recusa_listagem_ou_modal_sem_codigo_antes_do_show_do(busca, mensagem):
    """Sem o código, ou sem nenhum processo, a página é recusada e nenhum ``show.do`` sai.

    A listagem e o modal vazios não listaram processo algum: a mensagem não
    manda procurar um código que não existe.
    """
    pedidos: list = []
    prefixo = re.escape(f"TJSP cposg search.do: a busca de {CNJ} ")

    # Marcação que o código não lê, e não página de outro tipo: o download do
    # TJSP não refaz a busca por ela.
    with pytest.raises(MarcacaoInesperadaError, match=prefixo + mensagem) as erro:
        _buscar(busca, pedidos=pedidos)
    esperado = ("TJSP", "cposg search.do", f"{URL_CPOSG}search.do")
    assert (erro.value.tribunal, erro.value.etapa, erro.value.url) == esperado
    assert pedidos == [("search.do", None)]


def test_codigos_dos_links_le_href_relativo_e_absoluto():
    hrefs = [
        "/cpopg/show.do?localPesquisa.cdLocal=346&processo.codigo=1A0001&processo.foro=346",
        "https://esaj.tjsp.jus.br/cposg/show.do?processo.codigo=RI0002",
    ]
    assert codigos_dos_links(hrefs, CNJ, "TJSP", "cpopg search.do") == ["1A0001", "RI0002"]


@pytest.mark.parametrize("href", ["/cposg/show.do?processo.codigo=", "/cposg/show.do?outro=1", "#"])
def test_codigos_dos_links_recusa_link_sem_codigo(href):
    """O cpopg e o cposg recusam o link sem código do mesmo jeito (#846)."""
    with pytest.raises(MarcacaoInesperadaError, match=f"busca de {CNJ} listou processos, mas sem o código") as erro:
        codigos_dos_links(["/cposg/show.do?processo.codigo=A1", href], CNJ, "TJAC", "cposg search.do", "https://x/")
    assert (erro.value.tribunal, erro.value.etapa, erro.value.url) == ("TJAC", "cposg search.do", "https://x/")


def test_processos_da_busca_cita_a_mensagem_do_esaj():
    """A página de erro é de outro tipo, e não marcação mudada: o download do TJSP refaz a busca por ela."""
    with pytest.raises(PaginaInesperadaError, match="Não foi possível executar esta operação") as erro:
        _buscar(load_sample("tjsp", "cposg/show.html"))
    assert not isinstance(erro.value, MarcacaoInesperadaError)


@pytest.mark.parametrize(
    ("tribunal", "sample", "rota"),
    [
        ("tjac", "acordao/dois_acordaos/search.html", "pagina"),
        ("tjam", "acordao/apelacao/search.html", "pagina"),
        ("tjal", "acordao/com_senha/show_P0000BHXX0000.html", "pagina"),
        ("tjal", "acordao/apelacao/search.html", "ajax"),
        ("tjsp", "acordao/modal_incidentes/show_RI009HVDD0000.html", "ajax"),
        ("tjal", "acordao/sem_informacoes/search.html", None),
    ],
)
def test_rota_das_movimentacoes_pela_marca_da_pagina(tribunal, sample, rota):
    """A rota sai da página, e não do tribunal: o TJAL tem samples dos dois formatos."""
    assert rota_das_movimentacoes(load_sample(tribunal, sample)) == rota


def test_rota_das_movimentacoes_prefere_o_ajax_quando_a_pagina_traz_os_dois():
    """A tabela vazia ao lado do container daria processo sem documento."""
    pagina = (
        '<html><body><table><tbody id="tabelaTodasMovimentacoes"></tbody></table>'
        '<div id="containerMovimentacoesAjax"></div></body></html>'
    )
    assert rota_das_movimentacoes(pagina) == "ajax"


def test_busca_refeita_recusada_tambem_anota_os_processos_que_so_ela_listou():
    """A terceira busca não perde em silêncio o processo que só a segunda, recusada, trouxe."""
    listados: set[str] = set()
    conferir_busca_refeita(listados, ["A", "B"], CNJ, "TJSP", "cposg search.do")
    for codigos, falta in ((["A", "C"], "B"), (["A", "B"], "C")):
        with pytest.raises(PaginaInesperadaError, match=f"não trouxe {falta}, "):
            conferir_busca_refeita(listados, codigos, CNJ, "TJSP", "cposg search.do")
    conferir_busca_refeita(listados, ["A", "B", "C"], CNJ, "TJSP", "cposg search.do")
