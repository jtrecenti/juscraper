"""Os pedidos ao portal do STF (``portal.stf.jus.br``), com a pausa e a parada no bloqueio."""
from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from juscraper.common.sob_demanda import modulo_sob_demanda, requests
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.http import HTTPScraper

if TYPE_CHECKING:
    from juscraper.core import waf as _waf
else:
    _waf = modulo_sob_demanda("juscraper.core.waf")

# Tira os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
HEADERS_DE_PAGINA = {"Accept": "text/html,application/pdf,*/*;q=0.8", "Origin": None, "Referer": None}


def levantar_bloqueio(resposta: requests.Response) -> None:
    """Para na primeira recusa: insistir com o portal só prolonga o bloqueio.

    O portal não desafiou nem recusou nenhum pedido até 27/12/2026; o 403 foi
    medido em outro endereço do STF (``transparencia.stf.jus.br``), depois de
    umas 15 páginas.
    """
    if _waf.eh_desafio_waf(resposta):
        raise BotChallengeBlockedError(
            "STF", resposta.url, bot_manager="AWS WAF",
            mensagem="O portal do STF respondeu com o desafio JavaScript do AWS WAF, que esta consulta "
            "não resolve. Aguarde alguns minutos e, se ele continuar, abra uma issue no juscraper.",
        )
    if resposta.status_code == 403:
        raise BotChallengeBlockedError("STF", resposta.url, bot_manager="WAF")


class PortalSTFMixin(HTTPScraper):
    """O pedido ao portal, comum aos processos, às peças e às audiências."""

    def _pedir_ao_portal(
        self, url: str, *, perfil: str = "pecas", on_response: Callable[[requests.Response], None] = levantar_bloqueio,
        **kwargs: Any,
    ) -> requests.Response:
        """GET no portal, com a pausa entre pedidos e a parada no bloqueio."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(
                "GET", url, on_response=on_response, perfil=perfil, headers=HEADERS_DE_PAGINA, **kwargs
            )

    def _pagina_do_portal(self, url: str, params: dict[str, str]) -> str:
        # O portal não declara o charset no cabeçalho HTTP, e o ``requests`` leria em ISO-8859-1.
        return self._pedir_ao_portal(url, params=params).content.decode("utf-8", errors="replace")
