"""O ``cjsg`` do TJRJ sem ano nem competência (#1455): uma busca por competência e, acima do teto, uma por ano."""
from __future__ import annotations

import contextlib
import sqlite3
import warnings
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, RetryExhaustedError
from juscraper.courts.tjrj import download
from juscraper.utils.pagination.pasta import BANCO, PastaRecusadaError
from tests._conferencia import resposta_do_portal
from tests._helpers import gravar_meta_da_retomada, meta_da_retomada
from tests.tjrj._cjsg import sem_formulario

CIVEL, CRIMINAL = "1", "2"


class PortalFalso:
    """``processos[competência][ano]`` é quantos processos, de uma decisão cada, o portal tem ali."""

    def __init__(
        self, processos: dict[str, dict[int, int]], falhar_em: tuple[str, int] | None = None,
        contar: Callable[[list[int]], int] = len, status: int = 500,
    ) -> None:
        self.processos = processos
        self.contar = contar
        self.status = status
        self.falhar_em = falhar_em
        self.pedidos: list[tuple[str, int]] = []

    def _codigos(self, busca: str) -> list[int]:
        competencia, anos = busca.split(":")
        inicio, fim = map(int, anos.split("-"))
        do_ano = self.processos.get(competencia, {})
        return [
            int(f"{competencia}{ano}{n:03d}")
            for ano in sorted(do_ano, reverse=True) if inicio <= ano <= fim for n in range(do_ano[ano])
        ]

    def __call__(self, _metodo: str, _url: str, **kwargs) -> requests.Response:
        busca, indice = kwargs["json"]["pageSeq"], kwargs["json"]["numPagina"]
        self.pedidos.append((busca, indice + 1))
        if (busca, indice + 1) == self.falhar_em:
            raise RetryExhaustedError(self.status, 3)
        codigos = self._codigos(busca)
        janela = codigos[10 * indice:10 * indice + 20]
        return resposta_do_portal({"d": {
            "TotalDocs": self.contar(codigos),
            "DocumentosConsulta": [{"CodDoc": c, "Decisoes": [{"CodDoc": c}]} for c in janela[:10]],
            "ResultConsulta": [{"CodDoc": c} for c in janela],
        }})


def _buscar(portal: PortalFalso, **kwargs) -> pd.DataFrame:
    with (
        sem_formulario() as abrir,
        mock.patch("juscraper.courts.tjrj.client.TJRJScraper._request_with_retry", side_effect=portal),
    ):
        df: pd.DataFrame = jus.scraper("tjrj", sleep_time=0).cjsg("dano moral", turmas_recursais=False, **kwargs)
    # O formulário é um só para todas as buscas, e a pasta completa não o pede.
    assert abrir.call_count == bool(portal.pedidos)
    return df


@pytest.fixture
def teto_de_duas_paginas(monkeypatch) -> None:
    monkeypatch.setattr(download, "TETO_PAGINAS", 2)


def _dividida() -> PortalFalso:
    """A criminal tem 35 processos, acima das 2 páginas do teto: 15 de 2026, nenhum de 2025 e 20 de 2024."""
    return PortalFalso({CIVEL: {2026: 3}, CRIMINAL: {2026: 15, 2024: 20}})


def test_sem_filtro_busca_todos_os_anos_de_cada_competencia():
    portal = PortalFalso({CIVEL: {2026: 2, 1975: 1}, CRIMINAL: {2001: 12}})

    df = _buscar(portal)

    assert portal.pedidos == [("1:1975-2026", 1), ("2:1975-2026", 1), ("2:1975-2026", 2)]
    assert df["competencia"].tolist() == ["Cível"] * 3 + ["Criminal"] * 12
    assert df["cod_documento"].is_unique


