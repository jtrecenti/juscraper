"""O tamanho da página que cada raspador pede de verdade: o maior que o portal serve com folga.

Menos páginas são menos pedidos ao portal. Os demais testes offline pedem páginas do tamanho dos samples (fixture
``paginas_dos_samples``), e uma mudança no tamanho só reprovaria aqui.
"""
from __future__ import annotations

import copy
import json
from urllib.parse import parse_qsl, urlparse

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.comunica_cnj.download import BASE_URL as COMUNICA_URL
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.stm.download import BASE_URL as STM_URL
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.tjdft.download import BASE_URL as TJDFT_URL
from juscraper.courts.tjes.download import BASE_URL as TJES_BASE
from juscraper.courts.tjgo.download import build_cjsg_payload as build_payload_tjgo
from juscraper.courts.tjgo.schemas import InputCJSGTJGO
from juscraper.courts.tjmg.schemas import InputCJPGTJMG, InputCJSGTJMG
from juscraper.courts.tjro.download import BASE_URL as TJRO_URL
from juscraper.courts.tjto.download import BASE_URL as TJTO_URL
from juscraper.courts.trf3.cjsg_download import build_cjsg_payload
from juscraper.courts.trf3.cjsg_schemas import InputCJSGTRF3
from juscraper.utils.pagination.retomada import Retomada
from tests._helpers import load_sample, meta_da_retomada

TJES_URL = f"{TJES_BASE}/search"

pytestmark = pytest.mark.usefixtures("pausas")


@pytest.fixture(autouse=True)
def paginas_dos_samples() -> None:
    """Desliga o tamanho dos samples: aqui vale o do pacote."""


def _campos(pedido: requests.PreparedRequest) -> dict[str, str]:
    """Os campos do pedido: o corpo JSON, o formulário ou, no GET, a query."""
    if pedido.method == "GET":
        return dict(parse_qsl(urlparse(str(pedido.url)).query))
    corpo = pedido.body.decode() if isinstance(pedido.body, bytes) else str(pedido.body)
    if corpo.startswith("{"):
        return {campo: str(valor) for campo, valor in json.loads(corpo).items()}
    return dict(parse_qsl(corpo))


@pytest.mark.parametrize(
    ("tribunal", "metodo", "url", "campos", "tamanho"),
    [
        ("stm", "cjsg", STM_URL, ("rows", "start"), 200),
        ("stm", "listar_sessoes", EPROC_URL, ("length", "start"), 1000),
        ("tjro", "cjsg", TJRO_URL, ("size", "from"), 100),
        ("tjto", "cjsg", TJTO_URL, ("rows", "start"), 100),
        ("tjto", "cjpg", TJTO_URL, ("rows", "start"), 100),
    ],
)
@responses.activate
def test_tamanho_e_inicio_da_pagina_3(tribunal, metodo, url, campos, tamanho):
    """A página 3 começa depois de duas páginas do tamanho pedido; o 404 encerra a busca no primeiro pedido."""
    responses.add(responses.GET, url, status=404)
    responses.add(responses.POST, url, status=404)
    busca = {} if metodo == "listar_sessoes" else {"pesquisa": "dano moral"}

    with pytest.raises(requests.HTTPError):
        getattr(jus.scraper(tribunal), metodo)(paginas=[3], **busca)

    enviados = _campos(responses.calls[0].request)
    assert [enviados[campo] for campo in campos] == [str(tamanho), str(2 * tamanho)]


@pytest.mark.parametrize(
    ("tribunal", "metodo", "url", "campo", "tamanho"),
    [
        ("comunica_cnj", "listar_comunicacoes", COMUNICA_URL, "itensPorPagina", 1000),
        ("tjdft", "cjsg", TJDFT_URL, "tamanho", 40),
        ("tjes", "cjpg", TJES_URL, "per_page", 250),
        ("tjes", "cjsg", TJES_URL, "per_page", 250),
    ],
)
@responses.activate
def test_tamanho_padrao_de_quem_deixa_escolher(tribunal, metodo, url, campo, tamanho):
    """Sem o parâmetro, vai o maior tamanho medido; nestes portais a página vai pelo número, e não pelo início."""
    responses.add(responses.GET, url, status=404)
    responses.add(responses.POST, url, status=404)

    with pytest.raises(requests.HTTPError):
        getattr(jus.scraper(tribunal), metodo)("dano moral", paginas=1)

    assert _campos(responses.calls[0].request)[campo] == str(tamanho)


