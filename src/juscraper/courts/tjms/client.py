"""Scraper for the Tribunal de Justiça de Mato Grosso do Sul (TJMS)."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, ClassVar

from ...core.avisos import avisar
from ...core.exceptions import PaginaInesperadaError
from ...core.failures import MOTIVO_CAPTCHA_ESGOTADO
from ...core.intervalo import IntervaloEntrePedidos
from ...core.parse_utils import corpo_json_objeto
from ...utils.cnj import format_cnj
from .._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from .._esaj.cjpg import EsajCjpgScraper
from .._esaj.cpopg import EsajCpopgScraper
from .._esaj.prazos import TIMEOUT
from .recaptcha import FabricaDeTokens, RecaptchaRecusadoError

if TYPE_CHECKING:
    from pathlib import Path

    import requests

    from .._esaj.falhas_processo import NaRetomada
    from .._esaj.schemas import InputCPOPGDownloadEsaj

INTERVALO_MINIMO_DA_BUSCA = 8.0
"""Segundos, no mínimo, entre duas buscas do ``cpopg`` do TJMS, de todos os raspadores do processo.

Com 8 s, 6 de 6 buscas passaram pelo reCAPTCHA v3; em sequência rápida, 0 de
10 (22/12/2026). O ``sleep_time`` maior vale no lugar deste.
"""

INTERVALO_DEPOIS_DA_RECUSA = 30.0
"""Segundos entre a busca que o reCAPTCHA recusou e a seguinte."""


class _RitmoDaBusca:
    """O intervalo entre as buscas do ``cpopg`` do TJMS, comum a todos os raspadores do processo.

    O reCAPTCHA v3 dá nota à visita, e não a cada raspador: dois raspadores
    do TJMS no mesmo processo somam as buscas. Depois de uma recusa, a busca
    seguinte espera :data:`INTERVALO_DEPOIS_DA_RECUSA`.
    """

    def __init__(self) -> None:
        self.intervalo = IntervaloEntrePedidos()
        self.recusou = False

    @contextmanager
    def busca(self, sleep_time: float) -> Iterator[None]:
        """Contexto da preparação de uma busca, a um intervalo seguro do fim da anterior."""
        espera = INTERVALO_DEPOIS_DA_RECUSA if self.recusou else max(sleep_time, INTERVALO_MINIMO_DA_BUSCA)
        with self.intervalo.pedido(espera):
            yield


class _RecaptchaDaBusca:
    """O reCAPTCHA da busca do ``cpopg`` num lote, no formato de ``CaptchaDaBusca`` do eSAJ.

    Antes de cada busca, pede o ``uuidCaptcha`` da sessão e o token da
    fábrica, a um intervalo seguro da busca anterior; depois, confere se o
    portal recusou o token.
    """

    def __init__(
        self,
        sessao: requests.Session,
        url_da_consulta: str,
        fabrica: FabricaDeTokens,
        ritmo: _RitmoDaBusca,
        sleep_time: float,
    ) -> None:
        self.sessao = sessao
        self.url_da_consulta = url_da_consulta
        self.fabrica = fabrica
        self.ritmo = ritmo
        self.sleep_time = sleep_time

    def parametros(self) -> dict[str, str]:
        """O ``uuidCaptcha`` da sessão e o token do reCAPTCHA, a um intervalo seguro da busca anterior."""
        with self.ritmo.busca(self.sleep_time):
            uuid = self.uuid()
            token = self.fabrica.token()
        return {"recaptcha_response_token": token, "uuidCaptcha": uuid}

    def uuid(self) -> str:
        """O ``uuidCaptcha`` que ``captchaControleAcesso.do`` dá à sessão antes de cada busca."""
        resposta = self.sessao.post(
            f"{self.url_da_consulta}captchaControleAcesso.do",
            data={"uuidCaptcha": "", "conversationId": ""},
            timeout=TIMEOUT,
        )
        resposta.raise_for_status()
        uuid = corpo_json_objeto(resposta).get("uuidCaptcha")
        if not isinstance(uuid, str) or not uuid:
            raise PaginaInesperadaError(
                "TJMS captchaControleAcesso.do: a resposta não traz o uuidCaptcha.",
                tribunal="TJMS",
                etapa="cpopg captchaControleAcesso.do",
                url=resposta.url,
            )
        return uuid

    def conferir(self, resposta: requests.Response, id_limpo: str) -> None:
        """Levanta :class:`~.recaptcha.RecaptchaRecusadoError` quando o portal recusou o token da busca."""
        recusou = RecaptchaRecusadoError.na_pagina(resposta.text)
        self.ritmo.recusou = recusou
        if recusou:
            raise RecaptchaRecusadoError(
                format_cnj(id_limpo), INTERVALO_MINIMO_DA_BUSCA, INTERVALO_DEPOIS_DA_RECUSA, url=resposta.url,
            )


# Cada capacidade do eSAJ é uma base da família; com o cpopg, o TJMS soma três, e a soma passa de
# ``max-parents`` sem ser hierarquia funda (como no TJSP).
class TJMSScraper(  # pylint: disable=too-many-ancestors
    EsajCjpgScraper, EsajAcordaoCjsgScraper, EsajCpopgScraper,
):
    """TJMS no eSAJ: ``cjsg``, ``cjpg``, ``cpopg``, o PDF do acórdão e o da sentença.

    O PDF do acórdão sai de ``baixar_acordao``, e o da sentença, de
    ``baixar_sentenca``. A busca do ``cpopg`` pede o reCAPTCHA v3, resolvido
    pelo Chrome, Chromium ou Edge da máquina, aberto sem janela (extra
    ``juscraper[navegador]``; ver :mod:`juscraper.courts.tjms.recaptcha`), e
    sai a :data:`INTERVALO_MINIMO_DA_BUSCA` segundos ou mais da anterior.
    """

    BASE_URL = "https://esaj.tjms.jus.br/"
    TRIBUNAL_NAME = "TJMS"
    # O cjsg do TJMS serve 100 decisões por página, nas abas de acórdãos e de monocráticas (medido em 28/11/2026).
    CJSG_RESULTADOS_POR_PAGINA = 100
    CPOPG_ROTA = "cpopg5"

    _ritmo_da_busca: ClassVar[_RitmoDaBusca] = _RitmoDaBusca()

    @contextmanager
    def _captcha_da_busca_cpopg(self) -> Iterator[_RecaptchaDaBusca]:
        """O reCAPTCHA do lote; sem Playwright ou Chrome, levanta antes de qualquer busca, e o Chrome fecha no fim."""
        url_da_consulta = f"{self.BASE_URL}{self.CPOPG_ROTA}/"
        with FabricaDeTokens(f"{url_da_consulta}open.do", tribunal=self.TRIBUNAL_NAME, uso="o cpopg") as fabrica:
            yield _RecaptchaDaBusca(self.session, url_da_consulta, fabrica, self._ritmo_da_busca, self.sleep_time)

    def _baixar_cpopg(
        self,
        inp: InputCPOPGDownloadEsaj,
        pasta: str,
        *,
        na_retomada: NaRetomada | None = None,
        pasta_pecas: str | Path | None = None,
    ) -> dict[str, str]:
        """O download do eSAJ, com o aviso do reCAPTCHA recusado, que diz o que fazer."""
        falhas = super()._baixar_cpopg(inp, pasta, na_retomada=na_retomada, pasta_pecas=pasta_pecas)
        recusados = [cnj for cnj, motivo in falhas.items() if motivo == MOTIVO_CAPTCHA_ESGOTADO]
        if recusados:
            avisar(RecaptchaRecusadoError.aviso_do_lote(recusados, INTERVALO_MINIMO_DA_BUSCA))
        return falhas