def test_paginas_valem_para_cada_competencia():
    portal = PortalFalso({CIVEL: {2026: 30}, CRIMINAL: {2026: 30}})

    df = _buscar(portal, paginas=1)

    assert portal.pedidos == [("1:1975-2026", 1), ("2:1975-2026", 1)]
    assert df["competencia"].value_counts().to_dict() == {"Cível": 10, "Criminal": 10}


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_acima_do_teto_divide_por_ano_e_avisa():
    portal = _dividida()

    with pytest.warns(UserWarning, match=r"\(origem 1, Criminal, 2024 a 2026\) tem 35 processos.*dividida por ano"):
        df = _buscar(portal, ano_inicio=2024)

    assert portal.pedidos == [
        ("1:2024-2026", 1), ("2:2024-2026", 1),
        ("2:2026-2026", 1), ("2:2026-2026", 2), ("2:2025-2025", 1), ("2:2024-2024", 1), ("2:2024-2024", 2),
    ]
    assert df["competencia"].value_counts().to_dict() == {"Criminal": 35, "Cível": 3}


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_dividida_com_o_ano_mais_antigo_vazio_nao_diz_que_nao_trouxe_decisao():
    """449, a Primeira Câmara Criminal, não está no formulário aberto; a busca tem decisões, e 2024, a última, não."""
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        _buscar(PortalFalso({CRIMINAL: {2026: 15, 2025: 15}}), ano_inicio=2024, competencia="2", orgao_codigo="449")

    textos = [str(aviso.message) for aviso in avisos]
    assert any("dividida por ano" in texto for texto in textos)
    assert not any("não trouxe decisão" in texto for texto in textos)


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_ano_que_sozinho_passa_do_teto_vem_ate_ele_com_um_aviso_so():
    portal = PortalFalso({CRIMINAL: {2026: 21, 2025: 40, 2024: 5}})

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = _buscar(portal, competencia=CRIMINAL, ano_inicio=2024)

    assert [str(a.message).split(":")[1][:22] for a in avisos] == [" a busca (origem 1, Cr", " na divisão por ano (o"]
    assert "2 ano(s) sozinho(s) passam do limite do portal (2026, 2025)" in str(avisos[1].message)
    assert len(df) == 20 + 20 + 5


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_um_ano_so_ou_paginas_nao_dividem():
    portal = PortalFalso({CRIMINAL: {2026: 35}})
    with pytest.warns(UserWarning, match="tem 4 páginas, e o portal só entrega as 2 primeiras"):
        _buscar(portal, competencia=CRIMINAL, ano_inicio=2026)
    assert portal.pedidos == [("2:2026-2026", 1), ("2:2026-2026", 2)]

    portal = _dividida()
    _buscar(portal, competencia=CRIMINAL, paginas=[1])
    assert portal.pedidos == [("2:1975-2026", 1)]


@pytest.mark.parametrize(
    ("falha", "n_linhas"), [(("2:1975-2026", 1), 3), (("2:1975-2026", 2), 13)], ids=["ao abrir", "na página 2"]
)
def test_falha_numa_competencia_devolve_as_anteriores(falha, n_linhas):
    portal = PortalFalso({CIVEL: {2026: 3}, CRIMINAL: {2026: 15}}, falhar_em=falha)

    with pytest.raises(ColetaParcialError, match="a coleta parou na busca Criminal") as erro:
        _buscar(portal)

    assert len(erro.value.resultado) == n_linhas


@pytest.mark.parametrize(("paginas", "falha"), [(1, 1), (range(2, 4), 2)], ids=["na página 1", "sem a página 1"])
def test_falha_nas_paginas_pedidas_devolve_as_da_competencia_anterior(paginas, falha):
    portal = PortalFalso(
        {CIVEL: {2026: 30}, CRIMINAL: {2026: 30}}, falhar_em=("2:1975-2026", falha), status=503
    )

    with pytest.raises(ColetaParcialError, match="a coleta parou na busca Criminal") as erro:
        _buscar(portal, paginas=paginas)

    assert set(erro.value.resultado["competencia"]) == {"Cível"}


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_total_que_cabe_no_teto_com_decisoes_que_passam_dele_divide():
    """O portal conta 20 processos (2 páginas), e a página 2, a do teto, mostra que as decisões são mais."""
    portal = PortalFalso({CRIMINAL: {2026: 15, 2025: 15}}, contar=lambda codigos: min(len(codigos), 20))

    with pytest.warns(UserWarning, match="dividida por ano"):
        df = _buscar(portal, competencia=CRIMINAL, ano_inicio=2025)

    assert len(df) == 30


def _total_abaixo_da_metade_do_teto() -> PortalFalso:
    """O portal conta 20 processos (2 páginas), e as decisões passam das 5 do teto: 30 de cada ano."""
    return PortalFalso({CRIMINAL: {2026: 30, 2025: 30}}, contar=lambda codigos: min(len(codigos), 20))


