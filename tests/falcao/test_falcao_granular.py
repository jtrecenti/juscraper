"""Granular tests (offline) para helpers do agregador Falcao."""

import math
from typing import NamedTuple

import pytest
import requests

from juscraper.aggregators.falcao import download as falcao_download
from juscraper.aggregators.falcao.client import FalcaoScraper
from juscraper.aggregators.falcao.download import (
    BuscaRecusadaPeloBackendError,
    FalhaPassageiraDoBackendError,
    verificar_resposta,
)
from juscraper.aggregators.falcao.parse import RESPOSTA, chave_do_documento, data_juntada, parse_documentos
from juscraper.common.texto import normalizar_texto
from juscraper.core.exceptions import BotChallengeBlockedError, BuscaRecusadaError
from juscraper.core.failures import motivo_falha
from tests._helpers import load_sample, resposta_falsa
from tests.falcao._falcao_contract import _sample


def _documento(colecao: str, **campos) -> dict:
    return parse_documentos({"documentos": [campos]}, colecao)[0]


def _resposta(status: int, corpo: bytes = b"", **headers) -> requests.Response:
    return resposta_falsa(corpo, status, headers=headers, url="https://jurisprudencia.jt.jus.br/x")


def test_resposta_le_quantidade_total():
    body = _sample("acordaos")
    assert RESPOSTA.n_resultados(body) == body["quantidadeTotal"]


@pytest.mark.parametrize("body", [{"documentos": []}, {"quantidadeTotal": "10"}, {"quantidadeTotal": True}])
def test_resposta_sem_contagem_devolve_none(body):
    """A contagem ausente vai como ``None`` para ``contagem_pelos_resultados`` (``RESPOSTA.contagem``), que levanta."""
    assert RESPOSTA.n_resultados(body) is None


def test_parse_documentos_renomeia_processo_e_datas():
    docs = parse_documentos(_sample("acordaos"), "acordaos")
    d = docs[0]
    assert "numeroProcesso" not in d  # renomeado
    assert d["processo"]
    assert "dataJulgamento" not in d
    assert "data_julgamento" in d
    assert "dataJuntada" not in d
    assert "data_juntada" in d
    assert d["colecao"] == "acordaos"


@pytest.mark.parametrize(
    ("campos", "esperado"),
    [
        ({"tribunal": "TST", "tipo": "SUMULA", "numero": "392", "id": 1}, "TST-SUM-392"),
        (
            {"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL", "numero": "130", "id": 2,
             "orgaoJulgador": "Subseção II Especializada em Dissídios Individuais"},
            "TST-OJ-SBDI2-130",
        ),
        (
            {"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL", "numero": "130", "id": 3,
             "orgaoJulgador": "Subseção I Especializada em Dissídios Individuais"},
            "TST-OJ-SBDI1-130",
        ),
        # OJ transitoria: cada orgao tambem numera as suas (#350).
        (
            {"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL_TRANSITORIA", "numero": "50", "id": 5,
             "orgaoJulgador": "Subseção I Especializada em Dissídios Individuais"},
            "TST-OJT-SBDI1-50",
        ),
        (
            {"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL_TRANSITORIA", "numero": "50", "id": 6,
             "orgaoJulgador": "Seção Especializada em Dissídios Coletivos"},
            "TST-OJT-SDC-50",
        ),
        (
            {"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL_TRANSITORIA", "numero": "50", "id": 7,
             "orgaoJulgador": None},
            "TST-OJT-50-id7",
        ),
        # OJ de orgao fora do mapa e sem id: nada a desambigua, entao sem chave.
        ({"tribunal": "TST", "tipo": "ORIENTACAO_JURISPRUDENCIAL_TRANSITORIA", "numero": "50"}, None),
        ({"tribunal": "TRT2", "tipo": "ORIENTACAO_JURISPRUDENCIAL", "numero": "5", "id": ""}, None),
        # OJ de orgao fora do mapa: o id garante a unicidade.
        (
            {"tribunal": "TRT2", "tipo": "ORIENTACAO_JURISPRUDENCIAL", "numero": "5", "id": 77,
             "orgaoJulgador": "Seção Especializada em Dissídios Individuais 1"},
            "TRT2-OJ-5-id77",
        ),
        # Tipo fora do mapa entra com o valor bruto.
        ({"tribunal": "TRT4", "tipo": "TESE_JURIDICA_PREVALECENTE", "numero": "3", "id": 4},
         "TRT4-TESE_JURIDICA_PREVALECENTE-3"),
        # Sem numero (caso observado em precedentes do TRT9): cai para o id.
        ({"tribunal": "TRT9", "tipo": "SUMULA", "numero": None, "id": 915}, "TRT9-id915"),
        ({"tribunal": "TRT9", "numero": "12", "id": 916}, "TRT9-id916"),
        ({"tribunal": "TRT9", "idTema": "43-IUJ_7_TRT9", "tipo": None},
         "TRT9-idTema43-IUJ_7_TRT9"),
    ],
)
def test_processo_de_precedente_e_chave_composta(campos, esperado):
    assert _documento("precedentes", **campos)["processo"] == esperado


