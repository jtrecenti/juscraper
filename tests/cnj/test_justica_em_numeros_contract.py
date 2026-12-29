"""Contrato offline de ``listar_justica_em_numeros`` e ``listar_indicadores``."""
import io
import math
import os
import zipfile
from datetime import date

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.cnj.justica_em_numeros import PAGINA_URL, BaseForaDoCacheError
from juscraper.common.caminhos import pasta_de_cache
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import (
    assert_unknown_kwarg_raises,
    linhas_com_none,
    load_sample,
    load_sample_bytes,
    trocar_a_primeira,
    urls_enviadas,
    valores_das_linhas,
)

pytestmark = pytest.mark.usefixtures("pausas")

ZIP_URL = "https://www.cnj.jus.br/wp-content/uploads/2026/09/17-set-2026.zip"
_PASTA = "listar_justica_em_numeros"


def _pagina() -> str:
    return load_sample("cnj", f"{_PASTA}/pagina.html")


def _servir(pagina: str | None = None, url: str = ZIP_URL, corpo: bytes | None = None) -> None:
    responses.get(PAGINA_URL, body=pagina or _pagina())
    responses.get(url, body=corpo or load_sample_bytes("cnj", f"{_PASTA}/base.zip"))


@pytest.fixture
def cnj(tmp_path):
    return jus.scraper("cnj", cache_path=tmp_path)


@pytest.fixture
def servido():
    with responses.mock:
        _servir()
        yield


@pytest.mark.usefixtures("servido")
def test_filtra_por_ano_ramo_e_indicador(cnj):
    tabela = cnj.listar_justica_em_numeros(ano=2025, ramo="estadual", indicadores=["MAG", "ch"])

    assert linhas_com_none(tabela) == [
        {
            "ano": 2025, "ramo": "Estadual", "tribunal": sigla, "nome_tribunal": nome, "mag": mag, "ch": ch,
            "data_versao": date(2026, 6, 23), "arquivo_versao": "2026-09-17-set-2026.zip",
        }
        for sigla, nome, mag, ch in (
            ("TJAC", "TJ - Acre", 86, 8480.36798994089), ("TJSP", "TJ - São Paulo", 2879, 10989.889479363),
        )
    ]


@pytest.mark.usefixtures("servido")
def test_os_totais_do_ramo_so_vem_se_pedidos(cnj):
    """A soma da coluna sem eles é a do Estado; com eles, contaria cada tribunal duas vezes."""
    def siglas(**filtros):
        return cnj.listar_justica_em_numeros(ano=[2019], indicadores="mag", **filtros)["tribunal"].tolist()

    assert siglas() == ["TJAC", "TJSP", "AudM", "STM", "TRT2"]
    assert siglas(totais=True) == ["TJAC", "TJSP", "TJ", "AudM", "JMU", "STM", "TRT2", "TRT"]
    assert siglas(tribunal=["tj", "TJSP"]) == ["TJSP", "TJ"]


@pytest.mark.usefixtures("servido")
def test_le_os_numeros_e_os_vazios(cnj):
    """Vírgula decimal, notação científica, ``nd`` e a divisão por zero, que continua infinita."""
    tabela = cnj.listar_justica_em_numeros(ano=range(2025, 2026), ramo="Estadual", totais=True)

    total = tabela.set_index("tribunal").loc["TJ"]
    assert total["pib"] == 1.2738566e13
    assert total["dpj"] == 106136060884.25
    assert total["kstm"] == math.inf
    assert tabela["kstm"].isna().tolist() == [True, True, False]


@pytest.mark.usefixtures("servido")
def test_o_ramo_com_duas_grafias_sai_com_uma(cnj):
    tabela = cnj.listar_justica_em_numeros(ano=2025, ramo="Militar da União", totais=True, indicadores="mag")

    assert set(tabela["ramo"]) == {"Militar da União"}
    assert valores_das_linhas(tabela, ["tribunal", "mag"]) == [
        ["STM", None], [None, None], ["AudM", 29], ["JMU", 45],
    ]


@pytest.mark.usefixtures("servido")
def test_indicadores_com_a_sigla_que_sai_na_tabela(cnj):
    indicadores = cnj.listar_indicadores()

    assert indicadores.set_index("indicador")["descricao"]["kstm"] == (
        "KSTM – Carga de Trabalho Total dos Magistrados no STM"
    )
    colunas = cnj.listar_justica_em_numeros().columns
    assert set(indicadores["indicador"]) == set(colunas) - {"data_versao", "arquivo_versao"}


@pytest.mark.usefixtures("servido")
def test_uma_leitura_da_pagina_por_raspador_e_um_download_por_versao(cnj, tmp_path):
    cnj.listar_justica_em_numeros()
    cnj.listar_indicadores()
    assert urls_enviadas() == [PAGINA_URL, ZIP_URL]

    jus.scraper("cnj", cache_path=tmp_path).listar_justica_em_numeros()
    assert urls_enviadas() == [PAGINA_URL, ZIP_URL, PAGINA_URL]


@responses.activate
def test_a_pagina_com_outro_arquivo_baixa_a_versao_nova(cnj, tmp_path):
    """A versão anterior fica na pasta, e ``atualizar=False`` lê a última usada."""
    antigo = tmp_path / "justica_em_numeros" / "2026-06-23-jun-2026.zip"
    antigo.parent.mkdir()
    antigo.write_bytes(load_sample_bytes("cnj", f"{_PASTA}/base.zip"))
    os.utime(antigo, (0, 0))
    assert set(cnj.listar_indicadores(atualizar=False)["arquivo_versao"]) == {antigo.name}

    _servir()
    assert set(cnj.listar_indicadores()["arquivo_versao"]) == {"2026-09-17-set-2026.zip"}
    assert set(cnj.listar_indicadores(atualizar=False)["arquivo_versao"]) == {"2026-09-17-set-2026.zip"}
    assert antigo.is_file()


