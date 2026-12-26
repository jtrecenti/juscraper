"""O filtro de data do ``cjpg`` do eSAJ é o da disponibilização: ``data_julgamento_*`` é o nome antigo (#1469)."""
from __future__ import annotations

import contextlib
import inspect
import json
import sqlite3
import warnings
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.common.identidade import atualizar_busca_gravada, identidade_da_busca
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.eproc.raspador import fins_da_chamada
from juscraper.utils.pagination.pasta import BANCO
from tests._helpers import load_sample_bytes, params_enviados

TRIBUNAIS = ["tjsp", "tjms"]
MARCO: dict[str, Any] = {"inicio": "01/03/2024", "fim": "31/03/2024"}
NOVO: dict[str, Any] = {f"data_disponibilizacao_{ponta}": dia for ponta, dia in MARCO.items()}
ANTIGO: dict[str, Any] = {f"data_julgamento_{ponta}": dia for ponta, dia in MARCO.items()}


def _pesquisar(tribunal: str) -> None:
    responses.add(
        responses.GET, f"{jus.scraper(tribunal).BASE_URL}cjpg/pesquisar.do",
        body=load_sample_bytes(tribunal, "cjpg/single_page.html"), content_type="text/html; charset=utf-8",
    )


def _datas_enviadas() -> list[tuple[str, str]]:
    enviados = (params_enviados(chamada.request) for chamada in responses.calls)
    return [(str(pedido["dadosConsulta.dtInicio"]), str(pedido["dadosConsulta.dtFim"])) for pedido in enviados]


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
def test_cjpg_diz_que_a_data_e_a_da_disponibilizacao(tribunal):
    raspador = jus.scraper(tribunal)
    abertura = "\n\n".join((inspect.getdoc(raspador.cjpg) or "").split("\n\n")[:2])

    assert "data_disponibilizacao_*" in abertura
    for campo in NOVO:
        assert "disponibilização" in (raspador.INPUT_CJPG.model_fields[campo].description or "")


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate
def test_nome_antigo_faz_a_mesma_busca_com_aviso(tribunal, tmp_path):
    _pesquisar(tribunal)
    raspador = jus.scraper(tribunal, download_path=str(tmp_path))

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        novo = raspador.cjpg("dano moral", **NOVO)
    with pytest.warns(DeprecationWarning, match=r"use data_disponibilizacao_\*") as avisos:
        antigo = raspador.cjpg("dano moral", **ANTIGO)
    with pytest.warns(DeprecationWarning, match=r"use data_disponibilizacao_\*"):
        raspador.cjpg_download("dano moral", **ANTIGO)

    assert [a.filename for a in avisos if a.category is DeprecationWarning] == [__file__]
    pd.testing.assert_frame_equal(antigo, novo)
    assert _datas_enviadas() == [("01/03/2024", "31/03/2024")] * 3


@pytest.mark.parametrize("metodo", ["cjpg", "cjpg_download"])
@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate
def test_nome_antigo_com_o_novo_levanta_antes_do_pedido(tribunal, metodo):
    with pytest.raises(ValueError, match="nome antigo"):
        getattr(jus.scraper(tribunal), metodo)(
            "dano moral", data_julgamento_inicio="01/03/2024", data_disponibilizacao_fim="31/03/2024"
        )
    assert not responses.calls


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate
def test_varios_tribunais_levam_o_periodo_a_disponibilizacao_sem_aviso(tribunal):
    """``jus.cjpg`` aplica o período à data que cada portal filtra, e não usa o nome antigo do raspador."""
    _pesquisar(tribunal)

    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        df = jus.cjpg([tribunal], "dano moral", **ANTIGO)

    assert len(df) == 2
    assert _datas_enviadas() == [("01/03/2024", "31/03/2024")]


@responses.activate
def test_recusa_em_varios_tribunais_cita_o_filtro_que_a_chamada_recebeu():
    with pytest.raises(ValueError, match=r"'data_julgamento_inicio'.*posterior") as erro:
        jus.cjpg(["tjms"], "x", data_julgamento_inicio="02/01/2025", data_julgamento_fim="01/01/2025")
    assert "data_disponibilizacao" not in str(erro.value)
    assert not responses.calls


@pytest.mark.parametrize("datas", [{}, NOVO], ids=["sem-data", "com-data"])
@pytest.mark.parametrize("tribunal", TRIBUNAIS)
def test_pasta_gravada_com_o_nome_antigo_e_a_mesma_busca(tribunal, datas):
    schema = jus.scraper(tribunal).INPUT_CJPG
    atual = identidade_da_busca(schema(pesquisa="x", **datas), tribunal=tribunal.upper(), metodo="cjpg")
    # A 0.7.0 só gravava ``data_julgamento_*``, com o valor que ia ao eSAJ.
    antiga = {campo: valor for campo, valor in atual["busca"].items() if campo not in ANTIGO}
    antiga = {campo.replace("data_disponibilizacao", "data_julgamento"): valor for campo, valor in antiga.items()}
    gravada = {**atual, "busca": antiga}

    assert gravada != atual
    assert atualizar_busca_gravada(gravada) == atual
    assert atualizar_busca_gravada(atual) == atual


