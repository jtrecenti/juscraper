"""Capture cjsg and acórdão samples for TJAC.

Run from repo root::

    python -m tests.fixtures.capture.tjac
"""
import logging

import juscraper as jus
from juscraper.core.download import tem_cabecalho_pdf

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._util import capture_acordao_samples, capture_cjsg_samples, dump, samples_dir_for

logger = logging.getLogger(__name__)

# Processo com dois acórdãos: apelação (julgada em 13/04/2026) e embargos
# (27/10/2026), este tipado como "Embargos de Declaração" na pasta. Com
# 22/04/2026 a busca passa pelas certidões que pedem senha antes dos embargos.
ACORDAO_CASOS = [
    ("dois_acordaos", "0700021-98.2018.8.01.0001", "13/04/2026"),
    ("dois_acordaos", "0700021-98.2018.8.01.0001", "22/04/2026"),
    ("sem_informacoes", "0700000-00.2026.8.01.0001", "01/01/2026"),
]

# Widget do reCAPTCHA na página que ``getArquivo.do`` serve no lugar do PDF.
RECAPTCHA = b'class="g-recaptcha"'


def main() -> None:
    """Capture cjsg and acórdão samples for TJAC."""
    capture_cjsg_samples(
        tribunal="tjac",
        base_url="https://esaj.tjac.jus.br/",
        monocratica_query="usucapiao rural familia",
    )
    capture_acordao_samples("tjac", ACORDAO_CASOS)
    capture_getarquivo_recaptcha()
    capture_cpopg()


def capture_getarquivo_recaptcha() -> None:
    """Grava ``getarquivo_recaptcha.html``, a página de reCAPTCHA que ``cjsg/getArquivo.do`` serve no TJAC.

    No TJCE, TJMS e TJSP esta rota serve o PDF com ``casChecked=true``
    (``EsajAcordaoCjsgScraper``; o TJCE também sem ele), e o contrato do TJMS
    usa esta página como a resposta que não é PDF. Se o TJAC passar a servir o
    PDF, avisa e o sample gravado fica como está.

    Raises:
        RuntimeError: Qualquer outro status, ou HTTP 200 que não é o PDF nem
            a página com o widget do reCAPTCHA; nada é gravado.
    """
    scraper = jus.scraper("tjac")
    resposta = scraper.session.get(
        f"{scraper.BASE_URL}cjsg/getArquivo.do", params={"cdAcordao": "1978313", "cdForo": "0"}, timeout=60
    )
    if resposta.status_code == 200 and tem_cabecalho_pdf(resposta.content):
        logger.warning("[tjac] getArquivo.do serviu o PDF, sem reCAPTCHA; getarquivo_recaptcha.html fica como está")
        return
    if resposta.status_code != 200 or RECAPTCHA not in resposta.content:
        raise RuntimeError(
            f"[tjac] esperava a página de reCAPTCHA em getArquivo.do, veio HTTP {resposta.status_code} "
            f"({resposta.headers.get('Content-Type')!r}) sem o widget; nada foi gravado"
        )
    dump(samples_dir_for("tjac", "acordao") / "getarquivo_recaptcha.html", resposta.content)
    logger.info("[tjac] wrote getarquivo_recaptcha.html (bytes=%s)", len(resposta.content))


# Processo cível com poucas movimentações e documento público (10/12/2026).
CPOPG_CNJ = "0715474-89.2025.8.01.0001"

# Processo cível com 4 partes, 2 na tabela principal (16/12/2026).
CPOPG_CNJ_TODAS_AS_PARTES = "0702407-96.2021.8.01.0001"


def capture_cpopg() -> None:
    """Grava os samples do cpopg.

    Ver :func:`~._esaj_cpopg.capture_cpopg_samples` e :func:`~._esaj_cpopg.capture_cpopg_partes`.
    """
    capture_cpopg_samples(
        "tjac", CPOPG_CNJ, cnj_ficticio(9999999, 2024, "01", "0001"),
    )
    capture_cpopg_partes("tjac", CPOPG_CNJ_TODAS_AS_PARTES, "search_todas_as_partes.html", com_mais_partes)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
