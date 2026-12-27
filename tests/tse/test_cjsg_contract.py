"""Contratos offline do ``cjsg`` do TSE, com os samples reais de ``tests/tse/samples/cjsg``.

O Chrome que gera os tokens do hCaptcha sai pelo fixture ``tokens``: o
gerador falso devolve ``token-1``, ``token-2``... e o contrato confere que cada
pedido leva um token novo.
"""
import json
import re
from datetime import date

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError
from juscraper.courts.tse.download import (
    CAMPO_INTEIRO_TEOR,
    CAMPOS_DA_BUSCA,
    INTERVALO_BUSCA,
    PORTAL,
    ServidorDaBuscaError,
    VerificacaoAntirroboError,
)
from juscraper.courts.tse.parse import cjsg_parse, cjsg_tabela
from juscraper.courts.tse.schemas import TIPOS_DECISAO_DO_PORTAL, OutputCJSGTSE
from tests._helpers import corpo_json_enviado, linhas_com_none, load_sample, trocar_o_chrome_dos_tokens

pytestmark = pytest.mark.usefixtures("pausas")

URL_TSE = "https://sjur-pesquisa-api.tse.jus.br/tse/sjur-pesquisa-backend/rest/public/pesquisa"
URL_TRES = "https://sjur-pesquisa-api.tse.jus.br/tres/sjur-pesquisa-backend/rest/public/pesquisa"
CANONICAS = [
    "processo",
    "classe",
    "assunto",
    "tipo_decisao",
    "tipo_decisao_portal",
    "relator",
    "data_julgamento",
    "data_publicacao",
    "ementa",
    "decisao",
    "inteiro_teor",
    "codigo_decisao",
]
AMOSTRAS = (
    "results_normal_page_01.json",
    "results_normal_page_02.json",
    "single_page.json",
    "tre_sp.json",
    "decisoes_antigas.json",
    "classe_sem_termo.json",
)


@pytest.fixture
def tokens(mocker):
    """Troca o Chrome por um de tokens numerados (:func:`~tests._helpers.trocar_o_chrome_dos_tokens`)."""
    return trocar_o_chrome_dos_tokens(mocker)


def _registros(sample: str) -> list[dict]:
    registros: list[dict] = json.loads(load_sample("tse", f"cjsg/{sample}"))["content"]
    return registros


def _add(sample: str, url: str = URL_TSE) -> None:
    responses.add(responses.POST, url, body=load_sample("tse", f"cjsg/{sample}"), content_type="application/json")


def _add_classes(tribunal: str = "tse") -> None:
    pasta = "catalogos" if tribunal == "tse" else f"catalogos_{tribunal}"
    responses.add(
        responses.POST,
        f"https://sjur-pesquisa-api.tse.jus.br/{tribunal}/sjur-pesquisa-backend/rest/public/pesquisa/classes",
        body=load_sample("tse", f"{pasta}/classes.json"),
        content_type="application/json",
    )


def _siglas_enviadas(chamada) -> list[str]:
    siglas: list[str]
    [siglas] = [c["terms"]["siglaClasse.keyword"] for c in _consulta(chamada)["bool"]["must"]
                if "siglaClasse.keyword" in c.get("terms", {})]
    return siglas


def _tokens_enviados() -> list[str]:
    return [corpo_json_enviado(c.request)["captchaToken"] for c in responses.calls]


def _consulta(chamada) -> dict:
    consulta: dict = json.loads(corpo_json_enviado(chamada.request)["termoPesquisa"])
    return consulta


