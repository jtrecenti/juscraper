"""Filter-propagation contract for TJRS cjsg."""
import warnings
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjrs.exceptions import SemInteiroTeorDoEprocWarning
from juscraper.courts.tjrs.schemas import InputCJSGTJRS
from tests._helpers import load_sample
from tests.tjrs._cjsg_contract import BASE, _add_listas, _add_page


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """All TJRS public filters must reach the nested Solr params form body.

    Entrada ISO, datas em ``DD/MM/AAAA`` no body (#496). Classe, assunto, órgão, relator e tipo de processo
    são os valores conferidos ao vivo na auditoria de 17/12/2026 (#1127), os de
    ``test_cjsg_filters_integration.py``.
    """
    mocker.patch("time.sleep")
    _add_listas()
    _add_page(
        "dano moral",
        1,
        "cjsg/no_results.json",
        classe="198",
        assunto="10291",
        orgao_julgador="3",
        relator="510",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/03/2024",
        data_publicacao_inicio="01/02/2024",
        data_publicacao_fim="30/04/2024",
        tipo_processo="Apelação Cível",
        secao="crime",
        conteudo_busca="documento_text",
    )

    df = jus.scraper("tjrs").cjsg(
        "dano moral",
        paginas=1,
        classe="198",
        assunto="10291",
        orgao_julgador="3",
        relator="510",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-03-31",
        data_publicacao_inicio="2024-02-01",
        data_publicacao_fim="2024-04-30",
        tipo_processo="Apelação Cível",
        secao="crime",
        buscar_em="inteiro_teor",
    )

    assert isinstance(df, pd.DataFrame)


@responses.activate
def test_cjsg_aceita_date_e_datetime_nos_filtros_de_data(mocker):
    """``date`` e ``datetime`` chegam ao body no formato do backend, como a string equivalente."""
    mocker.patch("time.sleep")
    datas: dict[str, Any] = {
        "data_julgamento_inicio": date(2024, 1, 1),
        "data_julgamento_fim": datetime(2024, 3, 31, 15, 30, tzinfo=timezone.utc),
        "data_publicacao_inicio": date(2024, 2, 1),
        "data_publicacao_fim": datetime(2024, 4, 30, tzinfo=timezone.utc),
    }
    formato = InputCJSGTJRS.BACKEND_DATE_FORMAT
    _add_page(
        "dano moral",
        1,
        "cjsg/no_results.json",
        **{campo: valor.strftime(formato) for campo, valor in datas.items()},
    )

    df = jus.scraper("tjrs").cjsg("dano moral", paginas=1, **datas)

    assert isinstance(df, pd.DataFrame)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    ("secao", "no_body"),
    [("CIVEL", "civel"), ("Cível", "civel"), (" crime ", "crime"), ("  CíVel ", "civel"), ("", None)],
)
@responses.activate
def test_cjsg_secao_ignora_caixa_e_acento_e_vazio_nao_filtra(mocker, metodo, secao, no_body):
    """``secao`` ignora caixa, acento e espaços nas pontas; ``""`` não filtra."""
    mocker.patch("time.sleep")
    _add_page("dano moral", 1, "cjsg/no_results.json", secao=no_body)

    getattr(jus.scraper("tjrs"), metodo)("dano moral", paginas=1, secao=secao)

    assert len(responses.calls) == 1


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("secao", ["familia", "civil", "todas", "☃"])
@responses.activate
def test_cjsg_secao_fora_de_civel_e_crime_levanta(metodo, secao):
    """Seção desconhecida falha antes da busca, em vez de cobrir as duas em silêncio."""
    with pytest.raises(ValidationError, match="secao"):
        getattr(jus.scraper("tjrs"), metodo)("dano moral", paginas=1, secao=secao)

    assert not responses.calls


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@responses.activate
def test_cjsg_codigos_em_int_vao_ao_body_como_texto(mocker, metodo):
    """Os códigos vêm em ``int`` das colunas ``cod_*`` do cjsg; vão ao body como o texto equivalente."""
    mocker.patch("time.sleep")
    _add_page(
        "dano moral", 1, "cjsg/no_results.json", classe="460", assunto="7780", orgao_julgador="65", relator="650"
    )

    getattr(jus.scraper("tjrs"), metodo)(
        "dano moral", paginas=1, classe=460, assunto=7780, orgao_julgador=65, relator=" 650 "
    )

    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_assunto_por_nome_levanta_antes_da_busca():
    """O portal só dá a lista de assuntos por classe; com o nome, o Solr recusa a consulta."""
    with pytest.raises(ValidationError, match="cod_assunto_cnj"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, assunto="Indenização por Dano Material")

    assert not responses.calls


@pytest.mark.parametrize(
    ("filtro", "nome", "codigo"),
    [
        ("classe", "agravo de instrumento", "202"),
        ("orgao_julgador", "primeira turma recursal civel", "65"),
        ("orgao_julgador", "Terceira Câmara Cível", "3"),
        ("relator", "eduardo delgado", "510"),
        ("tipo_processo", "apelacao civel", "Apelação Cível"),
    ],
)
@responses.activate
def test_cjsg_filtro_pelo_nome_vai_como_o_portal_o_espera(mocker, filtro, nome, codigo):
    """O Solr filtra pelo código e, no tipo de processo, pelo texto exato: "apelacao civel" dava 0 (26/12/2026)."""
    mocker.patch("time.sleep")
    _add_listas()
    _add_page("dano moral", 1, "cjsg/no_results.json", **{filtro: codigo})

    jus.scraper("tjrs").cjsg("dano moral", paginas=1, **{filtro: nome})

    assert len(responses.calls) == (3 if filtro == "orgao_julgador" else 2)


