"""Contrato offline de ``listar_atos`` e ``detalhar_atos``."""
from datetime import date

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.cnj.atos_download import contagem, params_da_busca
from juscraper.aggregators.cnj.atos_parse import ATOS_URL, ler_ato, url_do_ato
from juscraper.aggregators.cnj.schemas import InputListarAtosCNJ
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import assert_unknown_kwarg_raises, linhas_com_none, load_sample, trocar_a_primeira
from tests.cnj._atos import servir_ato, servir_busca, servir_formulario

pytestmark = pytest.mark.usefixtures("pausas")


@pytest.fixture
def cnj():
    return jus.scraper("cnj")


@responses.activate
def test_le_as_colunas_da_lista(cnj):
    servir_busca("single_page.html")

    tabela = cnj.listar_atos()

    assert list(tabela.columns) == ["id_ato", "tipo", "numero", "data", "origem", "situacao", "ementa", "url"]
    assert len(tabela) == 7
    assert set(tabela["tipo"]) == {"Recomendação Conjunta"}


@responses.activate
def test_filtros_vao_com_o_codigo_do_formulario_e_a_lista_e_lida_uma_vez(cnj):
    servir_formulario()
    codigos = {"tipo": ["7", "26"], "situacao": ["4"], "origem": ["8"], "tema": ["1120"]}
    servir_busca("single_page.html", codigos=codigos, pesquisa="custódia", numero=213, ano=2015)

    for _ in range(2):
        cnj.listar_atos(
            "custódia", tipo=["resolucao", "Recomendação Conjunta"], situacao="VIGENTE", origem="corregedoria",
            tema="execução penal e sistema carcerário", numero=213, ano=2015,
        )

    assert len(responses.calls) == 3


def test_todo_campo_do_formulario_vai_mesmo_vazio():
    """Sem um deles, o portal responde com a lista vazia, sem erro."""
    assert params_da_busca(InputListarAtosCNJ(), {}, 2) == [
        ("atos", "sim"), ("numero", ""), ("ano", ""), ("argumento", ""), ("origem", ""), ("situacao", ""), ("tema", ""),
        ("page", "2"),
    ]


@responses.activate
def test_pagina_ate_a_ultima_e_retoma(cnj, tmp_path):
    for pagina in (1, 2):
        servir_busca(f"results_normal_page_0{pagina}.html", pagina, ano=2009)

    direta = cnj.listar_atos(ano=2009, paginas=2)
    com_pasta = cnj.listar_atos(ano=2009, paginas=2, retomada=tmp_path)
    pedidos = len(responses.calls)
    de_novo = cnj.listar_atos(ano=2009, paginas=2, retomada=tmp_path)

    assert len(direta) == direta["id_ato"].nunique() == 20
    assert direta.loc[0, ["id_ato", "numero", "data", "situacao"]].tolist() == [
        "69", "102", date(2009, 12, 15), "Alterado",
    ]
    pd.testing.assert_frame_equal(com_pasta, direta)
    pd.testing.assert_frame_equal(de_novo, direta)
    assert len(responses.calls) == pedidos == 4


@responses.activate
def test_busca_sem_resultado_volta_vazia(cnj):
    servir_busca("no_results.html", ano=1990)
    assert cnj.listar_atos(ano=1990).empty


@responses.activate
def test_pagina_alem_da_ultima_le_o_total_na_primeira(cnj, caplog):
    servir_busca("alem_do_total.html", 60, ano=2009)
    servir_busca("results_normal_page_01.html", 1, ano=2009)

    assert cnj.listar_atos(ano=2009, paginas=[60]).empty
    assert "60" in caplog.text
    assert "4" in caplog.text


@responses.activate
@pytest.mark.parametrize(
    ("filtros", "mensagem"),
    [({"tipo": "Resoluçao Conjuta"}, "Resolução Conjunta"), ({"situacao": "Em vigor"}, "situacao 'Em vigor'")],
)
def test_nome_fora_da_lista_levanta_antes_da_busca(cnj, filtros, mensagem):
    servir_formulario()
    with pytest.raises(ValueError, match=mensagem):
        cnj.listar_atos(**filtros)
    assert len(responses.calls) == 1


@pytest.mark.parametrize("numero", ["76/2009", 0, True])
def test_numero_so_inteiro(cnj, numero):
    """O portal ignora o "76/2009" e devolve a base inteira."""
    with pytest.raises(ValidationError):
        cnj.listar_atos(numero=numero)


def test_filtro_desconhecido(cnj):
    assert_unknown_kwarg_raises(cnj.listar_atos, "parametro_bobo")


def test_lista_vazia_com_o_bloco_do_paginador_nao_e_busca_sem_resultado():
    pagina = load_sample("cnj", "listar_atos/single_page.html")
    inicio, fim = pagina.index("<tbody>") + len("<tbody>"), pagina.index("</tbody>")
    with pytest.raises(PaginaInesperadaError, match="não é a lista de atos"):
        contagem(pagina[:inicio] + pagina[fim:])


