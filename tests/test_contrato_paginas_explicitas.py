"""``paginas`` explícito no ``cjsg``: página repetida uma vez só e página além do total sem pedido.

Contrato comum dos portais JSON (TJRN e TJRO, Elasticsearch, total em
``hits.total``; TJRS, Solr, ``numFound``; TJPA, ``data.totalPages``; TJBA, GraphQL, ``pageCount``; TJES,
``total_pages``; TJPB, ``total``; TJPE, cabeçalho ``X-Total-Count``) e dos HTML (TJSC, total no cabeçalho de toda
página; TJPI, contagem "de um total de N"), como já valia para
TJMG, TJRJ, TJTO e o eSAJ. A menor página pedida sai primeiro, porque é dela
que vem o total (como no TJTO); as demais saem na ordem pedida. Os samples são
respostas reais: a busca "dano moral" tem 69.440 resultados no TJRN e 23.109
no TJSC, 10 por página, e 100 páginas no TJPA. Os ``alem_do_total`` de TJBA e
TJPB e TJRO são a resposta a uma página além do total (65, 40 e 72 páginas) e
dentro do teto de 10.000 resultados desses portais, que tem os contratos no fim
do arquivo.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from functools import partial
from unittest.mock import patch

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.courts.tjpe.download import SEARCH_URL as TJPE_SEARCH_URL
from tests._contrato_paginas_explicitas import (
    BUSCAS,
    MODULOS_COM_TETO,
    PORTAIS,
    _pagina_da_query,
    _pagina_tjpe,
    _registrar_busca,
    _sample,
)
from tests._helpers import corpo_da_pagina, load_sample, pasta_da_retomada

# TJBA e TJRO dividem por data a busca acima do teto; sem a divisão, param nele, como o TJPB.
SEM_DIVISAO_POR_DATA = {"tjba": {"auto_chunk": False}, "tjpb": {"auto_chunk": False}, "tjro": {"auto_chunk": False}}


def _paginas_pedidas(tribunal: str) -> list[int]:
    """As páginas das buscas, na ordem dos pedidos."""
    paginas = (PORTAIS[tribunal][1](chamada.request) for chamada in responses.calls)
    return [pagina for pagina in paginas if pagina is not None]


@pytest.mark.parametrize("tribunal", list(PORTAIS))
@responses.activate
def test_repetida_e_alem_do_total_sem_pedido(tribunal, mocker, caplog):
    mocker.patch("time.sleep")
    registrar, _, alem = PORTAIS[tribunal]
    registrar()

    with caplog.at_level(logging.WARNING, logger=f"juscraper.{tribunal}"):
        brutos = jus.scraper(tribunal).cjsg_download("dano moral", paginas=[3, 2, 3, alem])

    assert _paginas_pedidas(tribunal) == [2, 3]
    assert len(brutos) == 2
    assert f"{tribunal.upper()}: página {alem} fora do intervalo" in caplog.text


@pytest.mark.parametrize("tribunal", list(PORTAIS))
@responses.activate
def test_so_paginas_alem_do_total_pede_so_a_menor(tribunal, mocker):
    """Só a menor página é pedida, para ler o total; nenhuma linha volta."""
    mocker.patch("time.sleep")
    registrar, _, alem = PORTAIS[tribunal]
    registrar()

    brutos = jus.scraper(tribunal).cjsg_download("dano moral", paginas=[alem, alem + 1])

    assert _paginas_pedidas(tribunal) == [alem]
    assert brutos == []


@pytest.mark.parametrize("tribunal", list(BUSCAS))
@responses.activate
def test_menor_pagina_volta_na_posicao_pedida(tribunal, mocker):
    """A menor página é pedida antes das outras, mas o retorno segue a ordem de ``paginas``."""
    mocker.patch("time.sleep")
    pagina_2 = _sample(tribunal, "results_normal_page_02")
    outra = _sample(tribunal, "results_normal_page_01")
    corpos = {2: pagina_2, 4: corpo_da_pagina(outra, 4), 5: corpo_da_pagina(outra, 5)}
    _registrar_busca(tribunal, corpo_de=corpos.__getitem__)

    brutos = jus.scraper(tribunal).cjsg_download("dano moral", paginas=[5, 2, 4])

    esperado = [corpos[5], pagina_2, corpos[4]]
    assert _paginas_pedidas(tribunal) == [2, 5, 4]
    assert brutos == (esperado if BUSCAS[tribunal][2] == "html" else [json.loads(corpo) for corpo in esperado])


# Por portal: o registro das respostas normais, com várias páginas (TJBA, TJPB e
# TJRO registram em ``PORTAIS`` a resposta além do total).
REGISTRO_NORMAL: dict[str, Callable[[], None]] = {
    tribunal: partial(_registrar_busca, tribunal) if tribunal in MODULOS_COM_TETO else registrar
    for tribunal, (registrar, _, _) in PORTAIS.items()
}


def _registrar_com_falha(tribunal: str, pagina_que_falha: int, registrar: Callable[[], None] | None = None) -> None:
    """Registra a busca do portal (``registrar``, ou a normal) com a ``pagina_que_falha`` respondendo 500."""
    pagina_de = PORTAIS[tribunal][1]
    add_callback = responses.add_callback

    def com_falha(metodo, url, callback, **kwargs):
        def responder(request):
            return (500, {}, "") if pagina_de(request) == pagina_que_falha else callback(request)

        add_callback(metodo, url, callback=responder, **kwargs)

    with patch.object(responses, "add_callback", com_falha):
        (registrar or REGISTRO_NORMAL[tribunal])()


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize("tribunal", list(PORTAIS))
@responses.activate
def test_falha_no_meio_levanta_coleta_parcial_com_o_que_o_cjsg_devolveria(tribunal, metodo, mocker):
    """Antes, a falha da página 3 descartava a página 2 já baixada; só TJMG, TJPR, TJRS e TJTO a guardavam.

    O ``cjsg_download`` devolve as páginas brutas, mas o ``resultado`` do erro
    é o mesmo DataFrame do ``cjsg``: é o tipo anotado em ``ColetaParcialError``.
    """
    mocker.patch("time.sleep")
    _registrar_com_falha(tribunal, 3)
    scraper = jus.scraper(tribunal)

    with pytest.raises(ColetaParcialError, match=rf"^{tribunal.upper()}: a página 3 falhou") as erro:
        getattr(scraper, metodo)("dano moral", paginas=[2, 3, 4])

    assert erro.value.__cause__ is not None
    assert erro.value.falhas == [(None, None, erro.value.__cause__)]
    assert "faltam as páginas [3, 4]" in str(erro.value)
    so_a_2 = scraper.cjsg("dano moral", paginas=[2])
    assert not so_a_2.empty
    pd.testing.assert_frame_equal(erro.value.resultado, so_a_2)


@pytest.mark.parametrize("tribunal", ["tjba", "tjpa", "tjpb", "tjpe", "tjro"])
@responses.activate
def test_busca_abaixo_do_teto_com_auto_chunk_guarda_as_paginas_como_o_laco_comum(tribunal, mocker):
    """Com ``paginas=None`` e ``auto_chunk``, a busca que cabe no teto não é dividida e segue a mesma regra.

    Antes, a falha da página 3 subia crua e perdia as páginas 1 e 2; com
    ``paginas`` explícito ou ``auto_chunk=False``, o laço comum já as guardava.
    """
    mocker.patch("time.sleep")
    _registrar_com_falha(tribunal, 3, PORTAIS[tribunal][0])
    scraper = jus.scraper(tribunal)

    with pytest.raises(ColetaParcialError, match=rf"^{tribunal.upper()}: a página 3 falhou") as erro:
        scraper.cjsg_download("dano moral")

    assert erro.value.falhas == [(None, None, erro.value.__cause__)]
    assert "faltam as páginas range(3, " in str(erro.value)
    assert "que podem ser pedidas de novo com paginas=." in str(erro.value)
    pd.testing.assert_frame_equal(erro.value.resultado, scraper.cjsg("dano moral", paginas=[1, 2]))


def _registrar_tres_paginas(tribunal: str) -> None:
    """Registra a busca do portal com total de 3 páginas (abaixo do teto, sem precisar baixar dezenas de páginas)."""
    if tribunal == "tjpe":
        corpo = json.dumps(json.loads(load_sample("tjpe", "cjsg/results_normal_page_01.json"))["corpo"])
        responses.add_callback(
            responses.GET,
            TJPE_SEARCH_URL,
            callback=lambda request: (
                200, {"X-Total-Count": "300"}, corpo_da_pagina(corpo, _pagina_tjpe(request)),
            ),
            content_type="application/json",
        )
        return
    if tribunal == "tjpa":
        dados = json.loads(_sample("tjpa", "janela_abaixo_do_teto"))
        dados["data"]["totalPages"] = 3
        dados["data"]["totalElements"] = 3 * len(dados["data"]["content"])
        _registrar_busca("tjpa", corpo_de=partial(corpo_da_pagina, json.dumps(dados)))
        return
    dados = json.loads(_sample(tribunal, "alem_do_total"))
    *caminho, campo = MODULOS_COM_TETO[tribunal]._RESPOSTA.itens  # noqa: SLF001 - caminho declarado no download
    destino, origem = dados, json.loads(_sample(tribunal, "results_normal_page_02"))
    for chave in caminho:
        destino, origem = destino[chave], origem[chave]
    destino[campo] = origem[campo]
    if tribunal == "tjba":
        dados["data"]["filter"]["pageCount"] = 3
        dados["data"]["filter"]["itemCount"] = 3 * len(origem[campo])
    elif tribunal == "tjpb":
        dados["total"] = 3 * len(origem[campo])
    elif tribunal == "tjro":
        dados["hits"]["total"] = {"value": 3 * len(origem[campo]), "relation": "eq"}
    _registrar_busca(tribunal, corpo_de=partial(corpo_da_pagina, json.dumps(dados)))


@pytest.mark.parametrize("tribunal", ["tjba", "tjpa", "tjpb", "tjpe", "tjro"])
@responses.activate
def test_busca_abaixo_do_teto_com_auto_chunk_grava_a_pasta_do_laco_comum(tribunal, mocker, tmp_path):
    """A página 1 decide: com ``auto_chunk``, a busca que cabe no teto faz os pedidos e grava a pasta de ``False``.

    Antes, ela ia inteira à divisão, que a gravava por janela e fixava o fim
    da divisão no manifesto; só o portal com índice (TJMG e a consulta antiga do TJPE) decidia pela
    página 1.
    """
    mocker.patch("time.sleep")
    _registrar_tres_paginas(tribunal)
    scraper = jus.scraper(tribunal)
    scraper.cjsg_download("dano moral", auto_chunk=False, retomada=tmp_path / "sem")
    sem_auto_chunk = _paginas_pedidas(tribunal)
    responses.calls.reset()

    scraper.cjsg_download("dano moral", retomada=tmp_path / "com")

    assert _paginas_pedidas(tribunal) == sem_auto_chunk
    unidades, divisao = pasta_da_retomada(tmp_path / "com")
    assert (unidades, divisao) == pasta_da_retomada(tmp_path / "sem")
    assert divisao is None


@responses.activate
def test_tjes_cjpg_segue_o_mesmo_contrato(mocker, caplog):
    """O ``cjpg`` do TJES usa o download do ``cjsg``, com ``core=pje1g``."""
    mocker.patch("time.sleep")
    corpo = load_sample("tjes", "cjpg/results_normal_page_02.json")
    responses.add_callback(
        responses.GET,
        BUSCAS["tjes"][1],
        callback=lambda request: (200, {}, corpo_da_pagina(corpo, _pagina_da_query(request))),
        content_type="application/json",
    )

    with caplog.at_level(logging.WARNING, logger="juscraper.tjes"):
        brutos = jus.scraper("tjes").cjpg_download("dano moral", paginas=[3, 2, 3, 10**6])

    assert _paginas_pedidas("tjes") == [2, 3]
    assert len(brutos) == 2
    assert "TJES: página 1000000 fora do intervalo" in caplog.text


@pytest.mark.parametrize("tribunal", list(MODULOS_COM_TETO))
@pytest.mark.parametrize("paginas", [[1, 1001], range(1, 10**7), 1001])
@responses.activate
def test_pagina_alem_do_teto_levanta_sem_pedido(tribunal, paginas):
    """TJBA, TJPB e TJRO respondem com erro além dos 10.000 resultados; a página não chega a ser pedida."""
    with pytest.raises(ValueError, match=r"só entrega as 1000 primeiras páginas"):
        jus.scraper(tribunal).cjsg_download("dano moral", paginas=paginas)

    assert len(responses.calls) == 0


@pytest.mark.parametrize("tribunal", list(MODULOS_COM_TETO))
@responses.activate
def test_todas_as_paginas_param_no_teto_com_aviso(tribunal, mocker):
    """``paginas=None`` sem divisão por data numa busca acima do teto baixa até ele e avisa.

    O teto é reduzido para o teste. Com ``auto_chunk=True`` a busca é dividida por data
    (``tests/<tribunal>/test_cjsg_auto_chunk_contract.py``).
    """
    mocker.patch("time.sleep")
    mocker.patch.object(MODULOS_COM_TETO[tribunal], "MAX_RESULTS", 30)
    _registrar_busca(tribunal)

    with pytest.warns(UserWarning, match=r"só entrega as 3 primeiras"):
        brutos = jus.scraper(tribunal).cjsg_download("dano moral", **SEM_DIVISAO_POR_DATA.get(tribunal, {}))

    assert _paginas_pedidas(tribunal) == [1, 2, 3]
    assert len(brutos) == 3


@pytest.mark.parametrize("tribunal", list(MODULOS_COM_TETO))
@responses.activate
def test_ultima_pagina_do_teto_e_pedida(tribunal, mocker):
    mocker.patch("time.sleep")
    _registrar_busca(tribunal)

    brutos = jus.scraper(tribunal).cjsg_download("dano moral", paginas=[1000])

    assert _paginas_pedidas(tribunal) == [1000]
    assert len(brutos) == 1
