"""Capture listar_decisoes samples for the Falcao aggregator (Jurisprudencia Nacional da JT).

Run from repo root::

    python -m tests.fixtures.capture.falcao                       # todos os cenários
    python -m tests.fixtures.capture.falcao acordaos_menos_recente_marco_2024.json

Dispara buscas reais no endpoint ``/no-auth/pesquisa`` e grava o JSON cru em
``tests/falcao/samples/pesquisa/`` para os testes de contrato offline.

Cenarios capturados (busca ``"dano moral"``, 5 documentos por pagina):

    {colecao}_normal.json   — uma pagina de cada colecao de
                              :data:`juscraper.aggregators.falcao.schemas.COLECOES`.
                              Em ``precedentes``, a busca traz sumulas do TST
                              e precedentes regionais sem ``numero``.
    acordaos_vazio.json     — termo sem resultados (``documentos == []``).
    acordaos_ementa_inteira.json — página 2 de ``"horas extras"`` em
                              ``acordaos``, com a ``ementa`` sem truncar: traz
                              ementa em vários ``<p>``, documento HTML com
                              ``<style>`` e quebra de linha no meio da frase,
                              para os testes de ``html_para_texto``.
    acordaos_menos_recente_marco_2024.json — ``ordenacao="menos_recente"``
                              com ``data_juntada`` de 01 a 31/03/2024: a
                              combinação que a coleta integral e a retomada
                              enviam, com as datas em ordem crescente.
    erro_403_alem_de_200_documentos.json — corpo do HTTP 403 com que o
                              backend recusa, ao usuário não autenticado, a
                              página que começa depois do 200º documento
                              (página 41 com 5 por página: "Seu usuário não
                              tem autorização para ir além da página 40!";
                              com 10, a 21ª). Gravado como veio.
    {colecao}_inteiro_teor_completo.json — uma decisão de ``acordaos``,
                              ``sentencas``, ``decisoesmonocraticas`` e
                              ``recursorevista`` juntada em março de 2024,
                              com os campos de texto inteiro sem corte (e a
                              imagem em base64 que eles trazem), para os testes
                              de ``inteiro_teor`` (#1331).
                              ``acordaos_tst_inteiro_teor_completo.json`` traz
                              dois acórdãos do TST. Só os documentos escolhidos
                              ficam, e ``quantidadeTotal`` é o da busca.
    erro_400_passageiro.json — corpo do HTTP 400 ``Request execution
                              cancelled``, que o backend devolve ao acaso a
                              qualquer busca (ver ``FALHA_PASSAGEIRA``). Não é
                              um cenário: é gravado quando aparece no caminho
                              de outro, e o pedido é repetido.
    opcoes_{colecao}.json   — as listas de opções dos filtros
                              (``/no-auth/pesquisa/filtros``) sem termo, em
                              ``acordaos`` (relatores e prioridades cortados)
                              e em ``recursorevista`` (só relatores cortados).
                              Gravadas como vieram.
    acordaos_nov_2026.json  — a mesma resposta com o período de 01 a
                              30/11/2026, para ``contar_por_tribunal`` (em
                              ``samples/contar_por_tribunal/``): o TRT14 e o
                              TRT16 vêm com zero. Ficam só as listas
                              ``colecao`` e ``tribunal``.

A querystring vem de
``juscraper.aggregators.falcao.download.build_pesquisa_params``, a mesma
funcao que ``client.py`` chama em producao, e as respostas passam por
``verificar_resposta`` como no scraper, que repete o 400 passageiro. O backend bloqueia o IP por horas
quando a janela de rate limit estoura (429 com
``x-rate-limit-retry-after-seconds``); por isso ha ``PAUSA`` entre as
requisicoes e o script para na primeira resposta de bloqueio.
"""
from __future__ import annotations

import json
import logging
import sys
import time
from pathlib import Path
from typing import Any, NamedTuple

import requests

from juscraper.aggregators.falcao.client import gerar_session_id
from juscraper.aggregators.falcao.download import (
    DEFAULT_HEADERS,
    FILTROS_URL,
    SEARCH_URL,
    FalhaPassageiraDoBackendError,
    build_pesquisa_params,
    params_da_contagem,
    params_das_listas,
    verificar_resposta,
)
from juscraper.aggregators.falcao.schemas import COLECOES, InputContarPorTribunalFalcao, InputListarDecisoesFalcao
from juscraper.core.exceptions import BuscaRecusadaError
from tests.fixtures.capture._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

PESQUISA = "dano moral"
PESQUISA_VAZIA = "juscraper_probe_zero_hits_xyzqwe"
TAMANHO_PAGINA = 5
PAUSA = 3.0
TENTATIVAS = 10
COLECOES_DAS_LISTAS = ("acordaos", "recursorevista")
ARQUIVO_400 = "erro_400_passageiro.json"
ARQUIVO_CONTAGEM = "acordaos_nov_2026.json"

