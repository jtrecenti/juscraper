"""Contratos offline do ``cjsg`` do TRF2 e do TRF4 e do ``cjpg`` do TRF4 (samples de 26 e 27/12/2026)."""
from __future__ import annotations

import datetime
import json
import warnings
from urllib.parse import parse_qs

import pytest
import requests
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.common.exceptions import TermoSoNaEmentaWarning
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import css_first, parse_html
from juscraper.courts._eproc.busca import Pagina, total_da_busca
from juscraper.courts._eproc.parse import _numero
from juscraper.courts._eproc.trf_parse import _instancia
from tests._eproc.trf import SIGLAS, TIPO_HTML, adicionar_listas, adicionar_pagina, url_da_pagina, url_das_listas
from tests._helpers import classe_da_sigla, corpo_enviado, load_sample, load_sample_bytes, trocar

pytestmark = pytest.mark.usefixtures("pausas")
dos_dois = pytest.mark.parametrize("sigla", SIGLAS)

DO_FORMULARIO = {
    "txtPesquisa", "txtProcesso", "dtDecisaoInicio", "dtDecisaoFim", "dtPublicacaoInicio", "dtPublicacaoFim",
    "selOrigem[]", "rdoCampo", "selOrdenacao", "hdnPaginaAtual", "selTamanhoPagina",
}


def _corpo(pedido: requests.PreparedRequest) -> dict[str, list[str]]:
    return parse_qs(corpo_enviado(pedido), keep_blank_values=True)


def _enviado(sigla: str, metodo: str = "cjsg", **filtros) -> dict[str, list[str]]:
    """O corpo da busca com ``filtros``, que o portal responde sem documentos."""
    adicionar_listas(sigla)
    responses.add(
        responses.POST, url_da_pagina(sigla, 1), body=load_sample_bytes(sigla, "cjsg/no_results.html"),
        content_type=TIPO_HTML,
    )
    assert getattr(jus.scraper(sigla), metodo)("dano moral", paginas=1, **filtros).empty
    return _corpo(responses.calls[-1].request)


def _contagem(html: str) -> int:
    total = total_da_busca(Pagina.ler(html))
    assert total is not None
    return total


def _pagina(sigla: str, sample: str, metodo: str = "cjsg"):
    """A tabela de um sample, pelo parser público."""
    html = load_sample(sigla, f"{metodo}/{sample}.html", encoding="latin-1")
    return getattr(jus.scraper(sigla), f"{metodo}_parse")([html])


@dos_dois
@responses.activate
def test_busca_sem_filtro_leva_so_o_termo_as_origens_e_a_pagina(sigla):
    corpo = _enviado(sigla)

    assert set(corpo) == DO_FORMULARIO
    assert corpo["txtPesquisa"] == ["dano moral"]
    # O tribunal, a Turma Regional de Uniformização e as turmas recursais; as varas do TRF4 (4) são do cjpg.
    assert corpo["selOrigem[]"] == ["1", "2", "3"]
    assert corpo["rdoCampo"] == ["I"]
    assert corpo["selOrdenacao"] == ["1"]
    assert len(responses.calls) == 1  # sem classe, relator nem órgão, as listas não são lidas


@dos_dois
@responses.activate
def test_todos_os_filtros_chegam_ao_formulario(sigla):
    corpo = _enviado(
        sigla,
        buscar_em="ementa",
        processo="5006143-77.2020.4.04.7110",
        tipo_documento=["acordao", "Decisão Monocrática"],
        so_precedentes_relevantes=True,
        agrupar_resultados=True,
        turmas_recursais=False,
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio=datetime.date(2024, 2, 1),
        data_publicacao_fim="2024-04-30",
    )

    assert corpo == {
        "txtPesquisa": ["dano moral"],
        "txtProcesso": ["5006143-77.2020.4.04.7110"],
        "dtDecisaoInicio": ["01/01/2024"],
        "dtDecisaoFim": ["31/03/2024"],
        "dtPublicacaoInicio": ["01/02/2024"],
        "dtPublicacaoFim": ["30/04/2024"],
        "selOrigem[]": ["1"],
        "rdoCampo": ["E"],
        "selTipoDocumento[]": ["1", "2"],
        "chkPrecedenteRelevante": ["on"],
        "chkAgruparResultados": ["on"],
        "selOrdenacao": ["1"],
        "hdnPaginaAtual": ["1"],
        "selTamanhoPagina": ["10"],
    }


