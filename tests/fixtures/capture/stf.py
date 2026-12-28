"""Captura os samples do STF: a busca de jurisprudência, as peças dos autos e o acompanhamento processual.

Da raiz do repositório::

    python -m tests.fixtures.capture.stf          # tudo
    python -m tests.fixtures.capture.stf pecas    # só as peças (pede o extra ``navegador``)
    python -m tests.fixtures.capture.stf processos # só o acompanhamento processual
    python -m tests.fixtures.capture.stf audiencias # só as audiências públicas
    python -m tests.fixtures.capture.stf textos   # só as decisões com o texto sem corte
    python -m tests.fixtures.capture.stf classes  # só as siglas das classes
    python -m tests.fixtures.capture.stf contagem # só a contagem por tipo

Desde novembro de 2026 o portal responde sem o desafio do AWS WAF; o extra
``waf`` (Playwright) so e usado se o desafio voltar.
Os samples sao saneados para caber no repositorio: ``decisao_texto``,
``ementa_texto`` e ``partes_lista_texto`` truncados em 300 caracteres e o bloco
``highlight`` de cada hit removido. Os ``inteiro_teor_completo_*`` não têm corte:
o ``acordaos`` traz um acórdão com o texto e um de 2009, sem ele; o
``monocratica``, uma decisão.

``collection/limites.json`` e a resposta a consulta de limites da coleta
integral (``bounds_payload``, sem hits): o servidor falso de
``tests/stf/_collection_helpers.py`` a usa como molde do envelope.

``collection/classes.json`` traz a sigla de cada classe do indice, em todas as
bases: a lista do schema (``CLASSES``) e conferida contra ela.

``listar_decisoes/recusa_limite_por_consulta.json`` e o corpo do HTTP 403 com
que a API recusa mais de 250 documentos por pagina (``detail``), gravado como
veio. O pedido vai pela sessao do scraper, e nao por ``_buscar``, porque o erro
da recusa nao guarda a resposta, e o corpo cru e o que se grava.
"""
import json
import logging
import sys
import time

from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.courts.stf._coleta import bounds_payload
from juscraper.courts.stf._tipos import ABAS
from juscraper.courts.stf.client import STFScraper, _levantar_limite_da_api
from juscraper.courts.stf.download import _CAMPO_CLASSE, BASE_URL, build_contagem_payload
from juscraper.courts.stf.pecas import BUSCA_POR_NUMERO_URL, HOST_DOS_AUTOS, VISUALIZADOR_URL
from juscraper.courts.stf.processos import CABECALHO_URL, ENDERECO_DA_ABA
from tests.stf._collection_helpers import filtros, payload_esperado

from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

_CAMPOS_LONGOS = ("decisao_texto", "ementa_texto", "partes_lista_texto")


def _sanear(resposta: dict) -> None:
    for hit in resposta["result"]["hits"]["hits"]:
        hit.pop("highlight", None)
        for campo in _CAMPOS_LONGOS:
            valor = hit["_source"].get(campo)
            if isinstance(valor, str):
                hit["_source"][campo] = valor[:300]


def _capture(
    stf: STFScraper, endpoint: str, filename: str, payload: dict | None = None, *, cortar: bool = True, **payload_kwargs
) -> None:
    time.sleep(stf.sleep_time)
    payload = payload_esperado(**payload_kwargs) if payload is None else payload
    resposta = stf._buscar(payload)  # noqa: SLF001 - a resposta crua da API, sem o parser  # pylint: disable=protected-access
    if cortar:
        _sanear(resposta)
    dest = samples_dir_for("stf", endpoint)
    dump(dest / filename, json.dumps(resposta, ensure_ascii=False, indent=1).encode("utf-8"))
    logger.info("[stf] wrote %s/%s", endpoint, filename)


def _capture_recusa(stf: STFScraper, filename: str, **payload_kwargs) -> None:
    """Grava o corpo da recusa da API, conferido como o raspador o confere."""
    time.sleep(stf.sleep_time)
    resp = stf.session.post(BASE_URL, json=payload_esperado(**payload_kwargs), timeout=60)
    try:
        _levantar_limite_da_api(resp)
    except BuscaRecusadaError:
        dump(samples_dir_for("stf", "listar_decisoes") / filename, resp.content)
        logger.info("[stf] wrote listar_decisoes/%s (HTTP %s)", filename, resp.status_code)
        return
    raise SystemExit(f"[stf] a API não recusou a busca (HTTP {resp.status_code}); {filename} não foi gravado")


def _capture_pecas(stf: STFScraper) -> None:
    """As páginas de ``listar_pecas`` e a resposta do servidor dos PDFs à peça que ele não entrega.

    A ADI 3220 tem os três casos da árvore: peça disponível, excluída e
    indisponível, dentro e fora de grupo. A página não traz as partes.
    """
    destino = samples_dir_for("stf", "listar_pecas")
    for arquivo, incidente in (("adi_3220.html", "2224694"), ("nao_localizado.html", "999999999")):
        resposta = stf._pedir_dos_autos(  # noqa: SLF001 - a página crua, sem o parser  # pylint: disable=protected-access
            VISUALIZADOR_URL, "pecas", params={"seqobjetoincidente": incidente}
        )
        dump(destino / arquivo, resposta.content)
        logger.info("[stf] wrote listar_pecas/%s", arquivo)
    resposta = stf.session.get(
        BUSCA_POR_NUMERO_URL, params={"classe": "ADI", "numeroProcesso": "999999"}, allow_redirects=False, timeout=60
    )
    dump(destino / "busca_nao_encontrado.html", resposta.content)
    resposta = stf._pedir_dos_autos(  # noqa: SLF001 - a resposta crua  # pylint: disable=protected-access
        f"https://{HOST_DOS_AUTOS}/paginadorpub/paginador.jsp?docTP=TP&docID=999999999&prcID=2224694", "documento"
    )
    dump(samples_dir_for("stf", "baixar_peca") / "acesso_restrito.html", resposta.content)


