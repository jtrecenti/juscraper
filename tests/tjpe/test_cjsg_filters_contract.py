"""Cada filtro do ``cjsg`` do TJPE chega à query string do +Jurisprudência, no campo que a API filtra.

Os valores vêm das listas do formulário (samples ``relatores.json``,
``classes.json`` e ``assuntos.json``, 18/12/2026): o relator "Eurico Brandão
de Barros Correia", a classe 198 (apelação cível) e o assunto 6226
(inclusão indevida em cadastro de inadimplentes), conferidos ao vivo em
``test_tjpe_cjsg.py``.
"""
from __future__ import annotations

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjpe.download import ASSUNTOS_URL, CLASSES_URL, RELATORES_URL, SEARCH_URL
from tests._helpers import chamadas_para, params_enviados
from tests.tjpe._helpers import registrar_busca, registrar_catalogo, sample

RELATOR = "Eurico Brandão de Barros Correia"


@pytest.fixture
def tjpe():
    return jus.scraper("tjpe", sleep_time=0)


@responses.activate
def test_cjsg_todos_os_filtros_vao_na_query(tjpe):
    """Os nomes de campo da API, escritos à mão: o filtro com outro nome a API ignora."""
    for url in (RELATORES_URL, CLASSES_URL, ASSUNTOS_URL):
        registrar_catalogo(url)
    registrar_busca(sample("no_results"))

    tjpe.cjsg(
        "dano moral",
        paginas=1,
        relator=RELATOR,
        classe="198",
        assunto="6226",
        meio_tramitacao="ELETRONICO",
        tipo_decisao="monocraticas",
        data_julgamento_inicio="01/03/2025",
        data_julgamento_fim="31/03/2025",
    )

    [busca] = chamadas_para(SEARCH_URL)
    assert params_enviados(busca) == {
        "page": "0",
        "size": "100",
        "origem.in": "ELETRONICO",
        "tipoSentenca.in": "D",
        "sort": "dataJulgamento,desc",
        "pesquisaLivre.contains": "dano moral",
        "dataJulgamento.greaterThanOrEqual": "2025-03-01",
        "dataJulgamento.lessThanOrEqual": "2025-03-31",
        "relator.equals": RELATOR,
        "classeCNJ.in": "198",
        "assuntoCNJ.in": "6226",
    }


@responses.activate
@pytest.mark.parametrize(("tipo", "valor"), [("acordaos", "A"), ("monocraticas", "D"), ("todos", "A,D")])
def test_cjsg_tipo_decisao_e_os_dois_meios(tjpe, tipo, valor):
    """Sem ``meio_tramitacao``, os dois meios numa busca só; o tipo vai em ``tipoSentenca.in``."""
    registrar_busca(sample("no_results"))

    tjpe.cjsg("dano moral", paginas=1, tipo_decisao=tipo)

    [busca] = chamadas_para(SEARCH_URL)
    assert params_enviados(busca)["origem.in"] == "ELETRONICO,FISICO"
    assert params_enviados(busca)["tipoSentenca.in"] == valor


@responses.activate
def test_cjsg_relator_sem_caixa_nem_acento_vai_como_na_lista(tjpe):
    """O relator em maiúsculas, sem acento e com espaço a mais acha o nome da lista, que é o que vai à busca."""
    registrar_catalogo(RELATORES_URL)
    registrar_busca(sample("no_results"))

    tjpe.cjsg("", paginas=1, relator="EURICO  BRANDAO DE BARROS CORREIA")

    [busca] = chamadas_para(SEARCH_URL)
    assert params_enviados(busca)["relator.equals"] == RELATOR


@responses.activate
def test_cjsg_lista_do_formulario_que_nao_e_de_opcoes_levanta(tjpe):
    """A lista do formulário fora do formato (API trocada) levanta ``PaginaInesperadaError``, sem buscar."""
    responses.add(responses.GET, CLASSES_URL, json=["APELAÇÃO CÍVEL"], status=200)

    with pytest.raises(PaginaInesperadaError, match="lista de classes"):
        tjpe.cjsg("dano moral", paginas=1, classe="198")
    assert not chamadas_para(SEARCH_URL)


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "valor", "url"),
    [
        ("relator", "Fulano de Tal", RELATORES_URL),
        ("relator", "Eurico", RELATORES_URL),
        ("classe", "APELAÇÃO CÍVEL", CLASSES_URL),
        ("assunto", "999999", ASSUNTOS_URL),
    ],
)
def test_cjsg_filtro_fora_da_lista_levanta_antes_da_busca(tjpe, filtro, valor, url):
    """Fora da lista do formulário, a API responde zero sem erro (18/12/2026): o raspador levanta antes."""
    registrar_catalogo(url)

    with pytest.raises(ValueError, match=f"TJPE cjsg: {filtro} '{valor}' não está na lista de .* do formulário"):
        tjpe.cjsg("dano moral", paginas=1, **{filtro: valor})
    assert not chamadas_para(SEARCH_URL)


