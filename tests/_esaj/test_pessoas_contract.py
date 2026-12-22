"""``listar_relatores``, ``listar_juizes_prolatores`` e ``listar_comarcas`` do eSAJ: a lista do popup do formulário.

O popup busca em dois pedidos, como no navegador: o ``AjaxServlet.ajax``
registra a busca na sessão, e o ``spjGenericSearch.do`` com o nome vazio
devolve todas as pessoas. Sem o primeiro, o segundo responde "Não foi possível
executar esta operação" (17/12/2026). As respostas são recortes reais
(``python -m tests.fixtures.capture._esaj_pessoas``).
"""
import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import load_sample_bytes, url_enviada

HOSTS = {
    "tjac": "https://esaj.tjac.jus.br",
    "tjal": "https://www2.tjal.jus.br",
    "tjam": "https://consultasaj.tjam.jus.br",
    "tjce": "https://esaj.tjce.jus.br",
    "tjms": "https://esaj.tjms.jus.br",
    "tjsp": "https://esaj.tjsp.jus.br",
}

# (chamada, contexto, tag do popup, property, códigos, nome, entityPKClass)
LISTAS = {
    "relatores_2": (
        lambda s: s.listar_relatores(), "cjsg", "agente", "dados.agentes", ("codigoCr", "codigoTr"), "nmAgente",
        "agentePK",
    ),
    "juizes_prolatores_2": (
        lambda s: s.listar_juizes_prolatores(), "cjsg", "juizProlator", "dados.juizesProlatores",
        ("codigoJuizCr", "codigoJuizTr"), "nmJuiz", "agentePK",
    ),
    "relatores_1": (
        lambda s: s.listar_relatores(grau="1"), "cjpg", "agente", "dadosConsulta.agentes", ("cdAgente",), "nmAgente",
        "agentePK",
    ),
    "comarcas_2": (
        lambda s: s.listar_comarcas(), "cjsg", "comarca", "dados.comarcas", ("cdComarca",), "nmComarca", "comarcaPK",
    ),
}

# A primeira linha de cada recorte ``samples/pessoas/<lista>_min.html``.
PRIMEIRA = {
    ("tjac", "relatores_2"): ("2227", "Anderson Siqueira"),
    ("tjac", "juizes_prolatores_2"): ("1015", "Juiz de Direito Adair Jose Longuini"),
    ("tjal", "relatores_2"): ("2152", "Adalberto Calheiros"),
    ("tjal", "juizes_prolatores_2"): ("2145", "Adalberto Correia de Lima"),
    ("tjam", "relatores_2"): ("10063-21416", "Abraham Peixoto Campos Filho"),
    ("tjam", "juizes_prolatores_2"): ("10063", "Abraham Peixoto Campos Filho"),
    ("tjce", "relatores_2"): ("822", "ABELMAR RIBEIRO DA CUNHA"),
    ("tjce", "juizes_prolatores_2"): ("1087", "ADAYDE MONTEIRO PIMENTEL"),
    ("tjms", "relatores_2"): ("10033", "Abdala Abi Faraj"),
    ("tjms", "juizes_prolatores_2"): ("10033", "Abdala Abi Faraj"),
    ("tjms", "relatores_1"): ("5528", "_Celso Antônio Schuch Santos"),
    ("tjsp", "relatores_2"): ("10521", "A Santini Teodoro"),
    ("tjsp", "juizes_prolatores_2"): ("30713", "Abelardo de Azevedo Silveira"),
    ("tjsp", "relatores_1"): ("47163", "."),
    ("tjac", "comarcas_2"): ("6", "Acrelândia"),
    ("tjal", "comarcas_2"): ("2", "Agua Branca"),
    ("tjam", "comarcas_2"): ("104", "Águas Lindas de Goiás"),
    ("tjce", "comarcas_2"): ("189", "--"),
    ("tjms", "comarcas_2"): ("49", "Agua Clara"),
    ("tjsp", "comarcas_2"): ("863", "1. TRIBUNAL DE ALÇADA CIVIL"),
}


def _registrar(sigla: str, lista: str, body: bytes | None = None) -> None:
    _, contexto, tag, propriedade, codigos, nome, classe_pk = LISTAS[lista]
    base = f"{HOSTS[sigla]}/{contexto}"
    binds = {f"bind_{campo}": campo for campo in (*codigos, nome)}
    responses.add(
        responses.GET,
        f"{base}/AjaxServlet.ajax",
        body='<?xml version="1.0" encoding="ISO-8859-1"?>\n<isr><m>Mais de um registro encontrado</m></isr>',
        match=[query_param_matcher({"tagId": tag, "component": "inputSelect", **binds}, strict_match=False)],
    )
    responses.add(
        responses.POST,
        f"{base}/spjGenericSearch.do",
        body=body if body is not None else load_sample_bytes(sigla, f"pessoas/{lista}_min.html"),
        content_type="text/html;charset=UTF-8",
        match=[
            urlencoded_params_matcher(
                {
                    "idObjRetorno": tag,
                    "multSelecaoProperty": propriedade,
                    "nomeClassePK": classe_pk,
                    "SpwInputSelectRequestOrigin": "InputSelectSearchGrid",
                    f"entity.{nome}": "",
                    "filterNames": f"entity.{nome}={nome};",
                    **binds,
                },
                allow_blank=True,
                strict_match=False,
            ),
        ],
    )


@pytest.mark.parametrize(("sigla", "lista"), list(PRIMEIRA), ids=[f"{s}-{lst}" for s, lst in PRIMEIRA])
@responses.activate
def test_lista_registra_a_busca_e_le_a_grade(sigla, lista):
    _registrar(sigla, lista)

    df = LISTAS[lista][0](jus.scraper(sigla))

    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == ["id", "nome"]
    assert tuple(df.iloc[0]) == PRIMEIRA[sigla, lista]
    assert df["id"].str.fullmatch(r"\d+(-\d+)*").all()
    # O registro vem antes da busca: sem ele, o portal recusa a busca.
    assert ["AjaxServlet.ajax" in url_enviada(c.request) for c in responses.calls] == [True, False]


@responses.activate
def test_id_junta_os_codigos_do_tribunal_e_do_colegio_recursal():
    """O relator com ``codigoCr=10001`` e ``codigoTr=10001-70001`` sai com um id só, que filtra as duas origens.

    Ao vivo, em 17/12/2026: o ``codigoTr`` filtra a origem T e o ``codigoCr``,
    a origem R, e os dois usam os mesmos ``cdAgente``, que o servidor lê como OU.
    """
    _registrar("tjsp", "relatores_2")

    df = jus.scraper("tjsp").listar_relatores()

    assert df.loc[df["nome"] == "Abeilard de Almeida Pires", "id"].tolist() == ["10001-70001"]
    assert df.loc[df["nome"] == "Abhner Youssif Mota Arabi", "id"].tolist() == ["15579"]


@responses.activate
def test_pagina_sem_a_grade_levanta_pagina_inesperada():
    """A busca que o portal recusa ("Não foi possível executar esta operação") não vira lista vazia."""
    recusa = "<html><body>Não foi possível executar esta operação.</body></html>".encode()
    _registrar("tjsp", "relatores_2", body=recusa)

    with pytest.raises(PaginaInesperadaError, match="grade do popup"):
        jus.scraper("tjsp").listar_relatores()


@pytest.mark.parametrize("sigla", ["tjac", "tjal", "tjam", "tjce"])
def test_relatores_de_primeiro_grau_so_nos_tribunais_com_cjpg(sigla):
    with pytest.raises(ValueError, match="relatores_1"):
        jus.scraper(sigla).listar_relatores(grau="1")
