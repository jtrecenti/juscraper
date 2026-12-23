"""A entrada de caminho dos ``*_parse`` do eSAJ não devolve tabela vazia em silêncio.

O ``cposg_parse`` do TJSP percorria ``path`` como pasta sem olhar se era um
arquivo ou se existia: o arquivo avulso e o caminho errado saíam numa tabela
de zero linhas, como um download sem processo. Os demais ``*_parse`` já liam o
arquivo, e o ``cjsg_parse`` e o ``cjpg_parse`` recusavam o caminho que não
existe; todos passam pela mesma entrada
(:func:`juscraper.common.caminhos.ler_arquivo_ou_pasta`).
"""
from __future__ import annotations

import shutil

import pytest

import juscraper as jus
from tests._helpers import caminho_do_sample

TRIBUNAIS_ESAJ = ["tjac", "tjal", "tjam", "tjce", "tjms", "tjsp"]
METODOS_DE_PARSE = ["cjsg_parse", "cjpg_parse", "cpopg_parse", "cposg_parse"]
PARSES = [
    (sigla, metodo)
    for sigla in TRIBUNAIS_ESAJ
    for metodo in METODOS_DE_PARSE
    if hasattr(jus.scraper(sigla), metodo)
]


@pytest.mark.parametrize(("sigla", "metodo"), PARSES)
def test_caminho_que_nao_existe_levanta_file_not_found(tmp_path, sigla, metodo):
    """O caminho errado não é lido como uma pasta sem arquivo."""
    parse = getattr(jus.scraper(sigla), metodo)
    with pytest.raises(FileNotFoundError, match="Caminho não encontrado"):
        parse(tmp_path / "nao_existe")


def test_cposg_parse_le_o_arquivo_avulso(tmp_path):
    """O HTML de um processo passado direto sai lido, como no ``cpopg_parse``."""
    arquivo = tmp_path / "processo.html"
    shutil.copy(caminho_do_sample("tjsp", "cposg/show_com_incidentes.html"), arquivo)

    tabela = jus.scraper("tjsp").cposg_parse(arquivo)

    assert tabela["processo"].tolist() == ["0022175-24.2003.8.26.0344"]
    assert tabela["classe"].tolist() == ["Apelação Criminal"]
    assert tabela["motivo_falha"].isna().all()


def test_cposg_parse_arquivo_avulso_que_nao_e_processo_sai_como_falha(tmp_path):
    """O arquivo que não é a página de um processo vira linha de falha e aviso, como na pasta."""
    arquivo = tmp_path / "abertura.html"
    shutil.copy(caminho_do_sample("tjsp", "cposg/open.html"), arquivo)

    with pytest.warns(UserWarning, match=r"TJSPScraper\.cposg_parse: 1 leitura\(s\) de arquivo falharam"):
        tabela = jus.scraper("tjsp").cposg_parse(arquivo)

    assert tabela["motivo_falha"].tolist() == ["resposta_inesperada"]


@pytest.mark.parametrize("metodo", ["cpopg_parse", "cposg_parse"])
def test_pasta_sem_arquivo_de_processo_levanta_value_error(tmp_path, metodo):
    """Sem processo nem falha de download registrada, a pasta não é a de um download.

    O ``*_download`` grava o arquivo de cada processo ou a falha dele; a pasta
    sem nenhum dos dois é a pasta errada. O ``cjsg`` e o ``cjpg`` ficam de
    fora: o download deles deixa a pasta sem página quando as ``paginas``
    pedidas passam do total da busca, e a tabela vazia é a resposta certa.
    """
    (tmp_path / "anotacoes.txt").write_text("sem processo", encoding="utf-8")
    parse = getattr(jus.scraper("tjsp"), metodo)
    with pytest.raises(ValueError, match="nenhum arquivo candidato"):
        parse(tmp_path)