@pytest.mark.parametrize("com_pasta", [False, True])
def test_busca_que_so_se_mostra_acima_do_teto_na_ultima_pagina_divide(monkeypatch, tmp_path: Path, com_pasta):
    """Com o total abaixo da metade do teto, a busca não é sondada, e é a página do teto que a mostra cortada."""
    monkeypatch.setattr(download, "TETO_PAGINAS", 5)
    monkeypatch.setattr(download._PaginasDaBusca, "falta_processo", lambda _, dados: download._ha_mais(dados))  # noqa: SLF001 - mais processos que o total do portal falso
    portal = _total_abaixo_da_metade_do_teto()

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = _buscar(
            portal, competencia=CRIMINAL, ano_inicio=2025, **({"retomada": tmp_path} if com_pasta else {})
        )

    textos = [str(aviso.message) for aviso in avisos]
    assert "Ela será dividida por ano" in textos[0]
    assert len(textos) == 1 + com_pasta  # com a pasta, também o das páginas descartadas
    assert len(df) == 60
    assert ("2:2025-2026", 5) in portal.pedidos


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_busca_que_acaba_antes_do_teto_nao_divide(monkeypatch):
    """O HTTP 500 da página do teto, além da última, não é falha da coleta."""
    monkeypatch.setattr(download, "TETO_PAGINAS", 3)
    portal = PortalFalso({CRIMINAL: {2026: 15}}, falhar_em=("2:1975-2026", 3))

    assert len(_buscar(portal, competencia=CRIMINAL)) == 15
    assert portal.pedidos == [("2:1975-2026", 1), ("2:1975-2026", 3), ("2:1975-2026", 2)]


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_falha_ao_conferir_o_teto_devolve_as_competencias_anteriores():
    portal = PortalFalso({CIVEL: {2026: 3}, CRIMINAL: {2026: 15}}, falhar_em=("2:1975-2026", 2), status=503)

    with pytest.raises(ColetaParcialError, match="a coleta parou na busca Criminal") as erro:
        _buscar(portal)

    assert len(erro.value.resultado) == 3


def test_ano_zero_nao_vale_como_sem_filtro():
    with sem_formulario(), pytest.raises(ValueError, match="ano_inicio='0' nao existe no formulario"):
        jus.scraper("tjrj").cjsg("dano moral", ano_inicio=0)


# ---------------------------------------------------------------------- retomada


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_retomada_da_dividida_pede_so_o_que_falta(tmp_path: Path):
    with pytest.warns(UserWarning, match="dividida por ano"):
        inteira = _buscar(_dividida(), ano_inicio=2024)
    interrompida = _dividida()
    interrompida.falhar_em = ("2:2024-2024", 2)
    with pytest.warns(UserWarning, match="dividida por ano"), pytest.raises(ColetaParcialError):
        _buscar(interrompida, ano_inicio=2024, retomada=tmp_path)

    segunda = _dividida()
    df = _buscar(segunda, ano_inicio=2024, retomada=tmp_path)

    assert segunda.pedidos == [("2:2024-2024", 1), ("2:2024-2024", 2)]
    assert df["cod_documento"].tolist() == inteira["cod_documento"].tolist()
    assert df["competencia"].tolist() == inteira["competencia"].tolist()
    terceira = _dividida()
    assert _buscar(terceira, ano_inicio=2024, retomada=tmp_path).equals(df)
    assert terceira.pedidos == []


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_pasta_completa_repete_o_aviso_dos_anos_cortados_sem_rede(tmp_path: Path):
    processos = {CRIMINAL: {2026: 21, 2025: 5}}
    for esperados in (4, 0):  # a busca inteira, as 2 de 2026 e a de 2025; depois, nada
        portal = PortalFalso(processos)
        with warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            _buscar(portal, competencia=CRIMINAL, ano_inicio=2025, retomada=tmp_path)
        assert "passam do limite do portal (2026)" in str(avisos[-1].message)
        assert len(portal.pedidos) == esperados


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_falha_num_ano_avisa_do_anterior_cortado():
    portal = PortalFalso({CRIMINAL: {2026: 40, 2025: 5}}, falhar_em=("2:2025-2025", 1), status=503)

    with (
        pytest.warns(UserWarning, match=r"passam do limite do portal \(2026\)"),
        pytest.warns(UserWarning, match="Ela será dividida por ano"),
        pytest.raises(ColetaParcialError, match="a coleta parou na busca 2025") as erro,
    ):
        _buscar(portal, competencia=CRIMINAL, ano_inicio=2025)

    assert len(erro.value.resultado) == 20


