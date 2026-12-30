"""Scraper for the Tribunal de Justiça de Mato Grosso do Sul (TJMS)."""
from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import modulo_sob_demanda, valor_sob_demanda

from ...core.token_no_navegador import TokenNoNavegadorMixin
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.base import EsajSearchScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.cposg import EsajCposgScraper

if TYPE_CHECKING:
    from .._esaj import recaptcha as _recaptcha
    from .._esaj import vinculos_cposg as _vinculos_cposg
    from .._esaj.recaptcha import RecaptchaDoCpopg
    from .._esaj.vinculos_cposg import NumeroAntigo
else:
    _recaptcha = modulo_sob_demanda("juscraper.courts._esaj.recaptcha")
    _vinculos_cposg = modulo_sob_demanda("juscraper.courts._esaj.vinculos_cposg")


# O cpopg, o cjpg e o cjsg vêm por três mixins da família, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJMSScraper(  # pylint: disable=too-many-ancestors
    TokenNoNavegadorMixin, EsajCposgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper
):
    """TJMS no eSAJ: ``cjsg``, ``cjpg``, ``cpopg``, ``cposg`` e os PDFs do acórdão (``baixar_acordaos``) e da sentença.

    A consulta de 2º grau (``cposg``, em ``cposg5/``) responde sem login e sem
    captcha (sonda de 2026-12-26). A do ``cpopg`` exige o token de um reCAPTCHA v3, e
    o ``vinculos``, que lê os dois graus, também. O raspador abre o
    Chrome da máquina (ou o Chromium, ou o Edge) numa janela com perfil
    temporário, só para gerar os tokens; a janela fica aberta para as chamadas
    seguintes e fecha com ``close()``, na saída de ``with jus.scraper("tjms")
    as tjms:`` ou no fim do processo. Os processos vêm por pedidos HTTP
    comuns. Precisa de um desses navegadores instalado e de um computador com
    tela: sem navegador, sobe o :class:`~juscraper.core.exceptions.NavegadorIndisponivelError`,
    e o ``vinculos`` entrega o 2º grau, que não pede token, no
    ``ColetaParcialError``. Ver :mod:`juscraper.courts._esaj.recaptcha`.
    O PDF da sentença sai de ``baixar_sentencas``.

    Args:
        download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
            temporária é criada no primeiro uso.
        sleep_time: Pausa mínima, em segundos, entre dois pedidos, também
            os de um mesmo processo. Default 1,0.
        navegador: Executável do Chrome, Chromium ou Edge que o ``cpopg``
            abre; ``None`` procura um instalado.
        **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
            como ``politica``; nome desconhecido levanta ``TypeError``.
    """

    BASE_URL = "https://esaj.tjms.jus.br/"
    TRIBUNAL_NAME = "TJMS"
    CPOPG_PATH = "cpopg5/"
    CPOSG_PATH = "cposg5/"
    # O número antes do CNJ, com o foro, o ano, o sequencial e o dígito, sem pontos: 023020000700 é o
    # 0000070-70.2002.8.12.0023 (página de 26/12/2026).
    if TYPE_CHECKING:
        NUMERO_ANTIGO: ClassVar[NumeroAntigo | None]
    else:
        NUMERO_ANTIGO = valor_sob_demanda(
            lambda: _vinculos_cposg.NumeroAntigo(re.compile(r"(?P<foro>\d{3})(?P<ano>\d{2})(?P<num>\d{6})\d$"))
        )
    # O cjsg do TJMS serve 100 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 100
    ESCOPO_CJSG = replace(EsajSearchScraper.ESCOPO_CJSG, por_pagina=str(CJSG_RESULTADOS_POR_PAGINA))

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        navegador: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__(download_path=download_path, sleep_time=sleep_time, navegador=navegador, **kwargs)

    def _captcha_do_cpopg(self) -> RecaptchaDoCpopg:
        """O reCAPTCHA v3 da busca do ``cpopg``, com os tokens do Chrome do raspador."""
        captcha = _recaptcha.recaptcha_do_cpopg(self.url_cpopg, self.TRIBUNAL_NAME)
        return _recaptcha.RecaptchaDoCpopg(self._gerador_de_token(captcha), captcha)
