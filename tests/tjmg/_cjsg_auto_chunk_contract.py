"""O que outros testes usam de ``test_cjsg_auto_chunk_contract.py``, fora dele para não os acoplar."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import responses

from juscraper.courts.tjmg import download
from juscraper.courts.tjmg.parse import INICIO_DO_ACORDAO, data_de_julgamento, id_do_acordao
from tests._helpers import CasoAutoChunk, PortalComTeto, load_sample
from tests.tjmg._helpers import SEARCH_URL, TAMANHO_DOS_SAMPLES, add_captcha, add_dwr

TETO = 30  # múltiplo das 10 linhas por página: o teto inteiro fica ao alcance

HOJE = "2026-11-30"

_REPETITIVOS = "categorizada_repetitivos.html"


def _sample(nome: str) -> str:
    return load_sample("tjmg", f"cjsg/{nome}", encoding="iso-8859-1")


@dataclass(frozen=True)
class _Acordao:
    html: str
    data: date
    repetitivo: bool


def _acordaos() -> list[_Acordao]:
    """Os acórdãos dos samples, sem repetir, do julgamento mais recente para o mais antigo (``order_by=2``).

    Sem cache: lê com ``data_de_julgamento`` e ``id_do_acordao`` do pacote, e o mutmut, que roda cada mutante num
    processo filho, veria a leitura do código original guardada no pai.
    """
    amostras = (
        "results_normal_page_01.html",
        "results_normal_page_02.html",
        "single_page.html",
        "categorizada_acordaos_page_01.html",
        "categorizada_acordaos_page_02.html",
        _REPETITIVOS,
    )
    por_id: dict[str | None, _Acordao] = {}
    for nome in amostras:
        for bloco in _sample(nome).split(INICIO_DO_ACORDAO)[1:]:
            data = data_de_julgamento(bloco)
            assert data is not None
            por_id[id_do_acordao(bloco)] = _Acordao(bloco, data, nome == _REPETITIVOS)
    return sorted(por_id.values(), key=lambda acordao: acordao.data, reverse=True)


def _data(texto: str | None, vazio: date) -> date:
    return datetime.strptime(texto, "%d/%m/%Y").date() if texto else vazio  # noqa: DTZ007 - data sem hora


def _lista(acordaos: list[_Acordao], total: int) -> str:
    """A página da lista com ``acordaos``, no cabeçalho real e com o ``totalLinhas`` da lista."""
    if not acordaos:
        return _sample("no_results.html")
    cabecalho = _sample("results_normal_page_01.html").split(INICIO_DO_ACORDAO, 1)[0]
    html = cabecalho + "".join(INICIO_DO_ACORDAO + acordao.html for acordao in acordaos)
    return re.sub(r"totalLinhas=\d+", f"totalLinhas={total}", html)


def _muitos(total: int) -> str:
    return _sample("muitos_resultados.html").replace("muitos resultados (11.170)", f"muitos resultados ({total})")


def _categorizada(repetitivos: int, outros: int) -> str:
    contagens = iter((repetitivos, outros))
    return re.sub(
        r"\d+(?= documento\(s\) encontrado\(s\))", lambda _: str(next(contagens)), _sample("categorizada.html")
    )


class _Portal(PortalComTeto):
    """O portal de mentira; ``teto_do_portal`` é onde ele passa a responder "muitos resultados"."""

    teto_do_portal = TETO
    erro_do_banco: date | None = None  # a janela que começa nesse dia responde com o ORA-20000
    dias_alem_do_fim = 0  # a janela fechada traz também os acórdãos desses dias depois do fim
    repetitivos_nos_demais = False  # a lista dos demais acórdãos traz também os de repetitivos

    def responder(self, request: requests.PreparedRequest) -> tuple[int, dict, str]:
        consulta = {
            chave: valor[0]
            for chave, valor in parse_qs(urlsplit(str(request.url)).query, keep_blank_values=True).items()
        }
        self.receber(consulta)
        inicio = _data(consulta["dataJulgamentoInicial"], date.min)
        fim = _data(consulta["dataJulgamentoFinal"], date.max)
        if fim != date.max:
            fim += timedelta(days=self.dias_alem_do_fim)
        if inicio == self.erro_do_banco:
            return 200, {}, _sample("erro_ora.html")
        na_janela = [acordao for acordao in _acordaos() if inicio <= acordao.data <= fim]
        if "listaClasse" in consulta:
            itens = [acordao for acordao in na_janela if acordao.repetitivo]
        elif "excluirRepetitivos" in consulta:
            itens = [acordao for acordao in na_janela if self.repetitivos_nos_demais or not acordao.repetitivo]
        elif len(na_janela) > self.teto_do_portal:
            return 200, {}, _muitos(len(na_janela))
        elif (repetitivos := sum(acordao.repetitivo for acordao in na_janela)) > 0:
            return 200, {}, _categorizada(repetitivos, len(na_janela) - repetitivos)
        else:
            itens = na_janela
        por_pagina, pagina = int(consulta["linhasPorPagina"]), int(consulta["paginaNumero"])
        return 200, {}, _lista(itens[(pagina - 1) * por_pagina : pagina * por_pagina], len(itens))


def _portal(mocker):
    estado = _Portal(mocker, download, TETO, HOJE)
    with responses.mock:
        add_captcha()
        add_dwr()
        responses.add_callback(responses.GET, SEARCH_URL, callback=estado.responder)
        yield estado


portal = pytest.fixture(_portal, name="portal")

AUTO_CHUNK = CasoAutoChunk(
    "tjmg",
    _portal,
    "data_julgamento",
    datas=lambda consulta: (
        _data(consulta["dataJulgamentoInicial"], date.min),
        _data(consulta["dataJulgamentoFinal"], date.max),
    ),
    janela=(
        {
            "data_julgamento_inicio": "2025-01-01",
            "data_julgamento_fim": "31/12/2025",
            "tamanho_pagina": TAMANHO_DOS_SAMPLES,
        },
        sum(acordao.data.year == 2025 for acordao in _acordaos()),
    ),
    teto=None,
    # Cai a lista de repetitivos das janelas de 2025: a busca não chega aos anos anteriores.
    falha=(
        lambda consulta: consulta["dataJulgamentoFinal"].endswith("/2025") and "listaClasse" in consulta,
        {"tamanho_pagina": TAMANHO_DOS_SAMPLES},
        51,
    ),
)
