"""A busca com data e sem termo do TJPB, que o portal filtra por ``dt_teor``, a data do documento.

O portal de mentira filtra por ``dt_teor`` e, como o real, não a manda no
resultado: ela só está no registro de cada documento
(``/api/jurisprudencia/view/<id>``). A ``dt_ementa`` das decisões fica fora da
janela ou vazia, como em 119 de 120 monocráticas da medição de 25/12/2026.
"""
import json
import re
import warnings
from datetime import date, datetime, timedelta
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, RetryExhaustedError
from juscraper.courts.tjpb.download import BASE_URL, SEARCH_URL
from tests.tjpb._helpers import add_get_classes

JANELA: dict[str, Any] = {"data_julgamento_inicio": "2025-08-01", "data_julgamento_fim": "2025-08-10"}


def _dia(texto: str) -> date:
    return datetime.strptime(texto, "%d/%m/%Y").date()  # noqa: DTZ007 - data sem hora


class _Portal:
    def __init__(self, datas: list[date], *, falhar_no_dia: str = "", falhar_na_pagina: int = 0):
        self.teor = {f"{n:020d}": dia for n, dia in enumerate(datas)}
        self.falhar_no_dia = falhar_no_dia
        self.falhar_na_pagina = falhar_na_pagina
        self.sem_registro: set[str] = set()
        self.quebrados: dict[str, tuple[int, dict, str]] = {}
        self.buscas: list[tuple[str, str, int]] = []
        self.registros: list[str] = []
        add_get_classes()
        responses.add_callback(responses.POST, SEARCH_URL, callback=self._buscar, content_type="application/json")
        responses.add_callback(
            responses.GET, re.compile(re.escape(f"{BASE_URL}/api/jurisprudencia/view/")), callback=self._registro,
            content_type="application/json",
        )

    def _buscar(self, request):
        corpo = json.loads(request.body)
        filtro, pagina = corpo["jurisprudencia"], corpo["page"]
        self.buscas.append((filtro["dt_inicio"], filtro["dt_fim"], pagina))
        if self.falhar_no_dia and filtro["dt_inicio"] == filtro["dt_fim"] == self.falhar_no_dia:
            return (500, {}, "")
        if pagina == self.falhar_na_pagina:
            return (500, {}, "")
        hits = [
            {"_id": id_, "numero_processo": id_, "ementa": "x", "dt_ementa": "08/10/2025" if int(id_) % 2 else None}
            for id_, dia in self.teor.items()
            if _dia(filtro["dt_inicio"]) <= dia <= _dia(filtro["dt_fim"])
        ]
        return (200, {}, json.dumps({"total": len(hits), "hits": hits[(pagina - 1) * 10 : pagina * 10]}))

    def _registro(self, request):
        id_ = request.url.rsplit("/", 1)[-1]
        self.registros.append(id_)
        if id_ in self.quebrados:
            return self.quebrados[id_]
        if id_ in self.sem_registro:
            return (200, {}, json.dumps({"_id": id_, "found": False}))
        return (200, {}, json.dumps({"_id": id_, "_source": {"dt_teor": f"{self.teor[id_]:%d/%m/%Y}"}}))


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


def _um_por_dia(n: int) -> list[date]:
    return [date(2025, 8, 1) + timedelta(days=i % 10) for i in range(n)]


@responses.activate
def test_com_uma_decisao_por_dia_ou_mais_busca_um_dia_por_vez():
    portal = _Portal(_um_por_dia(25))

    df = jus.scraper("tjpb").cjsg("", **JANELA)

    assert dict(zip(df["id_documento"], df["data_documento"], strict=True)) == portal.teor
    assert not portal.registros
    assert len(portal.buscas) == 11  # a página 1 do período e uma por dia


@responses.activate
def test_com_menos_decisoes_que_dias_le_a_data_no_registro_de_cada_uma():
    portal = _Portal([date(2025, 8, 2), date(2025, 8, 9), date(2025, 8, 9)])
    portal.sem_registro = {f"{2:020d}"}

    df = jus.scraper("tjpb").cjsg("", **JANELA)

    assert df["data_documento"].tolist()[:2] == [date(2025, 8, 2), date(2025, 8, 9)]
    assert df["data_documento"].isna().tolist() == [False, False, True]
    assert len(portal.buscas) == 1
    assert portal.registros == list(portal.teor)


@responses.activate
@pytest.mark.parametrize("opcao", [{"paginas": 1}, {"auto_chunk": False}])
def test_sem_a_busca_inteira_nao_ha_pedido_a_mais_nem_linha_descartada(opcao):
    portal = _Portal(_um_por_dia(10))

    df = jus.scraper("tjpb").cjsg("", **JANELA, **opcao)

    assert len(df) == 10
    assert df["data_documento"].isna().all()
    assert (len(portal.buscas), portal.registros) == (1, [])


@responses.activate
def test_termo_so_de_espacos_filtra_pela_ementa_e_mantem_a_conferencia():
    portal = _Portal(_um_por_dia(10))

    df = jus.scraper("tjpb").cjsg(" ", **JANELA)

    assert df.empty  # a dt_ementa do portal de mentira fica fora da janela
    assert (len(portal.buscas), portal.registros) == (1, [])


@responses.activate
def test_janela_de_um_dia_traz_a_data_tambem_com_paginas():
    portal = _Portal([date(2025, 8, 1)] * 12)

    df = jus.scraper("tjpb").cjsg(
        "", paginas=1, data_julgamento_inicio="01/08/2025", data_julgamento_fim="01/08/2025"
    )

    assert df["data_documento"].tolist() == [date(2025, 8, 1)] * 10
    assert (len(portal.buscas), portal.registros) == (1, [])