@responses.activate
def test_sem_atualizar_nao_pede_nada(cnj):
    with pytest.raises(BaseForaDoCacheError, match="Chame sem atualizar=False"):
        cnj.listar_justica_em_numeros(atualizar=False)
    assert urls_enviadas() == []


@pytest.mark.usefixtures("servido")
@pytest.mark.parametrize(
    ("filtro", "mensagem"),
    [
        ({"ano": [2008, 2025]}, "ano '2008' não está .*2 opções"),
        ({"ramo": "Militar"}, "ramo 'Militar' não está"),
        ({"tribunal": "TJXX"}, "tribunal 'TJXX' não está"),
        ({"indicadores": ["mag", "magg"]}, r"'magg' não está .*listar_indicadores\(\)"),
    ],
)
def test_o_que_nao_esta_na_base_e_erro(cnj, filtro, mensagem):
    with pytest.raises(ValueError, match=mensagem):
        cnj.listar_justica_em_numeros(**filtro)


@responses.activate
@pytest.mark.parametrize("filtro", [{"ano": "x"}, {"ano": [2025, None]}, {"ano": True}, {"totais": "talvez"}])
def test_filtro_invalido_nao_pede_nada(cnj, filtro):
    with pytest.raises(ValidationError):
        cnj.listar_justica_em_numeros(**filtro)
    assert urls_enviadas() == []


def test_parametro_desconhecido(cnj):
    assert_unknown_kwarg_raises(cnj.listar_justica_em_numeros, "tribunais")


@responses.activate
def test_a_pagina_sem_o_link_do_zip_e_erro(cnj):
    _servir(pagina='<html><body><a href="/base-de-dados/">Base de dados para download</a></body></html>')
    with pytest.raises(PaginaInesperadaError, match="não tem o link do ZIP"):
        cnj.listar_justica_em_numeros()


def _zip_com(**arquivos: str) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as arquivo:
        for nome, texto in arquivos.items():
            arquivo.writestr(f"{nome}.csv", texto)
    return saida.getvalue()


@responses.activate
@pytest.mark.parametrize(
    ("corpo", "mensagem"),
    [(b"<html>manutencao</html>", "não é um ZIP"), (_zip_com(outra="a;b"), r"mudou, e traz \['outra.csv'\]")],
    ids=["pagina-html", "outro-zip"],
)
def test_o_arquivo_que_nao_e_a_base_nao_e_gravado(cnj, tmp_path, corpo, mensagem):
    _servir(corpo=corpo)
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        cnj.listar_justica_em_numeros()
    assert not list(tmp_path.rglob("*.zip"))


@responses.activate
def test_a_base_sem_as_colunas_da_linha_e_erro(cnj):
    _servir(corpo=_zip_com(**{"JN_01-set-2027": "ano;sigla\n2026;TJSP", "Variaveis": "sigla;dsc_sigla\nano;Ano"}))
    with pytest.raises(PaginaInesperadaError, match=r"não traz \['nome_tribunal', 'ramo', 'seq_orgao'\]"):
        cnj.listar_justica_em_numeros()
    assert set(cnj.listar_indicadores()["data_versao"]) == {date(2027, 9, 1)}


@responses.activate
@pytest.mark.parametrize(
    ("nome", "esperada"),
    [("JN_01-Sep-2027", date(2027, 9, 1)), ("JN_1-Março-2027", date(2027, 3, 1)), ("JN_01-xyz-2027", None)],
)
def test_a_data_da_versao_no_nome_da_base(cnj, nome, esperada):
    """O mês em português ou em inglês; o que não se lê deixa a data vazia."""
    _servir(corpo=_zip_com(**{nome: "ano", "Variaveis": "sigla;dsc_sigla\nano;Ano"}))
    assert linhas_com_none(cnj.listar_indicadores())[0]["data_versao"] == esperada


@responses.activate
def test_o_endereco_relativo_com_espaco_e_o_texto_quebrado_tambem_servem(cnj):
    caminho = "/wp-content/uploads/2027/03/10%20mar%C3%A7o.zip"
    pagina = trocar_a_primeira(_pagina(), f"{ZIP_URL}\">Base de dados", f"{caminho}\">Base&nbsp;de\n dados")
    _servir(pagina=pagina, url=f"https://www.cnj.jus.br{caminho}")
    assert set(cnj.listar_indicadores()["arquivo_versao"]) == {"2027-03-10-mar-o.zip"}


@pytest.mark.usefixtures("servido")
def test_a_copia_apagada_e_baixada_de_novo_no_mesmo_raspador(cnj, tmp_path):
    cnj.listar_indicadores()
    for arquivo in tmp_path.rglob("*.zip"):
        arquivo.unlink()
    assert len(cnj.listar_indicadores()) == 12
    assert urls_enviadas() == [PAGINA_URL, ZIP_URL, ZIP_URL]


def test_a_pasta_padrao_segue_o_xdg(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert jus.scraper("cnj").cache_path == tmp_path / "juscraper" / "cnj"
    monkeypatch.delenv("XDG_CACHE_HOME")
    assert pasta_de_cache("cnj").parts[-3:] == (".cache", "juscraper", "cnj")
