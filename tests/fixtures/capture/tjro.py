"""Capture cjsg samples for TJRO.

Run from repo root::

    python -m tests.fixtures.capture.tjro

Saves raw JSON responses (Elasticsearch) under
``tests/tjro/samples/cjsg/``. Paginates via ``from`` offset — each
user-facing page is ``(p-1)*TAMANHO_DA_PAGINA``.

``python -m tests.fixtures.capture.tjro bloqueio`` grava só
``bloqueio_robotizacao.html``, a página do WAF que o portal serve com HTTP 200
ao pedido sem os cabeçalhos do ``cjsg`` (``CJSG_HEADERS``).

``python -m tests.fixtures.capture.tjro publicacao`` grava só
``acordaos_sistema_antigo.json``: acórdãos julgados até 2017, em que os do
sistema antigo (``sistema_origem`` ``SDSG_ACORDAO``) trazem ``dtpublicacao`` e
os do PJe vêm sem ela.

``python -m tests.fixtures.capture.tjro inteiro_teor`` grava só
``inteiro_teor_completo.json``: a ementa, o acórdão e o voto de um processo,
sem cortar ``ds_modelo_documento``.

``python -m tests.fixtures.capture.tjro opcoes`` grava só ``opcoes.json``, as
listas de opções do formulário, num pedido só.

``python -m tests.fixtures.capture.tjro sentencas`` grava só ``sentencas.json``:
a página 1 de "dano" com ``tipo=["SENTENÇA"]``, de 1º grau.

``python -m tests.fixtures.capture.tjro desafio`` grava só ``desafio_f5.html``,
o desafio em JavaScript do F5 (TSPD). O sample atual são os 3.000 primeiros
caracteres do desafio de 16/12/2026, como a sessão do #1125 os registrou: em
18/12/2026, o portal respondeu JSON ao mesmo pedido, e este modo não teve o que
gravar. Rodado quando o portal voltar a desafiar, ele grava a página inteira.
"""
import json
import logging
import sys
from typing import Any

import requests

import juscraper as jus
from juscraper.core.anti_bot import BROWSER_HEADERS
from juscraper.core.corpo_json import corpo_json
from juscraper.core.exceptions import BotChallengeBlockedError, DesafioF5Error
from juscraper.courts.tjro.download import (
    AGREGACOES_URL,
    BASE_URL,
    build_cjsg_payload,
    conferir_bloqueio,
    corpo_das_agregacoes,
)
from juscraper.courts.tjro.schemas import InputCJSGTJRO

from ._util import build_session, dump, resposta_recusada, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# Heavy field on each hit: truncate HTML blob to keep samples small. O texto
# inteiro fica em ``inteiro_teor_completo.json`` (:func:`capture_inteiro_teor`).
_HIT_TRUNCATE = {"ds_modelo_documento": 500}


def _minify(raw: bytes, *, truncar: bool = True) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", {}).get("hits", []) or []:
        if truncar:
            truncar_campos(hit.get("_source", {}) or {}, _HIT_TRUNCATE)
        # Drop highlight duplicates: parser doesn't read them.
        hit.pop("highlight", None)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


#: Resultados por página dos samples: menos que o padrão do raspador, para o arquivo ficar pequeno.
TAMANHO_DA_PAGINA = 10


def _payload(filtros: InputCJSGTJRO, offset: int = 0) -> dict:
    return {**build_cjsg_payload(filtros, offset=offset), "size": TAMANHO_DA_PAGINA}