@responses.activate
def test_cjsg_relator_que_casa_com_dois_da_lista_levanta(tjpe):
    """Dois nomes da lista com a mesma chave: o nome exato escolhe o seu, e o outro jeito de escrever levanta.

    Nenhuma lista do formulário tinha nomes assim em 18/12/2026 (1.941
    relatores, 800 classes e 4.509 assuntos); a lista aqui é inventada.
    """
    responses.add(
        responses.GET, RELATORES_URL, json=[{"nomeRelator": "José Silva"}, {"nomeRelator": "JOSE SILVA"}], status=200
    )
    registrar_busca(sample("no_results"))

    ambiguo = r"relator 'jose silva' casa com mais de uma opção.*\['JOSE SILVA', 'José Silva'\]"
    with pytest.raises(ValueError, match=ambiguo):
        tjpe.cjsg("dano moral", paginas=1, relator="jose silva")
    assert not chamadas_para(SEARCH_URL)

    tjpe.cjsg("dano moral", paginas=1, relator="JOSE SILVA")
    [busca] = chamadas_para(SEARCH_URL)
    assert params_enviados(busca)["relator.equals"] == "JOSE SILVA"


@pytest.mark.parametrize(
    "kwargs",
    [{"meio_tramitacao": "AMBOS"}, {"pesquisa": "a" * 101}],
    ids=["meio_fora_do_enum", "pesquisa_longa"],
)
def test_cjsg_entrada_invalida_levanta_antes_da_requisicao(tjpe, kwargs):
    """O meio fora do enum e a pesquisa de mais de 100 caracteres (HTTP 500 na API) não saem do schema."""
    # Uma cópia: o `pop` no dicionário do `parametrize` o deixaria sem a pesquisa numa segunda execução no mesmo
    # processo (o mutmut roda os testes mais de uma vez).
    opcoes = dict(kwargs)
    pesquisa = opcoes.pop("pesquisa", "dano moral")
    with responses.RequestsMock(), pytest.raises(ValidationError):
        tjpe.cjsg(pesquisa, paginas=1, **opcoes)


@responses.activate
def test_cjsg_le_cada_lista_do_formulario_uma_vez_por_instancia(tjpe):
    """Duas buscas na mesma instância pedem cada lista uma vez; outra instância as pede de novo."""
    registrar_catalogo(RELATORES_URL)
    registrar_catalogo(CLASSES_URL)
    registrar_busca(sample("no_results"))

    tjpe.cjsg("", paginas=1, relator=RELATOR, classe="198")
    tjpe.cjsg("dano moral", paginas=1, relator="eurico brandao de barros correia", classe="198")
    assert (len(chamadas_para(RELATORES_URL)), len(chamadas_para(CLASSES_URL))) == (1, 1)

    jus.scraper("tjpe", sleep_time=0).cjsg("", paginas=1, relator=RELATOR)
    assert len(chamadas_para(RELATORES_URL)) == 2


@responses.activate
def test_cjsg_retomada_completa_nao_pede_a_lista_do_formulario(tmp_path):
    """A pasta completa volta sem pedido nenhum, também numa instância que ainda não leu a lista."""
    registrar_catalogo(RELATORES_URL)
    registrar_busca(sample("no_results"))
    filtros = {"paginas": 1, "relator": RELATOR, "retomada": tmp_path / "coleta"}
    jus.scraper("tjpe", sleep_time=0).cjsg("", **filtros)
    feitas = len(responses.calls)

    jus.scraper("tjpe", sleep_time=0).cjsg("", **filtros)

    assert len(responses.calls) == feitas


@responses.activate
def test_cjsg_lista_do_formulario_sem_opcoes_levanta_e_nao_fica_guardada(tjpe):
    """A lista vazia é outra resposta: levanta sem buscar, e a busca seguinte da instância a pede de novo."""
    responses.add(responses.GET, RELATORES_URL, json=[], status=200)
    registrar_catalogo(RELATORES_URL)
    registrar_busca(sample("no_results"))

    with pytest.raises(PaginaInesperadaError, match=r"lista de relatores .* veio sem opções"):
        tjpe.cjsg("", paginas=1, relator=RELATOR)
    assert not chamadas_para(SEARCH_URL)

    tjpe.cjsg("", paginas=1, relator=RELATOR)
    assert len(chamadas_para(RELATORES_URL)) == 2
    assert len(chamadas_para(SEARCH_URL)) == 1