@responses.activate
def test_retomada_continua_do_dia_que_falhou(tmp_path):
    portal = _Portal(_um_por_dia(25), falhar_no_dia="05/08/2025")
    tjpb = jus.scraper("tjpb", politica={"cjsg": {"max_retries": 1}})

    with pytest.raises(ColetaParcialError) as erro:
        tjpb.cjsg("", **JANELA, retomada=tmp_path / "coleta")
    assert erro.value.resultado["data_documento"].min() == date(2025, 8, 6)

    portal.falhar_no_dia = ""
    portal.buscas.clear()
    df = tjpb.cjsg("", **JANELA, retomada=tmp_path / "coleta")

    assert dict(zip(df["id_documento"], df["data_documento"], strict=True)) == portal.teor
    assert len(portal.buscas) == 5  # de 05/08 a 01/08


@responses.activate
@pytest.mark.parametrize(("n", "dias"), [(110, 100), (110, 200)])
def test_acima_de_100_requisicoes_avisa(n, dias):
    inicio = date(2025, 1, 1)
    _Portal([inicio + timedelta(days=i % dias) for i in range(n)])

    with pytest.warns(UserWarning, match=r"requisições.*auto_chunk=False") as avisos:
        df = jus.scraper("tjpb").cjsg(
            "", data_julgamento_inicio=inicio, data_julgamento_fim=inicio + timedelta(days=dias - 1)
        )

    assert len(avisos) == 1
    assert df["data_documento"].notna().all()
    assert len(df) == n


@responses.activate
@pytest.mark.parametrize("resposta", [(500, {}, ""), (200, {}, json.dumps({"_id": f"{0:020d}", "_source": {}}))])
def test_registro_que_falha_deixa_a_data_vazia_com_aviso_e_nao_para_a_busca(resposta):
    portal = _Portal([date(2025, 8, 2), date(2025, 8, 9)])
    portal.quebrados = {f"{0:020d}": resposta}

    with pytest.warns(UserWarning, match=f"a data do documento {0:020d} não pôde ser lida"):
        df = jus.scraper("tjpb").cjsg("", **JANELA)

    assert df["data_documento"].isna().tolist() == [True, False]


@responses.activate
def test_bloqueio_no_registro_para_a_coleta():
    portal = _Portal([date(2025, 8, 2), date(2025, 8, 9)])
    portal.quebrados = {f"{0:020d}": (429, {}, "")}

    with pytest.raises(RetryExhaustedError):
        jus.scraper("tjpb").cjsg("", **JANELA)


@responses.activate
def test_total_que_cresce_durante_a_coleta_nao_deixa_a_data_vazia():
    """20 dias com 19 decisões; antes da página 2 entra outra, e o total chega ao número de dias."""
    portal = _Portal([date(2025, 8, 1 + n) for n in range(19)])
    original = portal._buscar  # noqa: SLF001 - o portal de mentira é deste módulo

    def crescer(request):
        if json.loads(request.body)["page"] == 2:
            portal.teor[f"{99:020d}"] = date(2025, 8, 20)
        return original(request)

    responses.remove(responses.POST, SEARCH_URL)
    responses.add_callback(responses.POST, SEARCH_URL, callback=crescer, content_type="application/json")

    df = jus.scraper("tjpb").cjsg("", data_julgamento_inicio="2025-08-01", data_julgamento_fim="2025-08-20")

    assert len(df) == 20
    assert df["data_documento"].notna().all()


def _coletar_como_antes(mocker, pasta, **kwargs):
    """A coleta de uma versão anterior, sem a divisão em dias."""
    remendo = mocker.patch("juscraper.utils.divisao.busca.BuscaComTeto.divide_em_dias", return_value=False)
    try:
        return jus.scraper("tjpb", politica={"cjsg": {"max_retries": 1}}).cjsg("", **JANELA, retomada=pasta, **kwargs)
    finally:
        mocker.stop(remendo)


@responses.activate
@pytest.mark.parametrize("teto", [10, 10_000])
def test_pasta_completa_de_versao_anterior_nao_repete_decisao(mocker, tmp_path, teto):
    """Dividida pelo teto (10) ou no laço comum, a pasta volta com as mesmas linhas, sem nenhuma busca."""
    mocker.patch("juscraper.courts.tjpb.download.MAX_RESULTS", teto)
    portal = _Portal(_um_por_dia(25))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # o da primeira divisão tem teste próprio
        antes = _coletar_como_antes(mocker, tmp_path / "coleta")
    portal.buscas.clear()

    df = jus.scraper("tjpb").cjsg("", **JANELA, retomada=tmp_path / "coleta")

    assert sorted(df["id_documento"]) == sorted(antes["id_documento"]) == sorted(portal.teor)
    assert not portal.buscas


@responses.activate
def test_pasta_incompleta_de_versao_anterior_segue_sem_descartar_paginas(mocker, tmp_path):
    portal = _Portal(_um_por_dia(25), falhar_na_pagina=3)
    with pytest.raises(ColetaParcialError):
        _coletar_como_antes(mocker, tmp_path / "coleta")
    portal.falhar_na_pagina = 0
    portal.buscas.clear()

    df = jus.scraper("tjpb").cjsg("", **JANELA, retomada=tmp_path / "coleta")

    assert sorted(df["id_documento"]) == sorted(portal.teor)
    assert [pagina for *_, pagina in portal.buscas][-1] == 3
    assert len(portal.buscas) <= 2