def test_processo_de_precedente_desambigua_sumula_e_oj_de_mesmo_numero():
    sumula = _documento("precedentes", tribunal="TST", tipo="SUMULA", numero="392", id=1)
    oj = _documento(
        "precedentes", tribunal="TST", tipo="ORIENTACAO_JURISPRUDENCIAL", numero="392", id=2,
        orgaoJulgador="Subseção I Especializada em Dissídios Individuais",
    )
    assert sumula["processo"] != oj["processo"]


def test_precedentes_do_sample_tem_processo_unico():
    docs = parse_documentos(_sample("precedentes"), "precedentes")
    processos = [d["processo"] for d in docs]
    assert all(processos)
    assert len(set(processos)) == len(processos)


def test_relator_cai_para_nomeredator_quando_nomerelator_vazio():
    d = _documento("sentencas", nomeRelator="", nomeRedator="FULANA DE TAL")
    assert d["relator"] == "FULANA DE TAL"


def test_relator_prefere_nomerelator_quando_preenchido():
    d = _documento("recursorevista", nomeRelator="RELATOR", nomeRedator="REDATOR")
    assert d["relator"] == "RELATOR"


def test_relator_de_acordaos_preservado():
    d = _documento("acordaos", relator="DESEMBARGADOR X")
    assert d["relator"] == "DESEMBARGADOR X"


@pytest.mark.parametrize("colecao", ["sentencas", "decisoesmonocraticas"])
def test_relator_preenchido_nos_samples_de_juiz_singular(colecao):
    docs = parse_documentos(_sample(colecao), colecao)
    assert all(d["relator"] for d in docs)


@pytest.mark.parametrize(
    ("colecao", "campos", "classe", "sigla"),
    [
        ("acordaos", {"classeProcesso": "Recurso Ordinário Trabalhista", "siglaClasseProcesso": "ROT"},
         "Recurso Ordinário Trabalhista", "ROT"),
        ("decisoesmonocraticas", {"classeProcesso": "Agravo de Petição", "siglaClasseProcesso": "AP"},
         "Agravo de Petição", "AP"),
        ("sentencas", {"classeProcessual": "ATOrd",
                       "classeProcessualPorExtenso": "AÇÃO TRABALHISTA - RITO ORDINÁRIO"},
         "AÇÃO TRABALHISTA - RITO ORDINÁRIO", "ATOrd"),
        # Sem o par por extenso, 'classeProcessual' nao e tratado como sigla.
        ("recursorevista", {"classeProcessual": "Recurso de Revista"}, "Recurso de Revista", None),
        ("precedentes", {}, None, None),
    ],
)
def test_classe_e_classe_sigla(colecao, campos, classe, sigla):
    d = _documento(colecao, **campos)
    assert d["classe"] == classe
    assert d["classe_sigla"] == sigla


@pytest.mark.parametrize("colecao", ["acordaos", "sentencas", "decisoesmonocraticas", "recursorevista"])
def test_classe_sigla_preenchida_nos_samples(colecao):
    docs = parse_documentos(_sample(colecao), colecao)
    assert all(d["classe_sigla"] for d in docs)


def test_ementa_vira_texto_sem_html():
    d = _documento(
        "acordaos",
        ementa='<p style="x"><strong>DANO MORAL.</strong> Caracteriza&ccedil;&atilde;o\n  do  dano.</p>',
    )
    assert d["ementa"] == "DANO MORAL. Caracterização do dano."


@pytest.mark.parametrize("ementa", ["", "   ", "<p> </p>", None])
def test_ementa_vazia_vira_none(ementa):
    assert _documento("acordaos", ementa=ementa)["ementa"] is None


def test_ementa_do_sample_sem_tags():
    docs = parse_documentos(_sample("acordaos"), "acordaos")
    ementas = [d["ementa"] for d in docs if d["ementa"]]
    assert ementas
    assert not any("<" in e and ">" in e for e in ementas)