@pytest.mark.parametrize("sample", AMOSTRAS)
def test_cjsg_parse_da_os_nomes_canonicos(sample):
    registros = _registros(sample)
    linhas = cjsg_parse(registros)

    assert len(linhas) == len(registros) > 0
    for bruto, linha in zip(registros, linhas, strict=True):
        assert list(linha)[: len(CANONICAS)] == CANONICAS
        assert not {
            "textoEmenta", "textoDecisao", "dataDecisao", "descricaoClasse", "codigoDecisao", "assuntos"
        } & linha.keys()
        assert linha["processo"] == (bruto["numeroUnicoFormatado"] or bruto["numeroProcesso"])
        # Texto de campo curto, sem os espaços que a API às vezes deixa no fim.
        assert linha["classe"] == bruto["descricaoClasse"]
        assert linha["tipo_decisao_portal"] == bruto["descricaoTipoDecisao"].strip()
        assert linha["data_julgamento"] == bruto["dataDecisao"]
        assert linha["codigo_decisao"] == bruto["codigoDecisao"]
        # As listas aninhadas continuam como vêm.
        assert linha["relatores"] == bruto["relatores"]
        assert linha["relator"]
        # O assunto sai em texto, sem a marcação do termo buscado.
        assert linha["assunto"] is None or "<" not in linha["assunto"]
        # A decisão monocrática pode vir sem ementa; o texto que vem sai sem as tags.
        assert bool(linha["ementa"]) == bool(bruto["textoEmenta"])
        assert not re.search(r"<(?:div|p|br|html|body)\b", (linha["ementa"] or "") + (linha["decisao"] or ""))
    # As datas saem em ``date`` só na tabela (``cjsg_tabela``); é ela que segue o schema.
    tabela = cjsg_tabela(registros)
    for linha in linhas_com_none(tabela):
        OutputCJSGTSE.model_validate(linha)


def test_decisao_antiga_sem_numero_unico_usa_o_numero_do_processo():
    """Antes do número único (1996), ``processo`` é o número que o portal mostra."""
    registros = _registros("decisoes_antigas.json")
    sem_numero_unico = [r for r in registros if not r["numeroUnicoFormatado"]]

    linhas = cjsg_parse(sem_numero_unico)

    assert sem_numero_unico
    assert [linha["processo"] for linha in linhas] == [r["numeroProcesso"] for r in sem_numero_unico]


def test_data_publicacao_e_a_primeira_publicacao_com_data():
    """Nas decisões antigas, a primeira publicação às vezes vem sem data."""
    registros = _registros("decisoes_antigas.json")
    sem_data_na_primeira = [r for r in registros if not r["publicacoes"][0]["dataPublicacao"]]

    linhas = cjsg_parse(sem_data_na_primeira)

    assert sem_data_na_primeira
    for bruto, linha in zip(sem_data_na_primeira, linhas, strict=True):
        primeira = next(p["dataPublicacao"] for p in bruto["publicacoes"] if p["dataPublicacao"])
        assert linha["data_publicacao"] == primeira


@pytest.mark.parametrize("lista", [None, "texto", [], [None, "x", {}, {"nomeAssunto": "", "dataPublicacao": None}]])
def test_assunto_e_data_vazios_sem_objeto_preenchido_na_lista(lista):
    linha, = cjsg_parse([{"assuntos": lista, "publicacoes": lista}])

    assert linha["assunto"] is None
    assert linha["data_publicacao"] is None


def test_campos_saem_sem_o_destaque_do_termo_buscado():
    """A API marca o termo buscado em qualquer campo da busca, também nos aninhados."""
    destaque = "<span class='highlighted'>{}</span>"
    registro = {
        "numeroUnicoFormatado": destaque.format("0600023-85.2024.6.17.0061"),
        "descricaoClasse": f"{destaque.format('Recurso')} Especial Eleitoral",
        "descricaoTipoDecisao": destaque.format("Acórdão"),
        "relatores": [{"nome": f"{destaque.format('Cármen')} Lúcia", "competencia": "Relator(a)"}],
        "catalogos": [{"nomeTema": f"PARTIDO POLÍTICO - {destaque.format('PROPAGANDA')} PARTIDÁRIA"}],
    }

    [linha] = cjsg_parse([registro])

    assert linha["processo"] == "0600023-85.2024.6.17.0061"
    assert linha["classe"] == "Recurso Especial Eleitoral"
    assert (linha["tipo_decisao"], linha["tipo_decisao_portal"]) == ("acordao", "Acórdão")
    assert linha["relator"] == "Cármen Lúcia"
    assert linha["catalogos"] == [{"nomeTema": "PARTIDO POLÍTICO - PROPAGANDA PARTIDÁRIA"}]


