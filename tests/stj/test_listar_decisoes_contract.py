"""Contratos da busca do STJ no índice local: colunas, sintaxe do termo e filtros."""
from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
import responses
from pydantic import ValidationError

from juscraper.courts.stj.client import _do_indice
from juscraper.courts.stj.parse import COLUNAS, linha_do_espelho
from juscraper.courts.stj.pesquisa import traduzir
from tests._helpers import assert_unknown_kwarg_raises
from tests.stj._portal import Portal, espelhos, raspador

ORGAO = "Segunda Seção"


@pytest.fixture(scope="module")
def pasta(tmp_path_factory):
    """O cache da Segunda Seção pronto."""
    destino = tmp_path_factory.mktemp("stj")
    with responses.mock:
        Portal().registrar()
        raspador(destino).atualizar_espelhos(ORGAO)
    return destino


@pytest.fixture
def stj(pasta):
    return raspador(pasta)


def _ids(stj, *args, **kwargs) -> list[str]:
    tabela = stj.listar_decisoes(*args, orgao_julgador=ORGAO, atualizar=False, **kwargs)
    ids = list(tabela.id_espelho)
    assert stj.contar_decisoes(*args, orgao_julgador=ORGAO, atualizar=False, **kwargs) == {"acordaos": len(ids)}
    return ids


def test_colunas_e_ordem(stj):
    tabela = stj.listar_decisoes(orgao_julgador=ORGAO, atualizar=False)

    assert list(tabela.columns) == COLUNAS
    assert list(tabela.id_espelho) == ["1519665", "831352", "813190", "68881", "370972", "376825"]
    linha = tabela.iloc[0]
    assert linha.processo == "AgInt nos EAREsp 3113084"
    assert linha.numero_registro == "202504585717"
    assert (linha.data_julgamento, linha.data_publicacao) == (dt.date(2026, 11, 12), dt.date(2026, 11, 19))
    assert (linha.relator, linha.orgao_julgador) == ("RICARDO VILLAS BÔAS CUEVA", "SEGUNDA SEÇÃO")
    assert linha.tipo_decisao == "acordao"
    assert linha.descricao_classe == "AGRAVO INTERNO NOS EMBARGOS DE DIVERGÊNCIA EM AGRAVO EM RECURSO ESPECIAL"
    assert tabela.set_index("id_espelho").loc["376825", "classe"] == "EDcl na AR"


@pytest.mark.parametrize(
    ("publicacao", "data"),
    [
        ("DJE        DATA:12/06/2020", dt.date(2020, 6, 12)),
        ("REPDJE     DATA:01/06/2022\nDJE        DATA:06/05/2022", dt.date(2022, 5, 6)),
        ("DJ       DATA:01/02/1993   PG:00433\nREPDJ    DATA:08/02/1993   PG:01023", dt.date(1993, 2, 1)),
        ("REPDJE     DATA:12/11/2020", dt.date(2020, 11, 12)),
        ("RSTJ       VOL.:00011           PG:00354", None),
        (None, None),
    ],
)
def test_data_de_publicacao_e_a_original_e_na_falta_dela_a_da_republicacao(publicacao, data):
    [espelho] = espelhos("mes.json")
    assert linha_do_espelho({**espelho, "dataPublicacao": publicacao})["data_publicacao"] == data


@pytest.mark.parametrize(
    ("pesquisa", "ids"),
    [
        ("sumula", ["1519665"]),
        ("SÚMULA 315", ["1519665"]),
        ('"embargos de divergencia"', ["1519665"]),
        ("inviave$", ["1519665"]),
        ("inviave", []),
        ("divergencia não agravo", []),
        ("315 ou inexistente", ["1519665"]),
        ("(inexistente ou 315) e merito", ["1519665"]),
    ],
)
def test_sintaxe_do_termo(stj, pesquisa, ids):
    datas = {"data_julgamento_inicio": "01/01/2026"}
    assert _ids(stj, pesquisa, **datas) == ids


@pytest.mark.parametrize(
    ("pesquisa", "expressao"),
    [
        ("dano moral", '"dano" AND "moral"'),
        ("“dano moral” voo$", '"dano moral" AND "voo"*'),
        ('"dano moral" voo$', '"dano moral" AND "voo"*'),
        ("a e não b", '"a" NOT "b"'),
        ("(a OU b) c", '( "a" OR "b" ) AND "c"'),
        ("dano - moral", '"dano" AND "moral"'),
        ('"e"', '"e"'),
        ("art. 5º/CF", '"art." AND "5º/CF"'),
    ],
)
def test_traducao(pesquisa, expressao):
    assert traduzir(pesquisa) == expressao