def test_score_nan_em_texto_sai_como_numero():
    """Na ordenação por data, o backend manda ``score: "NaN"``, que sai ``NaN`` (número), como o ausente."""
    docs = parse_documentos(_sample("acordaos", "menos_recente_marco_2024"), "acordaos")
    relevantes = parse_documentos(_sample("acordaos"), "acordaos")

    assert docs
    assert all(isinstance(d["score"], float) and math.isnan(d["score"]) for d in docs)
    assert all(isinstance(d["score"], float) and d["score"] > 0 for d in relevantes)


@pytest.mark.parametrize("colecao", ["acordaos", "sentencas", "precedentes"])
def test_campos_highlight_nao_entram_na_saida(colecao):
    body = _sample(colecao)
    assert any(k.startswith("highlight") for doc in body["documentos"] for k in doc)
    docs = parse_documentos(body, colecao)
    assert not any(k.startswith("highlight") for d in docs for k in d)


@pytest.mark.parametrize(
    ("total", "tamanho", "esperado"),
    [(0, 10, 1), (5, 10, 1), (10, 10, 1), (11, 10, 2), (95, 10, 10),
     (200, 10, 20), (201, 10, 20), (999999, 10, 20), (999999, 5, 40)],
)
def test_total_paginas_respeita_o_alcance(total, tamanho, esperado):
    # o backend entrega os 200 primeiros documentos ao usuário não autenticado
    assert FalcaoScraper._total_paginas(total, tamanho) == esperado  # noqa: SLF001 - a matriz confere o cálculo interno do teto


def test_verificar_resposta_waf_cloudfront_vira_bot_challenge():
    resp = _resposta(403, b"<HTML><TITLE>ERROR: The request could not be satisfied</TITLE></HTML>",
                     **{"Server": "CloudFront", "Content-Type": "text/html"})
    with pytest.raises(BotChallengeBlockedError) as erro:
        verificar_resposta(resp)
    assert (erro.value.tribunal, erro.value.url, erro.value.bot_manager) == ("Falcao", resp.url, "CloudFront")
    # O 403 do CloudFront é o bloqueio do IP: a mensagem é a padrão, testada no core.
    assert erro.value.args == BotChallengeBlockedError("Falcao", resp.url, bot_manager="CloudFront").args


def test_verificar_resposta_403_json_vira_busca_recusada():
    """A recusa do backend sai com a classe comum, que é ``ValueError``, o erro que o 403 levantava antes.

    O corpo real da recusa da página além do 200º documento (captura de 05/12/2026).
    """
    corpo = load_sample("falcao", "pesquisa/erro_403_alem_de_200_documentos.json").encode()
    resp = _resposta(403, corpo, **{"Content-Type": "application/json"})
    with pytest.raises(BuscaRecusadaError) as erro:
        verificar_resposta(resp, pagina=41)
    recusa = "Seu usuário não tem autorização para ir além da página 40! Adicione mais filtros para melhorar a busca."
    assert erro.value.args == (f'Falcao pesquisa: o portal recusou a busca: "{recusa}"',)
    contexto = (erro.value.mensagem_do_portal, erro.value.tribunal, erro.value.etapa, erro.value.pagina, erro.value.url)
    assert contexto == (recusa, "Falcao", "pesquisa", 41, resp.url)
    assert isinstance(erro.value, ValueError)
    assert not isinstance(erro.value, requests.HTTPError)


def test_verificar_resposta_429_longo_vira_httperror():
    resp = _resposta(429, b'{"userMessage":"Too Many Requests"}',
                     **{"Content-Type": "application/json", "x-rate-limit-retry-after-seconds": "20880"})
    with pytest.raises(requests.HTTPError, match="5h48min") as erro:
        verificar_resposta(resp)
    assert str(erro.value).endswith(
        "Aguarde a liberação antes de tentar outra busca; aumentar sleep_time não remove o bloqueio ativo."
    )
    # O ``HTTPError`` leva a resposta, como os do ``requests``: quem trata o erro lê o status nela.
    assert erro.value.response is resp


def test_verificar_resposta_400_passageiro_vira_falha_passageira():
    """O corpo real do 400 que o backend devolve ao acaso (captura de 05/12/2026)."""
    corpo = load_sample("falcao", "pesquisa/erro_400_passageiro.json").encode()
    resp = _resposta(400, corpo, **{"Content-Type": "application/json"})
    with pytest.raises(FalhaPassageiraDoBackendError, match="Request execution cancelled") as erro:
        verificar_resposta(resp)
    assert isinstance(erro.value, requests.HTTPError)
    assert erro.value.response is resp