@dos_dois
@responses.activate
def test_caput_marca_a_caixa_dele(sigla):
    corpo = _enviado(sigla, buscar_em="caput")
    assert (corpo["rdoCampo"], corpo["chkCaput"]) == (["E"], ["on"])


@dos_dois
@responses.activate
def test_so_as_turmas_recursais_leva_a_uniformizacao_junto(sigla):
    assert _enviado(sigla, segundo_grau=False)["selOrigem[]"] == ["2", "3"]


@pytest.mark.parametrize(
    ("sigla", "filtros", "esperado"),
    [
        # As duas grafias da lista vão juntas.
        ("trf2", {"classe": "apelacao criminal"}, {"selClasse[]": ["APELAÇÃO CRIMINAL", "Apelação Criminal"]}),
        (
            "trf4",
            {"classe": ["APELAÇÃO CRIMINAL"], "relator": "adamastor nicolau turnes", "orgao_julgador": "10a turma"},
            {
                "selClasse[]": ["APELAÇÃO CRIMINAL"],
                "selRelator[]": ["ADAMASTOR NICOLAU TURNES"],
                "selOrgao[]": ["10ª Turma"],
            },
        ),
    ],
)
@responses.activate
def test_filtros_pelo_nome_vao_como_a_lista_os_escreve(sigla, filtros, esperado):
    corpo = _enviado(sigla, **filtros)
    assert {campo: corpo[campo] for campo in esperado} == esperado
    assert len(responses.calls) == 2


@dos_dois
@pytest.mark.parametrize("filtro", ["classe", "relator", "orgao_julgador"])
@responses.activate
def test_nome_fora_da_lista_e_recusado_antes_da_busca(sigla, filtro):
    adicionar_listas(sigla)
    with pytest.raises(ValueError, match=f"{filtro} 'Inexistente xyz' não está na lista do formulário"):
        jus.scraper(sigla).cjsg("dano moral", paginas=1, **{filtro: "Inexistente xyz"})
    assert len(responses.calls) == 1


@dos_dois
@responses.activate
def test_as_listas_sao_lidas_uma_vez_por_raspador(sigla):
    listas = adicionar_listas(sigla)
    adicionar_pagina(sigla, "dano moral", 1, "cjsg/no_results.html")
    raspador = jus.scraper(sigla)
    raspador.cjsg("dano moral", paginas=1, orgao_julgador={"trf2": "Corregedoria", "trf4": "10ª Turma"}[sigla])
    raspador.cjsg("dano moral", paginas=1, classe="Apelação Cível")
    assert listas.call_count == 1


@dos_dois
@responses.activate
def test_resposta_sem_as_listas_do_formulario_levanta(sigla):
    responses.replace(responses.POST, adicionar_listas(sigla).url, json={"arrClasse": {"A": "A"}})
    with pytest.raises(PaginaInesperadaError, match="não traz as opções de orgao_julgador, relator"):
        jus.scraper(sigla).cjsg("dano moral", paginas=1, classe="A")


@pytest.mark.parametrize(("sigla", "tipo"), [("trf4", "Súmula"), ("trf4", "Sentença"), ("trf2", "Voto")])
def test_tipo_que_o_tribunal_nao_tem_e_recusado(sigla, tipo):
    with pytest.raises(ValidationError, match=f"{sigla.upper()} cjsg: tipo_documento '{tipo}' não está no formulário"):
        jus.scraper(sigla).cjsg("dano moral", paginas=1, tipo_documento=tipo)


