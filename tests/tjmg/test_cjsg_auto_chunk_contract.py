"""Contrato offline do ``auto_chunk`` do TJMG: a busca que o portal recusa é dividida por data de julgamento.

Acima do teto, o portal não lista nada: responde "muitos resultados (N)", só
com a contagem (medido em 30/11/2026: lista 4.927 resultados e recusa 5.090;
samples ``teto_listada.html`` e ``teto_recusada.html``). Abaixo dele, a janela
com acórdãos de repetitivos vem como a busca categorizada, uma lista por
categoria, e a recusa vem antes da categorização: em 30/11/2026, "dano moral"
de 01/01 a 31/03/2025 veio "muitos resultados (11.170)", e março sozinho, que
tem o acórdão de repetitivos, veio categorizado (1 e 4.140).

O portal de mentira responde com os acórdãos reais dos samples, filtrados pelas
datas da consulta (``dataJulgamentoInicial``/``Final``, em ``DD/MM/AAAA``) e
paginados por ``paginaNumero``, nas páginas reais de cada formato: a lista, a
de "muitos resultados", a categorizada e a de nenhum resultado. Só o total, o
teto (30 no lugar de 5.000) e as linhas de cada página são do teste.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjmg import download
from juscraper.courts.tjmg.parse import (
    INICIO_DO_ACORDAO,
    TJMGBuscaSemListaError,
    data_de_julgamento,
    id_do_acordao,
    total_da_busca_categorizada,
    total_de_muitos_resultados,
)
from tests._helpers import PortalComTeto, load_sample
from tests.tjmg._helpers import SEARCH_URL, add_captcha, add_dwr, add_form

TETO = 30  # múltiplo das 10 linhas por página: o teto inteiro fica ao alcance
HOJE = "2026-11-30"
_REPETITIVOS = "categorizada_repetitivos.html"

# O aviso da primeira divisão tem teste próprio; nos demais é esperado.
pytestmark = [
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning"),
    pytest.mark.usefixtures("txtcaptcha_falso"),
]


def _sample(nome: str) -> str:
    return load_sample("tjmg", f"cjsg/{nome}", encoding="iso-8859-1")


@dataclass(frozen=True)
class _Acordao:
    html: str
    data: date
    repetitivo: bool


@functools.cache
def _acordaos() -> list[_Acordao]:
    """Os acórdãos dos samples, sem repetir, do julgamento mais recente para o mais antigo (``order_by=2``)."""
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
    return re.sub(r"\d+(?= documento\(s\) encontrado\(s\))", lambda _: str(next(contagens)), _sample(
        "categorizada.html"
    ))


class _Portal(PortalComTeto):
    """O portal de mentira; ``teto_do_portal`` é onde ele passa a responder "muitos resultados"."""

    teto_do_portal = TETO
    erro_do_banco: date | None = None  # a janela que começa nesse dia responde com o ORA-20000

    def responder(self, request: requests.PreparedRequest) -> tuple[int, dict, str]:
        consulta = {chave: valor[0] for chave, valor in parse_qs(
            urlsplit(str(request.url)).query, keep_blank_values=True
        ).items()}
        self.receber(consulta)
        inicio = _data(consulta["dataJulgamentoInicial"], date.min)
        fim = _data(consulta["dataJulgamentoFinal"], date.max)
        if inicio == self.erro_do_banco:
            return 200, {}, _sample("erro_ora.html")
        na_janela = [acordao for acordao in _acordaos() if inicio <= acordao.data <= fim]
        if "listaClasse" in consulta:
            itens = [acordao for acordao in na_janela if acordao.repetitivo]
        elif "excluirRepetitivos" in consulta:
            itens = [acordao for acordao in na_janela if not acordao.repetitivo]
        elif len(na_janela) > self.teto_do_portal:
            return 200, {}, _muitos(len(na_janela))
        elif (repetitivos := sum(acordao.repetitivo for acordao in na_janela)) > 0:
            return 200, {}, _categorizada(repetitivos, len(na_janela) - repetitivos)
        else:
            itens = na_janela
        por_pagina, pagina = int(consulta["linhasPorPagina"]), int(consulta["paginaNumero"])
        return 200, {}, _lista(itens[(pagina - 1) * por_pagina:pagina * por_pagina], len(itens))


@pytest.fixture
def portal(mocker):
    estado = _Portal(mocker, download, TETO, HOJE)
    with responses.mock:
        add_form()
        add_captcha()
        add_dwr()
        responses.add_callback(responses.GET, SEARCH_URL, callback=estado.responder)
        yield estado


def _ids(blocos: list[str]) -> list[str]:
    return sorted(str(id_do_acordao(bloco)) for bloco in blocos)


def test_busca_recusada_e_dividida_por_data_e_vem_inteira(portal):
    total = len(_acordaos())
    aviso = (
        f"TJMG: a busca tem {total} resultados, e o portal não lista a busca com mais de {TETO}. Ela será "
        "dividida por data_julgamento"
    )
    with pytest.warns(UserWarning, match=re.escape(aviso)) as avisos:
        brutos = jus.scraper("tjmg").cjsg_download("dano moral")

    df = jus.scraper("tjmg").cjsg_parse(brutos)
    assert len(df) == total
    assert df["processo_interno"].notna().all()
    assert _ids([acordao.html for acordao in _acordaos()]) == _ids(
        [bloco for html in brutos for bloco in html.split(INICIO_DO_ACORDAO)[1:]]
    )
    assert len(avisos) == 1
    # A busca original vai sem data, uma vez só; a divisão vai do piso até hoje, em DD/MM/AAAA.
    assert portal.pedidos[0]["dataJulgamentoInicial"] == ""
    assert sum(pedido["dataJulgamentoInicial"] == "" for pedido in portal.pedidos) == 1
    assert portal.pedidos[1]["dataJulgamentoFinal"] == "30/11/2026"
    assert min(_data(pedido["dataJulgamentoInicial"], date.max) for pedido in portal.pedidos[1:]) == date(1990, 1, 1)
    assert all(pedido["palavras"] == "dano moral" for pedido in portal.pedidos)
    # A janela com o acórdão de repetitivos veio categorizada e foi seguida nas duas listas, a de acórdãos
    # com duas páginas e o totalLinhas lido na página 1 dela.
    assert any("listaClasse" in pedido for pedido in portal.pedidos)
    outros = [pedido for pedido in portal.pedidos if "excluirRepetitivos" in pedido]
    assert [pedido["paginaNumero"] for pedido in outros] == ["1", "2"]
    assert outros[1]["totalLinhas"] == "20"
    # Só uma sessão de captcha para a coleta inteira.
    assert sum(str(chamada.request.url).startswith(download.FORM_URL) for chamada in responses.calls) == 1


def test_datas_de_quem_chamou_limitam_a_divisao(portal):
    df = jus.scraper("tjmg").cjsg(
        "dano moral", data_julgamento_inicio="2025-01-01", data_julgamento_fim="31/12/2025"
    )

    esperados = [acordao for acordao in _acordaos() if acordao.data.year == 2025]
    assert len(df) == len(esperados) > TETO
    assert all(
        date(2025, 1, 1) <= _data(pedido["dataJulgamentoInicial"], date.min)
        and _data(pedido["dataJulgamentoFinal"], date.max) <= date(2025, 12, 31)
        for pedido in portal.pedidos
    )
    assert all(data.year == 2025 for data in df["data_julgamento"])


def test_muitos_resultados_abaixo_do_teto_medido_tambem_divide(portal):
    """O teto de 5.000 é medido entre os dois lados; a página "muitos resultados" sem lista é partida mesmo abaixo."""
    portal.teto_do_portal = TETO - 5

    df = jus.scraper("tjmg").cjsg("dano moral")

    assert len(df) == len(_acordaos())


def test_dia_acima_do_teto_nao_e_baixado_e_avisa(portal, mocker):
    """O portal não lista o dia que sozinho passa do teto: ele fica de fora, com os dois avisos."""
    mocker.patch.object(download, "MAX_RESULTS", 10)
    portal.teto_do_portal = 10
    cheios = {dia: [acordao for acordao in _acordaos() if acordao.data == dia] for dia in (
        date(2025, 1, 31), date(2025, 12, 17)
    )}

    with pytest.warns(UserWarning, match="^TJMG: ") as avisos:
        df = jus.scraper("tjmg").cjsg("dano moral")

    assert len(df) == len(_acordaos()) - sum(len(acordaos) for acordaos in cheios.values())
    mensagens = [str(aviso.message) for aviso in avisos]
    assert all(len(acordaos) > 10 for acordaos in cheios.values())
    # Um aviso só para os dois dias cheios, em ordem de data, com a contagem de cada um.
    listados = ", ".join(f"{dia} ({len(acordaos)})" for dia, acordaos in cheios.items())
    assert (
        f"TJMG: em 2 dias, os resultados passam de 10, o máximo com que o portal lista uma busca: {listados}. "
        f"Nenhum resultado desses dias foi baixado: ficaram de fora {sum(map(len, cheios.values()))} resultados. "
        "Restrinja a busca por outro filtro para alcançá-los."
    ) in mensagens
    assert any(f"as janelas de data_julgamento somaram {len(df)}" in mensagem for mensagem in mensagens)


def test_falha_depois_da_divisao_levanta_coleta_parcial_com_dataframe(portal):
    """As janelas mais recentes são baixadas; a mais antiga cai, e o erro leva as primeiras."""
    portal.falhar = lambda consulta: consulta["dataJulgamentoFinal"].endswith("/2025") and "listaClasse" in consulta

    with pytest.raises(ColetaParcialError, match="dividida por data_julgamento") as erro:
        jus.scraper("tjmg").cjsg("dano moral")

    assert isinstance(erro.value.__cause__, requests.ConnectionError)
    assert 0 < len(erro.value.resultado) < len(_acordaos())
    assert erro.value.resultado["data_julgamento"].min() >= date(2025, 12, 17)
    assert "Falta o intervalo de 1990-01-01" in str(erro.value)


def test_erro_do_banco_numa_janela_vira_coleta_parcial(portal):
    portal.erro_do_banco = date(1990, 1, 1)

    with pytest.raises(ColetaParcialError, match="dividida por data_julgamento") as erro:
        jus.scraper("tjmg").cjsg("dano moral")

    assert isinstance(erro.value.__cause__, TJMGBuscaSemListaError)
    assert "ORA-20000" in str(erro.value.__cause__)
    assert len(erro.value.resultado) > 0


def test_amostras_dos_dois_lados_do_teto():
    """Medido em 30/11/2026: 4.927 resultados listados, 5.090 recusados; ``MAX_RESULTS`` fica entre eles."""
    listada = _sample("teto_listada.html")
    recusada = _sample("teto_recusada.html")

    assert re.search(r"totalLinhas=4927\b", listada)
    assert listada.count(INICIO_DO_ACORDAO) == 10
    assert total_de_muitos_resultados(listada) is None
    assert total_de_muitos_resultados(recusada) == 5090
    assert 4927 <= download.MAX_RESULTS < 5090
    assert total_da_busca_categorizada(_sample("categorizada.html")) == 2523
    assert total_da_busca_categorizada(recusada) is None
