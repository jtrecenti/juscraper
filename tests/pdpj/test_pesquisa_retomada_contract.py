"""Contrato da ``retomada`` na ``pesquisa`` do PDPJ: a unidade ``cursor`` (#9).

Cada página vai para a pasta com o ``searchAfter`` da seguinte; a sessão
seguinte continua desse cursor, sem pedir as páginas gravadas, e a busca que
chegou ao fim não é pedida de novo. O servidor de mentira responde pela
querystring: o ``searchAfter`` diz qual página ele quer.
"""
from __future__ import annotations

import copy
import json

import pandas as pd
import pytest
import requests
import responses

from juscraper.aggregators.pdpj.download import BASE_URL
from juscraper.core.download import temporario
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.utils.pagination.retomada import MANIFESTO
from tests._helpers import load_sample, params_enviados
from tests.pdpj.test_pdpj_contract import _mk_scraper

N_PAGINAS = 4
_MODELO = json.loads(load_sample("pdpj", "pesquisa/single_page.json"))


def _cursor(pagina: int) -> list[object]:
    return [1_000 + pagina, f"proc-{pagina}"]


def _pagina(pagina: int, total: int) -> dict[str, object]:
    processos = []
    for linha in range(2):
        processo = copy.deepcopy(_MODELO["content"][0])
        processo["id"] = f"p{pagina}-{linha}"
        processo["numeroProcesso"] = f"{pagina:07d}{linha:013d}"
        processos.append(processo)
    seguinte = _cursor(pagina) if pagina < N_PAGINAS else None
    return {**_MODELO, "total": total, "numberOfElements": 2, "content": processos, "searchAfter": seguinte}


class _Portal:
    """A pesquisa de mentira: a página sai do ``searchAfter``; ``falhar`` derruba a conexão nessa página."""

    def __init__(self, *, falhar: int | None = None, total: int = 2 * N_PAGINAS) -> None:
        self.falhar, self.total = falhar, total
        self.pedidas: list[int] = []

    def __call__(self, request: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        cursor = params_enviados(request).get("searchAfter")
        pagina = 1 if cursor is None else int(str(cursor).split(",")[0]) - 1_000 + 1
        self.pedidas.append(pagina)
        if pagina == self.falhar:
            raise requests.ConnectionError(f"queda na página {pagina}")
        return 200, {}, json.dumps(_pagina(pagina, self.total))


def _pesquisar(portal: _Portal, tribunal: str = "TRF1", **kwargs: object) -> pd.DataFrame:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        mock.add_callback(responses.GET, f"{BASE_URL}/processos", callback=portal, content_type="application/json")
        df: pd.DataFrame = _mk_scraper().pesquisa(tribunal=tribunal, **kwargs)
    return df


def test_interrompida_retoma_do_cursor_sem_repetir_e_da_o_mesmo_resultado(tmp_path):
    sem_retomada = _pesquisar(_Portal())

    with pytest.raises(ColetaParcialError) as erro:
        _pesquisar(_Portal(falhar=3), retomada=tmp_path)
    assert erro.value.resultado["numero_processo"].tolist() == sem_retomada["numero_processo"].tolist()[:4]
    assert "2 páginas" in str(erro.value)

    portal = _Portal()
    df = _pesquisar(portal, retomada=tmp_path)

    assert portal.pedidas == [3, 4]
    pd.testing.assert_frame_equal(df, sem_retomada)


def test_busca_concluida_nao_e_pedida_de_novo(tmp_path):
    primeira = _pesquisar(_Portal(), retomada=tmp_path)
    portal = _Portal()

    segunda = _pesquisar(portal, retomada=tmp_path)

    assert portal.pedidas == []
    pd.testing.assert_frame_equal(segunda, primeira)


def test_paginas_grava_so_as_pedidas_e_conclui_na_maior(tmp_path):
    df = _pesquisar(_Portal(), paginas=[2, 3], retomada=tmp_path)
    assert df["numero_processo"].str[:7].tolist() == ["0000002", "0000002", "0000003", "0000003"]

    portal = _Portal()
    _pesquisar(portal, paginas=[2, 3], retomada=tmp_path)
    assert portal.pedidas == []


def test_outra_busca_e_recusada_antes_de_pedir(tmp_path):
    _pesquisar(_Portal(), retomada=tmp_path)
    portal = _Portal()
    with pytest.raises(PastaRecusadaError, match="tribunal"):
        _pesquisar(portal, tribunal="TRF3", retomada=tmp_path)
    assert portal.pedidas == []


def test_total_que_muda_avisa_e_segue(tmp_path):
    with pytest.raises(ColetaParcialError):
        _pesquisar(_Portal(falhar=3), retomada=tmp_path)

    with pytest.warns(UserWarning, match="total da busca mudou de 8 para 9"):
        df = _pesquisar(_Portal(total=9), retomada=tmp_path)
    assert len(df) == 2 * N_PAGINAS


def test_pasta_alheia_e_recusada_e_o_manifesto_temporario_nao(tmp_path):
    alheia = tmp_path / "alheia"
    alheia.mkdir()
    (alheia / "notas.txt").write_text("x", encoding="utf-8")
    portal = _Portal()
    with pytest.raises(PastaRecusadaError, match=r"notas\.txt"):
        _pesquisar(portal, retomada=alheia)
    assert portal.pedidas == []

    sobra = tmp_path / "sobra"
    sobra.mkdir()
    temporario(sobra / MANIFESTO).write_text("{", encoding="utf-8")
    assert len(_pesquisar(_Portal(), retomada=sobra)) == 2 * N_PAGINAS