def test_relator_junta_quem_relata_e_cai_no_primeiro_nome():
    relatores = [
        {"nome": "Fulano", "competencia": "Relator(a)"},
        {"nome": "Beltrano", "competencia": "Redator(a) para o acórdão"},
        {"nome": "Sicrano", "competencia": "Relator(a) designado(a)"},
    ]
    sem_relator = [{"nome": "Fulano", "competencia": None}, {"nome": "Beltrano", "competencia": "Revisor"}]

    linhas = cjsg_parse([{"relatores": relatores}, {"relatores": sem_relator}, {"relatores": None}])

    assert [linha["relator"] for linha in linhas] == ["Fulano; Sicrano", "Fulano", None]


@responses.activate
def test_cjsg_baixa_as_paginas_com_um_token_novo_em_cada(tokens):
    _add("results_normal_page_01.json")
    _add("results_normal_page_02.json")

    df = jus.scraper("tse").cjsg("propaganda antecipada", paginas=[1, 2], tamanho_pagina=3)

    corpos = [corpo_json_enviado(chamada.request) for chamada in responses.calls]
    assert [corpo["pagina"] for corpo in corpos] == [0, 1]
    assert _tokens_enviados() == ["token-1", "token-2"]
    assert {corpo["tamanho"] for corpo in corpos} == {3}
    assert tokens == [None]
    assert len(df) == 6
    assert list(df.columns[: len(CANONICAS)]) == CANONICAS
    assert all(isinstance(valor, date) for valor in df["data_julgamento"])
    assert df["codigo_decisao"].is_unique


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_cjsg_manda_a_origem_do_portal():
    _add("single_page.json")

    jus.scraper("tse").cjsg("outdoor", paginas=1)

    cabecalhos = responses.calls[0].request.headers
    assert cabecalhos["Origin"] == PORTAL
    assert cabecalhos["Referer"] == f"{PORTAL}/"


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_cjsg_sem_paginas_para_na_unica_pagina():
    _add("single_page.json")

    df = jus.scraper("tse").cjsg("outdoor", tamanho_pagina=3)

    assert len(responses.calls) == 1
    assert len(df) == len(_registros("single_page.json"))


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_cjsg_sem_resultado_tem_as_colunas_canonicas():
    _add("no_results.json")

    df = jus.scraper("tse").cjsg("juscraper_probe_zero_hits_xyzqwe", paginas=1)

    assert df.empty
    assert list(df.columns) == CANONICAS


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_cjsg_parse_sobre_o_download_da_o_mesmo_dataframe():
    _add("single_page.json")
    _add("single_page.json")
    tse = jus.scraper("tse")

    df = tse.cjsg_parse(tse.cjsg_download("outdoor", paginas=1))

    pd.testing.assert_frame_equal(df, tse.cjsg("outdoor", paginas=1))


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_consulta_padrao_tem_os_campos_e_os_tipos_do_formulario():
    _add("single_page.json")

    jus.scraper("tse").cjsg("outdoor", paginas=1)

    corpo = corpo_json_enviado(responses.calls[0].request)
    must = _consulta(responses.calls[0])["bool"]["must"]
    assert must[0]["query_string"] == {"query": "outdoor", "default_operator": "AND", "fields": list(CAMPOS_DA_BUSCA)}
    assert must[1] == {"terms": {"descricaoTipoDecisao.keyword": list(TIPOS_DECISAO_DO_PORTAL)}}
    assert len(must) == 2
    assert _consulta(responses.calls[0])["bool"]["filter"] == []
    assert corpo["tribunais"] == ["tse"]
    assert corpo["ordenacao"] == "dj_desc"
    assert corpo["tamanho"] == 250


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_filtros_viram_clausulas_da_consulta():
    _add("single_page.json")

    jus.scraper("tse").cjsg(
        "outdoor",
        paginas=1,
        tipo_decisao=["decisao monocratica", "ACÓRDÃO"],
        buscar_em="inteiro_teor",
        data_julgamento_inicio="2024-03-01",
        data_julgamento_fim="10/03/2024",
        data_publicacao_inicio="01/04/2024",
        data_publicacao_fim="30/04/2024",
    )

    must = _consulta(responses.calls[0])["bool"]["must"]
    assert must[0]["query_string"]["fields"] == [*CAMPOS_DA_BUSCA, CAMPO_INTEIRO_TEOR]
    assert must[1] == {"terms": {"descricaoTipoDecisao.keyword": ["Decisão monocrática", "Acórdão"]}}
    assert must[2:] == [
        {"bool": {"should": [{"range": {"dataDecisao": {"gte": "01/03/2024", "lte": "10/03/2024"}}}]}},
        {"bool": {"should": [{"range": {"publicacoes.dataPublicacao": {"gte": "01/04/2024", "lte": "30/04/2024"}}}]}},
    ]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_um_tre_vai_na_busca_dos_tres_com_o_filtro_da_sigla():
    _add("tre_sp.json", URL_TRES)

    df = jus.scraper("tse").cjsg("abuso de poder", paginas=1, tamanho_pagina=3, tribunal="TRE-SP")

    corpo = corpo_json_enviado(responses.calls[0].request)
    assert responses.calls[0].request.url == URL_TRES
    assert corpo["tribunais"] == ["tre-*"]
    assert _consulta(responses.calls[0])["bool"]["filter"] == [{"terms": {"siglaTribunalJE.keyword": ["TRE-SP"]}}]
    assert set(df["siglaTribunalJE"]) == {"TRE-SP"}


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_tres_vai_sem_o_filtro_da_sigla():
    _add("tre_sp.json", URL_TRES)

    jus.scraper("tse").cjsg("abuso de poder", paginas=1, tamanho_pagina=3, tribunal="tres")

    assert _consulta(responses.calls[0])["bool"]["filter"] == []


