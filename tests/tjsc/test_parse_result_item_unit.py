"""Unit tests for the TJSC result-item parser.

Most tests characterize behavior kept from the original parser. The tests on
``DECISÃO``, on the ``/TJSC`` and ``/SC`` suffixes and on the class read from
the ``<span>`` lock fixes: they fail against the parser that predates them.
"""
import datetime
from pathlib import Path

import pytest
from bs4 import BeautifulSoup, SoupStrainer

from juscraper.core.html import HtmlElement, css_first, css_select, parse_html
from juscraper.courts.tjsc.parse import _parse_result_item, _resolve_field, cjsg_parse_manager
from tests._helpers import load_sample, trocar
from tests._samples import ler_sample_texto, samples_em

# HTML mínimo com variantes de rótulo que as páginas reais gravadas não
# reproduzem: DECISÃO antes e depois de EMENTA, rótulo sem acento, rótulo
# desconhecido, rótulo conhecido dentro de texto maior e rótulo sem valor.
# Não é resposta do portal; por isso fica aqui e não em ``samples/``.
ITENS_COM_VARIANTES = """\
  <div class="resultadoItem" id="direct-labels">
    <div class="resLabel">ÓRGÃO JULGADOR</div>
    <div class="resValue">Primeira Câmara</div>
    <div class="resLabel">RELATORA</div>
    <div class="resValue">Desembargadora Ana</div>
    <div class="resLabel">EMENTA</div>
    <div class="resValue">Ementa preferencial</div>
    <div class="resLabel">DECISÃO</div>
    <div class="resValue">Decisão posterior</div>
  </div>

  <div class="resultadoItem" id="normalized-labels">
    <div class="resLabel">ORGAO JULGADOR</div>
    <div class="resValue">Segunda Câmara</div>
    <div class="resLabel">DATA DA PUBLICACAO</div>
    <div class="resValue">02/07/2025</div>
    <div class="resLabel">DECISAO</div>
    <div class="resValue">Decisão usada como ementa</div>
    <div class="resLabel">CAMPO DESCONHECIDO</div>
    <div class="resValue">Valor ignorado</div>
  </div>

  <div class="resultadoItem" id="decision-before-summary">
    <div class="resLabel">DECISÃO</div>
    <div class="resValue">Decisão preservada</div>
    <div class="resLabel">EMENTA</div>
    <div class="resValue">Ementa preferencial</div>
  </div>

  <div class="resultadoItem" id="partial-labels">
    <div class="resLabel">INFORMAÇÃO DO RELATOR</div>
    <div class="resValue">Desembargador Bruno</div>
    <div class="resLabel">DATA DO JULGAMENTO DO RECURSO</div>
    <div class="resValue">01/07/2025</div>
  </div>

  <div class="resultadoItem" id="primeiro-grau-magistrado">
    <div class="resLabel">MAGISTRADO</div>
    <div class="resValue">Juiz Carlos</div>
  </div>

  <div class="resultadoItem" id="primeiro-grau-magistrada">
    <div class="resLabel">MAGISTRADA</div>
    <div class="resValue">Juíza Diana</div>
  </div>

  <div class="resultadoItem" id="truncated-pairs">
    <div class="resLabel">UF</div>
    <div class="resLabel">RELATOR</div>
    <div class="resValue">SC</div>
  </div>
"""


def _sample_items() -> dict[str, HtmlElement]:
    doc = parse_html(ITENS_COM_VARIANTES)
    return {str(item.get("id")): item for item in css_select(doc, "div.resultadoItem")}


def test_rotulos_das_paginas_gravadas_resolvem_para_o_campo_certo():
    """Cada rótulo das páginas gravadas, com e sem acento, cai no campo dele; ``REVISORA`` fica de fora."""
    pasta = Path(__file__).parent / "samples" / "cjsg"
    rotulos = {
        rotulo.get_text(strip=True).upper()
        for arquivo in samples_em(pasta, "*.html")
        for rotulo in BeautifulSoup(
            ler_sample_texto(arquivo, "latin-1"), "html.parser", parse_only=SoupStrainer("div", class_="resLabel")
        ).find_all("div", class_="resLabel")
    }
    assert {rotulo: _resolve_field(rotulo) for rotulo in rotulos} == {
        "PROCESSO": "processo",
        "UF": "uf",
        "ÓRGÃO JULGADOR": "orgao_julgador",
        "DATA DO JULGAMENTO": "data_julgamento",
        "DATA DA PUBLICAÇÃO": "data_publicacao",
        "RELATOR": "relator",
        "RELATORA": "relator",
        "REVISORA": None,
        "EMENTACONTENT_COPY": "ementa",
        "DECISÃO": "decisao",
        "DECISÃOCONTENT_COPY": "decisao",  # nas monocráticas, com o botão de copiar que a ementa também tem
    }