# Os campos de inteiro teor (``textoAcordao``, ``textoSentenca``,
# ``conteudoDecisao``, ``highlight*``) tem dezenas de kB por documento, com
# imagens em base64. O contrato so precisa do shape, entao strings longas sao
# truncadas aqui, e nao a mao.
TEXTO_TRUNC = 600
MARCA_TRUNC = "…[truncado]"


class Cenario(NamedTuple):
    colecao: str
    pesquisa: str
    arquivo: str
    inteiros: frozenset[str] = frozenset()
    pagina: int = 1
    filtros: tuple[tuple[str, Any], ...] = ()
    recusa: bool = False  # o cenário é a recusa do backend (``BuscaRecusadaError``), gravada como veio
    documentos: tuple[str, frozenset[str]] | None = None  # (chave, ids) dos documentos que ficam no sample


# Datas de juntada em março de 2024, na ordem crescente: a combinação que a coleta integral e a retomada enviam.
_MARCO_2024 = (
    ("ordenacao", "menos_recente"), ("data_juntada_inicio", "2024-03-01"), ("data_juntada_fim", "2024-03-31"),
)
# A chave do id do documento em cada coleção de decisões.
_CHAVE_DO_ID = {
    "acordaos": "idDocumentoAcordao",
    "sentencas": "idSentenca",
    "decisoesmonocraticas": "idDocumento",
    "recursorevista": "idRecursoRevista",
}


def _texto_inteiro(colecao: str, tribunal: str, pesquisa: str, ids: set[str], inteiros: set[str]) -> Cenario:
    """Os documentos ``ids`` da busca de março de 2024 no ``tribunal``, com os campos ``inteiros`` sem corte (#1331)."""
    nome = "acordaos_tst" if tribunal == "TST" else colecao
    return Cenario(
        colecao, pesquisa, f"{nome}_inteiro_teor_completo.json", frozenset(inteiros),
        filtros=(("tribunais", tribunal), *_MARCO_2024), documentos=(_CHAVE_DO_ID[colecao], frozenset(ids)),
    )


# Escolhidos à mão em 24/12/2026, entre os mais curtos da página: sem dado de saúde nem outro dado sensível (a
# monocrática é de ação civil pública do MPT contra empresa). Um layout de HTML por tribunal: o PJe do TRT4, a tabela
# do TRT3, e o do TST, num acórdão com o HTML do Word e noutro com o HTML dentro de ``<![CDATA[...]]>``. Ao trocar
# um, leia o sample inteiro antes de commitar.
_PESQUISA_ACP = "ação civil pública Ministério Público do Trabalho"
_TEXTOS_INTEIROS = [
    _texto_inteiro("acordaos", "TRT4", _PESQUISA_ACP, {"80490351"}, {"textoAcordao", "ementa"}),
    _texto_inteiro(
        "acordaos", "TST", "horas extras",
        {"5de96d6cce532f3f10ebfebde3b51bbb", "7c42531ec66ca4678ae17cc7b8dee6e1"}, {"textoAcordao", "ementa"},
    ),
    _texto_inteiro("sentencas", "TRT4", _PESQUISA_ACP, {"143541937"}, {"textoSentenca"}),
    _texto_inteiro(
        "decisoesmonocraticas", "TRT4", "horas extras", {"104430657"}, {"conteudoDocumento", "textoDocumentoAnonim"},
    ),
    _texto_inteiro("recursorevista", "TRT3", "horas extras", {"107968386"}, {"textoRecursoRevista"}),
]


def _truncar(valor: Any, inteiros: frozenset[str] = frozenset()) -> Any:
    """Trunca as strings longas, menos as das chaves em ``inteiros``."""
    if isinstance(valor, str) and len(valor) > TEXTO_TRUNC:
        return valor[:TEXTO_TRUNC] + MARCA_TRUNC
    if isinstance(valor, dict):
        return {k: v if k in inteiros else _truncar(v, inteiros) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_truncar(v, inteiros) for v in valor]
    return valor


def _pedir(
    session: requests.Session, params: dict[str, Any], dest: Path, *, recusa: bool = False, url: str = SEARCH_URL
) -> requests.Response:
    """O pedido, repetido no 400 passageiro, cujo corpo é gravado quando aparece.

    Com ``recusa``, devolve a resposta que o backend recusa, e a que ele aceita é erro.
    """
    for tentativa in range(1, TENTATIVAS + 1):
        resp = session.get(url, params=params, timeout=60)
        try:
            verificar_resposta(resp)
        except BuscaRecusadaError:
            if recusa:
                return resp
            raise
        except FalhaPassageiraDoBackendError:
            if not (dest / ARQUIVO_400).exists():
                dump(dest / ARQUIVO_400, resp.content)
            logger.info("[falcao] HTTP 400 passageiro (pedido %d/%d); corpo em %s",
                        tentativa, TENTATIVAS, ARQUIVO_400)
            time.sleep(PAUSA)
            continue
        resp.raise_for_status()
        if recusa:
            raise SystemExit(f"[falcao] o backend aceitou a busca que o cenário espera recusada: {resp.url}")
        return resp
    raise SystemExit(f"[falcao] HTTP 400 passageiro em {TENTATIVAS} pedidos seguidos")


