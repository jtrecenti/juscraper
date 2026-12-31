"""O aviso do período em que a busca do portal tem poucas decisões (``LACUNAS_CJSG``)."""
import contextlib
import warnings
from dataclasses import replace
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.common.exceptions import BuscaIncompletaWarning
from juscraper.common.lacunas import LacunaDaBusca, avisar_lacunas
from juscraper.utils.divisao.coleta import hoje
from tests._helpers import classe_da_sigla

pytestmark = pytest.mark.usefixtures("pausas")

_COM_LACUNA = sorted(sigla for sigla in _SCRAPERS if getattr(classe_da_sigla(sigla), "LACUNAS_CJSG", ()))
_FECHADA = LacunaDaBusca(date(2026, 10, 24), date(2026, 11, 4), date(2026, 12, 27), "havia 3 decisões")
_ABERTA = LacunaDaBusca(date(2026, 10, 9), None, date(2026, 12, 29), "não havia decisões")


def _avisos(chamar) -> list[str]:
    """Os avisos de busca incompleta de ``chamar``, que pode parar no primeiro pedido."""
    with warnings.catch_warnings(record=True) as registro:
        warnings.simplefilter("always")
        with contextlib.suppress(_PediuError):
            chamar()
    return [str(aviso.message) for aviso in registro if aviso.category is BuscaIncompletaWarning]


class _PediuError(Exception):
    """O raspador chegou ao primeiro pedido."""


def _raspador(sigla: str, mocker):
    raspador = jus.scraper(sigla)
    mocker.patch.object(type(raspador), "_request_with_retry", side_effect=_PediuError)
    mocker.patch.object(raspador.session, "send", side_effect=_PediuError)
    return raspador


@pytest.mark.parametrize(
    ("lacuna", "inicio", "fim", "alcanca"),
    [
        (_FECHADA, "2026-10-01", "2026-10-23", False),
        (_FECHADA, "2026-10-01", "24/10/2026", True),
        (_FECHADA, "2026-11-04", None, True),
        (_FECHADA, date(2026, 11, 5), None, False),
        (_FECHADA, None, None, True),
        (_ABERTA, "2020-01-01", "2026-10-08", False),
        (_ABERTA, "2027-03-01", "2027-03-31", True),
        (_ABERTA, None, None, True),
    ],
)
def test_periodo_que_toca_a_lacuna(lacuna, inicio, fim, alcanca):
    assert lacuna.alcancada(SimpleNamespace(data_julgamento_inicio=inicio, data_julgamento_fim=fim)) is alcanca


@pytest.mark.parametrize(
    ("medida", "filtros", "alcanca"),
    [
        ("publicacao", {"data_julgamento_fim": "2026-10-01"}, True),  # julgada antes, publicada dentro da lacuna
        ("publicacao", {"data_julgamento_fim": "2026-08-31"}, False),
        ("publicacao", {"data_publicacao_fim": "2026-10-23"}, False),
        ("julgamento", {"data_publicacao_inicio": "2026-11-20"}, True),  # publicada depois, julgada dentro da lacuna
        ("julgamento", {"data_publicacao_inicio": "2026-12-20"}, False),
        ("julgamento", {"data_publicacao_fim": "2026-10-23"}, False),
    ],
)
def test_filtro_pela_outra_data(medida, filtros, alcanca):
    lacuna = replace(_FECHADA, data=medida)

    assert lacuna.alcancada(SimpleNamespace(**filtros)) is alcanca


def test_basta_uma_das_datas_ficar_fora_da_lacuna():
    entrada = SimpleNamespace(data_julgamento_inicio="2026-01-01", data_publicacao_fim="2026-09-30")

    assert _avisos(lambda: avisar_lacunas("TJXX", (_ABERTA,), entrada)) == []


def test_um_aviso_so_com_as_lacunas_alcancadas():
    [mensagem] = _avisos(lambda: avisar_lacunas("TJXX", (_FECHADA, _ABERTA), SimpleNamespace()))

    assert mensagem.startswith("TJXX: ")
    assert "Em 27/12/2026, havia 3 decisões. Em 29/12/2026, não havia decisões." in mensagem
    assert "pode ter mudado" in mensagem


def test_os_tribunais_com_lacuna():
    assert _COM_LACUNA == ["tjac", "tjal", "tjam", "tjba", "tjce", "tjpb", "tjpi", "tjro", "tjrs", "tjto"]


@pytest.mark.parametrize("sigla", _COM_LACUNA)
def test_cjsg_avisa_uma_vez_antes_do_primeiro_pedido(sigla, mocker):
    raspador = _raspador(sigla, mocker)

    [mensagem] = _avisos(lambda: raspador.cjsg("dano moral", paginas=1))

    assert mensagem.startswith(f"{sigla.upper()}: ")
    assert len(_avisos(lambda: raspador.cjsg_download("dano moral", paginas=1))) == 1
    assert len(_avisos(lambda: raspador.cjsg("dano moral", count_only=True))) == 1