def test_parse_result_item_keeps_later_decision():
    """A DECISÃO after EMENTA stays next to it."""
    result = _parse_result_item(_sample_items()["direct-labels"])

    assert result == {
        "orgao_julgador": "Primeira Câmara",
        "relator": "Desembargadora Ana",
        "ementa": "Ementa preferencial",
        "decisao": "Decisão posterior",
    }


def test_parse_result_item_fills_ementa_from_decisao_and_keeps_both():
    """DECISÃO fills a missing ementa and stays as its own field.

    Unaccented label variants map directly and unknown labels are ignored.
    """
    result = _parse_result_item(_sample_items()["normalized-labels"])

    assert result == {
        "orgao_julgador": "Segunda Câmara",
        "data_publicacao": "02/07/2025",
        "ementa": "Decisão usada como ementa",
        "decisao": "Decisão usada como ementa",
    }


def test_parse_result_item_keeps_decision_when_it_precedes_explicit_summary():
    """DECISÃO remains available when a later EMENTA takes precedence."""
    result = _parse_result_item(_sample_items()["decision-before-summary"])

    assert result == {
        "decisao": "Decisão preservada",
        "ementa": "Ementa preferencial",
    }


def test_parse_result_item_preserves_partial_matching():
    """Known labels embedded in longer text keep the first matching field."""
    result = _parse_result_item(_sample_items()["partial-labels"])

    assert result == {
        "relator": "Desembargador Bruno",
        "data_julgamento": "01/07/2025",
    }


@pytest.mark.parametrize(("item", "nome"), [("magistrado", "Juiz Carlos"), ("magistrada", "Juíza Diana")])
def test_parse_result_item_magistrado_do_primeiro_grau_vai_a_relator(item, nome):
    """As sentenças e os despachos do primeiro grau trazem MAGISTRADO ou MAGISTRADA no lugar de RELATOR."""
    assert _parse_result_item(_sample_items()[f"primeiro-grau-{item}"]) == {"relator": nome}


def test_parse_result_item_pareia_cada_rotulo_com_o_valor_seguinte():
    """Cada rótulo fica com o ``resValue`` que o segue; rótulo sem valor próprio sai.

    Antes, rótulos e valores eram pareados pela posição, e o valor ``SC``, que
    vem depois de RELATOR, ia para ``uf``.
    """
    result = _parse_result_item(_sample_items()["truncated-pairs"])

    assert result == {"relator": "SC"}


def test_cjsg_parse_manager_drops_items_without_ementa_or_processo():
    """Items with neither ``ementa`` nor ``processo`` do not become rows.

    ``partial-labels``, ``truncated-pairs`` and the two ``primeiro-grau`` items are dropped; the other three stay.
    """
    with pytest.warns(UserWarning, match=r"3 registro\(s\) sem número de processo"):
        df = cjsg_parse_manager([ITENS_COM_VARIANTES])

    assert len(_sample_items()) == 7
    assert len(df) == 3
    assert df["ementa"].notna().all()


def test_cjsg_parse_manager_reads_process_number_without_link():
    """Registro sem link ``a.numero-processo`` traz o número como texto (#495).

    Sample real: acórdão do Conselho da Magistratura, julgado em 09/07/2027
    segundo o portal, que mostra ``0000.14.36.787202-3/TJSC`` sem link.
    """
    df = cjsg_parse_manager([load_sample("tjsc", "cjsg/processo_sem_link.html", encoding="latin-1")])

    assert df["processo"].tolist() == ["0000.14.36.787202-3"]
    assert df["data_julgamento"].tolist() == [datetime.date(2027, 7, 9)]


def test_cjsg_parse_manager_drops_sc_suffix_from_linked_process_number():
    """O link traz ``<número>/SC`` além de ``<número>/TJSC``; nenhum sufixo fica em ``processo``.

    Sample real (16/11/2026): ``0000.20.06.300854-0/SC`` e
    ``0000.20.06.047047-0/TJSC`` na mesma página, os dois com link.
    """
    df = cjsg_parse_manager([load_sample("tjsc", "cjsg/processo_sufixo_sc.html", encoding="latin-1")])

    assert {"0000.20.06.300854-0", "0000.20.06.047047-0"} <= set(df["processo"])
    assert not df["processo"].str.contains("/").any()


