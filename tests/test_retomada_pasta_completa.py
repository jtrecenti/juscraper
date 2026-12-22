"""Pasta completa volta sem requisição: a trava do contrato de ``docs/_dev/retomada.md``.

Para cada método público com ``retomada=``, uma coleta pequena num portal de mentira grava a pasta, a mesma chamada
é repetida e não pode pedir nada ao portal: nem a página, nem a sessão, nem o formulário, nem a lista de opções.
O furo que ela fecha é o do download que abre a busca antes do laço de páginas, que sozinho não pediria nada (o
TRF3, o TJRR, o TJRJ e o TJMG faziam isso, e nenhum outro teste olhava a segunda chamada).

Cada método de ``METODOS`` tem um destes três lugares:

- ``CENARIOS``: o portal de mentira montado aqui, que reaproveita os dos contratos do tribunal;
- ``COBERTOS``: um teste de outro arquivo que já grava a pasta e confere que a repetição não pede nada, com o nome
  dele (o laço de itens, ``test_lote_interrompido_retoma_so_o_que_falta_e_da_o_mesmo_resultado``);
- ``SEM_CENARIO``: o motivo de não haver portal simulado. É dívida, e não isenção: ligação nova de ``retomada``
  entra em ``CENARIOS`` ou ``COBERTOS``, e a que sai de ``SEM_CENARIO`` ganha o cenário.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts.tjes import download as tjes_download
from juscraper.courts.tjmg import download as tjmg_download
from tests import test_contrato_paginas_explicitas as portais
from tests._esaj.cjsg import add_get as esaj_add_get
from tests._esaj.cjsg import add_post as esaj_add_post
from tests._helpers import corpo_da_pagina, load_sample
from tests.schemas._registro import INPUT_SCHEMAS, resolve
from tests.tjmg._helpers import SEARCH_URL as TJMG_SEARCH_URL
from tests.tjmg._helpers import add_captcha, add_dwr, add_form
from tests.tjmg.test_cjsg_auto_chunk_contract import HOJE, TETO
from tests.tjmg.test_cjsg_auto_chunk_contract import _Portal as _PortalTJMG
from tests.tjpr._helpers import add_ementa_completa as tjpr_add_ementa_completa
from tests.tjpr._helpers import add_home as tjpr_add_home
from tests.tjpr._helpers import add_search_page as tjpr_add_search_page
from tests.tjrj import test_cjsg_contract as tjrj
from tests.tjrr import test_cjsg_contract as tjrr
from tests.tjrr._helpers import add_get_initial, add_page_2_ajax
from tests.trf3._cjsg_mock import add_page as trf3_add_page
from tests.trf3._cjsg_mock import add_search as trf3_add_search

pytestmark = [
    pytest.mark.filterwarnings("ignore:.*Ela será dividida por:UserWarning"),
    pytest.mark.usefixtures("txtcaptcha_falso"),  # o do TJMG; nos demais, não é usado
]

Chamada = Callable[[Path], Any]


@pytest.fixture(autouse=True)
def _sem_tls_navegador_no_cjsg_do_trf3(monkeypatch):
    """Como ``tests/trf3/conftest.py``: o ``cjsg`` não monta o adapter de TLS e o ``responses`` intercepta."""
    monkeypatch.setattr("juscraper.courts.trf3.cjsg_download.montar_tls_navegador", lambda *_: None)


class Cenario(NamedTuple):
    """``registrar(mocker)`` põe o portal de mentira no ``responses`` e devolve a chamada com a pasta."""

    registrar: Callable[[Any], Chamada]


def _trf3(_mocker) -> Chamada:
    from tests.trf3.test_cjsg_contract import SEMESTRE, _semestre  # noqa: PLC0415 - o módulo importa o conftest do TRF3

    trf3_add_search(_semestre("medicamento"), "results_normal_page_01.html")
    trf3_add_page(2, "results_normal_page_02.html")
    return lambda pasta: jus.scraper("trf3", sleep_time=0).cjsg(
        "medicamento", paginas=range(1, 3), retomada=pasta, **SEMESTRE
    )


def _tjrr(_mocker) -> Chamada:
    add_get_initial()
    tjrr._add_post_initial("cjsg/step_02_search.html")  # noqa: SLF001 - o portal de mentira do contrato do TJRR
    add_page_2_ajax()
    return lambda pasta: jus.scraper("tjrr", sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)


def _tjrj(_mocker) -> Chamada:
    filtros = {"ano_inicio": "2024", "ano_fim": "2024"}
    tjrj._add_form_get()  # noqa: SLF001 - o portal de mentira do contrato do TJRJ
    tjrj._add_form_post("dano moral", page_seq=1, **filtros)  # noqa: SLF001
    tjrj._add_xhr(0, "xhr_page_01.json", page_seq=1)  # noqa: SLF001
    tjrj._add_xhr(1, "xhr_page_02.json", page_seq=1)  # noqa: SLF001
    return lambda pasta: jus.scraper("tjrj", sleep_time=0).cjsg(
        "dano moral", ano_inicio=2024, ano_fim=2024, paginas=range(1, 3), retomada=pasta
    )


def _tjmg(mocker) -> Chamada:
    """A busca sem data passa do teto e é dividida: a pasta completa tem janelas e avisos a repetir."""
    estado = _PortalTJMG(mocker, tjmg_download, TETO, HOJE)
    add_form()
    add_captcha()
    add_dwr()
    responses.add_callback(responses.GET, TJMG_SEARCH_URL, callback=estado.responder)
    return lambda pasta: jus.scraper("tjmg", sleep_time=0).cjsg("dano moral", retomada=pasta)


def _portal_de_uma_url(sigla: str, metodo: str = "cjsg") -> Cenario:
    """Os portais JSON ou HTML de uma URL só de ``test_contrato_paginas_explicitas.py``, as páginas 1 e 2."""

    def registrar(_mocker) -> Chamada:
        portais.PORTAIS[sigla][0]()
        raspador = jus.scraper(sigla, sleep_time=0)
        return lambda pasta: getattr(raspador, metodo)("dano moral", paginas=[1, 2], retomada=pasta)

    return Cenario(registrar)


def _esaj_cjsg(sigla: str) -> Cenario:
    """O ``cjsg`` dos eSAJ de ``tests/_esaj/cjsg.py`` (menos o TJSP, que tem o POST dele): o POST e as páginas 1 e 2."""

    def registrar(_mocker) -> Chamada:
        esaj_add_post(sigla, "dano moral")
        for pagina in (1, 2):
            esaj_add_get(sigla, pagina, f"cjsg/results_normal_page_0{pagina}.html")
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)

    return Cenario(registrar)


def _tjes_cjpg(_mocker) -> Chamada:
    """O ``cjpg`` do TJES usa o download do ``cjsg``, com ``core=pje1g``."""
    corpo = load_sample("tjes", "cjpg/results_normal_page_02.json")
    responses.add_callback(
        responses.GET,
        f"{tjes_download.BASE_URL}/search",
        callback=lambda request: (200, {}, corpo_da_pagina(corpo, portais._pagina_da_query(request))),  # noqa: SLF001
        content_type="application/json",
    )
    return lambda pasta: jus.scraper("tjes", sleep_time=0).cjpg_download("dano moral", paginas=[3, 2], retomada=pasta)


def _tjpr(_mocker) -> Chamada:
    tjpr_add_home()
    for pagina in (1, 2):
        tjpr_add_search_page("dano moral", pagina, f"cjsg/results_normal_page_0{pagina}.html")
    tjpr_add_ementa_completa()
    return lambda pasta: jus.scraper("tjpr", sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)


CENARIOS: dict[tuple[str, str], Cenario] = {
    ("trf3", "cjsg"): Cenario(_trf3),
    ("tjrr", "cjsg"): Cenario(_tjrr),
    ("tjrj", "cjsg"): Cenario(_tjrj),
    ("tjmg", "cjsg"): Cenario(_tjmg),
    **{(sigla, "cjsg"): _portal_de_uma_url(sigla) for sigla in portais.PORTAIS},
    **{(sigla, "cjsg"): _esaj_cjsg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    ("tjpr", "cjsg"): Cenario(_tjpr),
    ("tjes", "cjpg"): Cenario(_tjes_cjpg),
}

_LOTE = "test_retomada_contract.py::test_lote_interrompido_retoma_so_o_que_falta_e_da_o_mesmo_resultado"
_CJSG_DE_PASTA = "test_retomada_contract.py::test_cjsg_retoma_da_ultima_pagina_e_reabre_sem_rede"

COBERTOS: dict[tuple[str, str], str] = {
    ("tjsp", "cpopg"): _LOTE,
    ("tjsp", "cposg"): _LOTE,
    ("tjmg", "cposg"): _LOTE,
    ("trf1", "cpopg"): _LOTE,
    ("trf6", "cpopg"): _LOTE,
    ("jusbr", "cpopg"): _LOTE,
    ("tjms", "baixar_acordaos"): _LOTE,
    ("pdpj", "documentos"): _LOTE,
    ("stm", "cjsg"): _CJSG_DE_PASTA,
    ("tjdft", "cjsg"): _CJSG_DE_PASTA,
    ("tjsp", "cjsg"): "tjsp/test_cjsg_retomada_contract.py::test_cjsg_completo_nao_abre_a_busca_de_novo",
    ("stf", "listar_decisoes"): (
        "stf/test_listar_decisoes_retomada_contract.py::test_interrupcao_e_retomada_sem_repetir_paginas"
    ),
    ("falcao", "listar_decisoes"): (
        "falcao/test_listar_decisoes_retomada_contract.py::"
        "test_interrupcao_e_retomada_sem_repetir_dao_a_coleta_sem_retomada"
    ),
    ("comunica_cnj", "listar_comunicacoes"): (
        "comunica_cnj/test_listar_comunicacoes_retomada_contract.py::test_paginas_pedidas_com_retomada_dao_a_mesma_tabela"
    ),
    ("pdpj", "pesquisa"): "pdpj/test_pesquisa_retomada_contract.py::test_busca_concluida_nao_e_pedida_de_novo",
}

# Dívida de cenário, por família: cada uma vira uma sessão que monta o portal simulado e fecha o furo que ele mostrar.
_ITENS = (
    "laço de itens sem portal simulado aqui: o laço não pede o item gravado, mas o que o download pede antes dele "
    "(sessão, token, login) ainda não é conferido"
)
_ESAJ_ITENS = "download do eSAJ por item (cpopg, acórdão, sentença) sem portal simulado de pasta completa"
_CJSG_SEM_MOCK = "cjsg/cjpg paginado sem portal simulado reaproveitável de duas páginas"
_STM = "método do STM sem portal simulado de pasta completa (a pasta completa do cjsg está em COBERTOS)"

SEM_CENARIO: dict[tuple[str, str], str] = {
    **dict.fromkeys(
        [
            ("tjac", "baixar_acordaos_por_processo"), ("tjal", "baixar_acordaos_por_processo"),
            ("tjam", "baixar_acordaos_por_processo"), ("tjsp", "baixar_acordaos_por_processo"),
            ("tjce", "baixar_acordaos"), ("tjsp", "baixar_acordaos"),
            ("tjms", "baixar_sentencas"), ("tjsp", "baixar_sentencas"),
            ("tjac", "cpopg"), ("tjal", "cpopg"), ("tjam", "cpopg"), ("tjce", "cpopg"),
        ],
        _ESAJ_ITENS,
    ),
    **dict.fromkeys(
        [("tjms", "cjpg"), ("tjsp", "cjpg"), ("tjmt", "cjsg"),
         ("tjto", "cjsg"), ("tjto", "cjpg")],
        _CJSG_SEM_MOCK,
    ),
    **dict.fromkeys(
        [("stm", "baixar_inteiros_teores"), ("stm", "baixar_modais"), ("stm", "listar_processos"),
         ("stm", "listar_sessoes"), ("stm", "movimentacoes"), ("stm", "pautas")],
        _STM,
    ),
    **dict.fromkeys(
        [("trf1", "cposg"), ("trf3", "cpopg"), ("trf3", "cposg"), ("trf5", "cpopg"), ("tjpe", "cpopg"),
         ("pdpj", "cpopg"), ("pdpj", "existe"), ("pdpj", "movimentos"), ("pdpj", "partes"),
         ("pdpj", "download_documents"), ("jusbr", "download_documents"), ("tse", "baixar_inteiros_teores")],
        _ITENS,
    ),
    ("datajud", "listar_processos"): (
        "busca por cursor, uma parte por alias: o teste do contrato confere o alias concluído, não a pasta inteira"
    ),
}


def _metodos_com_retomada() -> list[tuple[str, str]]:
    return sorted(
        chave for chave, (modulo, classe) in INPUT_SCHEMAS.items() if "retomada" in resolve(modulo, classe).model_fields
    )


METODOS = _metodos_com_retomada()


def test_todo_metodo_com_retomada_tem_cenario_cobertura_ou_motivo():
    listados = [*CENARIOS, *COBERTOS, *SEM_CENARIO]
    repetidos = sorted({chave for chave in listados if listados.count(chave) > 1})
    assert not repetidos, f"Método em mais de uma lista de tests/test_retomada_pasta_completa.py: {repetidos}"
    faltam = sorted(set(METODOS) - set(listados))
    assert not faltam, (
        "Método com retomada= sem a trava de pasta completa (docs/_dev/retomada.md): monte o cenário em CENARIOS, "
        f"aponte o teste que a confere em COBERTOS ou registre o motivo em SEM_CENARIO. {faltam}"
    )
    fora = sorted(set(listados) - set(METODOS))
    assert not fora, f"Método sem retomada= em alguma lista de tests/test_retomada_pasta_completa.py: {fora}"


@pytest.mark.parametrize("chave", list(CENARIOS), ids=[".".join(chave) for chave in CENARIOS])
@responses.activate
def test_pasta_completa_volta_sem_requisicao(chave, mocker, tmp_path):
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave].registrar(mocker)
    pasta = tmp_path / "pasta"

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        gravada = chamar(pasta)
        assert responses.calls, "a coleta que grava a pasta tem de pedir algo ao portal"
        responses.calls.reset()

        repetida = chamar(pasta)

    assert not responses.calls, [f"{c.request.method} {c.request.url}" for c in responses.calls]
    assert repetida.equals(gravada) if isinstance(gravada, pd.DataFrame) else repetida == gravada