@pytest.mark.parametrize(
    ("classe", "siglas"),
    [
        # A mesma classe tem mais de uma sigla: o nome e qualquer uma delas levam a todas.
        ("Consulta", ["CTA", "CTA_", "CtaEl"]),
        ("consulta", ["CTA", "CTA_", "CtaEl"]),
        ("CtaEl", ["CTA", "CTA_", "CtaEl"]),
        ("cta", ["CTA", "CTA_", "CtaEl"]),
        # O nome com espaço sobrando no catálogo.
        ("Agravo em Recurso Especial Eleitoral", ["AREspEl", "ARESPE"]),
        (["Lista Tríplice", "CTA"], ["LT", "CTA", "CTA_", "CtaEl"]),
    ],
)
@responses.activate
@pytest.mark.usefixtures("tokens")
def test_classe_vai_com_todas_as_siglas_do_nome(classe, siglas):
    _add_classes()
    _add("classe_sem_termo.json")

    df = jus.scraper("tse").cjsg("", paginas=1, classe=classe, tamanho_pagina=3)

    _, busca = responses.calls
    assert _siglas_enviadas(busca) == siglas
    assert set(df["siglaClasse"]) == {"CTA", "CtaEl"}


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_sigla_sem_descricao_leva_so_a_ela():
    """Nos TREs, siglas sem relação têm o mesmo nome, "Descrição inexistente"."""
    _add_classes("tre-ac")
    _add("classe_sem_termo.json", URL_TRES)

    jus.scraper("tse").cjsg("", paginas=1, classe="I2", tribunal="tre-ac")

    assert _siglas_enviadas(responses.calls[1]) == ["I2"]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_a_lista_de_classes_e_do_tribunal_e_lida_uma_vez():
    tse = jus.scraper("tse")
    for tribunal, url in (("tse", URL_TSE), ("tse", URL_TSE), ("tre-ac", URL_TRES)):
        _add_classes(tribunal)
        _add("classe_sem_termo.json", url)
        tse.cjsg("", paginas=1, classe="Consulta", tribunal=tribunal)

    urls = [chamada.request.url for chamada in responses.calls]
    assert urls == [
        f"{URL_TSE}/classes", URL_TSE, URL_TSE, f"{URL_TRES.replace('/tres/', '/tre-ac/')}/classes", URL_TRES
    ]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_a_lista_de_classes_e_a_busca_respeitam_a_pausa(pausas):
    _add_classes()
    _add("results_normal_page_01.json")
    _add("results_normal_page_02.json")

    jus.scraper("tse").cjsg("propaganda", paginas=[1, 2], classe="Consulta", tamanho_pagina=3)

    assert pausas == [INTERVALO_BUSCA] * 2