@responses.activate
@pytest.mark.parametrize("tribunal", TRIBUNAIS)
def test_retomada_antiga_sem_data_final_continua_ate_o_dia_da_primeira_sessao(tribunal, tmp_path):
    """O fim que a primeira sessão preencheu está na pasta com o nome antigo; sem ele, valeria o dia de hoje."""
    _pesquisar(tribunal)
    raspador = jus.scraper(tribunal, download_path=str(tmp_path / "html"))
    busca: dict[str, Any] = {"pesquisa": "x", "paginas": 1, "retomada": tmp_path / "coleta"}
    raspador.cjpg(**busca, **NOVO)
    with contextlib.closing(sqlite3.connect(tmp_path / "coleta" / BANCO)) as con, con:
        (texto,) = con.execute("SELECT valor FROM meta WHERE chave = 'identidade'").fetchone()
        identidade = json.loads(texto)
        campos = {campo: valor for campo, valor in identidade["busca"].items() if campo not in ANTIGO}
        identidade["busca"] = {c.replace("disponibilizacao", "julgamento"): v for c, v in campos.items()}
        con.execute("UPDATE meta SET valor = ? WHERE chave = 'identidade'", (json.dumps(identidade),))
        con.execute(
            "UPDATE meta SET valor = ? WHERE chave = 'fins_abertos'",
            (json.dumps({"data_julgamento_fim": "31/03/2024"}),),
        )

    with pytest.warns(UserWarning, match=r"'data_disponibilizacao_fim' não foi informada -- assumindo '31/03/2024'"):
        df = raspador.cjpg(**busca, data_disponibilizacao_inicio="01/03/2024")

    assert len(df) == 2
    assert len(responses.calls) == 1  # a pasta já tinha tudo


# ---------- TJSP: cada fonte com a sua data --------------------------------------


@pytest.fixture
def entradas(mocker, tmp_path) -> dict[str, Any]:
    """As entradas que o eSAJ e o eproc recebem na busca do TJSP."""
    recebidas: dict[str, Any] = {}
    tabela = pd.DataFrame({"cd_documento": ["0"]})
    mocker.patch.object(
        TJSPScraper, "_cjpg_baixar", side_effect=lambda inp, *_a, **_k: recebidas.update(esaj=inp) or str(tmp_path),
    )
    mocker.patch.object(TJSPScraper, "_cjpg_parse", return_value=tabela)
    mocker.patch.object(
        TJSPScraper, "_buscar_no_eproc", side_effect=lambda _e, inp: recebidas.update(eproc=inp) or tabela,
    )
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")
    return recebidas


def test_ambos_leva_cada_data_a_sua_fonte(entradas):
    jus.scraper("tjsp").cjpg(
        "x", fonte="ambos",
        data_disponibilizacao_inicio="02/12/2026", data_disponibilizacao_fim="03/12/2026",
        data_julgamento_inicio="01/12/2026", data_julgamento_fim="01/12/2026",
    )

    esaj, eproc = entradas["esaj"], entradas["eproc"]
    assert (esaj.data_disponibilizacao_inicio, esaj.data_disponibilizacao_fim) == ("02/12/2026", "03/12/2026")
    assert (esaj.data_julgamento_inicio, esaj.data_julgamento_fim) == (None, None)
    assert (eproc.data_julgamento_inicio, eproc.data_julgamento_fim) == ("01/12/2026", "01/12/2026")


def test_ambos_so_com_o_nome_antigo_vale_para_as_duas_fontes_com_aviso(entradas):
    with pytest.warns(DeprecationWarning, match=r"passe também data_disponibilizacao_\*"):
        jus.scraper("tjsp").cjpg("x", fonte="ambos", **ANTIGO)

    assert entradas["esaj"].data_disponibilizacao_inicio == "01/03/2024"
    assert entradas["eproc"].data_julgamento_inicio == "01/03/2024"


def test_eproc_filtra_o_julgamento_sem_aviso(entradas):
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        jus.scraper("tjsp").cjpg("x", fonte="eproc", **ANTIGO)

    assert entradas["eproc"].data_julgamento_fim == "31/03/2024"


@pytest.mark.parametrize(
    ("fonte", "mensagem"),
    [("eproc", "o eproc não filtra pela disponibilização"), ("ambos", "cada uma com a sua data")],
)
@responses.activate
def test_so_a_disponibilizacao_e_recusada_na_busca_que_vai_ao_eproc(fonte, mensagem):
    for pesquisa in ("x", ""):
        with pytest.raises(ValueError, match=mensagem):
            jus.scraper("tjsp").cjpg(pesquisa, fonte=fonte, **NOVO)
    assert not responses.calls


@pytest.mark.parametrize("subpasta", ["esaj", "eproc"])
def test_fim_aberto_da_pasta_antiga_vale_para_as_duas_fontes(subpasta, tmp_path):
    pasta = tmp_path / subpasta
    pasta.mkdir()
    metodo = "cjpg" if subpasta == "esaj" else "cjpg_eproc"
    identidade: dict[str, Any] = {"tribunal": "TJSP", "metodo": metodo, "busca": {}}
    with contextlib.closing(sqlite3.connect(pasta / BANCO)) as con, con:
        con.execute("CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT)")
        con.executemany("INSERT INTO meta VALUES (?, ?)", [
            ("identidade", json.dumps(identidade)),
            ("fins_abertos", json.dumps({"data_julgamento_fim": "01/12/2026"})),
        ])

    assert fins_da_chamada(tmp_path) == {
        "data_disponibilizacao_fim": "01/12/2026", "data_julgamento_fim": "01/12/2026",
    }
