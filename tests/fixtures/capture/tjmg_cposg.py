"""Capture cposg samples for TJMG (consulta processual de 2a instancia).

Run from repo root::

    python -m tests.fixtures.capture.tjmg_cposg
    python -m tests.fixtures.capture.tjmg_cposg --dest /tmp/tjmg_cposg  # para comparar

Roda o ``cposg_download`` real do ``TJMGScraper`` (mesmo ``request_fn``,
User-Agent e parametros) e grava, por um hook de resposta da sessao, os
bytes crus de cada pagina em ``tests/tjmg/samples/cposg/``:

- ``resultado_<cenario>.html`` — GET ``proc_resultado2.jsp?listaProcessos=<CNJ>``.
- ``partes_<...>.html`` — GET ``proc_partes_advogados2.jsp?listaProcessos=<numero TJMG>``
  para os recursos listados em ``CASOS``; os demais recursos sao baixados
  pelo raspador, mas nao gravados.

Grava tambem o captcha da consulta, resolvido pelo caminho do raspador
(``exigir_captcha`` com ``CAPTCHA_CPOSG``), em ``captcha.png`` e
``dwr_validate.txt`` (a resposta DWR 3 que aceita o codigo). O portal so exige
o captcha em parte do dia; nesse horario, o HTTP 401 que a pagina de
resultado devolve antes da validacao vai para ``resultado_nao_validado.html``.
Fora dele o 401 nao acontece, e esse sample nao e gravado (nem exigido).
Na primeira vez que for gravado, registrar o arquivo em ``Leitura.ignorar``
do ``("tjmg", "cposg")`` em ``tests/schemas/_output_columns.py`` (pagina
que o download repete antes do parser); a conferencia dali reprova entrada de
arquivo que nao existe.

O backend responde com quebras de linha CRLF, gravadas como LF (como nos samples versionados), e as paginas
trazem a versao do sistema ("Versao de ...") e a data/hora da consulta ("Consulta
realizada em ..."): ao comparar uma recaptura com os samples, desconsiderar
essas diferencas. O ``partes_baixado`` e o recurso ``/002``; o ``/001`` do
mesmo CNJ e um agravo com outras partes (``partes_baixado_1``).
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import requests

import juscraper as jus
from juscraper.courts.tjmg.captcha import exigir_captcha
from juscraper.courts.tjmg.cposg_download import CAPTCHA_CPOSG

from ._pseudonimizar import gravacao_conjunta
from ._util import dump_por_processo, request_fn_da_sessao, samples_dir_for

logger = logging.getLogger(__name__)

# (cenario, numero consultado, {numero TJMG do recurso: nome do sample de partes})
CASOS: list[tuple[str, str, dict[str, str]]] = [
    ("single", "0000359-79.2020.8.13.0205", {"10000264083767001": "partes_single"}),
    # O mesmo recurso do ``single``, consultado pelo numero TJMG em vez do CNJ.
    ("numero_tjmg", "1.0000.26.408376-7/001", {"10000264083767001": "partes_numero_tjmg"}),
    (
        "multi",
        "5000344-57.2025.8.13.0461",
        {"10000261492847001": "partes_multi_1", "10000261492847002": "partes_multi_2"},
    ),
    ("segredo", "5005546-42.2023.8.13.0701", {}),
    (
        "baixado",
        "0037050-21.2010.8.13.0439",
        {"10439100037050001": "partes_baixado_1", "10439100037050002": "partes_baixado"},
    ),
    # Uma apelacao, os embargos dela e dois agravos de instrumento com CNJ proprio (``vinculos``).
    ("agravos", "5000090-53.2021.8.13.0064", {}),
    ("not_found", "1234567-89.2020.8.13.0024", {}),
]

# A pagina de resultado dos ``agravos`` vem sem as de partes, e o extrator nao acha a parte pessoa fisica.
PARTES_HASH = ("ea2678ae292473bf451ea80813eec45e3a9305de62b5a5985f82147bf95751d5",)


def capturar(dest: Path) -> None:
    """Baixa cada caso de ``CASOS`` pelo ``cposg_download`` real e grava em ``dest``.

    As respostas ficam em memoria e so sao gravadas se todos os samples
    vierem: uma rodada com falha nao mistura samples novos e antigos. Resposta
    que nao seja HTTP 200 (o raspador repete e segue com aviso) nao conta;
    recurso fora de ``CASOS`` gera aviso. As quebras de linha sao normalizadas
    para LF, como nos samples versionados.
    """
    scraper = jus.scraper("tjmg")
    estado: dict = {"cenario": "", "partes": {}}
    capturados: dict[str, bytes] = {}

    def _guardar(resposta: requests.Response, *_args: object, **_kwargs: object) -> None:
        url = urlparse(resposta.request.url or "")
        numero = parse_qs(url.query).get("listaProcessos", [""])[0]
        rota = url.path.rsplit("/", 1)[-1]
        conteudo = resposta.content.replace(b"\r\n", b"\n")
        nome = None
        if rota == "proc_resultado2.jsp" and resposta.status_code == 401:
            capturados.setdefault("resultado_nao_validado.html", conteudo)
        elif rota == "proc_resultado2.jsp":
            nome = f"resultado_{estado['cenario']}"
        elif rota == "proc_partes_advogados2.jsp":
            nome = estado["partes"].get(numero)
            if nome is None:
                logger.warning("[tjmg/cposg/%s] recurso %s fora de CASOS; nao gravado", estado["cenario"], numero)
        elif rota == "captcha.svl":
            capturados["captcha.png"] = resposta.content
        elif rota.endswith("isCaptchaValid.dwr") and resposta.status_code == 200:
            capturados["dwr_validate.txt"] = conteudo
        if nome and resposta.status_code == 200:
            capturados[f"{nome}.html"] = conteudo
            logger.info("[tjmg/cposg/%s] %s?listaProcessos=%s -> %s.html", estado["cenario"], rota, numero, nome)

    scraper.session.hooks["response"].append(_guardar)
    for cenario, numero, partes in CASOS:
        estado.update(cenario=cenario, partes=partes)
        scraper.cposg_download(numero)
    # Fora do horario do captcha, o portal nao o pede; resolve-lo aqui grava a
    # imagem e a resposta DWR do mesmo jeito.
    if {"captcha.png", "dwr_validate.txt"} - capturados.keys():
        exigir_captcha(request_fn_da_sessao(scraper.session), CAPTCHA_CPOSG)

    esperados = {f"resultado_{cenario}.html" for cenario, _, _ in CASOS}
    esperados |= {f"{nome}.html" for _, _, partes in CASOS for nome in partes.values()}
    esperados |= {"captcha.png", "dwr_validate.txt"}
    faltantes = sorted(esperados - capturados.keys())
    if faltantes:
        raise SystemExit(f"TJMG cposg: samples nao gravados (falha na consulta?): {faltantes}")
    # A página de resultado de cada caso cita os nomes das páginas de partes dele.
    processos = [
        [f"resultado_{cenario}.html", *(f"{nome}.html" for nome in partes.values())] for cenario, _, partes in CASOS
    ]
    with gravacao_conjunta(partes_hash=PARTES_HASH):
        dump_por_processo(dest, capturados, processos)


def main() -> None:
    """Captura os samples de cposg do TJMG."""
    parser = argparse.ArgumentParser(description="Captura os samples de cposg do TJMG.")
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="Diretorio de saida (padrao: tests/tjmg/samples/cposg/).",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    capturar(args.dest or samples_dir_for("tjmg", "cposg"))


if __name__ == "__main__":
    main()
