"""Testes ao vivo do STJ: um órgão, só com os dois arquivos mais novos dele, e um inteiro teor."""
from pathlib import Path

import pytest

import juscraper as jus
from juscraper.courts.stj import client
from juscraper.courts.stj.catalogo import arquivos_do_catalogo

pytestmark = pytest.mark.integration

ORGAO = "Segunda Seção"


@pytest.fixture(scope="module")
def stj(tmp_path_factory):
    """Raspador com cache próprio, que vê só o fim do catálogo: o órgão inteiro são 57 pedidos e 16 MB."""
    with pytest.MonkeyPatch.context() as troca:
        troca.setattr(client, "arquivos_do_catalogo", lambda resposta: arquivos_do_catalogo(resposta)[-2:])
        yield jus.scraper("stj", cache_path=tmp_path_factory.mktemp("stj"))


def test_segunda_atualizacao_nao_baixa_nada(stj):
    assert set(stj.atualizar_espelhos(ORGAO).situacao) == {"novo"}
    assert set(stj.atualizar_espelhos(ORGAO).situacao) == {"inalterado"}


def test_busca_filtros_e_contagem(stj):
    todos = stj.listar_decisoes(orgao_julgador=ORGAO)
    assert not todos[["processo", "ementa", "data_julgamento", "data_publicacao", "numero_registro"]].isna().all().any()

    classe, relator = todos.classe.mode()[0], todos.relator.mode()[0]
    da_classe = stj.listar_decisoes(orgao_julgador=ORGAO, classe=classe, atualizar=False)
    do_relator = stj.listar_decisoes(orgao_julgador=ORGAO, relator=relator, atualizar=False)
    assert set(da_classe.classe) == {classe}
    assert set(do_relator.relator) == {relator}
    assert stj.contar_decisoes(orgao_julgador=ORGAO, classe=classe, atualizar=False) == {"acordaos": len(da_classe)}
    assert stj.contar_decisoes(orgao_julgador=ORGAO, relator=relator, atualizar=False) == {"acordaos": len(do_relator)}


def test_inteiro_teor(stj, tmp_path):
    decisoes = stj.listar_decisoes(orgao_julgador=ORGAO, atualizar=False).head(1)
    saida = stj.baixar_acordaos(decisoes, tmp_path)
    [caminho] = saida.caminho_acordao
    assert Path(caminho).read_bytes().startswith(b"%PDF-")
    # O PDF que já está na pasta não é pedido de novo.
    assert stj.baixar_acordao(decisoes.numero_registro.iloc[0], decisoes.data_publicacao.iloc[0], tmp_path) == caminho
