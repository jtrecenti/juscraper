"""Contrato da ``retomada`` no ``listar_processos`` do DataJud: a unidade ``cursor`` (#9).

Cada busca ao ``_search`` vai para a pasta, na parte do alias, com o estado do
cursor depois dela (``search_after``, processos percorridos); a sessão
seguinte continua desse estado, sem pedir o que está gravado, e o alias
concluído não é pedido de novo. O índice de mentira responde pelo
``search_after`` do corpo, como o do ``test_fallback_504_paginas.py``.
"""
from __future__ import annotations

import json
from typing import Any

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.core.download import temporario
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError, causa_original
from juscraper.utils.pagination.retomada import MANIFESTO

TAMANHO = 400
TOTAL = 2000
CNJ_TJSP = "1000413-22.2017.8.26.0415"
CNJ_TJMG = "1000413-22.2017.8.13.0415"


class _Indice:
    """O ``_search`` de mentira de um alias, com ``total`` processos ordenados pelo número.

    ``cair_em`` derruba a conexão na busca que parte desse ``search_after``;
    ``chamadas_com_504``, contadas a partir de 1, respondem 504 (o fallback de
    ``size``). ``buscas`` guarda o ``(search_after, size)`` de cada pedido.
    """

    def __init__(
        self, *, total: int = TOTAL, cair_em: int | None = None, chamadas_com_504: frozenset[int] = frozenset()
    ) -> None:
        self.total, self.cair_em, self.chamadas_com_504 = total, cair_em, chamadas_com_504
        self.buscas: list[tuple[int, int]] = []

    def __call__(self, request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        corpo = json.loads(request.body or "{}")
        inicio = corpo.get("search_after", [0])[0]
        self.buscas.append((inicio, corpo["size"]))
        if len(self.buscas) in self.chamadas_com_504:
            return 504, {}, ""
        if inicio == self.cair_em:
            raise requests.ConnectionError(f"queda depois do processo {inicio}")
        fim = min(inicio + corpo["size"], self.total)
        hits = [
            {"_id": f"id-{n:04d}", "_source": {"numeroProcesso": f"{n:04d}"}, "sort": [n]}
            for n in range(inicio + 1, fim + 1)
        ]
        return 200, {}, json.dumps({"hits": {"total": {"value": self.total, "relation": "eq"}, "hits": hits}})


def _listar(indices: dict[str, _Indice], **kwargs: Any) -> pd.DataFrame:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        for alias, indice in indices.items():
            mock.add_callback(responses.POST, f"{DatajudScraper.BASE_API_URL}/{alias}/_search", callback=indice)
        scraper = jus.scraper("datajud", verbose=0, sleep_time=0.0)
        return scraper.listar_processos(tamanho_pagina=TAMANHO, **kwargs)


def _numeros(primeiro: int, ultimo: int) -> list[str]:
    return [f"{n:04d}" for n in range(primeiro, ultimo + 1)]


@pytest.fixture(autouse=True)
def sem_espera(mocker):
    mocker.patch("juscraper.core.http.time.sleep")


def test_interrompida_retoma_do_cursor_sem_repetir_e_da_o_mesmo_resultado(tmp_path):
    sem_retomada = _listar({"api_publica_tjsp": _Indice()}, tribunal="TJSP")

    with pytest.raises(ColetaParcialError) as erro:
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", retomada=tmp_path)
    assert erro.value.resultado["numeroProcesso"].tolist() == _numeros(1, 800)
    assert "2 buscas" in str(erro.value)

    indice = _Indice()
    df = _listar({"api_publica_tjsp": indice}, tribunal="TJSP", retomada=tmp_path)

    assert indice.buscas == [(800, TAMANHO), (1200, TAMANHO), (1600, TAMANHO), (2000, TAMANHO)]
    pd.testing.assert_frame_equal(df, sem_retomada)


@pytest.mark.parametrize("com_retomada", [False, True], ids=["sem-retomada", "com-retomada"])
def test_coleta_parcial_do_alias_entra_na_cadeia(tmp_path, com_retomada):
    """O ``ColetaParcialError`` do alias é o ``__cause__`` do da coleta, e o dele, a queda da conexão.

    Antes, o de fora apontava direto para a queda, e o do alias sumia da
    cadeia. Com a pasta, a mensagem continua citando a queda, e não o erro
    do alias.
    """
    retomada = {"retomada": tmp_path} if com_retomada else {}
    with pytest.raises(ColetaParcialError) as erro:
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", **retomada)

    do_alias = erro.value.__cause__
    assert isinstance(do_alias, ColetaParcialError)
    assert isinstance(do_alias.__cause__, requests.ConnectionError)
    assert causa_original(erro.value) is do_alias.__cause__ is erro.value.falhas[0][2]
    if com_retomada:
        assert "a coleta parou (ConnectionError('queda depois do processo 800'))" in str(erro.value)


def test_size_reduzido_pelo_504_nao_passa_para_a_sessao_seguinte(tmp_path):
    """A sessão que sofreu o 504 busca em pedaços; a seguinte volta a ``tamanho_pagina`` na fronteira da página."""
    with pytest.warns(UserWarning, match="504/timeout"), pytest.raises(ColetaParcialError) as erro:
        _listar(
            {"api_publica_tjsp": _Indice(cair_em=600, chamadas_com_504=frozenset({2}))},
            tribunal="TJSP", retomada=tmp_path,
        )
    assert erro.value.resultado["numeroProcesso"].tolist() == _numeros(1, 600)

    indice = _Indice()
    df = _listar({"api_publica_tjsp": indice}, tribunal="TJSP", retomada=tmp_path)

    assert indice.buscas == [(600, 200), (800, TAMANHO), (1200, TAMANHO), (1600, TAMANHO), (2000, TAMANHO)]
    assert df["numeroProcesso"].tolist() == _numeros(1, TOTAL)


def test_alias_concluido_nao_e_pedido_de_novo(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _listar(
            {"api_publica_tjsp": _Indice(), "api_publica_tjmg": _Indice(cair_em=400)},
            numero_processo=[CNJ_TJSP, CNJ_TJMG], retomada=tmp_path,
        )
    assert len(erro.value.resultado) == TOTAL + 400
    assert "api_publica_tjmg" in str(erro.value)

    tjsp, tjmg = _Indice(), _Indice()
    df = _listar({"api_publica_tjsp": tjsp, "api_publica_tjmg": tjmg}, numero_processo=[CNJ_TJSP, CNJ_TJMG],
                 retomada=tmp_path)

    assert tjsp.buscas == []
    assert tjmg.buscas == [(400, TAMANHO), (800, TAMANHO), (1200, TAMANHO), (1600, TAMANHO), (2000, TAMANHO)]
    assert len(df) == 2 * TOTAL


def test_paginas_grava_a_passagem_e_retoma_so_o_que_falta(tmp_path):
    sem_retomada = _listar({"api_publica_tjsp": _Indice()}, tribunal="TJSP", paginas=range(2, 5))
    with pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _Indice(cair_em=1200)}, tribunal="TJSP", paginas=range(2, 5), retomada=tmp_path)

    indice = _Indice()
    df = _listar({"api_publica_tjsp": indice}, tribunal="TJSP", paginas=range(2, 5), retomada=tmp_path)

    assert indice.buscas == [(1200, TAMANHO)]
    pd.testing.assert_frame_equal(df, sem_retomada)


