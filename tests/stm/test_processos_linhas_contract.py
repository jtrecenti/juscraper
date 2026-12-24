"""Linhas inteiras de ``listar_processos_parse`` do STM, com os valores dos samples reais.

Comparar a linha inteira confere de uma vez cada coluna, a lista das partes,
dos representantes e dos feitos relacionados. As variações que nenhum sample
traz (rótulo novo, seção nova, feito sem link, representante sem ``<summary>``)
saem de uma troca num painel real (:func:`tests._helpers.trocar`).
"""
from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

import juscraper as jus
from tests._helpers import load_sample, trocar


def _linhas(html: str) -> list[dict[str, Any]]:
    """As linhas do parser público, com a célula vazia (``None``, ``NaN`` ou ``NaT``) como ``None``."""
    df = jus.scraper("stm").listar_processos_parse([html])
    return [
        {
            str(coluna): valor if isinstance(valor, (list, dict)) or not pd.isna(valor) else None
            for coluna, valor in linha.items()
        }
        for linha in df.to_dict("records")
    ]


def _vazia(**valores: Any) -> dict[str, Any]:
    """A linha com as colunas que o painel não traz vazias."""
    linha: dict[str, Any] = dict.fromkeys(
        [
            "processo", "classe", "orgao", "meio", "conselho", "relator", "relator_acordao", "revisor", "juiz",
            "situacao", "data_autuacao", "data_hora_autuacao", "data_crime", "decisao", "observacao", "autos_findos",
            "origem", "cidade_origem", "encarregado", "requerente", "requerido", "titulo", "id_processo",
            "url_processo",
        ]
    )
    linha |= {"assunto": [], "partes": [], "representantes": [], "feitos_relacionados": [], "outros_campos": {}}
    return linha | valores


_URL_EPROC_1G = (
    "https://eproc1g.stm.jus.br/eproc_1g_prod/externo_controlador.php?acao=processo_seleciona_publica"
    "&acao_origem=busca_processos&num_processo=70000680420267040004"
)

# O primeiro processo de ``single_page.html``: eletrônico, com assunto e representantes.
_ELETRONICO = _vazia(
    processo="7000068-04.2026.7.04.0004",
    classe="INQUÉRITO POLICIAL",
    orgao="CARTÓRIO DO JUÍZO DAS GARANTIAS NA AUDITORIA DA 4ª CJM - MG",
    meio="ELETRÔNICO",
    juiz="JORGE LUIZ DE OLIVEIRA DA SILVA",
    situacao="MOVIMENTO-REMETIDO AO STM",
    data_autuacao=date(2026, 6, 23),
    data_hora_autuacao=pd.Timestamp("2026-06-23 16:48:38"),
    titulo="INQUÉRITO POLICIAL N.º 7000068-04.2026.7.04.0004",
    assunto=[
        (
            "DIREITO PENAL MILITAR, CRIMES CONTRA A ADMINISTRAÇÃO MILITAR, FALSIDADE, ART. 315, CPM - USO DE "
            "DOCUMENTO FALSO"
        )
    ],
    partes=[
        {"tipo": "Autoridade delegada", "nome": "Parte Ficticia 1", "qualificacao": None},
        {"tipo": "Investigado(a)", "nome": "Parte Ficticia 2", "qualificacao": None},
        {"tipo": "Mp", "nome": "MINISTÉRIO PÚBLICO MILITAR", "qualificacao": None},
    ],
    representantes=[
        {"tipo": "Advogado", "nome": "Advogado Ficticio 1", "partes": ["Parte Ficticia 2"]},
        {"tipo": "Procurador", "nome": "Advogado Ficticio 2", "partes": ["MINISTÉRIO PÚBLICO MILITAR"]},
    ],
    url_processo=_URL_EPROC_1G,
)