@responses.activate
def test_classe_desconhecida_e_recusada_antes_do_navegador(tokens):
    _add_classes()

    with pytest.raises(ValueError, match=r"classe 'Consulda' não está na lista.*Consulta"):
        jus.scraper("tse").cjsg("", paginas=1, classe="Consulda")

    assert tokens == []
    assert len(responses.calls) == 1


@pytest.mark.parametrize("pesquisa", ["", "   "])
@responses.activate
@pytest.mark.usefixtures("tokens")
def test_busca_sem_termo_manda_o_asterisco_do_formulario(pesquisa):
    """Com o texto vazio, a API responderia zero, sem erro; o formulário manda ``*``."""
    _add("single_page.json")

    jus.scraper("tse").cjsg(pesquisa, paginas=1, data_julgamento_inicio="01/03/2024", data_julgamento_fim="10/03/2024")

    [chamada] = responses.calls
    assert _consulta(chamada)["bool"]["must"][0]["query_string"]["query"] == "*"


@pytest.mark.parametrize("filtros", [{}, {"tribunal": "tre-sp"}, {"tipo_decisao": "Acórdão"}, {"classe": " "}])
def test_busca_sem_termo_classe_nem_data_e_recusada(tokens, filtros):
    with pytest.raises(ValueError, match="TSE cjsg: informe ao menos um de: pesquisa, classe"):
        jus.scraper("tse").cjsg("", paginas=1, **filtros)

    assert tokens == []