def test_outra_busca_e_recusada_antes_de_pedir(tmp_path):
    _listar({"api_publica_tjsp": _Indice()}, tribunal="TJSP", paginas=1, retomada=tmp_path)
    indice = _Indice()
    with pytest.raises(PastaRecusadaError, match="paginas"):
        _listar({"api_publica_tjsp": indice}, tribunal="TJSP", paginas=2, retomada=tmp_path)
    assert indice.buscas == []


def test_total_que_muda_avisa_e_segue(tmp_path):
    with pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", retomada=tmp_path)

    with pytest.warns(UserWarning, match=f"total da busca mudou de {TOTAL} para 2100"):
        df = _listar({"api_publica_tjsp": _Indice(total=2100)}, tribunal="TJSP", retomada=tmp_path)
    assert df["numeroProcesso"].tolist() == _numeros(1, 2100)


class _ComNovosAntesDoCursor(_Indice):
    """O índice com ``novos`` processos a mais antes do cursor gravado: entram no total, e não no que vem depois."""

    def __init__(self, novos: int, *, cortar_em: int | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.novos, self.cortar_em = novos, cortar_em

    def __call__(self, request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        status, cabecalhos, corpo = super().__call__(request)
        resposta = json.loads(corpo)
        resposta["hits"]["total"]["value"] = TOTAL + self.novos
        if self.cortar_em is not None and self.buscas[-1][0] >= self.cortar_em:
            resposta["hits"]["hits"] = []  # a API que corta o cursor
        return status, cabecalhos, json.dumps(resposta)


def test_total_que_cresce_antes_do_cursor_avisa_e_nao_prende_a_retomada(tmp_path):
    """O cursor não recomeça com outro total, e o fim dele antes do total de agora não é término prematuro.

    O processo novo antes do cursor entra no total e nunca é percorrido: sem isso, a última página, curta antes
    do total, levantaria em toda sessão, e a retomada nunca terminaria.
    """
    with pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", retomada=tmp_path)

    indice = _ComNovosAntesDoCursor(10)
    with pytest.warns(UserWarning, match=f"total da busca mudou de {TOTAL} para {TOTAL + 10}"):
        df = _listar({"api_publica_tjsp": indice}, tribunal="TJSP", retomada=tmp_path)

    assert df["numeroProcesso"].tolist() == _numeros(1, TOTAL)
    assert indice.buscas[0] == (800, TAMANHO)  # continua do cursor, sem recomeçar o alias


def test_total_que_mudou_numa_sessao_anterior_continua_valendo_como_folga(tmp_path):
    """A folga vem do total de quando o cursor começou, e não da sessão anterior, que já gravou o total novo."""
    with pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", retomada=tmp_path)
    with pytest.warns(UserWarning, match="mudou"), pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _ComNovosAntesDoCursor(10, cair_em=1600)}, tribunal="TJSP", retomada=tmp_path)

    df = _listar({"api_publica_tjsp": _ComNovosAntesDoCursor(10)}, tribunal="TJSP", retomada=tmp_path)

    assert df["numeroProcesso"].tolist() == _numeros(1, TOTAL)