def test_verificar_resposta_outro_400_json_vira_busca_recusada_com_a_mensagem():
    """A recusa sai com a classe comum e continua ``requests.HTTPError``, o erro que o 400 levantava antes."""
    resp = _resposta(400, b'{"userMessage":"Erro","developerMessage":"For input string: \\"\\""}',
                     **{"Content-Type": "application/json"})
    with pytest.raises(BuscaRecusadaPeloBackendError) as erro:
        verificar_resposta(resp, pagina=2)
    assert erro.value.args == ('Falcao pesquisa: o portal recusou a busca: "Erro"',)
    assert (erro.value.mensagem_do_portal, erro.value.tribunal, erro.value.pagina, erro.value.url) == (
        "Erro", "Falcao", 2, resp.url,
    )
    # O texto interno do backend fica fora da mensagem, na resposta
    # (ficam no atributo da exceção, não na mensagem).
    assert "For input string" not in str(erro.value)
    assert erro.value.response is resp
    assert isinstance(erro.value, BuscaRecusadaError)
    assert isinstance(erro.value, requests.HTTPError)
    assert not isinstance(erro.value, FalhaPassageiraDoBackendError)
    # O ``HTTPError`` vem antes da página inesperada em ``motivo_falha``: o motivo segue o do 400.
    assert motivo_falha(erro.value) == "http_400"


def test_verificar_resposta_le_o_corpo_do_400_uma_vez_so(mocker):
    """O 400 com ``userMessage`` passa pelas duas checagens (falha passageira e recusa) com uma leitura do JSON."""
    ler = mocker.spy(falcao_download, "corpo_json_objeto")
    resp = _resposta(400, b'{"userMessage":"Erro","developerMessage":"x"}', **{"Content-Type": "application/json"})
    with pytest.raises(BuscaRecusadaPeloBackendError):
        verificar_resposta(resp)
    assert ler.call_count == 1


@pytest.mark.parametrize(
    ("status", "headers", "corpo"),
    [
        (200, {}, b""),
        # 400 sem JSON, ou JSON sem as mensagens do backend: segue para o ``raise_for_status``.
        (400, {"Content-Type": "text/html"}, b"<html>Bad Request</html>"),
        (400, {"Content-Type": "application/json"}, b'{"erro": 1}'),
        (400, {"Content-Type": "application/json"}, b'{"developerMessage": "outro"}'),
        (429, {"x-rate-limit-retry-after-seconds": "30"}, b""),
        (429, {}, b""),
        (403, {"Server": "Apache", "Content-Type": "text/html"}, b'["lista"]'),
        (500, {"Server": "CloudFront"}, b""),
        # 403 sem Content-Type nem Server, e JSON que não é objeto: nada a converter.
        (403, {}, b""),
        (403, {"Content-Type": "application/json"}, b'["lista"]'),
    ],
)
def test_verificar_resposta_deixa_passar_o_resto(status, headers, corpo):
    verificar_resposta(_resposta(status, corpo, **headers))


# --- parse: casos que o teste de mutação mostrou sem conferência ---


@pytest.mark.parametrize(
    ("campos", "esperado"),
    [
        # Sem tribunal, a chave usa "?".
        ({"tipo": "SUMULA", "numero": "1", "id": 5}, "?-SUM-1"),
        # ``id`` vazio conta como ausente: vale o ``idTema``.
        ({"tribunal": "TRT1", "id": "", "idTema": "12"}, "TRT1-idTema12"),
        # ``idTema`` vazio não é tema: vale tipo e número.
        ({"tribunal": "TRT1", "id": None, "idTema": "", "tipo": "SUMULA", "numero": "3"}, "TRT1-SUM-3"),
        # Número vazio cai para o id.
        ({"tribunal": "TST", "tipo": "SUMULA", "numero": "", "id": 9}, "TST-id9"),
        # Sem tipo, número nem id: não há chave.
        ({"tribunal": "TST"}, None),
    ],
)
def test_processo_de_precedente_nos_casos_de_borda(campos, esperado):
    assert _documento("precedentes", **campos)["processo"] == esperado


