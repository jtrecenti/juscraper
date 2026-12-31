"""Os cenários de ``retomada=``: a pasta completa de cada método e os downloads em lote, comuns a dois contratos.

``tests/test_retomada_pasta_completa.py`` confere que a pasta completa de cada cenário de :data:`CENARIOS` volta sem
requisição e, em :data:`DOWNLOADS_EM_LOTE`, que o arquivo apagado do destino é baixado de novo;
``tests/test_retomada_arquivo_apagado_contract.py`` tem os outros métodos que gravam arquivo. Cada cenário registra o
portal simulado e devolve a chamada, que recebe a pasta da ``retomada``. ``tests/test_retomada_pasta_completa_gates.py``
confere que todo método com ``retomada`` tem cenário, teste que o cobre ou motivo.
"""
from __future__ import annotations

import ast
import inspect
import json
import textwrap
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pandas as pd
import responses

import juscraper as jus
from juscraper.aggregators.datajud.client import DatajudScraper
from juscraper.courts.tjmg import download as tjmg_download
from juscraper.courts.tjto.download import PRIMEIRO_GRAU
from juscraper.courts.trf1.client import APLICACAO_1G as TRF1_APLICACAO_1G
from juscraper.courts.trf1.client import APLICACAO_2G as TRF1_APLICACAO_2G
from juscraper.courts.trf3.client import BASE_URL_1G, BASE_URL_2G
from juscraper.courts.tse.download import INTEIRO_TEOR_URL
from tests import _contrato_paginas_explicitas as portais
from tests import _pje_api
from tests._ast_do_pacote import argumento_nomeado, nome_chamado
from tests._eproc.trf import adicionar_pagina
from tests._esaj._cpopg_familia_contract import CNJS as CNJ_DO_CPOPG
from tests._esaj._cpopg_familia_contract import registrar_busca as esaj_registrar_busca
from tests._esaj._cpopg_familia_contract import trocar_o_recaptcha
from tests._esaj._cposg_familia_contract import registrar_cposg, registrar_sem_cposg
from tests._esaj._portal_cjpg import PortalFalso as PortalCjpgEsaj
from tests._esaj.cjsg import add_get as esaj_add_get
from tests._esaj.cjsg import add_post as esaj_add_post
from tests._helpers import (
    PDF_FALSO,
    corpo_da_pagina,
    load_sample,
    load_sample_bytes,
    registrar_rota_acordao,
    trocar_o_chrome_dos_tokens,
)
from tests._listas_de_opcoes import registrar_listas
from tests._trf import _vinculos as pje_vinculos
from tests.datajud._listar_processos_retomada_contract import CNJ_TJMG, CNJ_TJSP
from tests.datajud._listar_processos_retomada_contract import TAMANHO as DATAJUD_TAMANHO
from tests.datajud._listar_processos_retomada_contract import _Indice as _IndiceDataJud
from tests.jusbr import _retomada_contract as jusbr
from tests.pdpj import _pdpj_retomada_contract as pdpj
from tests.pdpj._raspador import METODOS_DE_LISTA
from tests.schemas._registro import raspadores
from tests.stf import _pecas as stf_pecas
from tests.stf import _processos as stf_processos
from tests.stm import _modais_contract as stm_modais
from tests.stm import _movimentacoes_contract as stm_movs
from tests.stm import _processos_contract as stm_processos
from tests.stm import _sessoes_contract as stm_sessoes
from tests.tjac._acordao_contract import CNJ as TJAC_PROCESSO
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES as TAMANHO_TJGO
from tests.tjgo._helpers import responder as tjgo_responder
from tests.tjmg import _decisoes_contract as tjmg_decisoes
from tests.tjmg._cjsg_auto_chunk_contract import HOJE, TETO
from tests.tjmg._cjsg_auto_chunk_contract import _Portal as _PortalTJMG
from tests.tjmg._helpers import MULTI as TJMG_MULTI
from tests.tjmg._helpers import RESULTADO_URL as TJMG_RESULTADO_URL
from tests.tjmg._helpers import SEARCH_URL as TJMG_SEARCH_URL
from tests.tjmg._helpers import TAMANHO_DOS_SAMPLES as TAMANHO_TJMG
from tests.tjmg._helpers import add_captcha, add_cposg, add_dwr
from tests.tjmt._cjsg_contract import API_URL as TJMT_API_URL
from tests.tjpe import _cpopg_contract as tjpe
from tests.tjpr._helpers import add_ementa_completa as tjpr_add_ementa_completa
from tests.tjpr._helpers import add_home as tjpr_add_home
from tests.tjpr._helpers import add_search_page as tjpr_add_search_page
from tests.tjrj import _cjsg as tjrj
from tests.tjrr import _cjsg_contract as tjrr
from tests.tjrr._helpers import add_get_initial, add_page_2_ajax
from tests.tjsp import _cposg_contract as tjsp_cposg
from tests.tjto._cjsg_contract import _add_post as tjto_add_post
from tests.trf1 import _cposg_contract as trf1_cposg
from tests.trf3 import _api as trf3_api
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_page as trf3_add_page
from tests.trf3._cjsg_mock import add_search as trf3_add_search
from tests.trf5 import _cpopg as trf5_cpopg

