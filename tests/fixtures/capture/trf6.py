"""Captura os samples do ``cpopg`` do TRF6 (eproc de 1º grau) no ar.

Rodar da raiz do repositório::

    uv run python -m tests.fixtures.capture.trf6

Grava em ``tests/trf6/samples/cpopg/`` ``form_initial.html``,
``detail_normal.html``, ``search_no_results.html``,
``search_bad_captcha.html`` e, para o ``vinculos``,
``detail_sem_relacionados.html``. O raspador pede o detalhe com
``eventos=true``: a página que ele lê do segundo processo é
``detail_todos_os_eventos.html``, e os outros dois detalhes são a página sem
esse parâmetro, só com os 10 últimos eventos e o link para todos. O ``detail_cumprimento_sentenca.html`` e o
``form_desafio_f5.html`` não saem daqui.

Formulário, detalhe e busca sem resultado saem do ``cpopg_download`` de
:class:`TRF6Scraper`, o fluxo de produção, por um hook de resposta na sessão:
se o TRF6 deixar de aceitar o que o raspador manda, este script quebra antes,
em vez de gravar samples velhos. Das tentativas do raspador, fica só a última,
a do captcha aceito. O captcha errado de propósito não passa pelo
``cpopg_download``, que tenta de novo até acertar: sai de ``fetch_form`` e
``submit_search``, as funções que o raspador usa, com o mesmo hook. Os bytes
são gravados como vieram, sem decodificar, e só depois de conferidas todas as
respostas.

Precisa do ``txtcaptcha``, do extra ``[captcha]`` (``uv pip install -e ".[captcha]"``);
o resolvedor baixa um modelo do HuggingFace na primeira chamada.
"""
from __future__ import annotations

import logging
import time
from urllib.parse import parse_qs, urlparse

import requests

from juscraper.common.cnj import format_cnj
from juscraper.core.captcha import exigir_txtcaptcha
from juscraper.courts.trf6.client import TRF6Scraper
from juscraper.courts.trf6.download import (
    build_search_payload,
    faltam_eventos,
    fetch_form,
    is_captcha_error,
    submit_search,
)

from ._util import dump, respostas_da_sessao, respostas_do_cpopg, samples_dir_for

logger = logging.getLogger(__name__)

# Processo do JEF da 3ª Vara Cível e JEF de Juiz de Fora (MG), de
# data/amostra_jf_primeiro_grau.csv.
FOUND_CNJ = "10052295520234063801"

# CNJ com a forma de um processo do TRF6, para passar pela máscara do
# formulário; o eproc devolve o formulário, sem erro, quando nada casa.
MISSING_CNJ = "00000000020994060000"

# O processo que o detalhe de ``FOUND_CNJ`` traz como "Dependente": a página dele não traz a seção de relacionados.
SEM_RELACIONADOS = "10023458720224063801"

# Segundos entre as consultas: cada ``cpopg_download`` leva um CNJ só, e
# a pausa do raspador vale apenas entre CNJs do mesmo lote.
PAUSA = 2

# Cada tentativa do raspador pede o formulário e manda a busca ao mesmo
# controlador; o que distingue as requisições é o parâmetro ``acao``. A busca
# que acha o processo redireciona (302) para o detalhe; as outras respondem ao
# próprio POST, com o formulário.
FORMULARIO = "GET processo_consulta_publica"
BUSCA = "POST processo_consulta_publica"
DETALHE = "GET processo_seleciona_publica"


def _acoes(respostas: list[requests.Response]) -> list[str]:
    """``MÉTODO acao`` de cada resposta."""
    return [f"{r.request.method} {parse_qs(urlparse(r.url).query).get('acao', [''])[0]}" for r in respostas]


def _tentativa_aceita(cnj: str, respostas: list[requests.Response], ultima: str) -> tuple[bytes, bytes]:
    """Formulário e resposta da busca na última tentativa, a do captcha aceito.

    As tentativas anteriores, de captcha recusado, são pares de formulário e
    busca; a última termina em ``ultima``.
    """
    obtidas = _acoes(respostas)
    recusadas = len(obtidas) // 2 - 1
    if obtidas != [FORMULARIO, BUSCA] * recusadas + [FORMULARIO, ultima]:
        raise RuntimeError(f"[trf6] {cnj}: esperava formulários e buscas terminando em {ultima!r}, veio {obtidas}")
    logger.info("[trf6] %s: captcha aceito na tentativa %d", cnj, recusadas + 1)
    formulario, busca = respostas[-2:]
    return formulario.content, busca.content


