"""Contrato da ``retomada=`` no ``listar_decisoes`` do STF: a pasta do motor comum, uma parte por janela de datas.

As garantias da coleta integral do STF valem com a pasta: contagem exata antes
e depois de cada janela, ordem por id, residual sem data como janela própria,
IDs duplicados entre janelas recusados. A retomada não pede de novo o que está
gravado; a janela incompleta cuja contagem mudou entre as sessões recomeça,
com ``UserWarning``, e as páginas da tentativa anterior saem do resultado.
"""

import contextlib
import json
import sqlite3

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, NavegadorIndisponivelError, PastaRecusadaError
from juscraper.utils.pagination import retomada as retomada_mod
from juscraper.utils.pagination.pasta import BANCO
from tests.stf._collection_helpers import Source, data_payloads, make_rows


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="secret-test-token", sleep_time=0)


def _concluidas(pasta) -> list[str]:
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con:
        sql = "SELECT chave FROM partes WHERE concluida = 1 ORDER BY ordem_aparicao"
        return [linha[0] for linha in con.execute(sql)]


def _filhas(pasta) -> list[list[str]]:
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con:
        return [
            json.loads(linha[0])
            for linha in con.execute("SELECT filhas FROM partes WHERE filhas IS NOT NULL ORDER BY ordem_aparicao")
        ]


def parar_em(condicao, mensagem="stop"):
    """Falha o pedido que satisfaz ``condicao``: a coleta para ali."""
    def before(body):
        if condicao(body):
            raise RuntimeError(mensagem)
    return before


@responses.activate
def test_interrupcao_e_retomada_sem_repetir_paginas(stf, tmp_path):
    """A falha na página 2 guarda a 1; a retomada pede só o que falta; igual à coleta sem retomada."""
    source = Source(make_rows(6)).install()
    sem_retomada = stf.listar_decisoes(tamanho_pagina=2)

    source.before = parar_em(lambda body: body["from"] == 2, "interrupt")
    with pytest.raises(ColetaParcialError, match="mesma retomada=") as erro:
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    assert isinstance(erro.value.__cause__, RuntimeError)
    assert erro.value.resultado.id.tolist() == ["doc-0", "doc-1"]

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert [body["from"] for body in data_payloads(source)] == [2, 4]
    assert all(body["sort"] == [{"id": "asc"}] for body in data_payloads(source))
    assert source.payloads == data_payloads(source)  # o total vem das páginas, sem pedido só de contagem
    assert b"secret-test-token" not in b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())

    source.payloads.clear()
    pd.testing.assert_frame_equal(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path), sem_retomada)
    assert not source.payloads  # a coleta concluída volta da pasta sem requisição


@responses.activate
def test_contagem_que_muda_recomeca_a_janela_na_retomada_com_aviso(stf, tmp_path):
    """Na sessão, a contagem que muda levanta; na seguinte, a janela recomeça, sem as páginas da tentativa anterior."""
    source = Source(make_rows(4)).install()
    antigo = source.rows[0]["id"]

    def mudar(body):
        if body["from"] == 2 and body["size"]:
            source.rows[0] = dict(source.rows[0], id="substituto")
            source.rows.pop()

    source.before = mudar
    with pytest.raises(ColetaParcialError) as erro:
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    assert isinstance(erro.value.__cause__, ValueError)
    assert "Contagem STF mudou durante a janela" in str(erro.value.__cause__)

    source.before = None
    source.payloads.clear()
    with pytest.warns(UserWarning, match=r"total da busca mudou de 4 para 3.*1 páginas dela.*saem do resultado"):
        df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    assert df.id.tolist() == [row["id"] for row in source.rows]
    assert antigo not in set(df.id)
    assert [body["from"] for body in data_payloads(source)] == [2, 0]  # a que faltava abre a janela, uma vez só

    source.payloads.clear()
    pd.testing.assert_frame_equal(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path), df)
    assert not source.payloads


@responses.activate
def test_mesmo_total_continua_de_onde_parou_sem_garantir_snapshot(stf, tmp_path):
    """Com a contagem igual, a janela continua: a troca que conserva o total passa (sem snapshot, como documentado)."""
    source = Source(make_rows(4)).install()
    source.before = parar_em(lambda body: body["from"] == 2)
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    antigo = source.rows[0]["id"]
    source.rows[0] = dict(source.rows[0], id="substituto")

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    assert [body["from"] for body in data_payloads(source)] == [2]
    assert antigo in set(df.id)
    assert "substituto" not in set(df.id)