# O primeiro processo de ``results_normal_page_01.html``: em papel, com a qualificação da parte e um feito relacionado.
_FISICO = _vazia(
    processo="273/93",
    classe="INSTRUÇÃO PROVISÓRIA DE DESERÇÃO",
    orgao="1ª AUDITORIA(AER) DA 1ª CJM - RJ",
    meio="FÍSICO",
    situacao="INCOMPETÊNCIA DE JUÍZO",
    data_crime="22/03/1993",
    decisao="[texto omitido no sample: cita pessoas]",
    origem="DIRETORIA DE ABASTECIMENTO DA MARINHA",
    cidade_origem="NÃO INFORMADO - RJ",
    encarregado="NAO INFORMADO ( - )",
    titulo="INSTRUÇÃO PROVISÓRIA DE DESERÇÃO Nº 273/93",
    partes=[{"tipo": "Envolvido", "nome": "R. B. D. S.", "qualificacao": "MARINHEIRO / MARINHA"}],
    feitos_relacionados=[
        {"descricao": "Procedimento Investigatório Nº 265/93 (Origem)", "processo": "0000000-00.0000.0.02.6593"}
    ],
    id_processo="a6b2a41788aadf81298471dd43c1278a",
)


def _primeiro_painel(sample: str) -> str:
    """O HTML da página com só o primeiro painel de processo (os demais saem pelo corte no segundo)."""
    html = load_sample("stm", f"processos/{sample}")
    inicio = '<div class="panel panel-default">'
    primeiro = html.index(inicio)
    segundo = html.index(inicio, primeiro + 1)
    while "Capa do Processo" not in html[primeiro:segundo]:
        primeiro, segundo = segundo, html.index(inicio, segundo + 1)
    return html[:segundo]


def test_processo_eletronico_sai_com_a_linha_inteira():
    assert _linhas(load_sample("stm", "processos/single_page.html"))[0] == _ELETRONICO


def test_processo_em_papel_sai_com_a_linha_inteira():
    assert _linhas(load_sample("stm", "processos/results_normal_page_01.html"))[0] == _FISICO


def test_processo_do_stm_com_relator_do_acordao_e_texto_em_duas_linhas():
    """O ``<br>`` do valor vira fim de linha; o mesmo número aparece em três classes e dois órgãos."""
    linhas = _linhas(load_sample("stm", "processos/por_numero.html"))

    assert [(linha["classe"], linha["orgao"]) for linha in linhas] == [
        ("APELAÇÃO", "SUPERIOR TRIBUNAL MILITAR"),
        ("DESERÇÃO DE PRAÇA", "AUDITORIA DA 10ª CJM - CE"),
        ("INSTRUÇÃO PROVISÓRIA DE DESERÇÃO", "AUDITORIA DA 10ª CJM - CE"),
    ]
    assert linhas[0] == _vazia(
        processo="0000002-80.2014.7.10.0010",
        classe="APELAÇÃO",
        orgao="SUPERIOR TRIBUNAL MILITAR",
        meio="FÍSICO",
        relator="MARCO ANTÔNIO DE FARIAS",
        relator_acordao="PÉRICLES AURÉLIO LIMA DE QUEIROZ",
        revisor="JOSÉ COÊLHO FERREIRA",
        situacao="RESTITUÍDOS À ORIGEM EM CUMPRIMENTO A DECISÃO DO TRIBUNAL",
        data_autuacao=date(2016, 9, 19),
        data_hora_autuacao=pd.Timestamp("2016-09-19"),
        decisao="[texto omitido no sample: cita pessoas]",
        requerente="APELANTE(S): O MINISTÉRIO PÚBLICO MILITAR.",
        requerido=(
            "APELADO(A): A DECISÃO DO CONSELHO PERMANENTE DE JUSTIÇA DA AUDITORIA DA 10ª CJM, DE 28/07/2016, QUE "
            "EXTINGUIU, COM FULCRO NO ART. 457, § 2º, DO CPPM, A AÇÃO PENAL MILITAR Nº 2-80.2014.7.10.0010, POR FALTA "
            'DE CONDIÇÃO DE PROSSEGUIBILIDADE, ANTE A AUSÊNCIA DO "STATUS" DE MILITAR DO EX-SD EX Parte Ficticia 1.\n'
            "ADVOGADO: DEFENSORIA PÚBLICA DA UNIÃO."
        ),
        titulo="APELAÇÃO Nº 0000002-80.2014.7.10.0010 - CE",
        partes=[{"tipo": "Envolvido", "nome": "Parte Ficticia 1", "qualificacao": "SOLDADO / EXÉRCITO"}],
        representantes=[
            {"tipo": "Defensor público", "nome": "DEFENSORIA PÚBLICA DA UNIÃO", "partes": ["Parte Ficticia 1"]}
        ],
        feitos_relacionados=[
            {
                "descricao": "Procedimento Investigatório Nº 0000002-80.2014.7.10.0010 - AUDITORIA DA 10a CJM",
                "processo": "0000002-80.2014.7.10.0010",
            },
            {
                "descricao": "Ação Penal Nº 0000002-80.2014.7.10.0010 - AUDITORIA DA 10a CJM",
                "processo": "0000002-80.2014.7.10.0010",
            },
        ],
        id_processo="46d69a241525133b888c703750e5cdda",
    )
    assert linhas[1]["conselho"] == "CONSELHO PERMANENTE DE JUSTIÇA - EXÉRCITO"
    assert linhas[1]["autos_findos"] == "2110/17 (720/17)"
    assert linhas[1]["juiz"] == "CELSO VIEIRA DE SOUZA"
    assert linhas[1]["data_crime"] == "21/12/2013 a 01/12/2015"


