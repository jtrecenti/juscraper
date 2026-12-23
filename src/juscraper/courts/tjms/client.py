"""Scraper for the Tribunal de Justiça de Mato Grosso do Sul (TJMS)."""
from contextlib import AbstractContextManager
from typing import Any

from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.cpopg import EsajCpopgScraper
from .._esaj.recaptcha import RecaptchaDoCpopg, recaptcha_da_busca


# O cpopg, o cjpg e o cjsg vêm por três mixins da família, e a soma passa de ``max-parents`` sem ser hierarquia funda.
class TJMSScraper(EsajCpopgScraper, EsajCjpgScraper, EsajAcordaoCjsgScraper):  # pylint: disable=too-many-ancestors
    """TJMS no eSAJ: ``cjsg``, ``cjpg``, ``cpopg`` e os PDFs do acórdão (``baixar_acordao``) e da sentença.

    A busca do ``cpopg`` exige o token de um reCAPTCHA v3. O raspador abre o
    Chrome da máquina (ou o Chromium, ou o Edge) numa janela com perfil
    temporário, só para gerar os tokens, e a fecha ao terminar; os processos
    vêm por pedidos HTTP comuns. Precisa do extra ``juscraper[navegador]`` e
    de um computador com tela. Ver :mod:`juscraper.courts._esaj.recaptcha`.
    O PDF da sentença sai de ``baixar_sentenca``.

    Args:
        download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
            temporária é criada no primeiro uso.
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira. Default 1,0.
        navegador: Executável do Chrome, Chromium ou Edge que o ``cpopg``
            abre; ``None`` procura um instalado.
        **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
            como ``politica``; nome desconhecido levanta ``TypeError``.
    """

    BASE_URL = "https://esaj.tjms.jus.br/"
    TRIBUNAL_NAME = "TJMS"
    CPOPG_PATH = "cpopg5/"
    # O cjsg do TJMS serve 100 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 100

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        navegador: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__(download_path=download_path, sleep_time=sleep_time, **kwargs)
        self.navegador = navegador

    def _captcha_do_cpopg(self) -> AbstractContextManager[RecaptchaDoCpopg | None]:
        """O reCAPTCHA v3 da busca do ``cpopg``, com os tokens do Chrome de ``navegador``."""
        return recaptcha_da_busca(self.url_cpopg, self.TRIBUNAL_NAME, self.navegador)
