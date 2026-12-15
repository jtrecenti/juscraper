"""Contrato da ``retomada=`` no ``listar_decisoes`` do STF: a pasta do motor comum, uma parte por janela de datas.

As garantias da coleta integral do STF valem com a pasta: contagem exata antes
e depois de cada janela, ordem por id, residual sem data como janela própria,
IDs duplicados entre janelas recusados. A retomada não pede de novo o que está
gravado; a janela incompleta cuja contagem mudou entre as sessões recomeça,
com ``UserWarning``, e as páginas da tentativa anterior saem do resultado. A
pasta antiga (``version`` 1) fica em ``test_pasta_antiga_contract.py``.
"""

import json

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.utils.pagination import retomada as retomada_mod
from tests.stf._collection_helpers import Source, data_payloads, make_rows


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="secret-test-token", sleep_time=0)


def indice(pasta):
    return [json.loads(linha) for linha in (pasta / "indice.jsonl").read_text(encoding="utf-8").splitlines()]


def parar_em(condicao, mensagem="stop"):
    """Falha o pedido que satisfaz ``condicao``: a coleta para ali."""
    def before(body):
        if condicao(body):
            raise RuntimeError(mensagem)
    return before


@responses.activate
def test_interrupcao_e_retomada_sem_repetir_paginas(stf, tmp_path):
    """A falha na página 2 guarda a 1; a retomada pede só a contagem e o que falta; igual à coleta sem retomada."""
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
    assert len(source.payloads) == 4  # a contagem antes e depois da janela
    assert b"secret-test-token" not in b"".join(p.read_bytes() for p in tmp_path.rglob("*") if p.is_file())

    source.payloads.clear()
    pd.testing.assert_frame_equal(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path), sem_retomada)
    assert not source.payloads  # a coleta concluída volta da pasta sem requisição


@responses.activate
def test_queda_entre_a_tabela_e_o_indice_pede_a_pagina_de_novo(stf, tmp_path):
    source = Source(make_rows(3)).install()
    source.before = parar_em(lambda body: body["from"] == 2)
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)
    # A queda entre os dois passos: a tabela da página 1 fica na pasta, e a linha dela no índice, não.
    arquivo_do_indice = tmp_path / "indice.jsonl"
    linhas = arquivo_do_indice.read_text(encoding="utf-8").splitlines()
    assert json.loads(linhas[-1])["pagina"] == 1
    arquivo_do_indice.write_text("".join(f"{linha}\n" for linha in linhas[:-1]), encoding="utf-8")
    assert list(tmp_path.rglob("*.json.gz"))

    source.before = None
    source.payloads.clear()
    assert len(stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)) == 3
    assert [body["from"] for body in data_payloads(source)] == [0, 2]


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
    assert [body["from"] for body in data_payloads(source)] == [0, 2]
    assert {"janela": "", "descartar": True} in indice(tmp_path)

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
        {"base": "acordaos"},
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
def test_pasta_com_outros_arquivos_levanta_antes_de_requisitar(stf, tmp_path):
    source = Source(make_rows(1)).install()
    (tmp_path / "user-file").write_text("preserve", encoding="utf-8")
    with pytest.raises(PastaRecusadaError, match="não é de uma retomada: tem user-file"):
        stf.listar_decisoes(retomada=tmp_path)
    assert (tmp_path / "user-file").read_text(encoding="utf-8") == "preserve"
    assert not source.payloads


@responses.activate
def test_manifesto_corrompido_levanta_antes_de_requisitar(stf, tmp_path):
    source = Source(make_rows(3)).install()
    stf.listar_decisoes(retomada=tmp_path, tamanho_pagina=2)
    (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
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
    assert "" not in json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["concluidas"]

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

    source.before = parar_em(lambda body: body["size"] and "02011988" in json.dumps(body["query"]))
    with pytest.raises(ColetaParcialError):
        stf.listar_decisoes(retomada=tmp_path)
    concluidas = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))["concluidas"]
    assert concluidas == ["1988-01-01_1988-01-01"]

    source.before = None
    source.payloads.clear()
    df = stf.listar_decisoes(retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert all("01011988" not in json.dumps(body["query"]) for body in data_payloads(source))
    assert not any("collection_bounds" in body["aggs"] for body in source.payloads)
    filhas = [linha["listas"] for linha in indice(tmp_path) if "listas" in linha]
    assert filhas == [["1988-01-01_1988-01-02", "sem_data"], ["1988-01-01_1988-01-01", "1988-01-02_1988-01-02"]]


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
    assert list((tmp_path / "partes" / "sem_data").glob("*.json.gz"))


@responses.activate
def test_total_da_janela_partida_que_muda_entre_sessoes_avisa_e_segue(stf, tmp_path, monkeypatch):
    """O total de uma janela partida numa sessão anterior que muda na conferência final avisa (regra única)."""
    monkeypatch.setattr("juscraper.courts.stf._coleta.MAX_REGISTROS", 2)
    source = Source(make_rows(4)).install()
    source.before = parar_em(lambda body: body["size"] and "02011988" in json.dumps(body["query"]))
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
    monkeypatch.setattr(retomada_mod, "gravar_arquivo", lambda *_args: pytest.fail("gravação inesperada"))
    assert len(stf.listar_decisoes()) == 3
