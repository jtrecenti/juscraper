"""Raspador do Tribunal Regional Federal da 5ª Região (TRF5).

Consulta pública do PJe 2.x em ``pje1g.trf5.jus.br/pjeconsulta/``, na família
:mod:`juscraper.courts._trf`. O formulário traz o reCAPTCHA, mas não o exige.

O PJe 1.x de cada seção judiciária (``pje.jfpe.jus.br``, ``pje.jfpb.jus.br``...)
continua no ar com os processos que não foram migrados em 2025, como os
baixados, e é outra aplicação, com captcha de imagem em cada busca: não é
consultado aqui (ver ``docs/condutas-dos-sistemas.md``).
"""
from __future__ import annotations

from typing import ClassVar

from .._trf.base import TRFConsultaScraper


class TRF5Scraper(TRFConsultaScraper):
    """Raspador do TRF5: consulta pública do PJe 2.x (1º grau).

    O processo que ficou no PJe 1.x da seção judiciária, como os baixados que não foram migrados em 2025, sai
    ``nao_encontrado``, igual ao que não existe ou está em segredo de justiça; o aviso diz onde procurá-lo.
    """

    BASE_URL = "https://pje1g.trf5.jus.br/pjeconsulta/"
    TRIBUNAL_NAME = "TRF5"
    SINAL_NAO_ENCONTRADO: ClassVar[str | None] = (
        "a consulta do PJe 2.x não mostra o processo, que pode não existir, estar em segredo de justiça ou ter ficado "
        "no PJe 1.x, como os baixados que não foram migrados em 2025; procure-o na \"Consulta Pública PJe 1.X\" da "
        "seção judiciária, em https://www.trf5.jus.br/index.php/pje"
    )
