"""A busca grande do TJSC se divide por data de julgamento, e só a janela com falta é pedida de novo.

O portal daqui filtra pelas datas do formulário, lista do mais recente ao mais antigo, com os sem data no fim, e
repete numa página um documento da anterior quando o teste manda. Os documentos são cópias de um do sample real.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta
from typing import Any

import pytest
import responses

import juscraper as jus
from juscraper.common.datas import ler_data_br
from juscraper.courts.tjsc.download import AJAX_URL, SEARCH_URL
from tests._helpers import corpo_form_enviado, load_sample

pytestmark = pytest.mark.usefixtures("pausas")

POR_PAGINA = 10
_SAMPLE = load_sample("tjsc", "cjsg/results_normal_page_01.html", encoding="latin-1")
_INICIOS = [achado.start() for achado in re.finditer(r'<div\b[^>]*\bresultadoItem\b', _SAMPLE)]
_TOPO, _DOCUMENTO = _SAMPLE[:_INICIOS[0]], _SAMPLE[_INICIOS[0]:_INICIOS[1]]


class _Portal:
    def __init__(self, datas: list[date | None]):
        # A ordem do portal: da mais recente à mais antiga, e as sem data por último.
        self.documentos = list(enumerate(sorted(datas, key=lambda dia: dia or date.min, reverse=True)))
        self.pedidos: list[tuple[str, str, int]] = []
        self.repete_em: tuple[str, str, int] | None = None

    def responder(self, request) -> tuple[int, dict, bytes]:
        corpo = corpo_form_enviado(request)
        inicio, fim = corpo["dtDecisaoInicio"], corpo["dtDecisaoFim"]
        pagina = int(corpo["hdnPaginaAtual"])
        self.pedidos.append((inicio, fim, pagina))
        de, ate = ler_data_br(inicio) or date.min, ler_data_br(fim) or date.max
        achados = [
            numero for numero, dia in self.documentos
            if not (inicio or fim) or (dia is not None and de <= dia <= ate)
        ]
        da_pagina = achados[(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]
        if self.pedidos[-1] == self.repete_em:
            self.repete_em = None
            da_pagina[0] = achados[(pagina - 1) * POR_PAGINA - 1]
        topo = re.sub(r"\d+ documentos encontrados", f"{len(achados)} documentos encontrados", _TOPO)
        itens = [re.sub(r'id="resultado\d+"', f'id="resultado{10**29 + numero}"', _DOCUMENTO) for numero in da_pagina]
        return 200, {}, "".join([topo, *itens]).encode("latin-1")


def _ligar(portal: _Portal) -> _Portal:
    for url in (SEARCH_URL, AJAX_URL):
        responses.add_callback(responses.POST, url, callback=portal.responder)
    return portal


def _ids(paginas: list | str) -> list[int]:
    assert isinstance(paginas, list)
    return [int(achado) - 10**29 for pagina in paginas for achado in re.findall(r'id="resultado(\d{30})"', pagina)]


def _um_por_dia(n: int) -> list[date | None]:
    return [date(2025, 12, 31) - timedelta(days=i) for i in range(n)]


PERIODO: dict[str, Any] = {"data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "2025-12-31"}


@responses.activate
def test_busca_no_limite_nao_se_divide():
    portal = _ligar(_Portal(_um_por_dia(500)))

    ids = _ids(jus.scraper("tjsc").cjsg_download("dano moral", **PERIODO))

    assert sorted(ids) == list(range(500))
    assert portal.pedidos == [("01/01/2024", "31/12/2025", pagina) for pagina in range(1, 51)]


@responses.activate
def test_so_a_janela_com_falta_e_pedida_de_novo():
    datas = _um_por_dia(700)
    sem_falta = _ligar(_Portal(datas))
    jus.scraper("tjsc").cjsg_download("dano moral", **PERIODO)
    inicio, fim, _ = next(pedido for pedido in sem_falta.pedidos if pedido[2] == 2)
    responses.reset()
    portal = _ligar(_Portal(datas))
    portal.repete_em = (inicio, fim, 2)

    ids = _ids(jus.scraper("tjsc").cjsg_download("dano moral", **PERIODO))

    assert sorted(ids) == list(range(700))
    assert sorted((Counter(portal.pedidos) - Counter(sem_falta.pedidos)).elements()) == [
        (inicio, fim, 1), (inicio, fim, 2),
    ]


@responses.activate
@pytest.mark.parametrize("com_pasta", [False, True], ids=["memoria", "pasta"])
def test_sem_filtro_de_data_os_sem_julgamento_saem_do_fim_da_busca(tmp_path, com_pasta, mocker):
    """Os 13 fora das janelas (12 sem data e o de 01/01/1900) estão nas duas últimas páginas da busca sem datas.

    Com a pasta, o limite da janela sai menor: a regra é a mesma, e ler centenas de decisões só custa tempo.
    """
    datados = 60 if com_pasta else 600
    if com_pasta:
        mocker.patch("juscraper.courts.tjsc.download.LIMITE_DA_JANELA", 50)
    portal = _ligar(_Portal([*_um_por_dia(datados), date(1900, 1, 1), *[None] * 12]))
    tjsc = jus.scraper("tjsc")

    if com_pasta:
        df = tjsc.cjsg("dano moral", retomada=tmp_path)
        assert df["id_jurisprudencia"].is_unique
        assert len(df) == datados + 13
        antes = len(portal.pedidos)
        assert len(tjsc.cjsg("dano moral", retomada=tmp_path)) == datados + 13
        assert len(portal.pedidos) == antes
    else:
        assert sorted(_ids(tjsc.cjsg_download("dano moral"))) == list(range(datados + 13))

    ultima = datados // POR_PAGINA + 2
    assert [pedido for pedido in portal.pedidos if pedido[:2] == ("", "")] == [
        ("", "", 1), ("", "", ultima - 1), ("", "", ultima),
    ]


@responses.activate
def test_a_data_de_publicacao_vai_em_todas_as_janelas():
    """A busca só com a data de publicação também se divide pelo julgamento, com o filtro mantido."""
    corpos: list[dict[str, str]] = []
    portal = _Portal(_um_por_dia(600))

    def responder(request):
        corpos.append(corpo_form_enviado(request))
        return portal.responder(request)

    for url in (SEARCH_URL, AJAX_URL):
        responses.add_callback(responses.POST, url, callback=responder)

    jus.scraper("tjsc").cjsg_download(
        "dano moral", data_publicacao_inicio="2024-01-01", data_publicacao_fim="2025-12-31"
    )

    assert len({corpo["dtDecisaoInicio"] for corpo in corpos}) > 2
    assert {(corpo["dtPublicacaoInicio"], corpo["dtPublicacaoFim"]) for corpo in corpos} == {
        ("01/01/2024", "31/12/2025")
    }