@pytest.mark.parametrize(
    ("pesquisa", "mensagem"),
    [
        ("dano adj2 moral", "proximidade 'adj2'"),
        ("dano PROX5 moral", "proximidade"),
        ("$moral", "fim da palavra"),
        ("dano (moral", "parênteses"),
        ("dano ou", "entre dois termos"),
        ('"dano moral', "aspas sem par"),
        ("  ", "nenhuma palavra"),
        ("...", "nenhuma palavra"),
    ],
)
def test_termo_que_nao_se_le_levanta_antes_de_baixar(tmp_path, pesquisa, mensagem):
    with pytest.raises(ValueError, match=mensagem):  # sem rota registrada: um pedido daria outro erro
        raspador(tmp_path).listar_decisoes(pesquisa, orgao_julgador=ORGAO)
    assert not list(tmp_path.iterdir())


def test_filtros(stj):
    assert _ids(stj, classe="agint nos earesp") == ["1519665"]
    assert _ids(stj, classe=["EDcl na AR", "AgInt nos EAREsp"]) == ["1519665", "376825"]
    assert _ids(stj, relator="ricardo villas boas cueva", data_julgamento_inicio="01/01/2026") == ["1519665"]
    assert _ids(stj, data_julgamento_fim="31/12/1992") == ["370972", "376825"]
    assert _ids(stj, data_publicacao_inicio="19/11/2026", data_publicacao_fim=dt.date(2026, 11, 19)) == ["1519665"]
    assert _ids(stj, data_publicacao_inicio="20/11/2026") == []


def test_busca_vazia_tem_as_mesmas_colunas(stj):
    tabela = stj.listar_decisoes("inexistente", orgao_julgador=ORGAO, atualizar=False)
    assert tabela.empty
    assert list(tabela.columns) == COLUNAS


def test_nome_sem_o_parentese_leva_o_do_convocado(mocker):
    nomes = ["FULANO", "FULANO (DESEMBARGADOR CONVOCADO DO TRF 1ª REGIÃO)", "FULANO DE TAL"]
    indice = mocker.Mock(**{"valores.return_value": nomes})
    assert _do_indice([indice], "relator", ["Fulano"]) == nomes[:2]
    assert _do_indice([indice], "relator", [nomes[1]]) == nomes[1:2]


def test_processo_sem_numero_fica_so_com_a_classe():
    [espelho] = espelhos("mes.json")
    assert linha_do_espelho({**espelho, "numeroProcesso": None})["processo"] == espelho["siglaClasse"].strip()


def test_classe_e_relator_desconhecidos_sugerem_os_parecidos(stj):
    with pytest.raises(ValueError, match=r"classe 'AgInt nos EREsps'.*AgInt nos EAREsp"):
        _ids(stj, classe="AgInt nos EREsps")
    with pytest.raises(ValueError, match="RICARDO VILLAS BÔAS CUEVA"):
        _ids(stj, relator="Ricardo Vilas Boas Cueva")


@pytest.mark.parametrize("nome", ["Segunda Seção", "2ª Seção", "2a secao", "segunda-secao", ["2 seção"]])
def test_nomes_do_orgao(stj, nome):
    assert stj.contar_decisoes(orgao_julgador=nome, atualizar=False) == {"acordaos": 6}


def test_orgao_invalido_ou_ausente(tmp_path):
    stj = raspador(tmp_path)
    with pytest.raises(TypeError, match="orgao_julgador"):
        stj.listar_decisoes("dano")
    recusados: tuple[tuple[Any, str], ...] = (
        (None, "orgao_julgador"),
        ([], "orgao_julgador"),
        ("Sétima Turma", "Quinta Turma|Sexta Turma"),
    )
    for valor, mensagem in recusados:
        with pytest.raises(ValidationError, match=mensagem):
            stj.contar_decisoes("dano", orgao_julgador=valor)


@responses.activate
def test_todos_pede_o_catalogo_dos_dez_orgaos(tmp_path):
    portal = Portal().registrar()
    assert raspador(tmp_path).contar_decisoes(orgao_julgador="todos") == {"acordaos": 60}
    assert len(set(portal.catalogos)) == len(portal.catalogos) == 10


def test_filtro_desconhecido(stj):
    for metodo in (stj.listar_decisoes, stj.contar_decisoes):
        assert_unknown_kwarg_raises(metodo, "parametro_bobo", "dano", orgao_julgador=ORGAO)
        assert_unknown_kwarg_raises(metodo, "paginas", "dano", orgao_julgador=ORGAO)


def test_sqlite_sem_fts5(stj, mocker):
    mocker.patch("juscraper.courts.stj.pesquisa.TOKENIZADOR", "inexistente")
    with pytest.raises(RuntimeError, match="FTS5"):
        stj.contar_decisoes(orgao_julgador=ORGAO, atualizar=False)