def _capture(session: requests.Session, session_id: str, dest: Path, cenario: Cenario) -> None:
    inp = InputListarDecisoesFalcao(
        pesquisa=cenario.pesquisa, colecao=cenario.colecao, tamanho_pagina=TAMANHO_PAGINA, **dict(cenario.filtros),
    )
    params = build_pesquisa_params(inp, session_id=session_id, pagina=cenario.pagina)
    resp = _pedir(session, params, dest, recusa=cenario.recusa)
    if cenario.recusa:
        dump(dest / cenario.arquivo, resp.content)
        logger.info("[falcao] wrote %s (HTTP %s)", cenario.arquivo, resp.status_code)
        return
    body = resp.json()
    if cenario.documentos:
        chave, ids = cenario.documentos
        body["documentos"] = [doc for doc in body["documentos"] if doc.get(chave) in ids]
        if len(body["documentos"]) != len(ids):
            raise SystemExit(f"[falcao] {cenario.arquivo}: {len(body['documentos'])} documentos com {chave} em {ids}")
    body = _truncar(body, cenario.inteiros)
    dump(dest / cenario.arquivo, json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"))
    total = body["quantidadeTotal"]
    logger.info("[falcao] wrote %s (%s docs, quantidadeTotal=%s)", cenario.arquivo, len(body['documentos']), total)


def _capture_contagem(session: requests.Session, session_id: str, dest: Path) -> None:
    inp = InputContarPorTribunalFalcao(data_juntada_inicio="2026-11-01", data_juntada_fim="2026-11-30")
    body = _pedir(session, params_da_contagem(inp, session_id=session_id), dest, url=FILTROS_URL).json()
    body["filtrosDisponiveis"] = [
        lista for lista in body["filtrosDisponiveis"] if lista["nomeDoFiltro"] in {"colecao", "tribunal"}
    ]
    destino = samples_dir_for("falcao", endpoint="contar_por_tribunal")
    dump(destino / ARQUIVO_CONTAGEM, json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"))
    logger.info("[falcao] wrote %s", ARQUIVO_CONTAGEM)


def main() -> None:
    """Capture os cenários pedidos na linha de comando (pelo nome do arquivo), ou todos."""
    dest = samples_dir_for("falcao", endpoint="pesquisa")
    session = requests.Session()
    session.headers.update(DEFAULT_HEADERS)
    session_id = gerar_session_id()

    cenarios = [Cenario(colecao, PESQUISA, f"{colecao}_normal.json") for colecao in COLECOES]
    cenarios.append(Cenario("acordaos", PESQUISA_VAZIA, "acordaos_vazio.json"))
    cenarios.append(Cenario(
        "acordaos", "horas extras", "acordaos_ementa_inteira.json", frozenset({"ementa"}), pagina=2,
    ))
    cenarios.append(Cenario("acordaos", PESQUISA, "acordaos_menos_recente_marco_2024.json", filtros=_MARCO_2024))
    cenarios.append(Cenario("acordaos", PESQUISA, "erro_403_alem_de_200_documentos.json", pagina=41, recusa=True))
    cenarios.extend(_TEXTOS_INTEIROS)
    pedidos = set(sys.argv[1:])
    listas = {f"opcoes_{colecao}.json": colecao for colecao in COLECOES_DAS_LISTAS}
    if desconhecidos := pedidos - {cenario.arquivo for cenario in cenarios} - set(listas) - {ARQUIVO_CONTAGEM}:
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    cenarios = [cenario for cenario in cenarios if not pedidos or cenario.arquivo in pedidos]
    for i, cenario in enumerate(cenarios):
        if i:
            time.sleep(PAUSA)
        _capture(session, session_id, dest, cenario)
    for arquivo, colecao in listas.items():
        if not pedidos or arquivo in pedidos:
            time.sleep(PAUSA)
            resp = _pedir(session, params_das_listas(colecao, session_id=session_id), dest, url=FILTROS_URL)
            dump(dest / arquivo, resp.content)
            logger.info("[falcao] wrote %s", arquivo)
    if not pedidos or ARQUIVO_CONTAGEM in pedidos:
        time.sleep(PAUSA)
        _capture_contagem(session, session_id, dest)

    logger.info("[falcao] all samples written to %s", dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