@dos_dois
def test_as_duas_instancias_desligadas_sao_recusadas(sigla):
    with pytest.raises(ValidationError, match="não podem ser False ao mesmo tempo"):
        jus.scraper(sigla).cjsg("dano moral", segundo_grau=False, turmas_recursais=False)


@dos_dois
@responses.activate
def test_pagina_2_vem_do_ajax_e_traz_outras_decisoes(sigla):
    for numero in (1, 2):
        adicionar_pagina(sigla, "dano moral", numero, f"cjsg/results_normal_page_0{numero}.html")

    df = jus.scraper(sigla).cjsg("dano moral", paginas=[1, 2])

    assert [chamada.request.url for chamada in responses.calls] == [url_da_pagina(sigla, 1), url_da_pagina(sigla, 2)]
    assert len(df) == 20
    assert set(df["id_jurisprudencia"][:10]) != set(df["id_jurisprudencia"][10:])
    # O portal declara ISO-8859-1 também no AJAX, em que o palpite do charset erra.
    assert df["orgao_julgador"].str.contains("ª").any()


@dos_dois
@responses.activate
def test_busca_inteira_de_uma_pagina_custa_um_pedido(sigla):
    adicionar_pagina(sigla, "", 1, "cjsg/single_page.html")
    df = jus.scraper(sigla).cjsg("", processo="5006143-77.2020.4.04.7110")
    assert len(df) == {"trf2": 1, "trf4": 2}[sigla]
    assert len(responses.calls) == 1


@dos_dois
@responses.activate
def test_busca_inteira_repassa_a_pagina_que_repetiu_uma_decisao(sigla):
    """A página 2 da primeira passada repete um documento da 1, no lugar do que a segunda traz."""
    paginas = [load_sample(sigla, f"cjsg/results_normal_page_0{n}.html", encoding="latin-1") for n in (1, 2)]
    raspador = jus.scraper(sigla)
    da_1, da_2 = (raspador.cjsg_parse([pagina])["id_jurisprudencia"] for pagina in paginas)
    contagem = _contagem(paginas[0])
    um, dois = (trocar(p, f"{contagem} documentos encontrados", "20 documentos encontrados") for p in paginas)
    # As capturas podem repetir documentos entre si: os da página 2 ganham ids próprios.
    for i, codigo in enumerate(da_2):
        dois = trocar(dois, f'id="resultado{codigo}"', f'id="resultado{i:029d}"')
    repetida = trocar(dois, f'id="resultado{0:029d}"', f'id="resultado{da_1[0]}"')
    responses.add(responses.POST, url_da_pagina(sigla, 1), body=um.encode("latin-1"))
    for corpo in (repetida, dois):
        responses.add(responses.POST, url_da_pagina(sigla, 2), body=corpo.encode("latin-1"))

    ids = raspador.cjsg("dano moral")["id_jurisprudencia"]

    assert ids.is_unique
    assert len(ids) == 20
    assert len(responses.calls) == 4


@dos_dois
@responses.activate
def test_redirecionamento_e_pagina_sem_contagem_levantam(sigla):
    responses.add(responses.POST, url_da_pagina(sigla, 1), status=302, headers={"Location": "https://outro.jus.br/"})
    with pytest.raises(RuntimeError, match=f"{sigla.upper()}: busca redirecionada"):
        jus.scraper(sigla).cjsg("dano moral", paginas=1)
    responses.replace(responses.POST, url_da_pagina(sigla, 1), body="<html><title>eproc</title></html>")
    with pytest.raises(PaginaInesperadaError):
        jus.scraper(sigla).cjsg("dano moral", paginas=1)