def test_corte_do_cursor_maior_que_a_mudanca_do_total_continua_levantando(tmp_path):
    """Com outro total, só a mudança dele pode faltar no percorrido: o cursor cortado antes levanta, sem concluir."""
    with pytest.raises(ColetaParcialError):
        _listar({"api_publica_tjsp": _Indice(cair_em=800)}, tribunal="TJSP", retomada=tmp_path)

    with pytest.warns(UserWarning, match="mudou"), pytest.raises(ColetaParcialError, match="prematuramente"):
        _listar({"api_publica_tjsp": _ComNovosAntesDoCursor(10, cortar_em=1200)}, tribunal="TJSP", retomada=tmp_path)

    indice = _Indice()
    with pytest.warns(UserWarning, match="mudou de 2010 para 2000"):
        _listar({"api_publica_tjsp": indice}, tribunal="TJSP", retomada=tmp_path)
    assert indice.buscas[0] == (1200, TAMANHO)  # o alias não foi concluído: continua de onde o cursor parou


def test_sem_retomada_o_cursor_que_acaba_antes_do_total_levanta():
    """Sem pasta (e na sessão de total igual), o fim do cursor antes do total continua sendo término prematuro."""
    with pytest.raises(ColetaParcialError, match="prematuramente"):
        _listar({"api_publica_tjsp": _ComNovosAntesDoCursor(10)}, tribunal="TJSP")


def test_pasta_alheia_e_recusada_e_o_manifesto_temporario_nao(tmp_path):
    alheia = tmp_path / "alheia"
    alheia.mkdir()
    (alheia / "notas.txt").write_text("x", encoding="utf-8")
    indice = _Indice()
    with pytest.raises(PastaRecusadaError, match=r"notas\.txt"):
        _listar({"api_publica_tjsp": indice}, tribunal="TJSP", retomada=alheia)
    assert indice.buscas == []

    sobra = tmp_path / "sobra"
    sobra.mkdir()
    temporario(sobra / MANIFESTO).write_text("{", encoding="utf-8")
    assert len(_listar({"api_publica_tjsp": _Indice()}, tribunal="TJSP", retomada=sobra)) == TOTAL


def test_busca_sem_linha_pedida_devolve_as_colunas_da_coleta_sem_retomada(tmp_path):
    """As buscas não pedidas vão para a pasta com as colunas da busca vazia, e não sem colunas."""
    sem_retomada = _listar({"api_publica_tjsp": _Indice(total=800)}, tribunal="TJSP", paginas=[3])
    df = _listar({"api_publica_tjsp": _Indice(total=800)}, tribunal="TJSP", paginas=[3], retomada=tmp_path)

    assert df.empty
    assert list(df.columns) == list(sem_retomada.columns)
