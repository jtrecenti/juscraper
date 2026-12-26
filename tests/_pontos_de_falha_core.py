"""Harnesses da matriz de falhas: o núcleo (``core/``), o laço de páginas, a retomada e a divisão por data.

Cada entrada de :data:`PONTOS` é ``"<módulo>:<função qualificada>"`` de um
``except`` que classifica (``tests/test_matriz_de_falhas_gates.py``) e um
:class:`~tests._amostras_de_falha.Ponto`. O harness roda o código real com a
amostra injetada onde o ponto a captura e só observa; o esperado sai de
``tests._amostras_de_falha`` ou de uma função daqui derivada de
:func:`~juscraper.core.failures.destino_da_falha` e de
:func:`~juscraper.core.failures.repetir_resolve`.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
import pytest
import requests

from juscraper.common.datas import iter_date_windows
from juscraper.core.exceptions import ColetaParcialError, WafChallengeError
from juscraper.core.failures import Destino, destino_da_falha, notas_do_erro
from juscraper.core.pecas import Peca, _pedir_peca, baixar_pecas
from juscraper.core.token_no_navegador import CaptchaNaPagina, TokenDoCaptchaError, _Chrome
from juscraper.core.waf import WafDoPortal, requisitar_com_renovacao
from juscraper.schemas import InputVinculos
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_em_lote, consultar_processo, linhas_de_processos
from juscraper.utils.divisao import OpcoesDaColeta, baixar_com_teto, baixar_dividindo_por_data
from juscraper.utils.janelas import juntar_janelas
from juscraper.utils.lote import DownloadEmLote, baixar_em_lote
from juscraper.utils.pagination import (
    Chamada,
    Retomada,
    baixar_com_retomada,
    baixar_em_sequencia,
    baixar_paginas_pedidas,
)
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.parcial import levantar_coleta_parcial
from juscraper.utils.vinculos import coletar_nos_graus, tabela_de_vinculos
from tests._amostras_de_falha import (
    ENCERRA,
    LINHA,
    NOTA,
    PARCIAL,
    SEM_NOTA,
    SOBE,
    Ponto,
    esperado_na_nota,
    esperado_na_pagina,
    esperado_no_lote,
    esperado_sem_encerramento,
    esperado_so_propaga,
    levantar,
    sem_avisos,
    sobe_ou,
    sobe_se_propaga,
)
from tests._helpers import resposta_falsa
from tests.utils._divisao_por_data import (
    _FALHA_NO_MEIO,
    HOJE,
    PISO,
    _busca,
    _data,
    _itens_em_listas,
    _Portal,
    _PortalComIndice,
    _um_por_dia,
)
from tests.utils._retomada import _contagem, _Entrada, _pagina, _parse
from tests.utils._retomada import _Portal as _PortalDePaginas

LOG = logging.getLogger("juscraper.testes.matriz")
TRADUZ = "traduz"
"""Observação do WAF e do gerador de tokens: a falha vira ``WafChallengeError`` ou ``TokenDoCaptchaError``."""


# ---------------------------------------------------------------------------
# Esperados derivados da matriz, para os tipos de ponto que não estão no módulo comum
# ---------------------------------------------------------------------------


def esperado_so_encerra(exc: BaseException) -> str:
    """O laço das peças de um processo: a falha que encerra para as peças; as outras sobem (a da peça vem antes)."""
    return ENCERRA if destino_da_falha(exc) is Destino.ENCERRA else SOBE


esperado_na_renovacao_do_waf = sobe_se_propaga(TRADUZ)
"""A renovação do cookie do WAF: a falha que propaga sobe; as outras viram ``WafChallengeError``."""


def esperado_no_token_do_captcha(exc: BaseException) -> str:
    """O Chrome do gerador: a falha de linha vira ``TokenDoCaptchaError``; as que propagam ou encerram sobem."""
    return TRADUZ if destino_da_falha(exc) is Destino.LINHA else SOBE


esperado_na_leitura_do_parcial = sobe_se_propaga(NOTA)
"""A leitura das páginas baixadas que falha: a que propaga sobe; a outra vira nota na falha da página."""


def esperado_nas_janelas(exc: BaseException) -> str:
    """O auto-chunk: a que propaga sobe, menos a coleta parcial da janela, que entra no erro daqui e segue.

    A que encerra (também como causa da coleta parcial da janela) deixa as
    janelas seguintes sem pedido; as demais viram falha da janela, e as
    seguintes são pedidas.
    """
    destino = destino_da_falha(exc)
    if isinstance(exc, ColetaParcialError):
        if exc.__cause__ is None:
            return LINHA
        destino = destino_da_falha(exc.__cause__)
    elif destino is Destino.PROPAGA:
        return SOBE
    return ENCERRA if destino is Destino.ENCERRA else LINHA


def esperado_na_retomada(exc: BaseException) -> str:
    """``abrir_retomada`` com unidade gravada: a coleta parcial da pasta; senão, sobe, com a nota se repetir resolve."""
    pagina = esperado_na_pagina(exc)
    return pagina if pagina == PARCIAL else f"{SOBE}, {esperado_na_nota(exc)}"


# ---------------------------------------------------------------------------
# Laço de itens e núcleo
# ---------------------------------------------------------------------------


class _Consulta(NamedTuple):
    bruto: object
    motivo: str | None


def _consultar_processo(exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois CNJs; o 1º levanta ``exc``. O 2º pedido diz se o lote seguiu."""
    pedidos: list[str] = []

    def buscar(cnj: str) -> object:
        pedidos.append(cnj)
        if cnj == "1":
            raise exc
        return {"cnj": cnj}

    def consultar(cnj: str) -> _Consulta:
        return _Consulta(*consultar_processo(buscar, cnj, tribunal="TJXX", logger=LOG))

    lote = LoteDeItens(consultar, lambda _cnj, m: _Consulta(None, m), sleep_time=0)
    subiu = sobe_ou(exc, lambda: consultar_em_lote(["1", "2"], lote))
    return subiu or (LINHA if pedidos == ["1", "2"] else ENCERRA)