def test_cjsg_parse_manager_warns_when_process_number_is_missing():
    """Sem link nem texto ``/TJSC``, a linha fica sem processo e há aviso."""
    html = """
    <div class="resultadoItem">
      <div class="resLabel">PROCESSO</div>
      <div class="resValue"><span>422070 - Recurso Administrativo</span></div>
      <div class="resLabel">EMENTA</div>
      <div class="resValue">Ementa sem número</div>
    </div>
    """

    with pytest.warns(UserWarning, match="1 registro\\(s\\) sem número de processo"):
        df = cjsg_parse_manager([html])

    assert df["ementa"].tolist() == ["Ementa sem número"]
    assert "processo" not in df.columns


@pytest.mark.parametrize(
    ("sample", "classes"),
    [
        # Código numérico no lugar da sigla (Conselho da Magistratura), sem link no número.
        ("processo_sem_link.html", ["Recurso Administrativo"]),
        # Sigla em caixa mista (ApCiv) ao lado de sigla em maiúsculas (RCIJEF).
        ("results_normal_page_01.html", ["RECURSO CÍVEL"] + ["Apelação"] * 7 + ["RECURSO CÍVEL"] * 2),
        # Outra sigla em caixa mista (AgExPe), com RSE e AI.
        (
            "filtro_data_julgamento.html",
            ["RECURSO EM SENTIDO ESTRITO", "Agravo de Execução Penal", "Apelação"]
            + ["Agravo de Instrumento"] * 4
            + ["Apelação"] * 3,
        ),
        # Sigla com espaço (``HC TR``), que a leitura pela forma da linha perdia.
        (
            "classe_sigla_com_espaco.html",
            ["Agravo de Execução Penal", "Apelação Criminal", "Habeas Corpus Criminal", "Habeas Corpus Criminal TR"]
            + ["Habeas Corpus Criminal"] * 5
            + ["Agravo de Execução Penal"],
        ),
    ],
)
def test_cjsg_parse_manager_reads_class_from_span_of_second_column(sample, classes):
    """A classe vem do ``<span>`` da segunda coluna do campo PROCESSO, nos layouts dos samples reais."""
    df = cjsg_parse_manager([load_sample("tjsc", f"cjsg/{sample}", encoding="latin-1")])

    assert df["classe"].tolist() == classes


def test_parse_result_item_keeps_span_text_without_separator():
    """Sem `` - `` no ``<span>``, a classe é o texto inteiro dele."""
    html = """
    <div class="resultadoItem">
      <div class="resLabel">PROCESSO</div>
      <div class="resValue">
        <div class="row">
          <div class="col-12 col-md-auto"><a class="numero-processo">5000000-00.2024.8.24.0000/TJSC</a></div>
          <div class="col-12 col-md-auto"><span>Apelação</span></div>
        </div>
      </div>
    </div>
    """
    item = css_first(parse_html(html), "div.resultadoItem")
    assert item is not None

    assert _parse_result_item(item)["classe"] == "Apelação"


def test_cjsg_parse_manager_warns_when_class_span_is_missing():
    """Registro com processo e sem o ``<span>`` da classe fica sem classe, com aviso."""
    html = load_sample("tjsc", "cjsg/processo_sem_link.html", encoding="latin-1")
    span = "<span>422070 - Recurso Administrativo</span>"
    assert html.count(span) == 1

    with pytest.warns(UserWarning, match=r"1 registro\(s\) sem classe"):
        df = cjsg_parse_manager([html.replace(span, "")])

    assert df["processo"].tolist() == ["0000.14.36.787202-3"]
    assert "classe" not in df.columns


def test_ementa_mantem_o_texto_escapado_do_inicio():
    """O ``&lt;`` do começo da ementa não vira tag nem some com o texto até o ``>``."""
    html = load_sample("tjsc", "cjsg/single_page.html", encoding="latin-1")
    abertura = 'id="campo-completo-321785499364998517185392115822-EMENTA">'

    df = cjsg_parse_manager([trocar(html, abertura, abertura + "Ver &lt;https://www.tjsc.jus.br&gt;. ")])

    assert df["ementa"].iloc[0].startswith("Ver <https://www.tjsc.jus.br>. DIREITO CIVIL")
