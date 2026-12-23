"""Pasta completa volta sem requisição: a coleta já completa de ``retomada=`` só lê a pasta.

Todo método público com ``retomada`` está em uma de três listas: ``CENARIOS`` (um portal simulado grava a pasta, a
chamada se repete e ``responses.calls`` tem de ficar vazio), ``COBERTOS`` (outro teste já confere a repetição sem
requisição, com o nome dele) ou ``SEM_CENARIO`` (o motivo de não haver portal simulado: dívida declarada, e não
isenção). Para cada método de ``METODOS``, uma coleta pequena grava a pasta, a mesma chamada é repetida e não pode pedir
nada ao portal: nem a página, nem a sessão, nem o formulário, nem a lista de opções, nem o token. O raspador que pede
algo antes do laço (``coleta_completa`` antes de abrir a busca, ou o pedido de preparo dentro do primeiro pedido de
página) só o pede quando há página a pedir.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.courts.tjmg import download as tjmg_download
from juscraper.courts.trf1.client import APLICACAO_2G as TRF1_APLICACAO_2G
from juscraper.courts.trf3.download import BASE_URL_1G, BASE_URL_2G
from juscraper.courts.tse.download import INTEIRO_TEOR_URL
from tests import _contrato_paginas_explicitas as portais
from tests import _pje_api
from tests._esaj._cpopg_familia_contract import CNJS as CNJ_DO_CPOPG
from tests._esaj._cpopg_familia_contract import registrar_busca as esaj_registrar_busca
from tests._esaj._portal_cjpg import PortalFalso as PortalCjpgEsaj
from tests._esaj.cjsg import add_get as esaj_add_get
from tests._esaj.cjsg import add_post as esaj_add_post
from tests._helpers import PDF_FALSO, corpo_da_pagina, load_sample, load_sample_bytes, registrar_rota_acordao
from tests.datajud._listar_processos_retomada_contract import CNJ_TJMG, CNJ_TJSP
from tests.datajud._listar_processos_retomada_contract import TAMANHO as DATAJUD_TAMANHO
from tests.datajud._listar_processos_retomada_contract import _Indice as _IndiceDataJud
from tests.jusbr import _retomada_contract as jusbr
from tests.pdpj import _pdpj_retomada_contract as pdpj
from tests.pdpj._raspador import METODOS_DE_LISTA
from tests.schemas._registro import INPUT_SCHEMAS, resolve
from tests.stm import _inteiro_teor_contract as stm_inteiro_teor
from tests.stm import _modais_contract as stm_modais
from tests.stm import _movimentacoes_contract as stm_movs
from tests.stm import _processos_contract as stm_processos
from tests.stm import _sessoes_contract as stm_sessoes
from tests.tjac._acordao_contract import CNJ as TJAC_PROCESSO
from tests.tjal._acordao_contract import APELACAO as TJAL_PROCESSO
from tests.tjal._acordao_contract import JULGAMENTO as TJAL_JULGAMENTO
from tests.tjam._acordao_contract import APELACAO as TJAM_PROCESSO
from tests.tjam._acordao_contract import JULGAMENTO as TJAM_JULGAMENTO
from tests.tjmg._cjsg_auto_chunk_contract import HOJE, TETO
from tests.tjmg._cjsg_auto_chunk_contract import _Portal as _PortalTJMG
from tests.tjmg._helpers import SEARCH_URL as TJMG_SEARCH_URL
from tests.tjmg._helpers import add_captcha, add_dwr, add_form
from tests.tjms import _cjpg_contract as tjms_cjpg
from tests.tjmt._cjsg_contract import API_URL as TJMT_API_URL
from tests.tjpe import _cpopg_contract as tjpe
from tests.tjpr._helpers import add_ementa_completa as tjpr_add_ementa_completa
from tests.tjpr._helpers import add_home as tjpr_add_home
from tests.tjpr._helpers import add_search_page as tjpr_add_search_page
from tests.tjrj import _cjsg as tjrj
from tests.tjrr import _cjsg_contract as tjrr
from tests.tjrr._helpers import add_get_initial, add_page_2_ajax
from tests.tjsp import _acordao_contract as tjsp_acordao
from tests.tjsp import _sentenca_contract as tjsp_sentenca
from tests.tjto._cjsg_contract import _add_post as tjto_add_post
from tests.trf1 import _cposg_contract as trf1_cposg
from tests.trf3 import _api as trf3_api
from tests.trf3._cjsg_mock import add_page as trf3_add_page
from tests.trf3._cjsg_mock import add_search as trf3_add_search
from tests.trf5 import _cpopg as trf5_cpopg

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso")  # o do TJMG; nos demais, não é usado

Chamada = Callable[[Path], Any]


def _trf3(mocker) -> Chamada:
    """Como ``tests/trf3/conftest.py``: o ``cjsg`` não monta o adapter de TLS e o ``responses`` intercepta."""
    mocker.patch("juscraper.courts.trf3.cjsg_download.montar_tls_navegador", return_value=None)
    from tests.trf3._cjsg_contract import SEMESTRE, _semestre  # noqa: PLC0415 - o módulo importa o conftest do TRF3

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
    tjrj.add_form_get()
    tjrj.add_form_post("dano moral", page_seq=1, **filtros)
    tjrj.add_xhr(0, "xhr_page_01.json", page_seq=1)
    tjrj.add_xhr(1, "xhr_page_02.json", page_seq=1)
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


def _portal_de_uma_url(sigla: str, metodo: str = "cjsg") -> Callable[[Any], Chamada]:
    """Os portais JSON ou HTML de uma URL só de ``test_contrato_paginas_explicitas.py``, as páginas 1 e 2."""

    def registrar(_mocker) -> Chamada:
        portais.PORTAIS[sigla][0]()
        raspador = jus.scraper(sigla, sleep_time=0)
        return lambda pasta: getattr(raspador, metodo)("dano moral", paginas=[1, 2], retomada=pasta)

    return registrar


def _esaj_cjsg(sigla: str) -> Callable[[Any], Chamada]:
    """O ``cjsg`` dos eSAJ de ``tests/_esaj/cjsg.py`` (menos o TJSP, que tem o POST dele): o POST e as páginas 1 e 2."""

    def registrar(_mocker) -> Chamada:
        esaj_add_post(sigla, "dano moral")
        for pagina in (1, 2):
            esaj_add_get(sigla, pagina, f"cjsg/results_normal_page_0{pagina}.html")
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)

    return registrar


def _tjes_cjpg(_mocker) -> Chamada:
    """O ``cjpg`` do TJES usa o download do ``cjsg``, com ``core=pje1g``."""
    corpo = load_sample("tjes", "cjpg/results_normal_page_02.json")
    portais._registrar_busca("tjes", corpo_de=partial(corpo_da_pagina, corpo))  # noqa: SLF001 - a busca falsa do contrato de páginas
    return lambda pasta: jus.scraper("tjes", sleep_time=0).cjpg_download("dano moral", paginas=[3, 2], retomada=pasta)


def _esaj_cjpg(sigla: str) -> Callable[[Any], Chamada]:
    """O ``cjpg`` do eSAJ de ``tests/_esaj/_portal_cjpg.py``: a busca e as páginas 1 e 2 de 10 decisões."""

    def registrar(_mocker) -> Chamada:
        PortalCjpgEsaj(sigla, [{1: list(range(10)), 2: list(range(10, 20))}], total=20)
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cjpg("dano moral", paginas=range(1, 3), retomada=pasta)

    return registrar


def _tjto(metodo: str) -> Callable[[Any], Chamada]:
    """O ``cjsg`` e o ``cjpg`` do TJTO: o POST de ``consulta.php`` de cada página (``start`` 0 e 20)."""

    def registrar(_mocker) -> Chamada:
        instancia = {"cjsg": "2", "cjpg": "1"}[metodo]
        for start in (0, 20):
            tjto_add_post(
                "dano moral", start=start, sample_path=f"{metodo}/results_normal_page_0{start // 20 + 1}.html",
                instancia=instancia,
            )
        return lambda pasta: getattr(jus.scraper("tjto", sleep_time=0), metodo)(
            "dano moral", paginas=range(1, 3), retomada=pasta
        )

    return registrar


def _tjmt(_mocker) -> Chamada:
    """O ``cjsg`` do TJMT: a API de uma URL só, com os 20 acórdãos do sample em duas páginas de 10."""
    resultados = json.loads(load_sample("tjmt", "cjsg/janela_publicacao.json"))["value"]["resultados"]

    def responder(request):
        params = parse_qs(urlparse(request.url).query)
        indice, tamanho = int(params["indicePagina"][0]), int(params["quantidadePagina"][0])
        corpo = {
            "success": True,
            "errorMessage": None,
            "value": {
                "resultados": resultados[indice * tamanho:(indice + 1) * tamanho],
                "countAcordaoDocumento": len(resultados),
                "countDecisaoMonocratica": 0,
            },
        }
        return (200, {"Content-Type": "application/json"}, json.dumps(corpo))

    responses.add_callback(responses.GET, TJMT_API_URL, callback=responder)
    return lambda pasta: jus.scraper("tjmt", sleep_time=0).cjsg(
        "dano moral", paginas=range(1, 3), tamanho_pagina=10, retomada=pasta
    )


def _tjpr(_mocker) -> Chamada:
    tjpr_add_home()
    for pagina in (1, 2):
        tjpr_add_search_page("dano moral", pagina, f"cjsg/results_normal_page_0{pagina}.html")
    tjpr_add_ementa_completa()
    return lambda pasta: jus.scraper("tjpr", sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)


def _stm_listar_processos(_mocker) -> Chamada:
    stm_processos._add_aer(1)  # noqa: SLF001 - o portal de mentira do contrato do STM
    stm_processos._add_aer(2)  # noqa: SLF001 - o portal de mentira do STM
    return lambda pasta: jus.scraper("stm", sleep_time=0).listar_processos(**stm_processos.AER_FISICO, retomada=pasta)


def _stm_listar_sessoes(_mocker) -> Chamada:
    stm_sessoes._add_sessoes(1, stm_sessoes._json("sessoes/todas_pagina_01.json"))  # noqa: SLF001 - o portal de mentira do STM
    stm_sessoes._add_sessoes(4, stm_sessoes._json("sessoes/todas_pagina_04.json"))  # noqa: SLF001 - o portal de mentira do STM
    return lambda pasta: jus.scraper("stm", sleep_time=0).listar_sessoes(paginas=[1, 4], retomada=pasta)


def _stm_pautas(_mocker) -> Chamada:
    """Dois itens por lote (aqui, a mesma pauta nas duas sessões): a pasta completa não repete nenhum."""
    sessoes = [stm_sessoes.SESSAO_GRANDE, stm_sessoes.OUTRA_SESSAO]
    pauta = stm_sessoes._json("pautas/pauta_38_processos.json")  # noqa: SLF001 - a amostra do contrato do STM
    for id_sessao in sessoes:
        stm_sessoes._add_pauta(id_sessao, 0, pauta)  # noqa: SLF001 - o portal de mentira do STM
    return lambda pasta: jus.scraper("stm", sleep_time=0).pautas(sessoes, retomada=pasta)


def _stm_movimentacoes(_mocker) -> Chamada:
    amostras = {
        stm_movs.COM_DOCUMENTO: "com_documento.html",
        stm_movs.COMPLEMENTO_E_DOCUMENTO: "complemento_e_documento.html",
    }
    for id_processo, amostra in amostras.items():
        stm_movs._add(id_processo, amostra)  # noqa: SLF001 - o portal de mentira do STM
    return lambda pasta: jus.scraper("stm", sleep_time=0).movimentacoes(list(amostras), retomada=pasta)


def _stm_baixar_modais(_mocker) -> Chamada:
    stm_modais._modal(stm_modais.ID, "notas", "notas.html")  # noqa: SLF001 - o portal de mentira do STM
    return lambda pasta: jus.scraper("stm", sleep_time=0).baixar_modais(
        [stm_modais.ID], tipos=["notas"], retomada=pasta
    )


def _stm_baixar_inteiros_teores(_mocker) -> Chamada:
    stm_inteiro_teor._pdf(stm_inteiro_teor.URL_EPROC)  # noqa: SLF001 - o portal de mentira do STM
    cjsg = stm_inteiro_teor._cjsg(stm_inteiro_teor.URL_EPROC)  # noqa: SLF001 - a tabela do contrato do STM
    # O destino fica fora da pasta: o PDF já gravado não pede nada, e a pasta é que tem de dispensar o pedido.
    return lambda pasta: jus.scraper("stm", sleep_time=0).baixar_inteiros_teores(
        cjsg, pasta.parent / "destino", retomada=pasta
    )


def _trf1_cposg(_mocker) -> Chamada:
    """O ``cposg`` do TRF1: a API do 2º grau (a TLS de navegador fica desligada nos testes offline)."""
    _pje_api.registrar_processo(TRF1_APLICACAO_2G, trf1_cposg.SAMPLES, "normal")
    return lambda pasta: jus.scraper("trf1", sleep_time=0).cposg([trf1_cposg.CNJ_APELACAO], retomada=pasta)


def _trf3_processual(metodo: str, base_url: str, cnj: str) -> Callable[[Any], Chamada]:
    """O ``cpopg`` ou o ``cposg`` do TRF3, na API JSON do grau e com o ``normal`` dos samples."""

    def registrar(_mocker) -> Chamada:
        trf3_api.registrar_processo(base_url, metodo, "normal")
        return lambda pasta: getattr(jus.scraper("trf3", sleep_time=0), metodo)([cnj], retomada=pasta)

    return registrar


def _cpopg(sigla: str) -> Callable[[Any], Chamada]:
    """O ``cpopg`` dos eSAJ de ``tests/_esaj/test_cpopg_familia_contract.py``: a busca pelo CNJ cai no processo."""

    def registrar(_mocker) -> Chamada:
        esaj_registrar_busca(sigla, CNJ_DO_CPOPG[sigla])
        raspador = jus.scraper(sigla, sleep_time=0)
        return lambda pasta: raspador.cpopg(CNJ_DO_CPOPG[sigla], retomada=pasta)

    return registrar


def _trf5(_mocker) -> Chamada:
    trf5_cpopg._registrar_ate_o_detalhe()  # noqa: SLF001 - o portal de mentira do contrato do TRF5
    return lambda pasta: jus.scraper("trf5", sleep_time=0).cpopg([trf5_cpopg.CNJ], retomada=pasta)


def _tjpe(_mocker) -> Chamada:
    tjpe._form()  # noqa: SLF001 - o portal de mentira do contrato do TJPE
    tjpe._busca()  # noqa: SLF001 - o portal de mentira do TJPE
    tjpe._detalhe()  # noqa: SLF001 - o portal de mentira do TJPE
    return lambda pasta: jus.scraper("tjpe", sleep_time=0).cpopg([tjpe.CNJ], retomada=pasta)


def _acordao_por_processo(sigla: str, cenario: str, cnj: str, julgamento: str) -> Callable[[Any], Chamada]:
    """O acórdão pela movimentação do processo, com as rotas gravadas de ``registrar_rota_acordao``."""

    def registrar(_mocker) -> Chamada:
        raspador = jus.scraper(sigla, sleep_time=0)
        registrar_rota_acordao(sigla, cenario, raspador.BASE_URL, raspador.CPOSG_PATH)
        tabela = pd.DataFrame({"processo": [cnj], "data_julgamento": [julgamento]})
        return lambda pasta: raspador.baixar_acordaos_por_processo(
            tabela, pasta.parent / "baixados", retomada=pasta
        )

    return registrar


def _acordao_do_cjsg(sigla: str) -> Callable[[Any], Chamada]:
    """O acórdão pelo ``cd_acordao`` do cjsg (``cjsg/getArquivo.do``): um pedido por linha."""

    def registrar(_mocker) -> Chamada:
        raspador = jus.scraper(sigla, sleep_time=0)
        responses.add(
            responses.GET, f"{raspador.BASE_URL}cjsg/getArquivo.do", body=PDF_FALSO, content_type="application/pdf"
        )
        tabela = pd.DataFrame({"cd_acordao": ["1001", "1002"], "cd_foro": ["0", "0"]})
        return lambda pasta: raspador.baixar_acordaos(tabela, pasta.parent / "baixados", retomada=pasta)

    return registrar


def _sentenca(registrar_portal: Callable[[], None], sigla: str, linha: dict[str, Any]) -> Callable[[Any], Chamada]:
    """A sentença do cjpg (``cjpg/obterArquivo.do``, a pasta e o ``getPDF.do``), de uma linha."""

    def registrar(_mocker) -> Chamada:
        registrar_portal()
        raspador = jus.scraper(sigla, sleep_time=0)
        tabela = pd.DataFrame([linha])
        return lambda pasta: raspador.baixar_sentencas(tabela, pasta.parent / "baixados", retomada=pasta)

    return registrar


def _pdpj_lista(metodo: str) -> Callable[[Any], Chamada]:
    """As consultas por CNJ do PDPJ: o mesmo laço de itens, cada método com o endpoint dele."""

    def registrar(_mocker) -> Chamada:
        raspador = pdpj._pdpj()  # noqa: SLF001 - o raspador autenticado do contrato do PDPJ
        sufixo, amostra = {**METODOS_DE_LISTA, "existe": ("/existe", None)}[metodo]
        for processo in pdpj.PROCESSOS[:2]:
            responses.add(
                responses.GET, f"{pdpj.BASE_URL}/processos/{processo}{sufixo}", content_type="application/json",
                body="true" if amostra is None else load_sample("pdpj", amostra),
            )
        return lambda pasta: getattr(raspador, metodo)(pdpj.PROCESSOS[:2], retomada=pasta)

    return registrar


def _pdpj_download_documents(_mocker) -> Chamada:
    raspador = pdpj._pdpj()  # noqa: SLF001 - o raspador autenticado do contrato do PDPJ
    docs = pd.DataFrame([{"processo": p, "numero_processo": p, "id_documento": "a"} for p in pdpj.PROCESSOS[:2]])
    for processo in pdpj.PROCESSOS[:2]:
        pdpj._texto(processo, "a")  # noqa: SLF001 - o portal de mentira do PDPJ
    return lambda pasta: raspador.download_documents(docs, retomada=pasta)


def _jusbr_download_documents(_mocker) -> Chamada:
    raspador = jusbr._jusbr()  # noqa: SLF001 - o raspador autenticado do contrato do JusBR
    jusbr._registrar_texto(jusbr.CNJ_1, "uuid-1")  # noqa: SLF001 - o portal de mentira do JusBR
    jusbr._registrar_texto(jusbr.CNJ_2, "uuid-2")  # noqa: SLF001 - o portal de mentira do JusBR
    return lambda pasta: raspador.download_documents(jusbr._base(), retomada=pasta)  # noqa: SLF001 - a tabela do contrato do JusBR


def _tse_inteiros_teores(_mocker) -> Chamada:
    pdf = load_sample_bytes("tse", "inteiro_teor/pdf_puro.bin")
    for codigo in ("2972172", "3522031"):
        responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/{codigo}", body=pdf, content_type="application/pdf")
    return lambda pasta: jus.scraper("tse", sleep_time=0).baixar_inteiros_teores(
        [2972172, 3522031], diretorio=pasta / "pdfs", retomada=pasta / "retomada"
    )


def _datajud(_mocker) -> Chamada:
    """Dois aliases, uma parte de cursor para cada: a pasta completa não consulta o índice nem conta de novo."""
    for alias in ("api_publica_tjsp", "api_publica_tjmg"):
        responses.add_callback(
            responses.POST, f"{DatajudScraper.BASE_API_URL}/{alias}/_search", callback=_IndiceDataJud(total=3)
        )
    return lambda pasta: jus.scraper("datajud", sleep_time=0).listar_processos(
        numero_processo=[CNJ_TJSP, CNJ_TJMG], tamanho_pagina=DATAJUD_TAMANHO, retomada=pasta
    )


CENARIOS: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    ("trf3", "cjsg"): _trf3,
    ("tjrr", "cjsg"): _tjrr,
    ("tjrj", "cjsg"): _tjrj,
    ("tjmg", "cjsg"): _tjmg,
    **{(sigla, "cjsg"): _portal_de_uma_url(sigla) for sigla in portais.PORTAIS},
    **{(sigla, "cjsg"): _esaj_cjsg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    ("tjpr", "cjsg"): _tjpr,
    ("tjes", "cjpg"): _tjes_cjpg,
    ("stm", "listar_processos"): _stm_listar_processos,
    ("stm", "listar_sessoes"): _stm_listar_sessoes,
    ("stm", "pautas"): _stm_pautas,
    ("stm", "movimentacoes"): _stm_movimentacoes,
    ("stm", "baixar_modais"): _stm_baixar_modais,
    ("stm", "baixar_inteiros_teores"): _stm_baixar_inteiros_teores,
    ("trf1", "cposg"): _trf1_cposg,
    ("trf3", "cpopg"): _trf3_processual("cpopg", BASE_URL_1G, "50211226520184036100"),
    ("trf3", "cposg"): _trf3_processual("cposg", BASE_URL_2G, "50211226520184036100"),
    ("trf5", "cpopg"): _trf5,
    ("tjpe", "cpopg"): _tjpe,
    **{(sigla, "cpopg"): _cpopg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce")},
    ("tjac", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjac", "dois_acordaos", TJAC_PROCESSO, "13/04/2026"
    ),
    ("tjal", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjal", "apelacao", TJAL_PROCESSO, TJAL_JULGAMENTO
    ),
    ("tjam", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjam", "apelacao", TJAM_PROCESSO, TJAM_JULGAMENTO
    ),
    ("tjsp", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjsp", "modal_incidentes", tjsp_acordao.CNJ, "21/09/2026"
    ),
    ("tjce", "baixar_acordaos"): _acordao_do_cjsg("tjce"),
    ("tjsp", "baixar_acordaos"): _acordao_do_cjsg("tjsp"),
    ("tjms", "baixar_sentencas"): _sentenca(
        tjms_cjpg._registrar_sentenca,  # noqa: SLF001 - o portal de mentira do contrato do TJMS
        "tjms",
        {
            "cd_processo": tjms_cjpg.CD_PROCESSO, "cd_foro": tjms_cjpg.CD_FORO,
            "nm_alias": tjms_cjpg.NM_ALIAS, "cd_documento": tjms_cjpg.CD_DOCUMENTO,
        },
    ),
    ("tjsp", "baixar_sentencas"): _sentenca(
        tjsp_sentenca._registrar_sentenca,  # noqa: SLF001 - o portal de mentira do contrato do TJSP
        "tjsp",
        {
            "cd_processo": tjsp_sentenca.CD_PROCESSO, "cd_foro": tjsp_sentenca.CD_FORO,
            "nm_alias": None, "cd_documento": tjsp_sentenca.CD_DOCUMENTO,
        },
    ),
    **{(sigla, "cjpg"): _esaj_cjpg(sigla) for sigla in ("tjms", "tjsp")},
    ("tjmt", "cjsg"): _tjmt,
    **{("tjto", metodo): _tjto(metodo) for metodo in ("cjsg", "cjpg")},
    **{("pdpj", metodo): _pdpj_lista(metodo) for metodo in ("cpopg", "existe", "movimentos", "partes")},
    ("pdpj", "download_documents"): _pdpj_download_documents,
    ("jusbr", "download_documents"): _jusbr_download_documents,
    ("tse", "baixar_inteiros_teores"): _tse_inteiros_teores,
    ("datajud", "listar_processos"): _datajud,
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
    ("tse", "cjsg"): "tse/test_navegador.py::test_retomada_grava_a_pasta_na_thread_de_quem_chama",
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

# Dívida de cenário: método com `retomada` ainda sem portal simulado de pasta completa, com o motivo. Está vazia de
# propósito (todo método tem cenário ou teste em COBERTOS); dívida nova entra aqui, com o motivo real.
SEM_CENARIO: dict[tuple[str, str], str] = {}


METODOS = sorted(
    chave for chave, (modulo, classe) in INPUT_SCHEMAS.items() if "retomada" in resolve(modulo, classe).model_fields
)


def test_todo_metodo_com_retomada_tem_cenario_cobertura_ou_motivo():
    listados = [*CENARIOS, *COBERTOS, *SEM_CENARIO]
    repetidos = sorted({chave for chave in listados if listados.count(chave) > 1})
    assert not repetidos, f"Método em mais de uma lista de tests/test_retomada_pasta_completa.py: {repetidos}"
    faltam = sorted(set(METODOS) - set(listados))
    assert not faltam, (
        "Método com retomada= sem a trava de pasta completa (a coleta completa volta da pasta sem requisição): "
        "monte o cenário em CENARIOS, "
        f"aponte o teste que a confere em COBERTOS ou registre o motivo em SEM_CENARIO. {faltam}"
    )
    fora = sorted(set(listados) - set(METODOS))
    assert not fora, f"Método sem retomada= em alguma lista de tests/test_retomada_pasta_completa.py: {fora}"
    sumidos = sorted(
        teste for teste in set(COBERTOS.values())
        if f"def {teste.split('::')[1]}(" not in (Path(__file__).parent / teste.split("::")[0]).read_text("utf-8")
    )
    assert not sumidos, f"Teste de COBERTOS que não existe mais (renomeado ou apagado): {sumidos}"


@pytest.mark.parametrize("chave", list(CENARIOS), ids=[".".join(chave) for chave in CENARIOS])
# O cenário do TJMG passa do teto de propósito, e a coleta que grava a pasta avisa da divisão.
@pytest.mark.filterwarnings("ignore:TJMG. a busca tem .* resultados:UserWarning")
@responses.activate
def test_pasta_completa_volta_sem_requisicao(chave, mocker, tmp_path):
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave](mocker)
    pasta = tmp_path / "pasta"

    gravada = chamar(pasta)
    assert responses.calls, "a coleta que grava a pasta tem de pedir algo ao portal"
    responses.calls.reset()

    repetida = chamar(pasta)

    assert not responses.calls, [f"{c.request.method} {c.request.url}" for c in responses.calls]
    if isinstance(gravada, dict):  # o cpopg devolve as tabelas por nome
        assert list(repetida) == list(gravada)
        assert all(repetida[nome].equals(tabela) for nome, tabela in gravada.items())
    else:
        assert repetida.equals(gravada) if isinstance(gravada, pd.DataFrame) else repetida == gravada