def _pedir_peca_(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    tmp_path: Path = request.getfixturevalue("tmp_path")
    return sobe_ou(exc, lambda: _pedir_peca(Peca(1, tmp_path / "1.pdf", levantar(exc)), "TJXX", LOG)) or LINHA


def _linhas_de_processos(exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Dois brutos; o parse do 1º levanta ``exc``. A linha dele com o motivo e a do 2º dizem que o lote seguiu."""
    linhas: list[dict[str, Any]] = []

    def parse(bruto: dict[str, Any]) -> dict[str, Any]:
        if bruto["n"] == 1:
            raise exc
        return {"processo": bruto["n"]}

    def ler() -> None:
        linhas.extend(linhas_de_processos(["1", "2"], [{"n": 1}, {"n": 2}], [None, None], parse=parse, logger=LOG))

    subiu = sobe_ou(exc, ler)
    if subiu:
        return subiu
    assert linhas[0]["motivo_falha"] is not None
    return LINHA if linhas[1].get("processo") == 2 else ENCERRA


_LOTE = DownloadEmLote(
    origem="tabela",
    colunas=("codigo",),
    coluna_caminho="caminho",
    descricao="download(s)",
    logger=LOG,
    rotulo=lambda linha: str(linha.codigo),
)


@sem_avisos
def _baixar_linha(exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """``baixar_em_lote`` de duas linhas; a 1ª levanta ``exc``. O pedido da 2ª diz se o lote seguiu."""
    pedidos: list[int] = []

    def baixar(linha: Any) -> str:
        pedidos.append(linha.codigo)
        if linha.codigo == 1:
            raise exc
        return f"/pasta/{linha.codigo}.pdf"

    tabela = pd.DataFrame({"codigo": [1, 2]})
    subiu = sobe_ou(exc, lambda: baixar_em_lote(tabela, baixar, _LOTE, Chamada("TJXX", "Raspador.baixar")))
    return subiu or (LINHA if pedidos == [1, 2] else ENCERRA)


def _baixar_pecas(exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """Duas peças; a gravação da 1ª levanta ``exc`` (o que ``_pedir_peca`` não registra chega ao laço)."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    monkeypatch.setattr("juscraper.core.pecas.gravar_arquivo", levantar(exc))
    pecas = [Peca(n, tmp_path / f"{n}.pdf", lambda: b"%PDF-1.4 peca") for n in (1, 2)]
    consultas: list[Any] = []
    subiu = sobe_ou(exc, lambda: consultas.append(baixar_pecas({}, pecas, rotulo="TJXX", logger=LOG)))
    if subiu:
        return subiu
    return ENCERRA if consultas[0].encerradas == len(pecas) else LINHA


def _requisitar_com_renovacao(
    exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch
) -> str:
    """O WAF desafia o 1º pedido, e a renovação do cookie levanta ``exc``."""
    desafio = resposta_falsa(status=202, headers={"x-amzn-waf-action": "challenge"})

    def enviar(_method: str, _url: str, *, on_response: Callable[[requests.Response], None]) -> requests.Response:
        on_response(desafio)
        return desafio

    traduzidas: list[WafChallengeError] = []

    def chamar() -> None:
        try:
            requisitar_com_renovacao(enviar, "GET", "https://portal", WafDoPortal(levantar(exc), "TJXX"))
        except WafChallengeError as traduzida:
            traduzidas.append(traduzida)

    subiu = sobe_ou(exc, chamar)
    if subiu:
        return subiu
    if traduzidas and traduzidas[0].__cause__ is exc:
        return TRADUZ
    return LINHA


def _token_do_chrome(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O Chrome do gerador de tokens levanta ``exc`` ao abrir a página do CAPTCHA."""
    captcha = CaptchaNaPagina(
        fonte="TJXX", captcha="CAPTCHA", uso="a busca", parametro="navegador=...", url="https://portal",
        pronto="() => true", executar="async () => 'token'",
    )
    chrome = _Chrome(captcha, None)
    monkeypatch.setattr(chrome, "_abrir", levantar(exc))
    traduzidas: list[TokenDoCaptchaError] = []

    def chamar() -> None:
        try:
            chrome.token()
        except TokenDoCaptchaError as traduzida:
            traduzidas.append(traduzida)

    subiu = sobe_ou(exc, chamar)
    if subiu:
        return subiu
    return TRADUZ if traduzidas and traduzidas[0].__cause__ is exc else LINHA


# ---------------------------------------------------------------------------
# Laço de páginas
# ---------------------------------------------------------------------------


def _portal_que_falha_em(pagina_que_falha: int, exc: BaseException) -> Callable[[int], dict[str, Any]]:
    """O ``buscar`` de mentira de ``tests/utils/test_retomada.py`` (5 itens, 3 páginas), com ``exc`` numa página."""

    def buscar(pagina: int) -> dict[str, Any]:
        if pagina == pagina_que_falha:
            raise exc
        return _pagina(pagina)

    return buscar


def _baixar_paginas_pedidas(
    exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch
) -> str:
    """O pedido e a gravação que levantam ``exc``, com página já baixada, têm o mesmo destino em memória e na pasta."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    memoria = _pedir_em_memoria(exc)
    assert _coleta_retomavel_pedir(exc, tmp_path / "pedir") == memoria
    assert _coleta_retomavel_gravar(exc, tmp_path / "gravar") == memoria
    return memoria


def _pedir_em_memoria(exc: BaseException) -> str:
    """A página 2 levanta ``exc``, com a 1 baixada."""
    subiu = sobe_ou(
        exc,
        lambda: baixar_paginas_pedidas(
            None, _portal_que_falha_em(2, exc), _contagem, OpcoesDoLaco(
                tribunal="TJXX",
                ler_parcial=_parse,
                sleep_time=0,
            ),
        ),
    )
    return subiu or LINHA


def esperado_na_sequencia(exc: BaseException) -> str:
    """Como no laço de páginas, e a coleta parcial de uma busca vira a das duas, com as páginas da anterior."""
    return PARCIAL if isinstance(exc, ColetaParcialError) else esperado_na_pagina(exc)


def _baixar_em_sequencia(
    exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch
) -> str:
    """A segunda busca levanta ``exc``, com a primeira baixada."""
    buscas = {"a": lambda _parte: [_pagina(1)], "b": levantar(exc)}
    subiu = sobe_ou(
        exc,
        lambda: baixar_em_sequencia(
            buscas, lambda busca, parte: busca(parte), _parse, tribunal="TJXX", retomada=None
        ),
    )
    return subiu or LINHA


def _levantar_coleta_parcial(
    exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch
) -> str:
    """A página 2 caiu (``Timeout``), e a leitura da página 1 baixada levanta ``exc``."""
    falha_da_pagina = requests.Timeout("página 2")
    ler = levantar(exc)
    subiu = sobe_ou(exc, lambda: levantar_coleta_parcial(ler, [{"pagina": 1}], falha_da_pagina, lambda: "parcial"))
    if subiu:
        return subiu
    notas = notas_do_erro(falha_da_pagina)
    return NOTA if any("não puderam ser lidas" in nota for nota in notas) else SEM_NOTA


def _com_retomada(tmp_path: Path, rodar: Callable[[Retomada], object]) -> None:
    """``rodar`` com a pasta aberta direto (sem ``abrir_retomada``, que tem harness próprio), fechada no fim."""
    retomada = Retomada(tmp_path / "retomada", {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}})
    try:
        rodar(retomada)
    finally:
        retomada.fechar()


def _coleta_retomavel_pedir(exc: BaseException, tmp_path: Path) -> str:
    """Com ``retomada``, a página 3 levanta ``exc`` no pedido, com a 1 e a 2 gravadas."""
    subiu = sobe_ou(exc, lambda: _com_retomada(tmp_path, lambda retomada: baixar_paginas_pedidas(
        None, _portal_que_falha_em(3, exc), _contagem, OpcoesDoLaco(
            tribunal="TJXX",
            ler_parcial=_parse,
            sleep_time=0,
            retomada=retomada,
        ),
    )))
    return subiu or LINHA


def _coleta_retomavel_gravar(exc: BaseException, tmp_path: Path) -> str:
    """Com ``retomada``, a leitura da página 2 para a pasta levanta ``exc``, com a 1 gravada."""

    def ler(paginas: list[dict[str, Any]]) -> pd.DataFrame:
        if any(pagina["pagina"] == 2 for pagina in paginas):
            raise exc
        return _parse(paginas)

    subiu = sobe_ou(exc, lambda: _com_retomada(tmp_path, lambda retomada: baixar_paginas_pedidas(
        None, _PortalDePaginas(), _contagem, OpcoesDoLaco(
            tribunal="TJXX",
            ler_parcial=ler,
            sleep_time=0,
            retomada=retomada,
        ),
    )))
    return subiu or LINHA


def _abrir_retomada(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """A coleta grava as três páginas e depois levanta ``exc`` fora do laço (a falha que o laço não converte)."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    inp = _Entrada(retomada=tmp_path / "retomada")

    def baixar(retomada: Retomada | None) -> None:
        baixar_paginas_pedidas(
            None, _PortalDePaginas(), _contagem, OpcoesDoLaco(
                tribunal="TJXX",
                ler_parcial=_parse,
                sleep_time=0,
                retomada=retomada,
            ),
        )
        raise exc

    subiu = sobe_ou(exc, lambda: baixar_com_retomada(inp, tribunal="TJXX", metodo="cjsg", baixar=baixar))
    if subiu != SOBE:
        return subiu or LINHA
    notas = notas_do_erro(exc)
    return f"{SOBE}, {NOTA if any('mesma retomada=' in nota for nota in notas) else SEM_NOTA}"


# ---------------------------------------------------------------------------
# Divisão por data e auto-chunk
# ---------------------------------------------------------------------------


def _busca_que_falha_em(
    portal: _Portal, alvo: tuple[date | None, date | None, int], exc: BaseException
) -> Any:
    """A ``BuscaComTeto`` de ``tests/utils/test_divisao_por_data.py``, com ``exc`` no pedido ``alvo``."""

    def buscar(inicio: str | None, fim: str | None, pagina: int) -> dict[str, Any]:
        if (_data(inicio), _data(fim), pagina) == alvo:
            raise exc
        return portal.buscar(inicio, fim, pagina)

    return replace(_busca(portal), buscar=buscar)


@sem_avisos
def _baixar_dividindo_por_data(
    exc: BaseException, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> str:
    """A falha no meio da divisão deve ter o mesmo destino em memória e na pasta."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    monkeypatch.setattr("juscraper.utils.divisao.coleta.hoje", lambda: HOJE)
    busca = _busca_que_falha_em(_Portal(_um_por_dia(25), teto=6), _FALHA_NO_MEIO, exc)
    memoria = sobe_ou(exc, lambda: baixar_dividindo_por_data(busca, None, None))
    pasta = sobe_ou(exc, lambda: _com_retomada(
        tmp_path, lambda retomada: baixar_dividindo_por_data(busca, None, None, retomada=retomada)
    ))
    assert memoria == pasta
    return memoria or LINHA


@sem_avisos
def _baixar_o_resto(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """No portal que não corta a busca, a página 11, com os sem data, levanta ``exc`` depois de todas as janelas."""
    monkeypatch.setattr("juscraper.utils.divisao.coleta.hoje", lambda: HOJE)
    portal = _Portal([*_um_por_dia(20), {"id": 20, "data": None}], teto=100)
    busca = replace(_busca_que_falha_em(portal, (None, None, 11), exc), teto=8, acima_do_teto="tudo")
    return sobe_ou(exc, lambda: baixar_dividindo_por_data(busca, None, None)) or LINHA


@sem_avisos
def _visitar_lista(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O dia único acima do alcance não se divide: a página 2 dele levanta ``exc``, com a 1 baixada."""
    monkeypatch.setattr("juscraper.utils.divisao.coleta.hoje", lambda: HOJE)
    dia = PISO
    portal = _Portal([{"id": n, "data": dia} for n in range(10)], teto=6)
    busca = _busca_que_falha_em(portal, (dia, dia, 2), exc)
    return sobe_ou(exc, lambda: baixar_dividindo_por_data(busca, dia.isoformat(), dia.isoformat())) or LINHA


@sem_avisos
def _baixar_do_indice(exc: BaseException, _request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """O índice oferece as listas "a" e "b"; a página 1 da "b" levanta ``exc``, com a "a" baixada."""
    monkeypatch.setattr("juscraper.utils.divisao.coleta.hoje", lambda: HOJE)

    class _IndiceQueFalha(_PortalComIndice):
        def lista(self, janela: tuple[str | None, str | None], nome: str, pagina: int) -> dict:
            if (nome, pagina) == ("b", 1):
                raise exc
            return super().lista(janela, nome, pagina)

    busca = _IndiceQueFalha(_itens_em_listas(5, em_b=2), teto=6).busca()
    return sobe_ou(exc, lambda: baixar_com_teto(busca, None, None, None, OpcoesDaColeta(auto_chunk=False))) or LINHA


@sem_avisos
def _abrir_busca(exc: BaseException, request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Sem divisão, a página 1 aberta para o gancho de listas levanta ``exc``, com a 2 gravada na pasta antes."""
    tmp_path: Path = request.getfixturevalue("tmp_path")
    portal = _Portal(_um_por_dia(5), teto=20)

    def baixar(pedido: int, falha: BaseException) -> Callable[[Retomada], object]:
        busca = replace(_busca_que_falha_em(portal, (None, None, pedido), falha), listas_da_janela=lambda _p, _j: None)
        return lambda retomada: baixar_com_teto(
            busca, None, None, None, OpcoesDaColeta(auto_chunk=False, retomada=retomada)
        )

    with pytest.raises(ColetaParcialError):
        _com_retomada(tmp_path, baixar(2, requests.ConnectionError("portal caiu")))
    return sobe_ou(exc, lambda: _com_retomada(tmp_path, baixar(1, exc))) or LINHA


def _juntar_janelas(exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch) -> str:
    """Três janelas; a 1ª levanta ``exc``. O pedido das seguintes diz se o auto-chunk seguiu."""
    janelas: list[tuple[str | None, str | None]] = []

    def buscar(inicio: str | None, fim: str | None) -> pd.DataFrame:
        janelas.append((inicio, fim))
        if len(janelas) == 1:
            raise exc
        return pd.DataFrame({"id": [len(janelas)]})

    parciais: list[ColetaParcialError] = []

    def chamar() -> None:
        try:
            juntar_janelas(buscar, list(iter_date_windows("01/01/2022", "31/12/2024", max_anos=1)), "id")
        except ColetaParcialError as erro:
            if erro is exc:
                raise
            parciais.append(erro)

    subiu = sobe_ou(exc, chamar)
    if subiu:
        return subiu
    if not parciais or not any(falha[2] is exc for falha in parciais[0].falhas):
        return "sem a falha da janela"
    return LINHA if len(janelas) == 3 else ENCERRA


def _segunda_consulta_do_vinculos(
    exc: BaseException, _request: pytest.FixtureRequest, _monkeypatch: pytest.MonkeyPatch,
) -> str:
    """O ``cposg`` volta com uma linha, e a consulta do ``cpopg``, a segunda, levanta ``exc``."""
    numero = "0000001-94.2025.8.17.3320"

    def coletar(_inp: InputVinculos, grau: str) -> pd.DataFrame:
        if grau == "cpopg":
            raise exc
        return tabela_de_vinculos([{"id_cnj": numero, "tribunal": "X", "fonte": grau, "situacao": "nao_informado"}])

    return sobe_ou(exc, lambda: coletar_nos_graus(InputVinculos(processos=[numero]), coletar)) or LINHA


PONTOS: dict[str, Ponto] = {
    "utils/consulta_em_lote.py:consultar_processo": Ponto(esperado_no_lote, _consultar_processo),
    "utils/consulta_em_lote.py:linhas_de_processos": Ponto(esperado_so_propaga, _linhas_de_processos),
    "utils/lote.py:_baixar_linha": Ponto(esperado_no_lote, _baixar_linha),
    "core/pecas.py:_pedir_peca": Ponto(esperado_sem_encerramento, _pedir_peca_),
    "core/pecas.py:baixar_pecas": Ponto(esperado_so_encerra, _baixar_pecas),
    "core/waf.py:requisitar_com_renovacao": Ponto(esperado_na_renovacao_do_waf, _requisitar_com_renovacao),
    "core/token_no_navegador.py:_Chrome.token": Ponto(esperado_no_token_do_captcha, _token_do_chrome),
    "utils/pagination/laco.py:baixar_paginas_pedidas": Ponto(esperado_na_pagina, _baixar_paginas_pedidas),
    "utils/pagination/parcial.py:levantar_coleta_parcial": Ponto(
        esperado_na_leitura_do_parcial, _levantar_coleta_parcial
    ),
    "utils/pagination/sequencia.py:baixar_em_sequencia": Ponto(esperado_na_sequencia, _baixar_em_sequencia),
    "utils/pagination/retomada.py:abrir_retomada": Ponto(esperado_na_retomada, _abrir_retomada),
    "utils/divisao/coleta.py:baixar_dividindo_por_data": Ponto(esperado_na_pagina, _baixar_dividindo_por_data),
    "utils/divisao/coleta.py:_Coleta.baixar_o_resto": Ponto(esperado_na_pagina, _baixar_o_resto),
    "utils/divisao/coleta.py:_Coleta._visitar_lista": Ponto(esperado_na_pagina, _visitar_lista),
    "utils/divisao/entrada.py:_LacoComum.baixar_do_indice": Ponto(esperado_na_pagina, _baixar_do_indice),
    "utils/divisao/entrada.py:_abrir_busca": Ponto(esperado_na_pagina, _abrir_busca),
    "utils/vinculos.py:coletar_nos_graus": Ponto(esperado_na_pagina, _segunda_consulta_do_vinculos),
    "utils/janelas.py:_pedir_janela": Ponto(esperado_nas_janelas, _juntar_janelas),
}