@pytest.mark.parametrize("sigla", _COM_LACUNA)
def test_cjsg_nao_avisa_no_periodo_anterior_as_lacunas(sigla, mocker):
    raspador = _raspador(sigla, mocker)
    vespera = min(lacuna.inicio for lacuna in raspador.LACUNAS_CJSG) - timedelta(days=31)
    data = "julgamento" if "data_julgamento_fim" in raspador.INPUT_CJSG.model_fields else "publicacao"
    filtros = {f"data_{data}_inicio": vespera - timedelta(days=30), f"data_{data}_fim": vespera}

    assert _avisos(lambda: raspador.cjsg("dano moral", paginas=1, **filtros)) == []


@pytest.mark.parametrize(
    ("filtros", "turmas", "camaras"),
    [
        ({"data_publicacao_inicio": "2026-01-01", "data_publicacao_fim": "2026-05-18"}, False, False),
        ({"data_publicacao_inicio": "2026-01-01", "data_publicacao_fim": "2026-05-19"}, True, False),
        ({"data_publicacao_inicio": "2026-06-01", "data_publicacao_fim": "2026-10-06"}, True, False),
        ({"data_publicacao_inicio": "2026-06-01", "data_publicacao_fim": "2026-10-07"}, True, True),
        ({"data_publicacao_inicio": "2026-06-01", "data_publicacao_fim": "2026-10-06", "turmas_recursais": False},
         False, False),
        ({"data_publicacao_inicio": "2026-06-01", "data_publicacao_fim": "2026-10-06", "tipo_acordaos": False},
         False, False),
        ({"turmas_recursais": False}, False, True),
        ({}, True, True),
    ],
)
def test_tjba_avisa_das_turmas_recursais_e_das_camaras_em_separado(filtros, turmas, camaras, mocker):
    raspador = _raspador("tjba", mocker)

    mensagens = _avisos(lambda: raspador.cjsg("dano moral", paginas=1, **filtros))

    assert len(mensagens) == (turmas or camaras)
    assert ("turmas recursais 1 a 5" in "".join(mensagens)) is turmas
    assert ("câmaras" in "".join(mensagens)) is camaras


@pytest.mark.parametrize(
    ("inicio", "fim", "avisa"),
    [
        ("2026-08-01", "2026-08-25", False),
        ("2026-08-01", "2026-08-26", True),
        ("2026-12-14", "2026-12-31", True),
        ("2026-12-15", "2026-12-31", False),
    ],
)
def test_tjpb_avisa_do_dia_em_que_a_carga_parou_ao_em_que_voltou(inicio, fim, avisa, mocker):
    raspador = _raspador("tjpb", mocker)
    filtros = {"data_julgamento_inicio": inicio, "data_julgamento_fim": fim}

    assert len(_avisos(lambda: raspador.cjsg("dano moral", paginas=1, **filtros))) == avisa


def test_a_contagem_do_esaj_avisa(mocker):
    raspador = _raspador("tjal", mocker)

    filtros = {"count_only": True, "data_julgamento_inicio": "2026-10-01"}

    assert len(_avisos(lambda: raspador.cjsg("dano moral", **filtros))) == 1


def test_cjpg_do_tjto_avisa(mocker):
    raspador = _raspador("tjto", mocker)

    [mensagem] = _avisos(lambda: raspador.cjpg("dano moral", paginas=1, data_julgamento_inicio="2026-11-01"))
    assert "sentença" in mensagem
    assert "acórdão" not in mensagem
    fora = {"data_julgamento_inicio": "2026-01-01", "data_julgamento_fim": "2026-03-31"}
    assert _avisos(lambda: raspador.cjpg("dano moral", paginas=1, **fora)) == []


@pytest.mark.parametrize(
    ("filtros", "tribunais"),
    [
        ({}, {"TRT10", "TRT14", "TRT16"}),
        ({"colecao": "sentencas"}, {"TRT10", "TRT14"}),
        ({"colecao": "precedentes"}, set()),
        ({"tribunais": ["TST", "TRT16"]}, {"TRT16"}),
        ({"tribunais": "TRT3"}, set()),
        ({"data_juntada_fim": "2026-03-31"}, set()),
        ({"data_juntada_inicio": "01/11/2026", "data_juntada_fim": "16/11/2026"}, {"TRT14", "TRT16"}),
    ],
)
def test_listar_decisoes_do_falcao_avisa_dos_tribunais_parados(filtros, tribunais, mocker):
    raspador = _raspador("falcao", mocker)

    mensagens = _avisos(lambda: raspador.listar_decisoes("dano moral", paginas=1, **filtros))

    assert len(mensagens) == bool(tribunais)
    assert {t for t in ("TRT10", "TRT14", "TRT16") if t in "".join(mensagens)} == tribunais


@pytest.mark.parametrize(
    ("dias_atras", "avisa"), [(None, True), (30, True), (90, False)], ids=["sem_data", "recente", "antiga"]
)
def test_cjsg_do_stm_avisa_dos_ultimos_60_dias(dias_atras, avisa, mocker):
    raspador = _raspador("stm", mocker)
    fim = None if dias_atras is None else hoje() - timedelta(days=dias_atras)
    filtros = {} if fim is None else {"data_julgamento_inicio": date(2020, 1, 1), "data_julgamento_fim": fim}

    assert len(_avisos(lambda: raspador.cjsg("deserção", paginas=1, **filtros))) == avisa