@pytest.mark.parametrize(
    ("sigla", "sample", "instancia", "tipo"),
    [
        ("trf2", "turmas_recursais", {"turma_recursal"}, {"acordao"}),
        ("trf4", "turmas_recursais", {"turma_recursal"}, {"acordao"}),
        ("trf2", "sentencas", {None}, {"sentenca"}),
        ("trf4", "anteriores_ao_eproc", {"segundo_grau"}, {"acordao"}),
        ("trf2", "vice_presidencia", {"segundo_grau"}, {"decisao_presidencia"}),
        ("trf4", "vice_presidencia", {"segundo_grau"}, {"decisao_presidencia"}),
    ],
)
def test_instancia_e_tipo_da_decisao(sigla, sample, instancia, tipo):
    df = _pagina(sigla, sample)
    assert set(df["instancia"]) == instancia
    assert set(df["tipo_decisao"]) == tipo


@dos_dois
def test_monocratica_traz_o_texto_em_decisao_sem_o_repetir_na_ementa(sigla):
    df = _pagina(sigla, "monocraticas")
    assert set(df["tipo_decisao"]) == {"monocratica"}
    assert df["ementa"].isna().all()
    assert df["decisao"].str.len().min() > 500


@dos_dois
def test_campos_de_uma_pagina(sigla):
    df = _pagina(sigla, "results_normal_page_01")
    obrigatorias = ["processo", "classe", "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "uf"]
    assert df[obrigatorias].notna().all().all()
    assert df["data_julgamento"].map(type).eq(datetime.date).all()
    assert df["processo"].str.fullmatch(r"\d{7}-\d{2}\.\d{4}\.4\.0[24]\.\d{4}").all()
    assert not df["classe"].str.contains(" - ").any()  # sem a sigla do portal ("ApCiv - ")
    assert df["id_jurisprudencia"].str.fullmatch(r"\d{29,30}").all()
    # O link de copiar da ementa traz o nome do ícone, que não vira coluna.
    assert not [coluna for coluna in df.columns if "copy" in coluna]


def test_documentos_anteriores_ao_eproc_trazem_os_rotulos_que_so_eles_tem():
    df = _pagina("trf4", "anteriores_ao_eproc")
    assert {"fonte", "indexacao", "referencia_legislativa"} <= set(df.columns)
    # O número de antes do CNJ sai como o portal o escreve, sem o sufixo do tribunal.
    assert df["processo"].str.fullmatch(r"\d{4}\.\d{2}\.\d{2}\.\d{6}-\w").any()
    assert not df["processo"].str.contains("/").any()


@responses.activate
def test_cjpg_do_trf4_pede_so_as_varas():
    corpo = _enviado("trf4", "cjpg", orgao_julgador="10ª Vara Federal de Porto Alegre")
    assert corpo["selOrigem[]"] == ["4"]
    assert corpo["selOrgao[]"] == ["10ª Vara Federal de Porto Alegre"]
    assert set(corpo) == DO_FORMULARIO | {"selOrgao[]"}


def test_cjpg_do_trf4_traz_a_sentenca_inteira():
    df = _pagina("trf4", "sentencas", "cjpg")
    assert set(df["tipo_decisao"]) == {"sentenca"}
    assert df["inteiro_teor"].str.len().min() > 2000
    assert df["relator"].notna().all()
    assert not {"ementa", "decisao", "instancia"} & set(df.columns)


def test_trf2_nao_tem_cjpg():
    assert not hasattr(jus.scraper("trf2"), "cjpg")


@dos_dois
@pytest.mark.parametrize("metodo", ["cpopg", "cposg"])
def test_consulta_processual_diz_que_o_captcha_e_so_dela(sigla, metodo):
    with pytest.raises(NotImplementedError, match=rf"só a jurisprudência .*Turnstile.*{sigla}_captcha\.md"):
        getattr(jus.scraper(sigla), metodo)("5006143-77.2020.4.04.7110")


@dos_dois
@responses.activate
def test_busca_agrupada_nao_se_divide_por_data(sigla, mocker):
    """O portal agrupa em cada pedido: dividida, a busca traria o mesmo grupo em cada período."""
    mocker.patch("juscraper.courts._eproc.trf_download.LIMITE_DA_JANELA", 10)
    paginas = [load_sample(sigla, f"cjsg/results_normal_page_0{n}.html", encoding="latin-1") for n in (1, 2)]
    contagem = _contagem(paginas[0])
    for numero, pagina in enumerate(paginas, start=1):
        curta = trocar(pagina, f"{contagem} documentos encontrados", "20 documentos encontrados")
        responses.add(responses.POST, url_da_pagina(sigla, numero), body=curta.encode("latin-1"))

    df = jus.scraper(sigla).cjsg("dano moral", agrupar_resultados=True)

    assert len(df) == 20
    assert [_corpo(c.request)["dtDecisaoInicio"] for c in responses.calls] == [[""], [""]]


@pytest.mark.parametrize(
    ("orgao", "tipo", "esperada"),
    [
        ("GABINETE PRESIDÊNCIA - TRU", "Decisão monocrática", "turma_recursal"),
        ("GABINETE 28 - RJ PREV - TRU", "Decisão monocrática", "turma_recursal"),
        ("Turma Regional de Uniformização - Cível", "Acórdão", "turma_recursal"),
        ("5ª TURMA ESPECIALIZADA", "Acórdão", "segundo_grau"),
        ("11ª VARA FEDERAL DO RIO DE JANEIRO", "Decisão monocrática", None),
        ("1ª TURMA RECURSAL DO RIO DE JANEIRO", "Sentença", None),
    ],
)
def test_instancia_pelos_nomes_de_orgao_da_lista(orgao, tipo, esperada):
    assert _instancia(tipo, orgao) == esperada


@responses.activate
def test_lista_vazia_de_outro_filtro_nao_impede_a_busca():
    listas = json.loads(load_sample("trf4", "cjsg/listas.json")) | {"arrOrgao": []}
    responses.add(responses.POST, url_das_listas("trf4"), json=listas)
    adicionar_pagina("trf4", "x", 1, "cjsg/no_results.html")

    trf4 = jus.scraper("trf4")
    assert trf4.cjsg("x", classe="Apelação Cível").empty
    with pytest.raises(PaginaInesperadaError, match=r"orgao_julgador.*vazia"):
        trf4.cjsg("x", orgao_julgador="1ª Turma")


@pytest.mark.parametrize(
    ("texto", "numero"),
    [("2012.900035-X/TJSC", "2012.900035-X"), ("5006143-77.2020.4.04.7110/RS", "5006143-77.2020.4.04.7110")],
)
def test_numero_do_processo_sem_link(texto, numero):
    campo = css_first(parse_html(f"<div><p>AC - Apelação</p><p>{texto}</p></div>"), "div")
    assert campo is not None
    assert _numero(campo) == numero


@dos_dois
@pytest.mark.parametrize(
    ("pesquisa", "filtros", "avisa"),
    [
        ("dano moral", {"buscar_em": "ementa", "tipo_documento": "Decisão monocrática"}, True),
        ("dano moral", {"buscar_em": "caput", "tipo_documento": "Despacho/Decisão da Vice-Presidência"}, True),
        ("dano moral", {"tipo_documento": "Decisão monocrática"}, False),
        ("dano moral", {"buscar_em": "ementa", "tipo_documento": "Acórdão"}, False),
        ("dano moral", {"buscar_em": "ementa"}, False),
        ("", {"buscar_em": "ementa", "tipo_documento": "Decisão monocrática"}, False),
    ],
)
def test_avisa_do_termo_na_ementa_de_quem_nao_a_tem(sigla, pesquisa, filtros, avisa):
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        classe_da_sigla(sigla).INPUT_CJSG(pesquisa=pesquisa, **filtros)
    assert [aviso.category for aviso in avisos] == [TermoSoNaEmentaWarning] * avisa