def test_trf3_pede_o_maior_tamanho_do_formulario():
    assert build_cjsg_payload(InputCJSGTRF3(pesquisa="medicamento"))["opcaoQtdePagina"] == "50"


def test_tjgo_e_tjmg_pedem_o_maior_tamanho_do_formulario():
    assert build_payload_tjgo(InputCJSGTJGO(pesquisa="dano moral"), 1, "")["qtdeItensPagina"] == b"50"
    assert InputCJSGTJMG(pesquisa="dano moral").tamanho_pagina == 50
    assert InputCJSGTJMG(pesquisa="dano moral", base="monocraticas").tamanho_pagina == 50
    assert InputCJPGTJMG(pesquisa="dano moral").tamanho_pagina == 50


@pytest.mark.parametrize("base", ["turmas_recursais", "turmas_recursais_pje"])
def test_turmas_recursais_do_tjmg_seguem_com_10_por_pagina(base):
    """O portal repete decisões entre as páginas, e as de 50 trazem menos decisões diferentes (#1335)."""
    assert InputCJSGTJMG(pesquisa="dano moral", base=base).tamanho_pagina == 10
    assert InputCJSGTJMG(pesquisa="dano moral", base=base, tamanho_pagina=50).tamanho_pagina == 50


@responses.activate
def test_tjro_baixa_250_decisoes_em_3_pedidos():
    """Com 10 por página seriam 25 pedidos."""
    sample = json.loads(load_sample("tjro", "cjsg/results_normal_page_01.json"))
    modelo = sample["hits"]["hits"][0]

    def responder(pedido):
        busca = json.loads(pedido.body)
        pagina = copy.deepcopy(sample)
        pagina["hits"]["total"]["value"] = 250
        pagina["hits"]["hits"] = [
            {**modelo, "_id": f"{i}-PJESG"} for i in range(busca["from"], min(busca["from"] + busca["size"], 250))
        ]
        return 200, {}, json.dumps(pagina)

    responses.add_callback(responses.POST, TJRO_URL, callback=responder, content_type="application/json")

    df = jus.scraper("tjro").cjsg("dano moral")

    assert len(df) == 250
    assert len(responses.calls) == 3


@pytest.mark.parametrize(
    ("tribunal", "metodo", "tamanho_antigo"),
    [
        ("stm", "cjsg", 100),
        ("stm", "listar_sessoes", 100),
        ("tjpa", "cjsg", 25),
        ("tjro", "cjsg", 10),
        ("tjto", "cjpg", 20),
        ("tjto", "cjsg", 20),
    ],
)
@responses.activate
def test_pasta_com_paginas_do_tamanho_antigo_e_recusada_antes_da_rede(tmp_path, tribunal, metodo, tamanho_antigo):
    """A pasta da versão anterior não diz o tamanho das páginas; seguir nela pularia decisões."""
    busca = {} if metodo == "listar_sessoes" else {"pesquisa": "dano moral"}
    raspador = jus.scraper(tribunal)
    nova = tmp_path / "nova"
    with pytest.raises(requests.exceptions.ConnectionError):  # sem resposta registrada: só cria a pasta
        getattr(raspador, metodo)(retomada=nova, **busca)
    identidade = meta_da_retomada(nova, "identidade")
    assert identidade["busca"].pop("tamanho_pagina") > tamanho_antigo
    antiga = Retomada(tmp_path / "antiga", identidade, None)
    antiga.gravar(1, pd.DataFrame({"processo": ["1"]}), None)
    antiga.fechar()
    responses.calls.reset()

    with pytest.raises(PastaRecusadaError, match="tamanho_pagina"):
        getattr(raspador, metodo)(retomada=tmp_path / "antiga", **busca)

    assert len(responses.calls) == 0
