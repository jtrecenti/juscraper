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
                              ficam, ``quantidadeTotal`` é o da busca, e
                              ``temasTopFive`` sai vazio.
    erro_400_passageiro.json — corpo do HTTP 400 ``Request execution
                              cancelled``, que o backend devolve ao acaso a
                              qualquer busca (ver ``FALHA_PASSAGEIRA``). Não é
                              um cenário: é gravado quando aparece no caminho
                              de outro, e o pedido é repetido.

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

from juscraper.aggregators.falcao.download import (
    DEFAULT_HEADERS,
    SEARCH_URL,
    FalhaPassageiraDoBackendError,
    build_pesquisa_params,
    gerar_session_id,
    verificar_resposta,
)
from juscraper.aggregators.falcao.schemas import COLECOES, InputListarDecisoesFalcao
from juscraper.core.exceptions import BuscaRecusadaError
from tests.fixtures.capture._pseudonimizar import lote_pseudonimizado
from tests.fixtures.capture._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

PESQUISA = "dano moral"
PESQUISA_VAZIA = "juscraper_probe_zero_hits_xyzqwe"
TAMANHO_PAGINA = 5
PAUSA = 3.0
TENTATIVAS = 10
ARQUIVO_400 = "erro_400_passageiro.json"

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
    partes: tuple[str, ...] = ()  # nomes de pessoas que a pseudonimização não acha sozinha


class TextoInteiro(NamedTuple):
    """Documentos de uma busca de março de 2024 cujos campos de texto inteiro vão sem corte (#1331)."""

    colecao: str
    tribunal: str
    pesquisa: str
    chave: str
    ids: frozenset[str]
    inteiros: frozenset[str]
    partes: tuple[str, ...] = ()


# Escolhidos à mão em 24/12/2026, entre os mais curtos da página: sem dado de saúde nem outro dado sensível (a
# monocrática é de ação civil pública do MPT contra empresa). Um layout de HTML por tribunal: o PJe do TRT4, a tabela
# do TRT3, e o do TST, num acórdão com o HTML do Word e noutro com o HTML dentro de ``<![CDATA[...]]>``. Ao trocar
# um, leia o sample inteiro antes de commitar.
_PESQUISA_ACP = "ação civil pública Ministério Público do Trabalho"
_TEXTOS_INTEIROS: dict[str, TextoInteiro] = {
    "acordaos_inteiro_teor_completo.json": TextoInteiro(
        "acordaos", "TRT4", _PESQUISA_ACP, "idDocumentoAcordao", frozenset({"80490351"}),
        frozenset({"textoAcordao", "ementa"}),
    ),
    "acordaos_tst_inteiro_teor_completo.json": TextoInteiro(
        "acordaos", "TST", "horas extras", "idDocumentoAcordao",
        frozenset({"5de96d6cce532f3f10ebfebde3b51bbb", "7c42531ec66ca4678ae17cc7b8dee6e1"}),
        frozenset({"textoAcordao", "ementa"}),
        # O extrator não acha a parte citada sem dois-pontos ("em que é RECORRIDO FULANO").
        partes=("LOURENCO DE SOUZA TAVARES", "WANDERLEY DE JESUS PINHEIRO"),
    ),
    "sentencas_inteiro_teor_completo.json": TextoInteiro(
        "sentencas", "TRT4", _PESQUISA_ACP, "idSentenca", frozenset({"143541937"}), frozenset({"textoSentenca"}),
    ),
    "decisoesmonocraticas_inteiro_teor_completo.json": TextoInteiro(
        "decisoesmonocraticas", "TRT4", "horas extras", "idDocumento", frozenset({"104430657"}),
        frozenset({"conteudoDocumento", "textoDocumentoAnonim"}),
    ),
    # O do TRT4 lista os advogados com a OAB sem o rótulo, "FULANO (RS - 12345)", que a pseudonimização não acha.
    "recursorevista_inteiro_teor_completo.json": TextoInteiro(
        "recursorevista", "TRT3", "horas extras", "idRecursoRevista", frozenset({"107968386"}),
        frozenset({"textoRecursoRevista"}),
    ),
}


def _truncar(valor: Any, inteiros: frozenset[str] = frozenset()) -> Any:
    """Trunca as strings longas, menos as das chaves em ``inteiros``."""
    if isinstance(valor, str) and len(valor) > TEXTO_TRUNC:
        return valor[:TEXTO_TRUNC] + MARCA_TRUNC
    if isinstance(valor, dict):
        return {k: v if k in inteiros else _truncar(v, inteiros) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_truncar(v, inteiros) for v in valor]
    return valor


def _pedir(session: requests.Session, params: dict[str, Any], dest: Path, *, recusa: bool = False) -> requests.Response:
    """O pedido, repetido no 400 passageiro, cujo corpo é gravado quando aparece.

    Com ``recusa``, devolve a resposta que o backend recusa, e a que ele aceita é erro.
    """
    for tentativa in range(1, TENTATIVAS + 1):
        resp = session.get(SEARCH_URL, params=params, timeout=60)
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
        # Os temas da busca não entram na saída, e o extrator lê nomes onde não há ("Horas Extras").
        body["temasTopFive"] = []
    body = _truncar(body, cenario.inteiros)
    with lote_pseudonimizado(partes=cenario.partes):
        dump(dest / cenario.arquivo, json.dumps(body, ensure_ascii=False, indent=1).encode("utf-8"))
    total = body["quantidadeTotal"]
    logger.info("[falcao] wrote %s (%s docs, quantidadeTotal=%s)", cenario.arquivo, len(body['documentos']), total)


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
    cenarios.append(Cenario(
        "acordaos", PESQUISA, "acordaos_menos_recente_marco_2024.json",
        filtros=(("ordenacao", "menos_recente"), ("data_juntada_inicio", "2024-03-01"),
                 ("data_juntada_fim", "2024-03-31")),
    ))
    cenarios.append(Cenario("acordaos", PESQUISA, "erro_403_alem_de_200_documentos.json", pagina=41, recusa=True))
    cenarios.extend(
        Cenario(
            texto.colecao, texto.pesquisa, arquivo, texto.inteiros,
            filtros=(("tribunais", texto.tribunal), ("ordenacao", "menos_recente"),
                     ("data_juntada_inicio", "2024-03-01"), ("data_juntada_fim", "2024-03-31")),
            documentos=(texto.chave, texto.ids),
            partes=texto.partes,
        )
        for arquivo, texto in _TEXTOS_INTEIROS.items()
    )
    pedidos = set(sys.argv[1:])
    if desconhecidos := pedidos - {cenario.arquivo for cenario in cenarios}:
        raise SystemExit(f"Cenário desconhecido: {sorted(desconhecidos)}")
    cenarios = [cenario for cenario in cenarios if not pedidos or cenario.arquivo in pedidos]
    for i, cenario in enumerate(cenarios):
        if i:
            time.sleep(PAUSA)
        _capture(session, session_id, dest, cenario)

    logger.info("[falcao] all samples written to %s", dest)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