Chamada = Callable[[Path], Any]


def caminhos_gravados(tabela: pd.DataFrame) -> list[str]:
    """Os caminhos gravados na saída: um por linha na coluna ``caminho_*``, a lista do processo em ``pecas``."""
    coluna = next(c for c in tabela.columns if c == "pecas" or str(c).startswith("caminho_"))
    celulas = [celula if isinstance(celula, list) else [celula] for celula in tabela[coluna]]
    return [caminho for lista in celulas for caminho in lista if isinstance(caminho, str)]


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


_STF_INTEIRO_TEOR = "https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp"


def _tjsp_baixar_acordaos(_mocker) -> Chamada:
    """O acórdão pelo ``cd_acordao`` do cjsg (``cjsg/getArquivo.do``): um pedido por linha."""
    raspador = jus.scraper("tjsp", sleep_time=0)
    responses.add(
        responses.GET, f"{raspador.BASE_URL}cjsg/getArquivo.do", body=PDF_FALSO, content_type="application/pdf"
    )
    tabela = pd.DataFrame({"cd_acordao": ["1001", "1002"], "cd_foro": ["0", "0"]})
    return lambda pasta: raspador.baixar_acordaos(tabela, pasta.parent / "baixados", retomada=pasta)


def _stf_baixar_acordaos(_mocker) -> Chamada:
    """O PDF pelo endereço da busca, que avisa dos repetidos antes de entregar a tabela ao lote."""
    enderecos = [f"{_STF_INTEIRO_TEOR}?idDocumento={numero}" for numero in (1, 2)]
    for url in enderecos:
        responses.add(responses.GET, url, body=PDF_FALSO, content_type="application/pdf")
    tabela = pd.DataFrame({"inteiro_teor_url": enderecos})
    return lambda pasta: jus.scraper("stf", sleep_time=0).baixar_acordaos(
        tabela, pasta.parent / "baixados", retomada=pasta
    )


def _tse_inteiros_teores(_mocker) -> Chamada:
    pdf = load_sample_bytes("tse", "inteiro_teor/pdf_puro.bin")
    for codigo in ("2972172", "3522031"):
        responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/{codigo}", body=pdf, content_type="application/pdf")
    return lambda pasta: jus.scraper("tse", sleep_time=0).baixar_inteiros_teores(
        [2972172, 3522031], diretorio=pasta / "pdfs", retomada=pasta / "retomada"
    )