@responses.activate
def test_paginas_gravadas_que_nao_fecham_com_as_de_agora_recomecam_a_janela_uma_vez(stf, tmp_path):
    """Mesmo total, mas um documento passou de página: a janela recomeça na mesma sessão, em vez de parar sempre ali."""
    source = Source(make_rows(6)).install()
    source.before = parar_em(lambda body: body["from"] == 2)
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    # Sai o último e entra um no começo: o total fica, e a página 2 de agora repete um ID da página 1 gravada.
    source.rows = [dict(source.rows[0], id="doc-novo"), *source.rows[:-1]]

    source.before = None
    source.payloads.clear()
    with pytest.warns(UserWarning, match=r"gravadas na sessão anterior.*não fecham.*1 páginas dela saem"):
        df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    assert df.id.tolist() == [row["id"] for row in source.rows]
    assert [body["from"] for body in data_payloads(source)] == [2, 0, 2, 4]
    source.payloads.clear()
    pd.testing.assert_frame_equal(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path), df)
    assert not source.payloads


@responses.activate
def test_sem_o_chromium_no_meio_da_busca_a_retomada_entrega_o_que_ja_veio(stf, tmp_path):
    """O WAF pode desafiar só na página 2: a 1 vem no erro, que diz o comando."""
    source = Source(make_rows(4)).install()

    def before(body):
        if body["from"] == 2:
            raise NavegadorIndisponivelError("rode `playwright install chromium`", tribunal="STF")

    source.before = before
    with pytest.raises(ColetaParcialError, match="playwright install chromium") as erro:
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    assert len(erro.value.resultado) == 2


@responses.activate
def test_resultado_parcial_traz_as_datas_como_o_inteiro(stf, tmp_path):
    source = Source(make_rows(4)).install()
    inteiro = stf.listar_decisoes(tamanho_pagina=2)
    source.before = parar_em(lambda body: body["from"] == 2)
    with pytest.raises(ColetaParcialError) as erro:
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    parcial = erro.value.resultado
    for coluna in ("data_julgamento", "data_publicacao"):
        assert parcial[coluna].tolist() == inteiro[coluna].iloc[:2].tolist()


@pytest.mark.parametrize(
    "change",
    [
        {"pesquisa": "different"},
        {"base": "decisoes"},
        {"tamanho_pagina": 1},
        {"paginas": [1]},
        {"classe": "Rcl"},
        {"buscar_em": "inteiro_teor"},
        {"data_julgamento_fim": "2020-01-01"},
    ],
)
@responses.activate
def test_outra_busca_levanta_antes_de_requisitar(stf, tmp_path, change):
    source = Source(make_rows(2)).install()
    stf.listar_decisoes(retomada=tmp_path)
    source.payloads.clear()
    with pytest.raises(PastaRecusadaError, match="guarda outra busca"):
        stf.listar_decisoes(retomada=tmp_path, **change)
    assert not source.payloads


@responses.activate
def test_pasta_do_padrao_antigo_e_recusada_dizendo_a_base_e_continua_com_ela(stf, tmp_path):
    """O padrão era ``base="decisoes"`` até a 0.7.0: a chamada sem ``base`` não junta acórdãos às monocráticas."""
    source = Source(make_rows(2, base="decisoes")).install()
    monocraticas = stf.listar_decisoes("x", base="decisoes", retomada=tmp_path)
    source.payloads.clear()

    with pytest.raises(PastaRecusadaError, match=r"base \('decisoes' na pasta, 'acordaos' agora\)"):
        stf.listar_decisoes("x", retomada=tmp_path)

    # O termo e a data entram na identidade traduzidos: a mensagem os nomeia sem o valor, que não serve na chamada.
    with pytest.raises(PastaRecusadaError, match=r"diferem: data_julgamento_fim, pesquisa\)"):
        stf.listar_decisoes("x ou y", base="decisoes", data_julgamento_fim="2020-01-01", retomada=tmp_path)

    pd.testing.assert_frame_equal(stf.listar_decisoes("x", base="decisoes", retomada=tmp_path), monocraticas)
    assert not source.payloads


@responses.activate
def test_a_mesma_busca_escrita_de_outro_jeito_retoma_a_pasta(stf, tmp_path):
    """Os operadores do portal e a ordem e repetição das classes não mudam a busca; um espaço a mais muda."""
    source = Source(make_rows(2)).install()
    stf.listar_decisoes("x ou y$", classe="Rcl", data_julgamento_fim="31/12/2020", retomada=tmp_path)
    source.payloads.clear()
    stf.listar_decisoes("x OR y*", classe=["Rcl", "Rcl"], data_julgamento_fim="2020-12-31", retomada=tmp_path)
    assert not source.payloads
    with pytest.raises(PastaRecusadaError, match="guarda outra busca"):
        stf.listar_decisoes("x  OR y*", classe="Rcl", data_julgamento_fim="2020-12-31", retomada=tmp_path)