def _capture(
    session: requests.Session, dest, pesquisa: str, pagina_1based: int, filename: str, **filtros: Any
) -> None:
    offset = (pagina_1based - 1) * TAMANHO_DA_PAGINA
    payload = _payload(InputCJSGTJRO(pesquisa=pesquisa, **filtros), offset=offset)
    response = session.post(BASE_URL, json=payload, timeout=30)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content))
    logger.info("[tjro] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJRO."""
    dest = samples_dir_for("tjro", "cjsg")
    session = jus.scraper("tjro").session  # com os cabeçalhos do ``cjsg``

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Página 501 de uma busca com 72 páginas: além do total, dentro do teto de 10.000.
    _capture(session, dest, "usucapião tabular", 501, "alem_do_total.json")


def capture_publicacao() -> None:
    """Grava ``acordaos_sistema_antigo.json``, a página com e sem ``dtpublicacao``.

    Medido em 23/12/2026, de IP residencial, com 100 resultados por pedido de
    "dano moral": ``dtpublicacao`` vinha preenchida em 12 de 100 acórdãos e em
    3 de 100 decisões, todos do sistema antigo (``SDSG_ACORDAO`` e
    ``SDSG_DECISAO``), e vazia nas ementas e sentenças e em todo documento do PJe.

    Raises:
        RuntimeError: A página não traz os dois casos; nada é gravado.
    """
    filtros = InputCJSGTJRO(pesquisa="dano moral", tipo=["ACÓRDÃO"], data_julgamento_fim="2017-12-31")
    resposta = jus.scraper("tjro").session.post(BASE_URL, json=_payload(filtros), timeout=30)
    resposta.raise_for_status()
    fontes = [hit.get("_source", {}) for hit in resposta.json().get("hits", {}).get("hits", [])]
    if not any(fonte.get("dtpublicacao") for fonte in fontes) or all(fonte.get("dtpublicacao") for fonte in fontes):
        raise RuntimeError("[tjro] a página não traz acórdãos com e sem dtpublicacao; nada foi gravado")
    dump(samples_dir_for("tjro", "cjsg") / "acordaos_sistema_antigo.json", _minify(resposta.content))
    logger.info("[tjro] wrote acordaos_sistema_antigo.json")


def capture_sentencas() -> None:
    """Grava ``sentencas.json``: sentenças de varas e juizados, com ``grau_jurisdicao`` 1."""
    _capture(
        jus.scraper("tjro").session, samples_dir_for("tjro", "cjsg"), "dano", 1, "sentencas.json", tipo=["SENTENÇA"]
    )


# Apelação cível julgada em 12/11/2026, escolhida em 24/12/2026 entre as de "dano moral": o processo tem a ementa,
# o acórdão e o voto, e o acórdão vai do cabeçalho à assinatura do relator.
_PROCESSO_INTEIRO = "7003741-17.2026.8.22.0005"


def capture_inteiro_teor() -> None:
    """Grava ``inteiro_teor_completo.json``: a ementa, o acórdão e o voto de um processo, sem cortes.

    Medido em 24/12/2026: o corpo dos tipos que não são ``EMENTA``
    (``ACÓRDÃO``, ``DECISÃO``, ``SENTENÇA`` e ``VOTO``, também no sistema antigo)
    é o documento inteiro, até a assinatura ou "É como voto.". A ementa e o voto
    apontam para o acórdão: o ``id_documento_principal`` deles é o
    ``id_processo_documento`` do acórdão.

    Raises:
        RuntimeError: A resposta não traz um documento de cada tipo; nada é gravado.
    """
    tipos = ["EMENTA", "ACÓRDÃO", "VOTO"]
    filtros = InputCJSGTJRO(pesquisa="", numero_processo=_PROCESSO_INTEIRO, tipo=tipos)
    resposta = jus.scraper("tjro").session.post(BASE_URL, json=_payload(filtros), timeout=30)
    resposta.raise_for_status()
    achados = sorted(hit["_source"]["tipo"] for hit in resposta.json()["hits"]["hits"])
    if achados != sorted(tipos):
        raise RuntimeError(f"[tjro] {_PROCESSO_INTEIRO}: veio {achados}, esperava um documento de cada {tipos}")
    dump(samples_dir_for("tjro", "cjsg") / "inteiro_teor_completo.json", _minify(resposta.content, truncar=False))
    logger.info("[tjro] wrote inteiro_teor_completo.json")


def capture_opcoes() -> None:
    """Grava ``opcoes.json``, as contagens por nome com que a página monta as listas do formulário."""
    resposta = jus.scraper("tjro").session.post(AGREGACOES_URL, json=corpo_das_agregacoes(), timeout=60)
    resposta.raise_for_status()
    dump(samples_dir_for("tjro", "cjsg") / "opcoes.json", resposta.content)
    logger.info("[tjro] wrote opcoes.json")


def capture_bloqueio() -> None:
    """Grava ``bloqueio_robotizacao.html``, a página "STIC - Página Bloqueada" do WAF do TJRO.

    Usa a sessão de captura, sem os cabeçalhos do ``cjsg`` (``CJSG_HEADERS``) e
    só com o User-Agent ``juscraper/...``: de 30/11 a 16/12/2026, o portal
    serviu esta página com HTTP 200 a todo pedido com esse UA. A
    página é conferida como no raspador (``conferir_bloqueio``) antes de ser
    gravada. Se vier o JSON da busca, o bloqueio acabou: avisa e o sample
    gravado fica como está.

    Raises:
        RuntimeError: A resposta não é a página de bloqueio nem JSON; nada é
            gravado.
    """
    payload = _payload(InputCJSGTJRO(pesquisa="dano moral"))
    resposta = sessao_de_captura().post(BASE_URL, json=payload, timeout=30)
    try:
        conferir_bloqueio(resposta)
    except DesafioF5Error:
        raise
    except BotChallengeBlockedError:
        dump(samples_dir_for("tjro", "cjsg") / "bloqueio_robotizacao.html", resposta.content)
        logger.info("[tjro] wrote bloqueio_robotizacao.html (bytes=%s)", len(resposta.content))
        return
    if corpo_json(resposta) is not None:
        logger.warning(
            "[tjro] o portal respondeu a busca com JSON, sem bloqueio; bloqueio_robotizacao.html fica como está"
        )
        return
    raise RuntimeError(
        f"[tjro] esperava a página de bloqueio ou JSON, veio HTTP {resposta.status_code} "
        f"({resposta.headers.get('Content-Type')!r}); nada foi gravado"
    )


def capture_desafio() -> None:
    """Grava ``desafio_f5.html``, o desafio em JavaScript do F5 (TSPD) no lugar do JSON.

    Faz o pedido que recebeu o desafio em 16/12/2026, só com o User-Agent de
    navegador, e confere a resposta como o raspador (``conferir_bloqueio``)
    antes de gravar; o desafio não traz dado pessoal.

    Raises:
        RuntimeError: O portal respondeu sem desafio (o JSON); nada é gravado.
        BotChallengeBlockedError: Veio a "Página Bloqueada"; nada é gravado.
    """
    sessao = build_session(headers={"User-Agent": BROWSER_HEADERS["User-Agent"]})
    payload = _payload(InputCJSGTJRO(pesquisa="dano moral"))
    corpo = resposta_recusada(
        sessao,
        "[tjro] desafio",
        lambda: conferir_bloqueio(sessao.post(BASE_URL, json=payload, timeout=30)),
        DesafioF5Error,
    )
    dump(samples_dir_for("tjro", "cjsg") / "desafio_f5.html", corpo)
    logger.info("[tjro] wrote desafio_f5.html (bytes=%s)", len(corpo))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["bloqueio"]:
        capture_bloqueio()
    elif sys.argv[1:] == ["publicacao"]:
        capture_publicacao()
    elif sys.argv[1:] == ["inteiro_teor"]:
        capture_inteiro_teor()
    elif sys.argv[1:] == ["opcoes"]:
        capture_opcoes()
    elif sys.argv[1:] == ["sentencas"]:
        capture_sentencas()
    elif sys.argv[1:] == ["desafio"]:
        capture_desafio()
    else:
        main()