#: Os downloads em lote com cenário, pela chave ``(sigla, método)``: um por função que chama ``baixar_em_lote`` e os que
#: fazem algo além de entregar a entrada a ela. Os outros, confere :func:`so_entrega_ao_lote`.
DOWNLOADS_EM_LOTE: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    ("tjac", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjac", "dois_acordaos", TJAC_PROCESSO, "13/04/2026"
    ),
    ("tjal", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjal", "monocratica_e_acordao", "0812322-80.2026.8.02.0000", "09/12/2026"
    ),
    ("tjam", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjam", "modal_incidentes", "0627605-27.2013.8.04.0001", "26/05/2025"
    ),
    ("tjsp", "baixar_acordaos_por_processo"): _acordao_por_processo(
        "tjsp", "modal_incidentes", "1502870-48.2020.8.26.0161", "28/10/2026"
    ),
    ("tjsp", "baixar_acordaos"): _tjsp_baixar_acordaos,
    ("stf", "baixar_acordaos"): _stf_baixar_acordaos,
    ("tse", "baixar_inteiros_teores"): _tse_inteiros_teores,
}

_LOTES_COMUNS = frozenset({"baixar_em_lote", "baixar_do_cjsg", "_baixar_lote"})


def _e_o_nome(no: ast.expr | None, nome: str) -> bool:
    return isinstance(no, ast.Name) and no.id == nome


def so_entrega_ao_lote(codigo: str) -> bool:
    """Se o método só valida a entrada, com ``diretorio`` e ``retomada``, e a entrega a um dos lotes comuns.

    A forma aceita é ``inp = Input...(..., diretorio=diretorio, retomada=retomada)``, uma ``chamada = Chamada(...)``
    opcional e ``return <lote comum>(..., inp)`` ou ``inp=inp``. Nela, a pasta completa, o arquivo apagado e a outra
    pasta corrente são do lote, que :data:`DOWNLOADS_EM_LOTE` exercita: o método não faz nada antes de o chamar.
    """
    [funcao] = ast.parse(textwrap.dedent(codigo)).body
    assert isinstance(funcao, ast.FunctionDef)
    entrada, *meio, retorno = funcao.body[1 if ast.get_docstring(funcao) else 0:] or [ast.Pass()]
    if not (
        isinstance(entrada, ast.Assign) and _e_o_nome(entrada.targets[0], "inp")
        and (nome_chamado(entrada.value) or "").startswith("Input") and isinstance(entrada.value, ast.Call)
        and all(_e_o_nome(argumento_nomeado(entrada.value, nome), nome) for nome in ("diretorio", "retomada"))
        and all(isinstance(no, ast.Assign) and nome_chamado(no.value) == "Chamada" for no in meio)
        and isinstance(retorno, ast.Return) and isinstance(retorno.value, ast.Call)
    ):
        return False
    lote = retorno.value
    return nome_chamado(lote) in _LOTES_COMUNS and (
        _e_o_nome(argumento_nomeado(lote, "inp"), "inp") or any(_e_o_nome(arg, "inp") for arg in lote.args)
    )