def test_tribunal_vem_do_documento_e_existe_mesmo_ausente():
    assert _documento("acordaos", tribunal="TRT2")["tribunal"] == "TRT2"
    sem = _documento("acordaos", numeroProcesso="1")
    assert sem["tribunal"] is None
    assert set(sem) == {
        "processo", "colecao", "tribunal", "relator", "classe", "classe_sigla", "orgao_julgador", "inteiro_teor",
    }


@pytest.mark.parametrize(
    ("campos", "orgao"),
    [
        pytest.param({"turma": "5ª Turma"}, "5ª Turma", id="acordao-turma"),
        pytest.param({"orgaoJulgador": "Vice-Presidência Judicial"}, "Vice-Presidência Judicial", id="monocratica"),
        pytest.param(
            {"orgaoJulgador": "41", "orgaoJulgadorPorExtenso": "2ª Vara do Trabalho de Teresina"},
            "2ª Vara do Trabalho de Teresina",
            id="sentenca-codigo-e-nome",
        ),
        pytest.param({"orgaoJulgador": "41"}, None, id="so-o-codigo"),
        pytest.param({}, None, id="sem-orgao"),
    ],
)
def test_orgao_julgador_sai_da_chave_de_cada_colecao(campos, orgao):
    """Cada coleção dá o órgão numa chave; o nome vence o código, e as chaves brutas ficam (#12)."""
    documento = _documento("acordaos", **campos)

    assert documento["orgao_julgador"] == orgao
    assert {chave: documento[chave] for chave in campos} == campos


def test_classe_do_documento_nao_e_sobrescrita():
    assert _documento("acordaos", classe="Própria", classeProcesso="Outra")["classe"] == "Própria"


def test_campos_de_texto_corrido_do_sample_sao_normalizados():
    r"""O sample de precedentes traz ``\r\n`` nos textos de admissão e mérito."""
    brutos = _sample("precedentes")["documentos"]
    docs = parse_documentos(_sample("precedentes"), "precedentes")
    campos = ("textoDecisaoAdmissao", "textoEmentaAdmissao", "textoEmentaMerito")
    pares = [
        (bruto[campo], doc[campo])
        for bruto, doc in zip(brutos, docs, strict=True)
        for campo in campos
        if isinstance(bruto.get(campo), str)
    ]
    assert all(lido == normalizar_texto(original) for original, lido in pares)
    assert sum(lido != original for original, lido in pares) == 3


def test_chave_do_documento_nao_depende_da_ordem_dos_campos():
    doc = _sample("acordaos")["documentos"][0]
    invertido = dict(reversed(list(doc.items())))
    assert chave_do_documento(invertido) == chave_do_documento(doc)
    assert chave_do_documento({**doc, "score": "outro"}) != chave_do_documento(doc)


@pytest.mark.parametrize("doc", [None, "01/02/2024", ["01/02/2024"]])
def test_data_juntada_de_quem_nao_e_documento_e_none(doc):
    assert data_juntada(doc) is None


# Cópia de ``parse._CAMPOS_INTEIRO_TEOR`` de propósito: o teste não confere o parser com ele mesmo.
_CAMPO_HTML = {
    "acordaos": "textoAcordao",
    "sentencas": "textoSentenca",
    "decisoesmonocraticas": "conteudoDocumento",
    "recursorevista": "textoRecursoRevista",
}
_CABECALHO_TRT = "PODER JUDICIÁRIO\nJUSTIÇA DO TRABALHO\nTRIBUNAL REGIONAL DO TRABALHO DA {}ª REGIÃO\n"


class CasoInteiroTeor(NamedTuple):
    """Uma decisão de um ``*_inteiro_teor_completo``, com o começo e o fim do texto (a assinatura)."""

    colecao: str
    comeco: str
    fim: str
    cenario: str = "inteiro_teor_completo"
    indice: int = 0
    com_imagem: bool = True