def test_rotulo_novo_da_capa_vai_para_outros_campos_e_o_numero_sai_do_cabecalho():
    """Sem o rótulo "Número do Feito", o número sai do rótulo do cabeçalho do painel, e o rótulo novo não some."""
    html = trocar(_primeiro_painel("single_page.html"), "<dt>Número do Feito:</dt>", "<dt>Número:</dt>")

    assert _linhas(html) == [_ELETRONICO | {"outros_campos": {"Número": ["7000068-04.2026.7.04.0004"]}}]


def test_secao_nova_vai_para_outros_campos_com_o_nome_da_secao_e_do_rotulo():
    """A seção nova leva o rótulo do ``<dt>`` no nome; sem ``<dt>``, só o nome da seção."""
    html = _primeiro_painel("results_normal_page_01.html")
    html = trocar(html, '<div class="row-title">Partes</div>', '<div class="row-title">Interessados</div>')
    html = trocar(
        html, '<div class="row-title">Feitos Relacionados</div>', '<div class="row-title">Apensos</div>'
    )

    assert _linhas(html) == [
        _FISICO
        | {
            "partes": [],
            "feitos_relacionados": [],
            "outros_campos": {
                "Interessados: Envolvido": ["R. B. D. S."],
                "Apensos": ["Procedimento Investigatório Nº 265/93 (Origem)"],
            },
        }
    ]


def test_feito_relacionado_sem_link_ou_sem_o_numero_no_link():
    """Sem link, o feito fica só com a descrição; com o link sem ``q``, sem o número."""
    html = _primeiro_painel("results_normal_page_01.html")
    link = (
        "<a class='link' href='consulta.php?search_filter=numero&q=0000000-00.0000.0.02.6593"
        "&q_or=0000000-00.0000.0.02.6593'>"
    )
    sem_link = trocar(trocar(html, link, ""), "(Origem)</a>", "(Origem)")
    sem_q = trocar(html, link, "<a class='link' href='consulta.php?search_filter=numero'>")

    descricao = "Procedimento Investigatório Nº 265/93 (Origem)"
    assert _linhas(sem_link) == [_FISICO | {"feitos_relacionados": [{"descricao": descricao, "processo": None}]}]
    assert _linhas(sem_q) == [_FISICO | {"feitos_relacionados": [{"descricao": descricao, "processo": None}]}]


def test_representante_sem_summary_sai_com_o_nome_fora_das_partes():
    html = trocar(
        _primeiro_painel("single_page.html"), "<summary>Advogado Ficticio 1</summary>", "Advogado Ficticio 1"
    )

    assert _linhas(html)[0]["representantes"] == _ELETRONICO["representantes"]


def test_valor_com_cr_e_caracteres_invisiveis_sai_como_no_texto_em_linhas():
    r"""O ``\r`` sozinho separa linhas, como o ``<br>``, e o hífen discricionário e os de largura zero saem.

    O portal não os trouxe na coleta de 05/12/2026; o valor passa por
    :func:`~juscraper.common.texto.texto_em_linhas`, como o texto puro dos outros tribunais.
    """
    html = trocar(
        _primeiro_painel("single_page.html"),
        "<dd>MOVIMENTO-REMETIDO AO STM</dd>",
        "<dd>MOVI\xadMENTO-REMETIDO\r AO\u200b\u200c\u200d STM</dd>",
    )

    assert _linhas(html)[0]["situacao"] == "MOVIMENTO-REMETIDO\nAO STM"