def entregues_ao_lote(metodos: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    """Os ``metodos`` ``(sigla, método)`` que :func:`so_entrega_ao_lote` aceita, pelo fonte da classe."""
    return {
        (sigla, metodo) for sigla, metodo in metodos
        if so_entrega_ao_lote(inspect.getsource(getattr(raspadores()[sigla], metodo)))
    }


def _trf3(_mocker) -> Chamada:
    trf3_add_search(_semestre("medicamento"), "results_normal_page_01.html")
    trf3_add_page(2, "results_normal_page_02.html")
    return lambda pasta: jus.scraper("trf3", sleep_time=0).cjsg(
        "medicamento", paginas=range(1, 3), retomada=pasta, **SEMESTRE
    )


def _tjrr(_mocker) -> Chamada:
    add_get_initial()
    tjrr.add_post_initial("cjsg/step_02_search.html")
    add_page_2_ajax()
    return lambda pasta: jus.scraper("tjrr", sleep_time=0).cjsg("dano moral", paginas=range(1, 3), retomada=pasta)


def _tjgo(mocker) -> Chamada:
    """O token sai de um Chrome falso: com a pasta completa, a busca não abre nem o Chrome."""
    trocar_o_chrome_dos_tokens(mocker)
    tjgo_responder("results_normal_page_01.html", "results_normal_page_02.html")
    return lambda pasta: jus.scraper("tjgo", sleep_time=0).cjsg(
        "dano moral", paginas=range(1, 3), tamanho_pagina=TAMANHO_TJGO, retomada=pasta
    )


def _tjrj(_mocker) -> Chamada:
    filtros = {"ano_inicio": "2024", "ano_fim": "2024"}
    tjrj.add_form_get()
    tjrj.add_form_post("dano moral", page_seq=1, **filtros)
    tjrj.add_xhr(0, "xhr_page_01.json", page_seq=1)
    tjrj.add_xhr(1, "xhr_page_02.json", page_seq=1)
    return lambda pasta: jus.scraper("tjrj", sleep_time=0).cjsg(
        "dano moral", competencia=1, turmas_recursais=False,
        ano_inicio=2024, ano_fim=2024, paginas=range(1, 3), retomada=pasta
    )


def _tjmg(mocker) -> Chamada:
    """A busca sem data passa do teto e é dividida: a pasta completa tem janelas e avisos a repetir."""
    estado = _PortalTJMG(mocker, tjmg_download, TETO, HOJE)
    add_captcha()
    add_dwr()
    responses.add_callback(responses.GET, TJMG_SEARCH_URL, callback=estado.responder)
    return lambda pasta: jus.scraper("tjmg", sleep_time=0).cjsg(
        "dano moral", tamanho_pagina=TAMANHO_TJMG, retomada=pasta
    )


def _tjmg_vinculos(_mocker) -> Chamada:
    add_cposg(TJMG_RESULTADO_URL, TJMG_MULTI, "resultado_multi")
    return lambda pasta: jus.scraper("tjmg", sleep_time=0).vinculos(TJMG_MULTI, retomada=pasta)


def _portal_de_uma_url(sigla: str, metodo: str = "cjsg") -> Callable[[Any], Chamada]:
    """Os portais JSON ou HTML de uma URL só de ``test_contrato_paginas_explicitas.py``, as páginas 1 e 2."""

    def registrar(_mocker) -> Chamada:
        portais.PORTAIS[sigla][0]()
        raspador = jus.scraper(sigla, sleep_time=0)
        return lambda pasta: getattr(raspador, metodo)(
            "dano moral", paginas=[1, 2], retomada=pasta, **portais.ARGUMENTOS[sigla]
        )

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
    portais.registrar_busca("tjes", corpo_de=partial(corpo_da_pagina, corpo))
    return lambda pasta: jus.scraper("tjes", sleep_time=0).cjpg_download(
        "dano moral", paginas=[3, 2], retomada=pasta, **portais.ARGUMENTOS["tjes"]
    )


def _esaj_cjpg(sigla: str) -> Callable[[Any], Chamada]:
    """O ``cjpg`` do eSAJ de ``tests/_esaj/_portal_cjpg.py``: a busca e as páginas 1 e 2 de 10 decisões."""

    def registrar(_mocker) -> Chamada:
        PortalCjpgEsaj(sigla, [{1: list(range(10)), 2: list(range(10, 20))}], total=20)
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cjpg("dano moral", paginas=range(1, 3), retomada=pasta)

    return registrar


def _tjto(metodo: str) -> Callable[[Any], Chamada]:
    """O ``cjsg`` e o ``cjpg`` do TJTO: o POST de ``consulta.php`` de cada página (``start`` 0 e 20)."""

    def registrar(_mocker) -> Chamada:
        filtros: dict[str, Any] = {
            "cjsg": {}, "cjpg": {"escopo": PRIMEIRO_GRAU, "tipo_documento": "sentencas"},
        }[metodo]
        for start in (0, 20):
            tjto_add_post(
                "dano moral", start=start, sample_path=f"{metodo}/results_normal_page_0{start // 20 + 1}.html",
                **filtros,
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
    registrar_listas("stm")
    stm_processos.add_aer(1)
    stm_processos.add_aer(2)
    return lambda pasta: jus.scraper("stm", sleep_time=0).listar_processos(**stm_processos.AER_FISICO, retomada=pasta)


def _stm_listar_sessoes(_mocker) -> Chamada:
    stm_sessoes.add_sessoes(1, stm_sessoes.amostra_json("sessoes/todas_pagina_01.json"))
    stm_sessoes.add_sessoes(4, stm_sessoes.amostra_json("sessoes/todas_pagina_04.json"))
    return lambda pasta: jus.scraper("stm", sleep_time=0).listar_sessoes(paginas=[1, 4], retomada=pasta)


def _stm_pautas(_mocker) -> Chamada:
    """Dois itens por lote (aqui, a mesma pauta nas duas sessões): a pasta completa não repete nenhum."""
    sessoes = [stm_sessoes.SESSAO_GRANDE, stm_sessoes.OUTRA_SESSAO]
    pauta = stm_sessoes.amostra_json("pautas/pauta_38_processos.json")
    for id_sessao in sessoes:
        stm_sessoes.add_pauta(id_sessao, 0, pauta)
    return lambda pasta: jus.scraper("stm", sleep_time=0).pautas(sessoes, retomada=pasta)


def _stm_movimentacoes(_mocker) -> Chamada:
    amostras = {
        stm_movs.COM_DOCUMENTO: "com_documento.html",
        stm_movs.COMPLEMENTO_E_DOCUMENTO: "complemento_e_documento.html",
    }
    for id_processo, amostra in amostras.items():
        stm_movs.registrar_movimentacoes(id_processo, amostra)
    return lambda pasta: jus.scraper("stm", sleep_time=0).movimentacoes(list(amostras), retomada=pasta)


def _stm_baixar_modais(_mocker) -> Chamada:
    stm_modais.registrar_modal(stm_modais.ID, "notas", "notas.html")
    return lambda pasta: jus.scraper("stm", sleep_time=0).baixar_modais(
        [stm_modais.ID], tipos=["notas"], retomada=pasta
    )


def _stf_listar_pecas(_mocker) -> Chamada:
    stf_pecas.registrar_autos()
    return lambda pasta: jus.scraper("stf", sleep_time=0).listar_pecas([stf_pecas.INCIDENTE], retomada=pasta)


def _stf_consultar_processos(_mocker) -> Chamada:
    stf_processos.registrar_adi_4()
    return lambda pasta: jus.scraper("stf", sleep_time=0).consultar_processos(
        [stf_processos.INCIDENTE], retomada=pasta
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


def _cpopg(sigla: str, metodo: str = "cpopg") -> Callable[[Any], Chamada]:
    """O ``cpopg`` e o ``vinculos`` da família eSAJ (``test_cpopg_familia_contract.py``): a busca cai no processo."""
    cnj = {**CNJ_DO_CPOPG, "tjsp": "1000149-71.2024.8.26.0346"}[sigla]

    def registrar(mocker) -> Chamada:
        trocar_o_recaptcha(mocker)
        esaj_registrar_busca(sigla, cnj)
        if metodo == "vinculos" and sigla != "tjsp":  # uma pasta por grau; o 2º não tem o número
            registrar_sem_cposg(sigla, cnj)
        raspador = jus.scraper(sigla, sleep_time=0)
        return lambda pasta: getattr(raspador, metodo)(cnj, retomada=pasta)

    return registrar


def _cposg(sigla: str) -> Callable[[Any], Chamada]:
    """O ``cposg`` da família eSAJ, com o processo de ``_cposg_familia_contract.py``."""

    def registrar(_mocker) -> Chamada:
        cnj = registrar_cposg(sigla)
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cposg(cnj, retomada=pasta)

    return registrar


def _tjsp_vinculos(mocker) -> Chamada:
    """O ``vinculos`` do TJSP, com uma pasta por grau: a busca cai no processo nos dois."""
    tjsp_cposg.registrar_busca_do_cposg(tjsp_cposg.CNJ, load_sample("tjsp", "cposg/search_listagem.html"))
    return _cpopg("tjsp", "vinculos")(mocker)


def _trf1_vinculos(_mocker) -> Chamada:
    """O ``vinculos`` do TRF1, com uma pasta por grau."""
    _pje_api.registrar_dados(TRF1_APLICACAO_1G, trf1_cposg.SAMPLES.parent / "cpopg", "normal")
    _pje_api.registrar_dados(TRF1_APLICACAO_2G, trf1_cposg.SAMPLES, "normal")
    return lambda pasta: jus.scraper("trf1", sleep_time=0).vinculos(trf1_cposg.CNJ_APELACAO, retomada=pasta)


def _trf3_vinculos(_mocker) -> Chamada:
    trf3_api.registrar_dados(BASE_URL_1G, "cpopg", "normal")
    trf3_api.registrar_dados(BASE_URL_2G, "cposg", "normal")
    return lambda pasta: jus.scraper("trf3", sleep_time=0).vinculos("50211226520184036100", retomada=pasta)


def _pje_vinculos(sigla: str) -> Callable[[Any], Chamada]:
    """O ``vinculos`` do PJe em HTML, do principal aos derivados."""

    def registrar(_mocker) -> Chamada:
        pje_vinculos.registrar_portal(sigla)
        return lambda pasta: jus.scraper(sigla, sleep_time=0).vinculos(
            pje_vinculos.PRINCIPAL[sigla], retomada=pasta
        )

    return registrar


def _trf5(_mocker) -> Chamada:
    trf5_cpopg.registrar_ate_o_detalhe()
    return lambda pasta: jus.scraper("trf5", sleep_time=0).cpopg([trf5_cpopg.CNJ], retomada=pasta)


def _tjpe(_mocker) -> Chamada:
    tjpe.registrar_form()
    tjpe.registrar_busca()
    tjpe.registrar_detalhe()
    return lambda pasta: jus.scraper("tjpe", sleep_time=0).cpopg([tjpe.CNJ], retomada=pasta)


def _pdpj_lista(metodo: str) -> Callable[[Any], Chamada]:
    """As consultas por CNJ do PDPJ: o mesmo laço de itens, cada método com o endpoint dele."""

    def registrar(_mocker) -> Chamada:
        raspador = pdpj.raspador_pdpj()
        sufixo, amostra = {**METODOS_DE_LISTA, "existe": ("/existe", None)}[metodo]
        for processo in pdpj.PROCESSOS[:2]:
            responses.add(
                responses.GET, f"{pdpj.BASE_URL}/processos/{processo}{sufixo}", content_type="application/json",
                body="true" if amostra is None else load_sample("pdpj", amostra),
            )
        return lambda pasta: getattr(raspador, metodo)(pdpj.PROCESSOS[:2], retomada=pasta)

    return registrar


def _pdpj_download_documents(_mocker) -> Chamada:
    raspador = pdpj.raspador_pdpj()
    docs = pd.DataFrame([{"processo": p, "numero_processo": p, "id_documento": "a"} for p in pdpj.PROCESSOS[:2]])
    for processo in pdpj.PROCESSOS[:2]:
        pdpj.registrar_texto(processo, "a")
    return lambda pasta: raspador.download_documents(docs, retomada=pasta)


def _jusbr_download_documents(_mocker) -> Chamada:
    raspador = jusbr.raspador_jusbr()
    jusbr.registrar_texto(jusbr.CNJ_1, "uuid-1")
    jusbr.registrar_texto(jusbr.CNJ_2, "uuid-2")
    return lambda pasta: raspador.download_documents(jusbr.tabela_base(), retomada=pasta)


def _datajud(_mocker) -> Chamada:
    """Dois aliases, uma parte de cursor para cada: a pasta completa não consulta o índice nem conta de novo."""
    for alias in ("api_publica_tjsp", "api_publica_tjmg"):
        responses.add_callback(
            responses.POST, f"{DatajudScraper.BASE_API_URL}/{alias}/_search", callback=_IndiceDataJud(total=3)
        )
    return lambda pasta: jus.scraper("datajud", sleep_time=0).listar_processos(
        numero_processo=[CNJ_TJSP, CNJ_TJMG], tamanho_pagina=DATAJUD_TAMANHO, retomada=pasta
    )


def _tjmg_cjpg(_mocker) -> Chamada:
    add_captcha()
    add_dwr()
    tjmg_decisoes.add_pagina("sentencas", 1, "cjpg/sentencas_page_01.html")
    tjmg_decisoes.add_pagina("sentencas", 2, "cjpg/sentencas_page_02.html")
    return lambda pasta: jus.scraper("tjmg", sleep_time=0).cjpg(
        "dano moral", tamanho_pagina=TAMANHO_TJMG, retomada=pasta
    )


def _eproc_trf(sigla: str, metodo: str) -> Callable[[Any], Chamada]:
    """O ``cjpg`` do TRF4 lê as mesmas páginas, com outra origem no formulário."""
    def montar(_mocker) -> Chamada:
        for pagina in (1, 2):
            adicionar_pagina(sigla, "dano moral", pagina, f"cjsg/results_normal_page_0{pagina}.html")
        return lambda pasta: getattr(jus.scraper(sigla, sleep_time=0), metodo)(
            "dano moral", paginas=[1, 2], retomada=pasta
        )

    return montar


CENARIOS: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    ("trf3", "cjsg"): _trf3,
    ("tjrr", "cjsg"): _tjrr,
    ("tjgo", "cjsg"): _tjgo,
    ("tjrj", "cjsg"): _tjrj,
    ("tjmg", "cjsg"): _tjmg,
    ("tjmg", "cjpg"): _tjmg_cjpg,
    ("tjmg", "vinculos"): _tjmg_vinculos,
    **{(sigla, "cjsg"): _portal_de_uma_url(sigla) for sigla in portais.PORTAIS},
    **{(sigla, "cjsg"): _esaj_cjsg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    ("tjpr", "cjsg"): _tjpr,
    ("tjes", "cjpg"): _tjes_cjpg,
    ("stm", "listar_processos"): _stm_listar_processos,
    ("stm", "listar_sessoes"): _stm_listar_sessoes,
    ("stm", "pautas"): _stm_pautas,
    ("stm", "movimentacoes"): _stm_movimentacoes,
    ("stm", "baixar_modais"): _stm_baixar_modais,
    ("stf", "listar_pecas"): _stf_listar_pecas,
    ("stf", "consultar_processos"): _stf_consultar_processos,
    ("trf1", "cposg"): _trf1_cposg,
    ("trf3", "cpopg"): _trf3_processual("cpopg", BASE_URL_1G, "50211226520184036100"),
    ("trf3", "cposg"): _trf3_processual("cposg", BASE_URL_2G, "50211226520184036100"),
    ("trf5", "cpopg"): _trf5,
    ("trf1", "vinculos"): _trf1_vinculos,
    ("trf3", "vinculos"): _trf3_vinculos,
    **{(sigla, "vinculos"): _pje_vinculos(sigla) for sigla in ("trf5", "tjpe")},
    ("tjpe", "cpopg"): _tjpe,
    **{(sigla, "cpopg"): _cpopg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    **{(sigla, "vinculos"): _cpopg(sigla, "vinculos") for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    **{(sigla, "cposg"): _cposg(sigla) for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms")},
    ("tjsp", "vinculos"): _tjsp_vinculos,
    **{(sigla, "cjpg"): _esaj_cjpg(sigla) for sigla in ("tjms", "tjsp")},
    ("tjmt", "cjsg"): _tjmt,
    **{("tjto", metodo): _tjto(metodo) for metodo in ("cjsg", "cjpg")},
    **{("pdpj", metodo): _pdpj_lista(metodo) for metodo in ("cpopg", "existe", "movimentos", "partes")},
    ("pdpj", "download_documents"): _pdpj_download_documents,
    ("jusbr", "download_documents"): _jusbr_download_documents,
    ("datajud", "listar_processos"): _datajud,
    **{chave: _eproc_trf(*chave) for chave in [("trf2", "cjsg"), ("trf4", "cjsg"), ("trf4", "cjpg")]},
    **DOWNLOADS_EM_LOTE,
}
"""Por método com ``retomada``, o portal simulado da pasta completa (``tests/test_retomada_pasta_completa.py``)."""