@responses.activate
def test_detalha_o_ato_com_e_sem_o_que_a_pagina_risca(cnj):
    servir_ato("110")

    ato = linhas_com_none(cnj.detalhar_atos("110"))[0]

    assert ato["identificacao"] == "Resolução Nº 76 de 12/05/2009"
    assert ato["temas"] == "Gestão Estratégica"
    assert ato["situacao"] == "Alterado"
    assert ato["apelido"] is None
    assert ato["alteracao"] == "Resolução nº 331, de 21.08.2020\nResolução nº 326, de 26 de junho de 2020"
    assert ato["url_original"] == "https://atos.cnj.jus.br/files/resolucao_76_12052009_10102012220048.pdf"
    assert ato["url_compilado"] == "https://atos.cnj.jus.br/files/compilado202935202008255f4574af97919.pdf"
    assert ato["texto"].startswith("O PRESIDENTE DO CONSELHO NACIONAL DE JUSTIÇA")
    antiga = "I - os dados estatísticos anuais serão transmitidos no período de 10 de janeiro a 28 de fevereiro"
    assert antiga in ato["texto_com_riscado"]
    assert antiga not in ato["texto"]
    assert "Art. 22. Esta Resolução entra em vigor" in ato["texto"]


@responses.activate
def test_ato_revogado_fica_sem_texto_vigente_e_sem_pdf_compilado(cnj):
    servir_ato("161")

    ato = linhas_com_none(cnj.detalhar_atos([161]))[0]

    assert (ato["texto"], ato["url_compilado"]) == (None, None)
    assert ato["texto_com_riscado"].startswith("O PRESIDENTE")


@responses.activate
def test_falhas_viram_linha_e_a_pasta_nao_repete_pedido(cnj, tmp_path):
    servir_ato("7250")
    responses.get(url_do_ato("999999"), status=404)

    for _ in range(2):
        with pytest.warns(UserWarning, match=r"ato 999999: nao_encontrado"):
            tabela = cnj.detalhar_atos(["7250", 999999, "76/2009", None], retomada=tmp_path)

    assert linhas_com_none(tabela[["id_ato", "motivo_falha"]]) == [
        {"id_ato": "7250", "motivo_falha": None},
        {"id_ato": "999999", "motivo_falha": "nao_encontrado"},
        {"id_ato": "76/2009", "motivo_falha": "entrada_invalida"},
        {"id_ato": None, "motivo_falha": "entrada_invalida"},
    ]
    assert len(responses.calls) == 2


@responses.activate
def test_erro_do_portal_sai_com_o_status(cnj):
    responses.get(url_do_ato("110"), status=403)
    with pytest.warns(UserWarning, match="retry_esgotado_403"):
        assert cnj.detalhar_atos("110")["motivo_falha"].tolist() == ["retry_esgotado_403"]


def test_pagina_sem_o_texto_levanta():
    pagina = trocar_a_primeira(load_sample("cnj", "detalhar_atos/7250.html"), ">Texto<", ">Outro<")
    with pytest.raises(PaginaInesperadaError, match="identificação e o texto"):
        ler_ato(pagina, "7250")


def test_texto_que_escapa_do_campo_levanta_em_vez_de_sair_cortado():
    amostra = load_sample("cnj", "detalhar_atos/7250.html")
    pagina = trocar_a_primeira(amostra, "Art. 2&ordm;", "</div></div>Art. 2&ordm;")
    with pytest.raises(PaginaInesperadaError, match="sairia cortado"):
        ler_ato(pagina, "7250")


def test_riscado_pelo_estilo_tambem_sai_do_texto():
    riscado = '<span style="TEXT-DECORATION: LINE-THROUGH">Redação antiga.</span> Art. 2&ordm;'
    ato = ler_ato(trocar_a_primeira(load_sample("cnj", "detalhar_atos/7250.html"), "Art. 2&ordm;", riscado), "7250")
    assert "Redação antiga." in ato["texto_com_riscado"]
    assert "Redação antiga." not in ato["texto"]


def test_link_do_texto_para_outra_norma_nao_vira_o_pdf_compilado():
    norma = '<a href="https://www.planalto.gov.br/lei.htm">Texto Compilado</a> Art. 2&ordm;'
    ato = ler_ato(trocar_a_primeira(load_sample("cnj", "detalhar_atos/7250.html"), "Art. 2&ordm;", norma), "7250")
    assert ato["url_compilado"] is None
    assert "Texto Compilado Art. 2º" in ato["texto"]


@pytest.mark.parametrize("pesquisa", [0, False, []])
def test_pesquisa_que_nao_e_texto_nao_lista_a_base_inteira(cnj, pesquisa):
    with pytest.raises(ValidationError):
        cnj.listar_atos(pesquisa)


def test_url_dos_atos():
    assert url_do_ato("110") == f"{ATOS_URL}/detalhar/110"