@responses.activate
def test_banco_corrompido_levanta_antes_de_requisitar(stf, tmp_path):
    source = Source(make_rows(3)).install()
    stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=2)
    (tmp_path / BANCO).write_bytes(b"corrompido")
    source.payloads.clear()
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=2)
    assert not source.payloads


@responses.activate
def test_ids_duplicados_entre_janelas_levantam_e_a_retomada_recusa_a_pasta(stf, tmp_path, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 4)
    monkeypatch.setattr("juscraper.courts.stf.download.MAX_REGISTROS", 4)
    rows = make_rows(6)
    rows[1]["id"] = rows[0]["id"]
    source = Source(rows).install()
    with pytest.raises(ColetaParcialError) as erro:
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    assert "duplicados entre janelas" in str(erro.value.__cause__)
    assert "" not in _concluidas(tmp_path)

    source.payloads.clear()
    with pytest.raises(PastaRecusadaError, match="duplicados entre janelas"):
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    assert not source.payloads


@responses.activate
def test_janela_concluida_e_filhas_gravadas_nao_sao_pedidas_de_novo(stf, tmp_path, monkeypatch):
    """A retomada refaz a árvore gravada, sem a agregação de limites, e não pede a janela concluída."""
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4)).install()
    sem_retomada = stf.listar_decisoes()

    source.before = parar_em(lambda body: '"from": "02011988"' in json.dumps(body["query"]))
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(retomada=tmp_path)
    assert _concluidas(tmp_path) == ["1988-01-01_1988-01-01"]

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert all('"lte": "01011988"' not in json.dumps(body["query"]) for body in data_payloads(source))
    assert not any("collection_bounds" in body["aggs"] for body in source.payloads)
    assert _filhas(tmp_path) == [
        ["1988-01-01_1988-01-02", "sem_data"],
        ["1988-01-01_1988-01-01", "1988-01-02_1988-01-02"],
    ]


@responses.activate
def test_residual_sem_data_e_janela_propria_na_pasta(stf, tmp_path, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    rows = make_rows(5, start="1988-01-01", days=3)
    rows[-1]["julgamento_data"] = None
    source = Source(rows).install()
    sem_retomada = stf.listar_decisoes()

    def sem_data(body):
        return body["size"] and body["query"]["function_score"]["query"]["bool"].get("must_not")

    source.before = parar_em(sem_data)
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(retomada=tmp_path)

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert [bool(sem_data(body)) for body in data_payloads(source)] == [True]
    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as con:
        assert con.execute("SELECT COUNT(*) FROM unidades WHERE parte = 'sem_data'").fetchone()[0] > 0


@responses.activate
def test_total_da_janela_partida_que_muda_entre_sessoes_avisa_e_segue(stf, tmp_path, monkeypatch):
    """O total de uma janela partida numa sessão anterior que muda na conferência final avisa (regra única)."""
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4)).install()
    source.before = parar_em(lambda body: '"from": "02011988"' in json.dumps(body["query"]))
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(retomada=tmp_path)
    # Entra um documento na janela já concluída: a conferência de agora não fecha com a da sessão que partiu.
    source.rows.append(dict(make_rows(1)[0], id="novo"))

    source.before = None
    with pytest.warns(UserWarning, match="desde a sessão que a partiu"):
        df = stf.listar_decisoes(retomada=tmp_path)
    assert "novo" not in set(df.id)
    assert len(df) == 4


@responses.activate
def test_paginas_explicitas_retomam_na_ordem_pedida(stf, tmp_path):
    source = Source(make_rows(6)).install()
    sem_retomada = stf.listar_decisoes(paginas=[3, 1], tamanho_pagina=2)
    source.before = parar_em(lambda body: body["size"] and body["from"] == 0)
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(paginas=[3, 1], tamanho_pagina=2, retomada=tmp_path)

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(paginas=[3, 1], tamanho_pagina=2, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert [body["from"] for body in data_payloads(source)] == [0]


@responses.activate
def test_sem_retomada_nao_grava(stf, monkeypatch):
    Source(make_rows(3)).install()
    monkeypatch.setattr(retomada_mod, "abrir_pasta", lambda *_args, **_kwargs: pytest.fail("gravação inesperada"))
    assert len(stf.listar_decisoes()) == 3
