"""Harnesses da matriz de falhas: os tribunais (``courts/``), no padrão de ``tests/_pontos_de_falha_core.py``.

Cada entrada de :data:`PONTOS` é ``"<módulo>:<função qualificada>"`` de um
``except`` que classifica e um :class:`~tests._amostras_de_falha.Ponto`. O
harness injeta a amostra onde o ponto a captura (o pedido, o parse, o
recurso) e só observa; o esperado sai de ``tests._amostras_de_falha`` ou das
funções ``esperado_*`` deste módulo, derivadas de ``destino_da_falha`` e
``repetir_resolve``.
"""
from __future__ import annotations

import contextlib
import logging
import warnings
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.common.opcoes import CatalogosLidos
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import falha_propaga
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.core.sessao import CompressaoNaoSuportadaError
from juscraper.courts._esaj import cjpg_download, cpopg_parse, cposg_parse, tentativas
from juscraper.courts._esaj import cpopg_download as tjsp_cpopg
from juscraper.courts._esaj.acordao import Movimentacao
from juscraper.courts._esaj.base import EsajSearchScraper
from juscraper.courts._esaj.cjpg_download import (
    PaginaNaoBaixadaError,
    _consultar_de_novo,
    _extract_page_count,
    _pedir_pagina,
)
from juscraper.courts._esaj.cpopg_download import _PecasPublicas
from juscraper.courts._esaj.cposg_parse import _linhas
from juscraper.courts._esaj.falhas_processo import baixar_processos
from juscraper.courts._esaj.parse import ler_diretorio
from juscraper.courts._esaj.tentativas import com_novas_tentativas, falha_de_transporte_passageira
from juscraper.courts._pje_api import download as pje_download
from juscraper.courts.tjmg import cposg_download as tjmg_cposg
from juscraper.courts.tjmg import decisoes as tjmg_decisoes
from juscraper.courts.tjpb.download import conferir_opcoes as conferir_opcoes_do_tjpb
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from juscraper.courts.tjpr import client as tjpr_client
from juscraper.courts.tjrr import download as tjrr_download
from juscraper.courts.tjrr.download import _BaixarPdfs, _Monocratica
from juscraper.courts.tjsp.eproc import coleta as eproc_coleta
from juscraper.courts.tjsp.eproc.busca import BuscaNoEproc
from juscraper.courts.tjsp.eproc.coleta import ColetaNoEproc
from juscraper.courts.tjsp.eproc.parse import PaginaDoEproc
from juscraper.courts.tjsp.eproc.parse import ler_tabela as eproc_ler_tabela
from tests._amostras_de_falha import (
    ENCERRA,
    LINHA,
    NOVA_TENTATIVA,
    SOBE,
    UMA_TENTATIVA,
    Ponto,
    esperado_na_pagina,
    esperado_na_tentativa_imediata,
    esperado_no_lote,
    esperado_sem_encerramento,
    esperado_so_propaga,
    levantar,
    sobe_ou,
)
from tests._baixar_um import baixar_um
from tests._helpers import load_sample, resposta_falsa

LOG = logging.getLogger("juscraper.testes.matriz")


_CAPTURADAS_NA_PAGINA_DO_CJPG = (requests.RequestException, CompressaoNaoSuportadaError)
"""O que o pedido de uma página do ``cjpg`` captura: a falha de transporte e a compressão que não descomprime."""


def esperado_na_pagina_do_cjpg(exc: BaseException) -> str | frozenset[str]:
    """O pedido de uma página do ``cjpg``: só o que :data:`_CAPTURADAS_NA_PAGINA_DO_CJPG` lista é capturado.

    A capturada que propaga sobe; a que não propaga é tentada de novo pela regra própria (D5),
    subconjunto de :func:`repetir_resolve`.
    """
    if falha_propaga(exc) or not isinstance(exc, _CAPTURADAS_NA_PAGINA_DO_CJPG):
        return SOBE
    return esperado_na_tentativa_imediata(exc)


VALE_O_ZERO = "vale o zero que já chegou"
"""A nova consulta à busca vazia do ``cjpg`` falhou, e a busca devolve o zero da consulta anterior."""


def esperado_na_nova_consulta_do_zero(exc: BaseException) -> str:
    """A nova consulta à busca que voltou vazia: a falha passageira de transporte mantém o zero; o resto sobe."""
    if falha_propaga(exc) or not isinstance(exc, requests.RequestException) or not falha_de_transporte_passageira(exc):
        return SOBE
    return VALE_O_ZERO


