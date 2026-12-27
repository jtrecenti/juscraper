"""O texto que a busca do TJTO já traz, em ``div.content_ementa`` (#1327).

Nos acórdãos, a ementa, que sai em ``ementa`` igual à do ``ementa.php``, sem
o "1" solto e o rodapé de citação que a página acrescenta. Nas decisões
monocráticas e nas sentenças, a decisão inteira, até a assinatura, em
``inteiro_teor``. As amostras não cortam esse texto: o script de captura só
tira a barra lateral de filtros.
"""

import json
import re

import pytest

from juscraper.common.texto import html_para_texto
from juscraper.courts.tjto.parse import cjsg_parse_manager
from tests._helpers import load_sample, trocar

_ACORDAOS = [
    "cjsg/duas_instancias.html",
    "cjsg/results_normal_page_01.html",
    "cjsg/results_normal_page_02.html",
    "cjsg/single_page.html",
]
_DECISOES_INTEIRAS = [
    "cjsg/decisoes_single_page.html",
    "cjsg/decisoes_turmas_recursais.html",
    "cjpg/results_normal_page_01.html",
    "cjpg/results_normal_page_02.html",
    "cjpg/sentencas_page_01.html",
    "cjpg/single_page.html",
]


@pytest.mark.parametrize("uuid", ["f4b3440350bb6c8e6bdd708d78c43e85", "a9a493e88b4575de7c18f6411c49348b"])
def test_ementa_da_busca_e_a_do_ementa_php(uuid):
    tabela = cjsg_parse_manager([load_sample("tjto", "cjsg/results_normal_page_01.html")]).set_index("uuid")
    doc = json.loads(load_sample("tjto", f"cjsg/ementa_{uuid}.json"))["response"]["docs"][0]

    assert tabela.loc[uuid, "ementa"] == html_para_texto(doc["ementa"])
    assert tabela.loc[uuid, "inteiro_teor"] is None


@pytest.mark.parametrize("sample", _ACORDAOS)
def test_acordao_traz_a_ementa_sem_o_rodape(sample):
    tabela = cjsg_parse_manager([load_sample("tjto", sample)])

    assert tabela["inteiro_teor"].isna().all()
    for ementa in tabela["ementa"]:
        assert len(ementa) > 100
        assert "(TJTO ," not in ementa
        assert not ementa.endswith("1"), ementa[-80:]


@pytest.mark.parametrize("sample", _DECISOES_INTEIRAS)
def test_decisao_e_sentenca_vem_inteiras_ate_a_assinatura(sample):
    tabela = cjsg_parse_manager([load_sample("tjto", sample)])

    assert tabela["ementa"].isna().all()
    for texto in tabela["inteiro_teor"]:
        assert "<" not in texto
        # Em 4 sentenças da amostra, uma nota de rodapé vem depois da assinatura.
        assert re.search(r"Documento eletrônico assinado por .+\n?Informações adicionais da assinatura", texto)
        assert re.search(r"Data e Hora: \d{1,2}/\d{1,2}/\d{4}, às \d{2}:\d{2}:\d{2}", texto)


def test_sentenca_longa_vem_sem_corte():
    tabela = cjsg_parse_manager([load_sample("tjto", "cjpg/sentencas_page_01.html")])
    primeira = tabela["inteiro_teor"].iloc[0]

    assert primeira.startswith("Despejo por Falta de Pagamento Cumulado Com Cobrança Nº 0002320-71.2025.8.27.2733/TO")
    assert "\nSENTENÇA\n" in primeira
    assert "\nII - FUNDAMENTAÇÃO\n" in primeira
    assert primeira.endswith("Signatário (a): LUCIANA COSTA AGLANTZAKIS Data e Hora: 20/10/2026, às 17:35:36")
    assert tabela["inteiro_teor"].str.len().max() > 30_000


@pytest.mark.parametrize("sample", ["cjsg/no_results.html", "cjpg/no_results.html"])
def test_busca_vazia_traz_as_colunas_de_texto(sample):
    tabela = cjsg_parse_manager([load_sample("tjto", sample)])

    assert tabela.empty
    assert {"ementa", "inteiro_teor"} <= set(tabela.columns)


@pytest.mark.parametrize(
    ("sample", "coluna", "vazia"),
    [
        ("cjsg/results_normal_page_01.html", "ementa", "inteiro_teor"),
        ("cjpg/sentencas_page_01.html", "inteiro_teor", "ementa"),
    ],
)
def test_sem_a_aba_ativa_o_rodape_decide_a_coluna(sample, coluna, vazia):
    """Sem a classe ``active`` nas abas, acórdão é o documento com o rodapé de citação."""
    html = load_sample("tjto", sample).replace("nav-link active", "nav-link")

    tabela = cjsg_parse_manager([html])

    assert tabela[coluna].notna().all()
    assert tabela[vazia].isna().all()
    assert set(tabela["tipo_decisao"]) == {"acordao" if coluna == "ementa" else None}


def test_texto_escapado_do_inicio_nao_some():
    """O ``&lt;`` do começo de ``div.content_ementa`` não vira tag nem some com o texto até o ``>``."""
    html = load_sample("tjto", "cjsg/decisoes_single_page.html")
    abertura = 'id="content_b38943196c84633d6e61389335437366" readonly="">'

    tabela = cjsg_parse_manager([trocar(html, abertura, abertura + "Ver &lt;https://www.tjto.jus.br&gt;. ")])

    assert tabela["inteiro_teor"].iloc[0].startswith("Ver <https://www.tjto.jus.br>. Apelação Cível")