def test_retomada_nao_sonda_de_novo_a_pagina_do_teto(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(download, "TETO_PAGINAS", 4)
    filtros = {"competencia": CRIMINAL, "retomada": tmp_path}
    sondas = []
    for falhar_em in (3, None):
        portal = PortalFalso({CRIMINAL: {2026: 25}}, falhar_em=("2:1975-2026", falhar_em) if falhar_em else None)
        with pytest.raises(ColetaParcialError) if falhar_em else contextlib.nullcontext():
            _buscar(portal, **filtros)
        sondas.append(portal.pedidos.count(("2:1975-2026", 4)))

    assert sondas == [1, 0]


@pytest.mark.usefixtures("teto_de_duas_paginas")
def test_busca_que_passou_do_teto_desde_a_sessao_anterior_recomeca_dividida(tmp_path: Path):
    antes = PortalFalso({CRIMINAL: {2026: 10, 2025: 8}}, falhar_em=("2:2025-2026", 2))
    with pytest.raises(ColetaParcialError):
        _buscar(antes, competencia=CRIMINAL, ano_inicio=2025, retomada=tmp_path)

    with (
        pytest.warns(UserWarning, match="Ela será dividida por ano"),
        pytest.warns(UserWarning, match=r"as 1 página\(s\) da busca sem divisão"),
    ):
        df = _buscar(
            PortalFalso({CRIMINAL: {2026: 14, 2025: 8}}), competencia=CRIMINAL, ano_inicio=2025, retomada=tmp_path
        )

    assert len(df) == 22
    assert df["cod_documento"].is_unique


@pytest.mark.usefixtures("teto_de_duas_paginas")
@pytest.mark.parametrize("contar", [len, lambda codigos: min(len(codigos), 20)], ids=["pelo total", "o total esconde"])
def test_pasta_que_a_versao_anterior_cortou_no_teto_recomeca_dividida(tmp_path: Path, monkeypatch, contar):
    def portal() -> PortalFalso:
        return PortalFalso({CRIMINAL: {2026: 15, 2024: 20}}, contar=contar)

    filtros = {"competencia": CRIMINAL, "ano_inicio": 2024, "retomada": tmp_path}
    with monkeypatch.context() as antes:  # a versão sem divisão
        antes.setattr(download.ColetaDoCjsg, "_passa_do_teto", lambda *_: False)
        antes.setattr(download, "_cortada_na_pasta", lambda _: False)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)  # os da versão sem divisão não são o assunto
            assert len(_buscar(portal(), **filtros)) == 20
    with contextlib.closing(sqlite3.connect(tmp_path / BANCO)) as conn, conn:
        conn.execute("UPDATE partes SET concluida = 0")
        conn.execute("UPDATE unidades SET cursor = '3' WHERE numero = 2")

    with (
        pytest.warns(UserWarning, match="Ela será dividida por ano"),
        pytest.warns(UserWarning, match=r"as 2 página\(s\) da busca sem divisão"),
    ):
        assert len(_buscar(portal(), **filtros)) == 35


def _como_a_versao_anterior(pasta: Path, **filtros: object) -> None:
    """A identidade que a versão anterior gravava, com o vazio como ``None``."""
    identidade = meta_da_retomada(pasta, "identidade")
    identidade["busca"].update(filtros)
    gravar_meta_da_retomada(pasta, "identidade", identidade)


def test_pasta_do_padrao_antigo_e_recusada(tmp_path: Path):
    """Sem filtro, a versão anterior guardava só a cível do ano corrente."""
    _buscar(PortalFalso({CIVEL: {2026: 3}}), retomada=tmp_path)
    _como_a_versao_anterior(tmp_path, ano_inicio=None, competencia=None)

    portal = PortalFalso({CIVEL: {2026: 3}})
    with pytest.raises(PastaRecusadaError, match="ano_inicio, competencia"):
        _buscar(portal, retomada=tmp_path)
    assert portal.pedidos == []


def test_pasta_antiga_com_ano_e_competencia_continua(tmp_path: Path):
    """Com os dois filtros, a busca é a mesma de antes: a pasta segue valendo."""
    filtros = {"competencia": CIVEL, "ano_inicio": 2026, "ano_fim": 2026}
    _buscar(PortalFalso({CIVEL: {2026: 3}}), **filtros, retomada=tmp_path)

    portal = PortalFalso({CIVEL: {2026: 3}})
    assert len(_buscar(portal, **filtros, retomada=tmp_path)) == 3
    assert portal.pedidos == []