_TEXTOS_INTEIROS = [
    CasoInteiroTeor(
        "acordaos", _CABECALHO_TRT.format(4),
        # A composição da turma vem depois da assinatura.
        "\nMARIA SILVANA ROTTA TEDESCO\nRelator\nVOTOS\nPARTICIPARAM DO JULGAMENTO:\n"
        "DESEMBARGADORA MARIA SILVANA ROTTA TEDESCO (RELATORA)\nDESEMBARGADOR MANUEL CID JARDON\n"
        "DESEMBARGADOR ROSIUL DE FREITAS AZAMBUJA",
    ),
    CasoInteiroTeor(
        "acordaos", "A C Ó R D Ã O\n7ª Turma\nGMAAB/lt/cmt\nAGRAVO.",
        "\nBrasília, 21 de fevereiro de 2024.\nFirmado por assinatura digital (MP 2.200-2/2001)\n"
        "ALEXANDRE AGRA BELMONTE\nMinistro Relator",
        cenario="tst_inteiro_teor_completo", com_imagem=False,
    ),
    CasoInteiroTeor(  # o HTML dentro de ``<![CDATA[...]]>``
        "acordaos", "A C Ó R D Ã O\n2ª Turma\nGDCMRC/ita/mcb\nRECURSO DE REVISTA",
        "\nBrasília, de de\nMARGARETH RODRIGUES COSTA\nDesembargadora Convocada Relatora",
        cenario="tst_inteiro_teor_completo", indice=1, com_imagem=False,
    ),
    CasoInteiroTeor(
        "sentencas", _CABECALHO_TRT.format(4),
        "\nPORTO ALEGRE/RS, 01 de março de 2024.\nMARIANA VIEIRA DA COSTA\nJuíza do Trabalho Substituta",
    ),
    CasoInteiroTeor(
        "decisoesmonocraticas", _CABECALHO_TRT.format(4),
        "\nGRAMADO/RS, 01 de março de 2024.\nOSVALDO ANTONIO DA SILVA STOCHER\nJuiz do Trabalho Substituto",
    ),
    CasoInteiroTeor(
        "recursorevista", _CABECALHO_TRT.format(3),
        "\nBELO HORIZONTE/MG, 01 de março de 2024.\nSebastião Geraldo de Oliveira\nDesembargador do Trabalho",
    ),
]


@pytest.mark.parametrize("caso", _TEXTOS_INTEIROS, ids=lambda c: f"{c.colecao}-{c.cenario}-{c.indice}")
def test_inteiro_teor_vai_do_cabecalho_a_assinatura(caso):
    """O texto inteiro, do cabeçalho à assinatura, sem HTML e sem as imagens em base64 (#1331)."""
    pagina = _sample(caso.colecao, caso.cenario)
    html = pagina["documentos"][caso.indice][_CAMPO_HTML[caso.colecao]]
    assert "[truncado]" not in html
    assert ("data:image" in html) is caso.com_imagem

    doc = parse_documentos(pagina, caso.colecao)[caso.indice]

    texto = doc["inteiro_teor"]
    assert texto.startswith(caso.comeco)
    assert texto.endswith(caso.fim)
    assert not any(marca in texto for marca in ("<", ">", "base64", "&nbsp;", "{"))
    assert doc[_CAMPO_HTML[caso.colecao]] == html  # o campo bruto, em HTML, continua na saída


def test_ementa_dentro_de_cdata_sai_sem_o_cdata():
    """Parte dos acórdãos do TST traz a ementa, como o texto, dentro de ``<![CDATA[...]]>``."""
    pagina = _sample("acordaos", "tst_inteiro_teor_completo")
    assert pagina["documentos"][1]["ementa"].startswith("<![CDATA[")

    ementa = parse_documentos(pagina, "acordaos")[1]["ementa"]

    assert ementa.startswith("RECURSO DE REVISTA DO RECLAMADO")
    assert ementa.endswith("\nRecurso de revista não conhecido.")


def test_inteiro_teor_das_monocraticas_nao_e_o_texto_anonimizado():
    """``textoDocumentoAnonim`` troca nomes por ``____`` e separa a pontuação; ``inteiro_teor`` vem do HTML."""
    doc = parse_documentos(_sample("decisoesmonocraticas", "inteiro_teor_completo"), "decisoesmonocraticas")[0]
    assert "____" in doc["textoDocumentoAnonim"]
    assert "____" not in doc["inteiro_teor"]
    assert "Paulo Roberto Pelissari\nAssistente de Diretor de Secretaria" in doc["inteiro_teor"]


@pytest.mark.parametrize("colecao", list(_CAMPO_HTML))
@pytest.mark.parametrize("html", [None, "", "<p> </p>"])
def test_inteiro_teor_vazio_ou_ausente_vira_none(colecao, html):
    campos = {} if html is None else {_CAMPO_HTML[colecao]: html}
    assert _documento(colecao, **campos)["inteiro_teor"] is None


def test_precedentes_nao_tem_inteiro_teor():
    """``precedentes`` traz enunciados de súmulas e OJs, e não decisões."""
    docs = parse_documentos(_sample("precedentes"), "precedentes")
    assert not any("inteiro_teor" in d for d in docs)
