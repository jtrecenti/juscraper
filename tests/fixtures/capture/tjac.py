"""Capture cjsg and acórdão samples for TJAC.

Run from repo root::

    python -m tests.fixtures.capture.tjac
"""
import logging

import juscraper as jus
from juscraper.core.download import MARCA_DO_RECAPTCHA

from ._esaj_cpopg import capture_cpopg_partes, capture_cpopg_samples, cnj_ficticio, com_mais_partes
from ._util import (
    CasoDeAcordao,
    PaginaNoLugarDoPdf,
    capture_acordao_samples,
    capture_cjsg_duas_instancias,
    capture_cjsg_samples,
    capture_getarquivo_nao_pdf,
)

# Processo com dois acórdãos: apelação (julgada em 13/04/2026) e embargos
# (27/10/2026), este tipado como "Embargos de Declaração" na pasta. Com
# 22/04/2026 a busca passa pelas certidões que pedem senha antes dos embargos.
# monocratica_e_acordao: monocrática de 30/06/2023, no agravo interno, e acórdão
# de 27/07/2023; sem o tipo da linha, a busca vai da monocrática ao acórdão (#1341).
ACORDAO_CASOS = [
    CasoDeAcordao("dois_acordaos", "0700021-98.2018.8.01.0001", "13/04/2026"),
    CasoDeAcordao("dois_acordaos", "0700021-98.2018.8.01.0001", "22/04/2026"),
    CasoDeAcordao("sem_informacoes", "0700000-00.2026.8.01.0001", "01/01/2026"),
    CasoDeAcordao(
        "monocratica_e_acordao", "1000687-53.2023.8.01.0000", "30/06/2023",
        data_publicacao="30/06/2023", tipo_decisao="monocratica",
    ),
    CasoDeAcordao("monocratica_e_acordao", "1000687-53.2023.8.01.0000", "30/06/2023"),
]

# O TJAC serve, no lugar do PDF de ``getArquivo.do``, uma página com o widget
# do reCAPTCHA. No TJCE, TJMS e TJSP a rota serve o PDF com ``casChecked=true``
# (``EsajAcordaoCjsgScraper``; o TJCE também sem ele), e o contrato do TJMS usa
# esta página como a resposta que não é PDF.
RECAPTCHA = PaginaNoLugarDoPdf("getarquivo_recaptcha.html", MARCA_DO_RECAPTCHA)
ACORDAO_RECAPTCHA = "1978313"


def main() -> None:
    """Capture cjsg and acórdão samples for TJAC."""
    capture_cjsg_samples(
        tribunal="tjac",
        base_url="https://esaj.tjac.jus.br/",
        monocratica_query="usucapiao rural familia",
    )
    capture_cjsg_duas_instancias(
        "tjac", "https://esaj.tjac.jus.br/", "consumidor",
        data_julgamento_inicio="10/03/2025", data_julgamento_fim="11/03/2025",
    )
    capture_acordao_samples("tjac", ACORDAO_CASOS)
    scraper = jus.scraper("tjac")
    capture_getarquivo_nao_pdf("tjac", scraper.session, scraper.BASE_URL, ACORDAO_RECAPTCHA, RECAPTCHA)
    capture_cpopg()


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