@pytest.mark.parametrize(
    ("filtro", "nome", "mensagem"),
    [
        # Duas classes do CNJ com o mesmo nome: a cível e a criminal.
        ("classe", "Apelação", "mais de uma opção.*198: Apelação.*417: Apelação"),
        ("classe", "Recurso Inominado", "não está na lista do formulário.*o código, das colunas cod_"),
        ("relator", "Eduardo Delgadu", "510: Eduardo Delgado"),
    ],
)
@responses.activate
def test_cjsg_nome_fora_da_lista_ou_repetido_levanta_antes_da_busca(mocker, filtro, nome, mensagem):
    mocker.patch("time.sleep")
    _add_listas()

    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, **{filtro: nome})

    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_tipo_de_processo_fora_da_lista_avisa_e_a_busca_segue(mocker):
    """A lista não traz o "Conflito Negativo de Competência", que tem 91 decisões de "recurso" (26/12/2026)."""
    mocker.patch("time.sleep")
    _add_listas()
    _add_page("dano moral", 1, "cjsg/no_results.json", tipo_processo="Conflito Negativo de Competência")

    with pytest.warns(UserWarning, match="tipo_processo .* não está na lista do formulário"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, tipo_processo="Conflito Negativo de Competência")

    assert len(responses.calls) == 2


@responses.activate
def test_cjsg_lista_e_lida_uma_vez_por_instancia_e_nao_na_retomada_completa(mocker, tmp_path):
    mocker.patch("time.sleep")
    _add_listas()
    _add_page("dano moral", 1, "cjsg/no_results.json", relator="510")
    tjrs = jus.scraper("tjrs")

    tjrs.cjsg("dano moral", paginas=1, relator="Eduardo Delgado", retomada=tmp_path)
    assert len(responses.calls) == 2
    tjrs.cjsg("dano moral", paginas=1, relator="Eduardo Delgado")
    assert len(responses.calls) == 3
    jus.scraper("tjrs").cjsg("dano moral", paginas=1, relator="Eduardo Delgado", retomada=tmp_path)
    assert len(responses.calls) == 3


@responses.activate
def test_cjsg_lista_sem_opcoes_levanta(mocker):
    mocker.patch("time.sleep")
    responses.add(responses.POST, BASE, json={"error": "x", "url": "y"})

    with pytest.raises(PaginaInesperadaError, match="lista de relator do formulário"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, relator="Eduardo Delgado")


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    ("buscar_em", "conteudo_busca"),
    [(None, "ementa_completa"), ("ementa", "ementa_completa"), ("inteiro_teor", "documento_text")],
)
@responses.activate
def test_cjsg_buscar_em_vai_no_conteudo_busca(metodo, buscar_em, conteudo_busca):
    """Cada valor de ``buscar_em`` vira a opção do formulário; com ``None``, a busca é na ementa."""
    _add_page("dano moral", 1, "cjsg/no_results.json", conteudo_busca=conteudo_busca)

    getattr(jus.scraper("tjrs"), metodo)("dano moral", paginas=1, buscar_em=buscar_em)

    assert len(responses.calls) == 1


@responses.activate
def test_cjsg_buscar_em_fora_do_dominio_levanta():
    """O nome do campo do portal não é valor do filtro."""
    with pytest.raises(ValidationError, match="buscar_em"):
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, buscar_em="documento_text")

    assert not responses.calls


def _avisos_do_eproc(**filtros: str) -> list[str]:
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        jus.scraper("tjrs").cjsg("dano moral", paginas=1, **filtros)
    return [str(aviso.message) for aviso in registro if aviso.category is SemInteiroTeorDoEprocWarning]


@pytest.mark.parametrize("tipo", ["julgamento", "publicacao"])
@responses.activate
def test_cjsg_no_inteiro_teor_avisa_do_eproc_conforme_o_fim_do_periodo(tipo):
    """A busca no inteiro teor avisa uma vez quando o período chega a março de 2019, o começo do eproc."""
    responses.add(responses.POST, BASE, body=load_sample("tjrs", "cjsg/no_results.json"))
    inicio = {f"data_{tipo}_inicio": "01/01/2019"}

    assert _avisos_do_eproc(buscar_em="inteiro_teor", **inicio, **{f"data_{tipo}_fim": "28/02/2019"}) == []
    (mensagem,) = _avisos_do_eproc(buscar_em="inteiro_teor", **inicio, **{f"data_{tipo}_fim": "01/03/2019"})
    assert "não acha as decisões do eproc" in mensagem


@responses.activate
def test_cjsg_sem_periodo_avisa_do_eproc_so_no_inteiro_teor():
    """Sem datas, a busca chega ao eproc: avisa no inteiro teor e não avisa na ementa, que o cobre."""
    responses.add(responses.POST, BASE, body=load_sample("tjrs", "cjsg/no_results.json"))

    assert len(_avisos_do_eproc(buscar_em="inteiro_teor")) == 1
    assert _avisos_do_eproc() == []