@pytest.mark.parametrize(
    ("filtro", "mensagem"),
    [
        ({"tribunal": "tre-xx"}, "tribunal deve ser"),
        ({"tipo_decisao": "despacho"}, "despacho"),
        ({"tamanho_pagina": 251}, "250"),
    ],
)
def test_filtro_invalido_e_recusado_antes_do_navegador(tokens, filtro, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tse").cjsg("outdoor", paginas=1, **filtro)

    assert tokens == []


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_token_recusado_tenta_outro_token_na_mesma_pagina():
    _add("falha_antirrobo.json")
    _add("single_page.json")

    df = jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert _tokens_enviados() == ["token-1", "token-2"]
    assert len(df) == len(_registros("single_page.json"))


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_token_recusado_duas_vezes_levanta():
    _add("falha_antirrobo.json")
    _add("falha_antirrobo.json")

    with pytest.raises(VerificacaoAntirroboError, match="antirrobô"):
        jus.scraper("tse").cjsg("outdoor", paginas=1)


@responses.activate
@pytest.mark.usefixtures("tokens")
@pytest.mark.parametrize(
    ("falha", "espera"),
    [
        ({"status": 503}, 2.0),
        ({"status": 429, "headers": {"Retry-After": "7"}}, 7.0),
        ({"body": "<html>erro</html>", "content_type": "text/html"}, 2.0),
    ],
    ids=["5xx", "429 com Retry-After", "corpo sem JSON"],
)
def test_falha_do_servidor_repete_a_pagina_com_um_token_novo(pausas, falha, espera):
    """O servidor pode gastar o token e falhar: a nova tentativa leva outro, depois da espera do perfil."""
    responses.add(responses.POST, URL_TSE, **falha)
    _add("single_page.json")

    df = jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert _tokens_enviados() == ["token-1", "token-2"]
    assert pausas == [espera]
    assert len(df) == len(_registros("single_page.json"))


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_erro_do_servidor_persistente_diz_que_foi_o_servidor():
    """Três 5xx, cada um com token novo, terminam em erro do servidor, não em recusa do antirrobô."""
    for _ in range(3):
        responses.add(responses.POST, URL_TSE, status=502)

    with pytest.raises(ServidorDaBuscaError, match=r"HTTP 502 nas 3 tentativas da página 1.*servidor, não do token"):
        jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert _tokens_enviados() == ["token-1", "token-2", "token-3"]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_403_nao_se_repete():
    """O 403 da busca não é passageiro: sai na primeira resposta, sem gastar outro token."""
    responses.add(responses.POST, URL_TSE, status=403)

    with pytest.raises(requests.HTTPError, match="403"):
        jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert _tokens_enviados() == ["token-1"]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_erro_do_servidor_nao_gasta_as_tentativas_do_antirrobo():
    """O 5xx conta nas tentativas do servidor; a recusa do token, nas do antirrobô."""
    responses.add(responses.POST, URL_TSE, status=503)
    _add("falha_antirrobo.json")
    _add("single_page.json")

    df = jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert _tokens_enviados() == ["token-1", "token-2", "token-3"]
    assert len(df) == len(_registros("single_page.json"))


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_outra_mensagem_da_api_e_busca_recusada():
    _add("limite_paginacao.json")

    with pytest.raises(BuscaRecusadaError, match="Limite de paginação"):
        jus.scraper("tse").cjsg("outdoor", paginas=1)

    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_recusa_na_segunda_pagina_vira_coleta_parcial():
    _add("results_normal_page_01.json")
    _add("limite_paginacao.json")

    with pytest.raises(ColetaParcialError) as erro:
        jus.scraper("tse").cjsg("propaganda antecipada", paginas=[1, 2], tamanho_pagina=3)

    assert len(erro.value.resultado) == 3


@pytest.mark.parametrize(("tamanho_pagina", "pagina"), [(250, 41), (100, 101), (3, 3334)])
def test_pagina_alem_dos_10000_resultados_e_recusada_antes_do_navegador(tokens, tamanho_pagina, pagina):
    with pytest.raises(ValueError, match="só entrega"):
        jus.scraper("tse").cjsg("eleitoral", paginas=pagina, tamanho_pagina=tamanho_pagina)

    assert tokens == []


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_sem_paginas_para_nos_10000_resultados_com_aviso():
    """A busca de 10.050 resultados em páginas de 250: baixa as 40 primeiras e avisa."""
    for pagina in range(40):
        conteudo = [{"codigoDecisao": pagina * 250 + i} for i in range(250)]
        responses.add(responses.POST, URL_TSE, json={"mensagem": None, "content": conteudo, "totalRegistros": 10_050})

    with pytest.warns(UserWarning, match="só entrega as 40 primeiras páginas"):
        downloads = jus.scraper("tse").cjsg_download("eleitoral", tamanho_pagina=250)

    assert len(responses.calls) == 40
    assert len(downloads) == 10_000


@responses.activate
def test_navegador_informado_vai_ao_gerador_de_tokens(tokens):
    _add("single_page.json")

    jus.scraper("tse", navegador="/opt/chrome").cjsg("outdoor", paginas=1)

    assert tokens == ["/opt/chrome"]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_busca_inteira_repassa_as_paginas_atras_da_decisao_que_o_desempate_deixou_de_fora():
    """A API desempata a cada pedido as decisões da mesma data: a 2 repete, e a 4 só vem na segunda passada.

    O total se completa na página 1 dela, e a 2 não é pedida de novo.
    """

    def pagina(*codigos: int) -> dict:
        return {"mensagem": None, "totalRegistros": 4, "content": [{"codigoDecisao": c} for c in codigos]}

    for codigos in ((1, 2), (2, 3), (1, 4)):
        responses.add(responses.POST, URL_TSE, json=pagina(*codigos))

    df = jus.scraper("tse").cjsg("outdoor", tamanho_pagina=2)

    assert len(responses.calls) == 3
    assert sorted(df["codigo_decisao"]) == [1, 2, 3, 4]


@responses.activate
@pytest.mark.usefixtures("tokens")
def test_paginas_explicitas_vem_como_a_api_as_serviu():
    for codigos in ((1, 2), (2, 3)):
        responses.add(
            responses.POST,
            URL_TSE,
            json={"mensagem": None, "totalRegistros": 4, "content": [{"codigoDecisao": c} for c in codigos]},
        )

    df = jus.scraper("tse").cjsg("outdoor", paginas=[1, 2], tamanho_pagina=2)

    assert len(responses.calls) == 2
    assert list(df["codigo_decisao"]) == [1, 2, 2, 3]