def _nova_consulta_do_zero(exc: BaseException, _request: pytest.FixtureRequest, _mp: pytest.MonkeyPatch) -> str:
    """A nova consulta levanta ``exc``: ``None`` é o zero anterior mantido."""
    sessao = Mock()
    sessao.get.side_effect = exc
    try:
        resposta = _consultar_de_novo(sessao, "https://esaj.exemplo/cjpg", {}, IntervaloEntrePedidos(), 0.0)
    except BaseException as erro:
        if erro is exc:
            return SOBE
        raise
    return VALE_O_ZERO if resposta is None else "voltou sem erro"


def _sobe_ou_traduz(exc: BaseException, chamar: Any) -> str:
    """:data:`SOBE` se a própria ``exc`` sobe; :data:`LINHA` se sobe outro erro com ela em ``__cause__``."""
    try:
        chamar()
    except BaseException as erro:
        if erro is exc:
            return SOBE
        if erro.__cause__ is exc:
            return LINHA
        raise
    return "voltou sem erro"


# ---------------------------------------------------------------------------
# eSAJ
# ---------------------------------------------------------------------------


def _acordao_por_processo(exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O acórdão gravado, e a checagem de empate entre incidentes levanta ``exc``."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    mov = Movimentacao("CD1", date(2024, 1, 2), "DOC1", "Acórdão", 0)
    monkeypatch.setattr(scraper, "_abrir_processo", lambda _cnj: [("CD1", "<html></html>")])
    monkeypatch.setattr(scraper, "_carregar_movimentacoes", lambda *_args: ([mov], []))
    monkeypatch.setattr(scraper, "_parametros_da_pasta", lambda *_args: "deTipoDocDigital=Ac%F3rd%E3o")
    monkeypatch.setattr(scraper, "_gravar_pdf", lambda *_args: str(tmp_path / "acordao.pdf"))
    monkeypatch.setattr(scraper, "_avisar_empate_entre_incidentes", levantar(exc))
    return sobe_ou(exc, lambda: baixar_um(
        scraper.baixar_acordaos_por_processo, processo="1000149-71.2024.8.26.0346", data_julgamento="01/01/2024"
    )) or LINHA


def _contagem_do_cjpg(exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """A contagem de páginas levanta ``exc``: a da página vira o erro com o HTML salvo (:data:`LINHA`)."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    monkeypatch.setattr(cjpg_download, "cjpg_n_pags", levantar(exc))
    resposta = resposta_falsa(b"<html></html>")
    return _sobe_ou_traduz(exc, lambda: _extract_page_count(resposta, str(tmp_path), "TJSP"))


def _pagina_do_cjpg(exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Cada pedido da página levanta ``exc``; conta os pedidos até a desistência."""
    sessao = Mock()
    sessao.get.side_effect = exc
    try:
        _pedir_pagina(sessao, "https://esaj.exemplo/cjpg", 1, IntervaloEntrePedidos(), 0.0)
    except BaseException as erro:
        if erro is exc and sessao.get.call_count == 1 and not isinstance(exc, _CAPTURADAS_NA_PAGINA_DO_CJPG):
            return SOBE
        if erro is exc and falha_propaga(exc):
            return SOBE
        if isinstance(erro, PaginaNaoBaixadaError) and erro.__cause__ is exc:
            return UMA_TENTATIVA if sessao.get.call_count == 1 else NOVA_TENTATIVA
        raise
    return "voltou sem erro"


def _leitura_do_diretorio(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois arquivos; a leitura do 1º levanta ``exc``. O arquivo perdido vai para o ``ColetaParcialError``."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    for nome in ("a.html", "b.html"):
        (tmp_path / nome).write_text("<html></html>", encoding="utf-8")

    def ler(arquivo: Path) -> pd.DataFrame:
        if arquivo.name == "a.html":
            raise exc
        return pd.DataFrame({"x": [1]})

    try:
        ler_diretorio(tmp_path, ler, lambda lidas: lidas[0], endpoint="cjsg")
    except BaseException as erro:
        if erro is exc:
            return SOBE
        if isinstance(erro, ColetaParcialError) and erro.falhas and erro.falhas[0][2] is exc:
            return LINHA
        raise
    return "voltou sem erro"


# ---------------------------------------------------------------------------
# _pje_api
# ---------------------------------------------------------------------------


def _recurso_paginado(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O 1º recurso paginado levanta ``exc``; os demais vêm vazios."""
    monkeypatch.setattr(pje_download, "buscar_processo", lambda *_args: {})
    monkeypatch.setattr(pje_download, "_processos_do_numero", lambda *_args: [{"idProcesso": "abc123"}])
    monkeypatch.setattr(pje_download, "_get_json", lambda *_args, **_kwargs: {})
    primeiro = pje_download.RECURSOS_PAGINADOS[0]

    def recurso(_request_fn: object, _app: object, _id: str, nome: str, **_kwargs: object) -> list[object]:
        if nome == primeiro:
            raise exc
        return []

    monkeypatch.setattr(pje_download, "baixar_recurso_paginado", recurso)
    app = pje_download.AplicacaoPJe(tribunal="TRF3", api_url="https://pje.exemplo/api")
    bruto: dict[str, Any] = {}

    def baixar() -> None:
        bruto.update(pje_download.baixar_processo(Mock(), app, "cnj") or {})

    subiu = sobe_ou(exc, baixar)
    if subiu:
        return subiu
    return LINHA if bruto[primeiro] is None and primeiro in bruto[pje_download.FALHAS_DOS_RECURSOS] else "sem falha"


# ---------------------------------------------------------------------------
# TJMG, TJPR
# ---------------------------------------------------------------------------


def _cposg_do_tjmg(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois números; a página que tem o 1º, junto do 2º ou só, levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    pedidos: list[str] = []
    numeros = ["00003597920208130205", "10000264083767001"]

    def get(_request_fn: object, _url: str, numero: str) -> str:
        pedidos.append(numero)
        if numeros[0] in numero:
            raise exc
        return "<html></html>"

    monkeypatch.setattr(tjmg_cposg, "_get", get)
    subiu = sobe_ou(exc, lambda: tjmg_cposg.baixar_numeros(numeros, Mock(), sleep_time=0))
    return subiu or (LINHA if pedidos == [",".join(numeros), *numeros] else ENCERRA)


def _turmas_do_tjmg(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """As turmas recursais: a 1ª página chega, e o pedido da 2ª levanta ``exc``."""
    html = load_sample("tjmg", "cjsg/turmas_recursais_page_01.html", encoding="iso-8859-1")
    monkeypatch.setattr(tjmg_decisoes, "resolver_nomes_e_captcha", Mock(return_value={}))
    monkeypatch.setattr(tjmg_decisoes, "fetch_page_revalidating", Mock(side_effect=[html, exc]))
    scraper = jus.scraper("tjmg", sleep_time=0)
    return sobe_ou(exc, lambda: scraper.cjsg_download("dano moral", base="turmas_recursais")) or LINHA


def _lista_de_pecas_do_stf(
    exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Dois incidentes; a página do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    pedidos: list[str] = []
    incidentes = ["1", "2"]

    def pedir(_url: str, _perfil: str, params: dict[str, str]) -> SimpleNamespace:
        pedidos.append(params["seqobjetoincidente"])
        if len(pedidos) == 1:
            raise exc
        return SimpleNamespace(text="")

    stf = jus.scraper("stf", sleep_time=0)
    monkeypatch.setattr(stf, "_pedir_dos_autos", pedir)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # o aviso das falhas tem teste em tests/stf
        subiu = sobe_ou(exc, lambda: stf.listar_pecas(incidentes))
    return subiu or (LINHA if pedidos == incidentes else ENCERRA)


def _consulta_de_processos_do_stf(
    exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Dois incidentes; o cabeçalho do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    pedidos: list[str] = []
    incidentes = ["1", "2"]

    def pedir(_url: str, incidente: str) -> str:
        pedidos.append(incidente)
        if len(pedidos) == 1:
            raise exc
        return ""

    stf = jus.scraper("stf", sleep_time=0)
    monkeypatch.setattr(stf, "_pagina_do_processo", pedir)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # o aviso das falhas tem teste em tests/stf
        subiu = sobe_ou(exc, lambda: stf.consultar_processos(incidentes))
    return subiu or (LINHA if pedidos == incidentes else ENCERRA)


def _parse_do_tjpr(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Duas páginas sem as ementas anexadas: a 1ª se completa, e o pedido da 2ª levanta ``exc``."""
    html = load_sample("tjpr", "cjsg/single_page.html")
    monkeypatch.setattr(tjpr_client, "completar_pagina", Mock(side_effect=[html, exc]))
    return sobe_ou(exc, lambda: jus.scraper("tjpr").cjsg_parse([html, html])) or LINHA


# ---------------------------------------------------------------------------
# TJSP
# ---------------------------------------------------------------------------

CNJ_1 = "1000149-71.2024.8.26.0346"
CNJ_2 = "0000001-12.2024.8.26.0100"


def _baixar_um_do_tjsp(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois CNJs; o download do 1º levanta ``exc``. O pedido do 2º diz se o lote seguiu."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    pedidos: list[str] = []

    def baixar(cnj: str) -> bool:
        pedidos.append(cnj)
        if cnj == CNJ_1:
            raise exc
        return True

    subiu = sobe_ou(exc, lambda: baixar_processos([CNJ_1, CNJ_2], tmp_path, baixar, LOG))
    return subiu or (LINHA if pedidos == [CNJ_1, CNJ_2] else ENCERRA)


def _novas_tentativas_do_tjsp(
    exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Toda tentativa levanta ``exc``; conta as tentativas até a desistência."""
    monkeypatch.setattr(tentativas.time, "sleep", lambda _segundos: None)
    baixar = Mock(side_effect=exc)
    try:
        com_novas_tentativas(baixar, "1", 0.0, LOG)
    except BaseException as erro:
        if erro is exc or erro.__cause__ is exc:
            return UMA_TENTATIVA if baixar.call_count == 1 else NOVA_TENTATIVA
        raise
    return "voltou sem erro"


def _documento_publico_do_tjsp(
    exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Um documento público; o PDF dele levanta ``exc``. A falha fica no documento (:data:`LINHA`)."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    documento = SimpleNamespace(cd_documento="D1", publico=True, url="/doc")
    monkeypatch.setattr(tjsp_cpopg, "documentos_vinculados", lambda _html: [documento])
    monkeypatch.setattr(tjsp_cpopg, "baixar_arquivo", levantar(exc))
    pecas = _PecasPublicas(0.0, IntervaloEntrePedidos())
    subiu = sobe_ou(exc, lambda: pecas.baixar("<html></html>", Mock(), "https://esaj.exemplo", tmp_path, "1"))
    return subiu or (LINHA if pecas.falhas else "sem falha")


def _pdf_da_monocratica_do_tjrr(
    exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """Uma monocrática da página; o AJAX do PDF dela levanta ``exc``. A falha fica na linha (:data:`LINHA`)."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    monocratica = _Monocratica("0", "1" * 20, "acordeao", "aba")
    monkeypatch.setattr(tjrr_download, "_monocraticas", lambda _html: [monocratica])
    monkeypatch.setattr(tjrr_download, "_url_do_pdf", levantar(exc))
    baixar = _BaixarPdfs(Mock(), {}, tmp_path, contextlib.nullcontext)
    pdfs: list[dict] = []
    subiu = sobe_ou(exc, lambda: pdfs.append(baixar("", None)))
    return subiu or (LINHA if pdfs[0]["0"]["motivo"] else "sem falha")


def _leitura_do_cpopg(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """O parse do arquivo levanta ``exc``: o arquivo vai para as falhas, que viram linha ``resposta_inesperada``."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    lidos: list[Any] = []
    subiu = sobe_ou(exc, lambda: lidos.append(cpopg_parse.ler_arquivos([tmp_path / "a.html"], levantar(exc))))
    return subiu or (LINHA if lidos[0][1] else "sem falha")


def _leitura_do_cposg(exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O parse do arquivo levanta ``exc``: o processo sai na linha ``resposta_inesperada``."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    monkeypatch.setattr(cposg_parse, "cposg_parse_single_html", levantar(exc))
    lidos: list[Any] = []
    subiu = sobe_ou(exc, lambda: lidos.append(_linhas([tmp_path / "a.html"], {})))
    return subiu or (LINHA if lidos[0][1] else "sem falha")


def _lista_de_ids_do_tjpb(
    exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch
) -> str:
    """O ``GET`` da lista que confere o id levanta ``exc``: a busca segue com um aviso."""
    inp = InputCJSGTJPB(pesquisa="dano moral", id_relator="18")
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        subiu = sobe_ou(exc, lambda: conferir_opcoes_do_tjpb(inp, levantar(exc), CatalogosLidos()))
    return subiu or (LINHA if len(avisos) == 1 else "sem aviso")


# ---------- eproc do TJSP (fonte="eproc" e "ambos") -------------------------


def _pagina_do_eproc(total: int, ids: list[str]) -> PaginaDoEproc:
    return PaginaDoEproc(total, [{"id_jurisprudencia": i, "processo": i} for i in ids])


def _coleta_do_eproc(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois dias de 90 decisões: o 1º sai inteiro, e o pedido do 2º levanta ``exc``."""
    primeiro, segundo = date(2026, 12, 1), date(2026, 12, 2)
    paginas = {
        ("01/12/2026", "02/12/2026"): _pagina_do_eproc(180, [f"a{n}" for n in range(100)]),
        ("01/12/2026", "01/12/2026"): _pagina_do_eproc(90, [f"a{n}" for n in range(90)]),
    }

    def pedir(corpo: list[tuple[str, str]]) -> bytes:
        campos = dict(corpo)
        chave = (campos["dtDecisaoInicio"], campos["dtDecisaoFim"])
        if chave not in paginas:
            raise exc
        return "|".join(chave).encode()

    monkeypatch.setattr(eproc_coleta, "ler_pagina", lambda bruto, **_: paginas[tuple(bruto.decode().split("|"))])
    coleta = ColetaNoEproc(pedir, BuscaNoEproc(("3",)), primeiro, segundo)
    return sobe_ou(exc, lambda: coleta.coletar(None, eproc_ler_tabela)) or LINHA


def _ambos_no_tjsp(exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """``fonte="ambos"``: o eSAJ volta com uma linha, e a busca no eproc levanta ``exc``."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    monkeypatch.setattr(
        EsajSearchScraper, "_executar_busca", lambda *_args, **_kwargs: pd.DataFrame({"cd_acordao": ["1"]})
    )
    monkeypatch.setattr(type(scraper), "_buscar_no_eproc", levantar(exc))
    return sobe_ou(exc, lambda: scraper.cjsg(
        "dano moral", fonte="ambos", data_julgamento_inicio="01/12/2026", data_julgamento_fim="01/12/2026",
    )) or LINHA


PONTOS: dict[str, Ponto] = {
    "courts/stf/client.py:STFScraper._pecas_do_processo": Ponto(esperado_no_lote, _lista_de_pecas_do_stf),
    "courts/stf/acompanhamento.py:AcompanhamentoSTFMixin._consultar_processo": Ponto(
        esperado_no_lote, _consulta_de_processos_do_stf
    ),
    "courts/_esaj/acordao.py:EsajAcordaoScraper._conferir_empate_depois_de_gravar": Ponto(
        esperado_so_propaga, _acordao_por_processo
    ),
    "courts/_esaj/cjpg_download.py:_consultar_de_novo": Ponto(
        esperado_na_nova_consulta_do_zero, _nova_consulta_do_zero
    ),
    "courts/_esaj/cjpg_download.py:_extract_page_count": Ponto(esperado_sem_encerramento, _contagem_do_cjpg),
    "courts/_esaj/cjpg_download.py:_pedir_pagina": Ponto(esperado_na_pagina_do_cjpg, _pagina_do_cjpg),
    "courts/_esaj/parse.py:ler_diretorio": Ponto(esperado_sem_encerramento, _leitura_do_diretorio),
    "courts/_pje_api/download.py:baixar_processo": Ponto(esperado_sem_encerramento, _recurso_paginado),
    "courts/tjmg/cposg_download.py:_Lote.pagina": Ponto(esperado_no_lote, _cposg_do_tjmg),
    "courts/tjmg/decisoes.py:_baixar_ate_a_vazia": Ponto(esperado_na_pagina, _turmas_do_tjmg),
    "courts/tjpb/download.py:conferir_opcoes": Ponto(esperado_sem_encerramento, _lista_de_ids_do_tjpb),
    "courts/tjpr/client.py:TJPRScraper._completar_paginas": Ponto(esperado_na_pagina, _parse_do_tjpr),
    "courts/_esaj/falhas_processo.py:_baixar_um": Ponto(esperado_no_lote, _baixar_um_do_tjsp),
    "courts/_esaj/tentativas.py:com_novas_tentativas": Ponto(esperado_na_tentativa_imediata, _novas_tentativas_do_tjsp),
    "courts/_esaj/cpopg_download.py:_PecasPublicas.baixar": Ponto(
        esperado_sem_encerramento, _documento_publico_do_tjsp,
    ),
    "courts/_esaj/cpopg_parse.py:ler_arquivos": Ponto(esperado_sem_encerramento, _leitura_do_cpopg),
    "courts/tjrr/download.py:_BaixarPdfs.__call__": Ponto(esperado_sem_encerramento, _pdf_da_monocratica_do_tjrr),
    "courts/_esaj/cposg_parse.py:_linhas": Ponto(esperado_sem_encerramento, _leitura_do_cposg),
    "courts/tjsp/eproc/coleta.py:ColetaNoEproc.coletar": Ponto(esperado_na_pagina, _coleta_do_eproc),
    "courts/tjsp/duas_consultas.py:somar_a_segunda": Ponto(esperado_na_pagina, _ambos_no_tjsp),
}