def _capture_processos(stf: STFScraper) -> None:
    """O cabeçalho e as abas do acompanhamento processual, 14 pedidos.

    A ADI 4 tem as cinco abas e é pequena. As outras páginas trazem o que falta
    nela: o redator do acórdão (HC 82424), o relator do último incidente, os
    advogados e o documento de uma decisão (ADO 26), o processo sigiloso, sem
    partes (Inq 4781), e o incidente que não existe.
    """
    paginas = {
        "adi_4": ("1480210", ("cabecalho", *ABAS)),
        "hc_82424": ("2052452", ("cabecalho",)),
        "ado_26": ("4515053", ("cabecalho", "partes", "decisoes")),
        "inq_4781": ("5651823", ("cabecalho", "informacoes", "partes")),
        "inexistente": ("999999999", ("cabecalho",)),
    }
    enderecos = {"cabecalho": CABECALHO_URL, **ENDERECO_DA_ABA}
    for processo, (incidente, nomes) in paginas.items():
        for nome in nomes:
            html = stf._pagina_do_processo(enderecos[nome], incidente)  # noqa: SLF001 - a página crua, sem o parser  # pylint: disable=protected-access
            arquivo = f"{processo}_{nome}.html"
            dump(samples_dir_for("stf", "consultar_processos") / arquivo, html.encode("utf-8"))
            logger.info("[stf] wrote consultar_processos/%s", arquivo)


def _capture_audiencias(stf: STFScraper) -> None:
    """A primeira e a última página das audiências públicas, a mais nova e a mais antiga."""
    destino = samples_dir_for("stf", "listar_audiencias")
    for pagina in (1, 3):
        html = stf._pagina_de_audiencias(pagina)  # noqa: SLF001 - a página crua, sem o parser  # pylint: disable=protected-access
        dump(destino / f"pagina_{pagina:02}.html", html.encode("utf-8"))
        logger.info("[stf] wrote listar_audiencias/pagina_%02d.html", pagina)


def _capture_textos(stf: STFScraper) -> None:
    """As decisões com o texto sem corte, pelo id do documento."""
    _capture(stf, "listar_decisoes", "inteiro_teor_completo_acordaos.json", cortar=False,
             pesquisa="id:(sjur525122 OR sjur169061)", base="acordaos", tamanho_pagina=2, incluir_inteiro_teor=True)
    _capture(stf, "listar_decisoes", "inteiro_teor_completo_monocratica.json", cortar=False,
             pesquisa="id:despacho1788313", base="decisoes", tamanho_pagina=1)


def _capture_classes(stf: STFScraper) -> None:
    """As siglas das classes, sem o filtro de base que a faceta do portal leva."""
    payload = payload_esperado(tamanho_pagina=0)
    payload["aggs"] = {"classes": {"terms": {"field": _CAMPO_CLASSE, "size": 1000}}}
    _capture(stf, "collection", "classes.json", payload)


def _capture_contagem(stf: STFScraper) -> None:
    """Quantos documentos há de cada tipo, a única faceta que ``contar_decisoes`` pede."""
    _capture(stf, "contar_decisoes", "results_normal.json", build_contagem_payload(filtros("pejotização")))


def main() -> None:
    """Captura os samples do STF."""
    stf = STFScraper()
    partes = {
        "pecas": _capture_pecas, "processos": _capture_processos, "audiencias": _capture_audiencias,
        "textos": _capture_textos, "classes": _capture_classes, "contagem": _capture_contagem,
    }
    if sys.argv[1:]:
        partes[sys.argv[1]](stf)
        return
    _capture_pecas(stf)
    _capture_processos(stf)
    _capture_audiencias(stf)
    _capture(stf, "listar_decisoes", "results_normal_page_01.json",
             pesquisa="pejotização", base="decisoes", classe="Rcl", pagina=1, tamanho_pagina=5)
    _capture(stf, "listar_decisoes", "results_normal_page_02.json",
             pesquisa="pejotização", base="decisoes", classe="Rcl", pagina=2, tamanho_pagina=5)
    _capture(stf, "listar_decisoes", "single_page.json",
             pesquisa="pejotização", base="decisoes", pagina=1, tamanho_pagina=250,
             data_julgamento_inicio="01012020", data_julgamento_fim="31122020")
    _capture(stf, "listar_decisoes", "no_results.json",
             pesquisa="juscraper_probe_zero_hits_xyzqwe", base="decisoes", pagina=1, tamanho_pagina=250)
    _capture_contagem(stf)
    _capture(stf, "listar_facetas", "results_normal.json",
             pesquisa="pejotização", base="decisoes", classe="Rcl", tamanho_pagina=0)
    _capture(stf, "listar_decisoes", "acordaos.json",
             pesquisa="Rcl 53688", base="acordaos", tamanho_pagina=2)
    _capture_textos(stf)
    _capture(stf, "listar_facetas", "acordaos_filtered.json",
             pesquisa="pejotização", base="acordaos", classe="Rcl", tamanho_pagina=0)
    _capture(stf, "collection", "limites.json",
             bounds_payload(
                 payload_esperado("pejotização", base="decisoes", classe="Rcl", tamanho_pagina=0), "julgamento_data"
             ))
    _capture_classes(stf)
    _capture_recusa(stf, "recusa_limite_por_consulta.json", pesquisa="pejotização", pagina=1, tamanho_pagina=251)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