def _so_os_ultimos_eventos(scraper: TRF6Scraper, detalhe: requests.Response) -> bytes:
    """A página do ``detalhe`` sem o ``eventos=true`` que o raspador manda, na mesma sessão."""
    time.sleep(PAUSA)
    resposta = scraper.session.get(detalhe.url.removesuffix("&eventos=true"), timeout=scraper.timeout)
    resposta.raise_for_status()
    if not faltam_eventos(resposta.text):
        raise RuntimeError(f"[trf6] {detalhe.url}: a página sem eventos=true não traz o link para todos os eventos")
    return resposta.content


def capturar_consulta(scraper: TRF6Scraper) -> dict[str, bytes]:
    """Formulário, detalhe e busca sem resultado, pelo ``cpopg_download`` do raspador.

    O conteúdo da última resposta já passou pelo ``fetch_detail``: ele só
    devolve HTML quando é o detalhe e só devolve ``None`` quando é o
    formulário de novo; o resto vira falha da consulta, que interrompe a
    captura.
    """
    html, respostas = respostas_do_cpopg(scraper, FOUND_CNJ)
    if html is None:
        raise RuntimeError(f"[trf6] {FOUND_CNJ}: a busca não trouxe o detalhe (processo arquivado ou em sigilo?)")
    formulario, _ = _tentativa_aceita(FOUND_CNJ, respostas, DETALHE)
    if "tableRelacionado" not in html:
        raise RuntimeError(f"[trf6] {FOUND_CNJ}: o detalhe não traz mais relacionados; escolha outro processo")
    detalhe = _so_os_ultimos_eventos(scraper, respostas[-1])
    time.sleep(PAUSA)

    html, respostas = respostas_do_cpopg(scraper, MISSING_CNJ)
    if html is not None:
        raise RuntimeError(f"[trf6] {MISSING_CNJ}: o CNJ sintético casou com um processo; escolha outro")
    _, sem_resultado = _tentativa_aceita(MISSING_CNJ, respostas, BUSCA)

    return {
        "form_initial.html": formulario,
        "detail_normal.html": detalhe,
        "search_no_results.html": sem_resultado,
    }


def capturar_captcha_errado(scraper: TRF6Scraper) -> bytes:
    """A busca com um captcha errado de propósito."""
    with respostas_da_sessao(scraper.session) as respostas:
        fetch_form(scraper.session, timeout=scraper.timeout)
        payload = build_search_payload(format_cnj(FOUND_CNJ), "WRONG")
        busca = submit_search(scraper.session, payload, timeout=scraper.timeout)
    obtidas = _acoes(respostas)
    if obtidas != [FORMULARIO, BUSCA] or not is_captcha_error(busca):
        raise RuntimeError(f"[trf6] esperava o formulário e a recusa do captcha, veio {obtidas}")
    return respostas[-1].content


def capturar_sem_relacionados(scraper: TRF6Scraper) -> dict[str, bytes]:
    """O detalhe que não traz a seção "Processos relacionados", com todos os eventos e só com os últimos."""
    html, respostas = respostas_do_cpopg(scraper, SEM_RELACIONADOS)
    if html is None or "tableRelacionado" in html:
        raise RuntimeError(f"[trf6] {SEM_RELACIONADOS}: o processo sumiu ou ganhou relacionados; escolha outro")
    _, completo = _tentativa_aceita(SEM_RELACIONADOS, respostas, DETALHE)
    return {
        "detail_todos_os_eventos.html": completo,
        "detail_sem_relacionados.html": _so_os_ultimos_eventos(scraper, respostas[-1]),
    }


def main() -> None:
    """Grava os samples do ``cpopg`` do TRF6, só depois de conferir todas as respostas."""
    exigir_txtcaptcha("TRF6")  # antes da rede, com a instrução de instalação

    scraper = TRF6Scraper(max_captcha_attempts=5)
    arquivos = capturar_consulta(scraper)
    time.sleep(PAUSA)
    arquivos["search_bad_captcha.html"] = capturar_captcha_errado(scraper)
    time.sleep(PAUSA)
    arquivos |= capturar_sem_relacionados(scraper)

    dest = samples_dir_for("trf6", "cpopg")
    for nome, conteudo in arquivos.items():
        dump(dest / nome, conteudo)
        logger.info("[trf6] cpopg/%s (%d bytes)", nome, len(conteudo))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
