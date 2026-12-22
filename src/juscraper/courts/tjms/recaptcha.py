"""reCAPTCHA v3 da busca do ``cpopg`` do TJMS, resolvido pelo Chrome da máquina, sem janela.

Sondagem de 22/12/2026, de rede residencial: a busca em ``cpopg5/search.do``
pede ``recaptcha_response_token``, o token do reCAPTCHA v3 da página (ação
``consulta``), e ``uuidCaptcha``, que ``cpopg5/captchaControleAcesso.do`` dá
na mesma sessão. O reCAPTCHA v3 não mostra desafio: ele dá uma nota à visita,
e o portal recusa o token de nota baixa com a página da consulta e a mensagem
"Esta página é protegida por reCAPTCHA e ocorreu um problema de validação".
Com 8 s entre as buscas, 6 de 6 passaram; em sequência rápida, 0 de 10. O
token vale uma busca. O Chrome sem janela (``--headless=new``) passou como o
de janela (3 de 3).

:class:`FabricaDeTokens` abre o Chrome da máquina como processo comum
(:mod:`juscraper.core.navegador`), na página da consulta; cada token liga o
Playwright pela porta de depuração, executa o reCAPTCHA e desliga. O
Playwright síncrono roda numa thread própria a cada token, porque não roda na
thread com o loop do Jupyter. Precisa do extra ``navegador``.
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from types import ModuleType, TracebackType
from typing import TYPE_CHECKING

from ...core.exceptions import CaptchaEsgotadoError, ExtraAusenteError, PaginaInesperadaError, importando_extra
from ...core.navegador import abrir_navegador, encerrar_navegador, localizar_navegador
from ...core.thread_interrompivel import rodar_em_thread_interrompivel

if TYPE_CHECKING:  # pragma: no cover - so o verificador de tipos le este bloco
    import subprocess  # nosec B404

    from playwright.sync_api import BrowserContext, Page

logger = logging.getLogger(__name__)

CHAVE_DO_SITE = "6Ld7VI4aAAAAAFv5gK5ePhA9j1sXMdAjV3_WX4Gg"
"""``sitekey`` do reCAPTCHA v3 da consulta de 1º grau do TJMS."""

ACAO = "consulta"
"""Ação que a página da consulta passa ao ``grecaptcha.execute``."""

TIMEOUT_DA_PAGINA = 60.0
"""Prazo, em segundos, para abrir a página da consulta e para o reCAPTCHA responder."""

MENSAGEM_DA_RECUSA = "Esta página é protegida por reCAPTCHA e ocorreu um problema de validação"
"""Começo do aviso da página da consulta quando o portal recusa o token da busca."""

_JS_DO_EXECUTE = """([chave, acao]) => new Promise((ok, falha) => {
    grecaptcha.ready(() => grecaptcha.execute(chave, {action: acao}).then(ok, falha));
})"""


class FabricaDeTokens:
    """Chrome sem janela na página da consulta, que dá um token do reCAPTCHA v3 por busca.

    Use como contexto: :meth:`__enter__` confere o Playwright e o Chrome (e
    levanta na hora se falta um deles), o primeiro :meth:`token` abre o
    navegador, e :meth:`__exit__` o fecha e apaga o perfil temporário. O lote
    sem nenhuma busca não abre o navegador.

    Args:
        url_da_pagina: A página da consulta, que carrega o reCAPTCHA.
        tribunal: Sigla do tribunal, para as mensagens de erro.
        uso: O que precisa do navegador, nas mensagens de erro.
    """

    def __init__(self, url_da_pagina: str, *, tribunal: str, uso: str) -> None:
        """Guarda a página e os textos das mensagens; o navegador só abre em :meth:`__enter__`."""
        self.url_da_pagina = url_da_pagina
        self.tribunal = tribunal
        self.uso = uso
        self._sync_api: ModuleType | None = None
        self._executavel: str | None = None
        self._perfil: tempfile.TemporaryDirectory[str] | None = None
        self._processo: subprocess.Popen[bytes] | None = None
        self._porta: int | None = None

    def __enter__(self) -> FabricaDeTokens:
        """Confere o Playwright e o navegador da máquina, sem abri-lo.

        Raises:
            ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
            RuntimeError: Sem Chrome, Chromium ou Edge na máquina.
        """
        with importando_extra(ExtraAusenteError("playwright", "navegador", uso=self.uso, tribunal=self.tribunal)):
            from playwright import sync_api  # noqa: PLC0415 - extra [navegador]
        self._sync_api = sync_api
        self._executavel = localizar_navegador(uso=f"{self.tribunal}: {self.uso}", parametro=None)
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        rastro: TracebackType | None,
    ) -> None:
        """Fecha o navegador e apaga o perfil."""
        self.fechar()

    def fechar(self) -> None:
        """Fecha o navegador e apaga o perfil; sem efeito quando já fechados."""
        if self._processo is not None:
            encerrar_navegador(self._processo)
            self._processo = None
        if self._perfil is not None:
            self._perfil.cleanup()
            self._perfil = None

    def token(self) -> str:
        """Um token novo do reCAPTCHA v3, para uma busca; o primeiro abre o navegador.

        Raises:
            RuntimeError: Fora do contexto, quando o navegador não abre, ou
                quando ele não dá o token (página fora do ar, reCAPTCHA que não carrega).
        """
        sync_api = self._sync_api
        if self._executavel is None or sync_api is None:
            raise RuntimeError(f"{self.tribunal}: a fábrica de tokens do reCAPTCHA está fora do contexto.")
        if self._processo is None:
            self._abrir(self._executavel)
        # No Ctrl-C, o worker pode estar preso esperando o reCAPTCHA; fechar o
        # navegador o solta.
        return rodar_em_thread_interrompivel(
            lambda: self._token_no_navegador(sync_api), nome="recaptcha", ao_interromper=self.fechar,
        )

    def _abrir(self, executavel: str) -> None:
        """Abre o Chrome sem janela num perfil temporário."""
        # ``ignore_cleanup_errors``: no Windows, processos filhos do navegador
        # podem segurar arquivos do perfil por um instante depois de fechado.
        # Sem ``with``: o perfil vive até :meth:`fechar`, no fim do lote.
        self._perfil = tempfile.TemporaryDirectory(  # pylint: disable=consider-using-with
            prefix="juscraper-recaptcha-", ignore_cleanup_errors=True,
        )
        try:
            self._processo, self._porta = abrir_navegador(executavel, Path(self._perfil.name), sem_janela=True)
        except BaseException:
            self.fechar()
            raise

    def _token_no_navegador(self, sync_api: ModuleType) -> str:
        """Liga o Playwright ao navegador aberto, pede o token na página da consulta e desliga."""
        try:
            with sync_api.sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self._porta}")
                pagina = self._pagina_da_consulta(browser.contexts[0])
                pagina.wait_for_function(
                    "() => window.grecaptcha && typeof grecaptcha.execute === 'function'",
                    timeout=TIMEOUT_DA_PAGINA * 1000,
                )
                token = pagina.evaluate(_JS_DO_EXECUTE, [CHAVE_DO_SITE, ACAO])
        except sync_api.Error as erro:
            # Só a classe: a mensagem do Playwright pode trazer a URL e o estado da página.
            raise RuntimeError(
                f"{self.tribunal}: o navegador não deu o token do reCAPTCHA ({type(erro).__name__})."
            ) from None
        if not isinstance(token, str) or not token:
            raise RuntimeError(f"{self.tribunal}: o reCAPTCHA devolveu um token vazio.")
        return token

    def _pagina_da_consulta(self, contexto: BrowserContext) -> Page:
        """A aba já na página da consulta; na primeira vez, a aba aberta navega até ela."""
        for pagina in contexto.pages:
            if pagina.url.startswith(self.url_da_pagina):
                return pagina
        pagina = contexto.pages[0] if contexto.pages else contexto.new_page()
        pagina.goto(self.url_da_pagina, wait_until="domcontentloaded", timeout=TIMEOUT_DA_PAGINA * 1000)
        return pagina


# As duas bases trazem a hierarquia das exceções do juscraper, e a soma passa de ``max-parents``.
class RecaptchaRecusadoError(PaginaInesperadaError, CaptchaEsgotadoError):  # pylint: disable=too-many-ancestors
    """O TJMS recusou o token do reCAPTCHA da busca do ``cpopg`` e voltou à página da consulta.

    É ``PaginaInesperadaError``, que a família eSAJ repete
    (:func:`~juscraper.courts._esaj.tentativas.falha_passageira`), com um
    token novo a cada tentativa, e ``CaptchaEsgotadoError``: esgotadas as
    tentativas, o processo sai com o motivo ``captcha_esgotado``.

    Attributes:
        cnj: O número buscado, formatado.
    """

    def __init__(self, cnj: str, intervalo: float, depois_da_recusa: float, *, url: str | None = None) -> None:
        """Monta a mensagem com o que fazer.

        Args:
            cnj: O número buscado, formatado.
            intervalo: O intervalo mínimo entre as buscas, em segundos.
            depois_da_recusa: A espera antes da busca seguinte, em segundos.
            url: Endereço da resposta.
        """
        self.cnj = cnj
        super().__init__(
            f'TJMS cpopg search.do: o portal recusou o reCAPTCHA da busca de {cnj} ("{MENSAGEM_DA_RECUSA}"). '
            f"O reCAPTCHA do TJMS recusa buscas próximas demais: o juscraper espera {intervalo:.0f} s entre elas "
            f"e {depois_da_recusa:.0f} s depois de uma recusa, e tenta de novo com outro token. "
            + _CAUSAS_DA_RECUSA,
            tribunal="TJMS",
            etapa="cpopg search.do",
            url=url,
        )

    @staticmethod
    def na_pagina(html: str) -> bool:
        """Diz se ``html`` é a página da consulta com o aviso da recusa do reCAPTCHA."""
        return MENSAGEM_DA_RECUSA in html

    @staticmethod
    def aviso_do_lote(cnjs: list[str], intervalo: float) -> str:
        """O aviso do lote em que o reCAPTCHA recusou todas as tentativas de ``cnjs``."""
        exemplos = ", ".join(cnjs[:3]) + (f" e mais {len(cnjs) - 3}" if len(cnjs) > 3 else "")
        return (
            f"TJMSScraper.cpopg: o reCAPTCHA do TJMS recusou todas as tentativas de {len(cnjs)} processo(s) "
            f"({exemplos}); eles saem com motivo_falha captcha_esgotado. O juscraper já espera {intervalo:.0f} s "
            "entre as buscas. " + _CAUSAS_DA_RECUSA + " Para pedir de novo só os que faltaram, use retomada=."
        )


_CAUSAS_DA_RECUSA = (
    "Se a recusa continua, outra consulta ao TJMS está somando buscas às do juscraper (outro processo do "
    "Python, um notebook rodando em paralelo, o site aberto no navegador, outra máquina na mesma rede): "
    "rode uma consulta por vez, ou aumente o sleep_time, e espere alguns minutos antes de repetir."
)
