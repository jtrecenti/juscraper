"""Métodos de autenticação que JusBR e PDPJ compartilham."""
from __future__ import annotations

import logging
import os
from typing import Any, ClassVar

import requests
from pydantic import ValidationError

from ...common.avisos import avisar
from ...utils.params import raise_on_extra_kwargs
from .cache import apagar_cache, carregar_credencial_cache, carregar_credencial_padrao, salvar_credencial
from .credencial import CredencialPdpj
from .login import obter_credencial_govbr
from .offline import TokenOfflineError, pedir_token_offline
from .renovacao import AuthPdpj, ErroSsoPdpj, renovar, revogar
from .schemas import InputAuthGovbrBase

logger = logging.getLogger(__name__)

# Variavel com o refresh token offline de ``auth_govbr(manter_login=True)``, para a maquina
# que nao tem o cache (outro computador, servidor, CI).
NOME_ENV_REFRESH = "PDPJ_REFRESH"


class PdpjSsoMixin:
    """Login gov.br, cache e renovação do token do SSO do PJe.

    A classe concreta fornece ``session``, ``token``, ``auth(token)`` e ``INPUT_AUTH_GOVBR``,
    e lista em ``NOMES_ENV_TOKEN`` as variáveis de ambiente que lê, em ordem de precedência.
    """

    NOMES_ENV_TOKEN: ClassVar[tuple[str, ...]] = ("PDPJ_JWT",)
    INPUT_AUTH_GOVBR: ClassVar[type[InputAuthGovbrBase]]
    session: requests.Session
    token: str | None

    def auth(self, token: str) -> bool:  # pragma: no cover - sobrescrito pelas classes concretas
        """Valida ``token`` e o instala na sessão; cada raspador tem a sua validação."""
        raise NotImplementedError

    def _check_auth(self) -> None:
        """Exige uma credencial instalada antes das consultas."""
        if not self.token:
            raise RuntimeError(
                "Autenticacao necessaria. Chame auth_govbr() para entrar pelo gov.br, auth(token) "
                "com um JWT ja obtido, ou defina a variavel de ambiente PDPJ_JWT (token de acesso) ou "
                "PDPJ_REFRESH (token de renovacao de auth_govbr(manter_login=True))."
            )

    def _instalar_credencial(self, credencial: CredencialPdpj, *, salvar_renovacao: bool) -> AuthPdpj:
        """Põe a credencial na sessão (``session.auth`` e ``session.headers``), com renovação se há refresh."""

        def ao_renovar(nova: CredencialPdpj) -> None:
            self.token = nova.access_token
            self.session.headers["Authorization"] = f"Bearer {nova.access_token}"
            if salvar_renovacao:
                # Com a gravacao falhando, o cache fica desatualizado e nao pode ser
                # lido: a instancia trocaria o refresh bom, que so ela tem, por um
                # antigo. A leitura volta quando uma gravacao seguinte der certo.
                auth.ler_cache = carregar_credencial_cache if _salvar_sem_derrubar(nova) else None
            logger.info("Token do PDPJ renovado.")

        self.token = credencial.access_token
        self.session.headers["Authorization"] = f"Bearer {credencial.access_token}"
        # Credencial que vive no cache tambem renova pelo cache, para aproveitar
        # a renovacao feita por outra instancia.
        ler_cache = carregar_credencial_cache if salvar_renovacao else None
        auth = AuthPdpj(credencial, ao_renovar, ler_cache)
        self.session.auth = auth
        return auth

    def _carregar_credencial_padrao(self) -> None:
        """Autentica com a primeira credencial válida: ``NOMES_ENV_TOKEN``, depois ``PDPJ_REFRESH``, depois o cache."""
        encontrada = carregar_credencial_padrao(self.NOMES_ENV_TOKEN)
        if encontrada is not None and not encontrada[1]:
            self._instalar_credencial(encontrada[0], salvar_renovacao=False)
            return
        do_refresh = _credencial_do_refresh_no_ambiente()
        if do_refresh is not None:
            # A variavel e a fonte: a rotacao fica so na memoria, e o cache nao e gravado nem lido.
            self._instalar_credencial(do_refresh, salvar_renovacao=False)
            return
        if encontrada is not None:
            self._instalar_credencial(encontrada[0], salvar_renovacao=True)

    def auth_govbr(
        self,
        timeout: float = 300.0,
        *,
        salvar: bool = True,
        navegador: str | None = None,
        manter_login: bool = False,
        **kwargs: Any,
    ) -> bool:
        """Obtém o token do PDPJ pelo login no gov.br, no Chrome da máquina.

        Abre o portal de serviços do PDPJ no Chrome, Chromium ou Edge
        instalado, com perfil temporário; a pessoa faz o login (CPF, senha,
        captcha e segundo fator) e o método captura o token que o portal
        recebe. Com refresh token, as requisições seguintes renovam o access
        token sozinhas, enquanto durar a sessão do login (nas medições de 22
        a 24/12/2026, a renovação tentada com 9,8 h falhou). Exige navegador
        com janela, então não roda em Colab nem em CI; nesses ambientes, use
        ``auth(token)`` ou a variável ``PDPJ_JWT``.

        Args:
            timeout: Segundos para concluir o login. Default ``300``.
            salvar: Grava a credencial em
                ``$XDG_CONFIG_HOME/juscraper/pdpj_token.json`` (ou
                ``~/.config/...``), com permissão ``0600``, para as proximas
                instâncias do JusBR e do PDPJ carregarem sem novo login; as
                renovações também são gravadas. Default ``True``.
            navegador: Executável do Chrome, Chromium ou Edge.
                ``None`` procura um instalado. Default ``None``.
            manter_login: Pede ao SSO, logo depois do login, um token
                offline, que renova sem prazo até ser revogado por
                :meth:`sair`, para consultas que duram mais que a sessão do
                login. Com ``salvar=True``, ele fica no cache: quem copiar o
                arquivo consulta em seu nome até a revogação. Para usar o
                login em outra máquina, ponha o ``refresh_token`` do cache na
                variável de ambiente ``PDPJ_REFRESH``. Se o pedido
                falhar, o login segue com o token do portal e um aviso.
                Default ``False``.
            **kwargs: Nenhum parâmetro adicional é aceito.

        Returns:
            ``True`` quando o token foi aceito.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ExtraAusenteError: Quando falta o extra ``juscraper[navegador]``.
            RuntimeError: Quando não há navegador, a janela é fechada ou o
                prazo acaba sem token.
            ValueError: Quando o token capturado é inválido ou já expirou.

        Avisos:
            ``UserWarning``: Com ``manter_login=True``, quando o SSO não
            entrega o token offline; a mensagem diz o motivo.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_govbr()
            >>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")

        See Also:
            :class:`InputAuthGovbrJusBR` e :class:`InputAuthGovbrPdpj`.
        """
        nome = f"{type(self).__name__}.auth_govbr()"
        try:
            inp = self.INPUT_AUTH_GOVBR(
                timeout=timeout, salvar=salvar, navegador=navegador, manter_login=manter_login, **kwargs
            )
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, nome, schema_cls=self.INPUT_AUTH_GOVBR)
            raise
        cookies_do_sso: list[dict[str, Any]] | None = [] if inp.manter_login else None
        credencial = obter_credencial_govbr(
            timeout=inp.timeout, navegador=inp.navegador, cookies_do_sso=cookies_do_sso
        )
        if cookies_do_sso is not None:
            credencial = _com_token_offline(credencial, cookies_do_sso)
        self.auth(credencial.access_token)
        auth = self._instalar_credencial(credencial, salvar_renovacao=inp.salvar)
        if inp.salvar and not _salvar_sem_derrubar(credencial):
            # O cache ficou com a credencial anterior; ler dele trocaria o refresh
            # recem-obtido por um antigo.
            auth.ler_cache = None
        if credencial.refresh_token is None:
            logger.warning(
                "O portal nao entregou refresh token; quando o access token vencer, "
                "sera preciso chamar auth_govbr() de novo."
            )
        return True

    def sair(self) -> bool:
        """Encerra o login: revoga a sessão no SSO do PJe e apaga o cache.

        Revoga o refresh token desta instância e o do cache de
        :meth:`auth_govbr`, e apaga o arquivo do cache. Serve sobretudo ao
        login de ``auth_govbr(manter_login=True)``, cujo token não vence: sem
        a revogação, quem tiver uma cópia do cache consulta em seu nome. As
        outras instâncias deixam de renovar o token; o access token já
        emitido pode valer até vencer (até 8 h, no login com
        ``manter_login=True``). Encerrada a sessão, o ``PDPJ_REFRESH`` da
        mesma sessão, em qualquer máquina, também deixa de valer; as
        variáveis de ambiente não são apagadas.

        Returns:
            ``True`` quando o SSO revogou ao menos uma sessão; ``False``
                quando não havia refresh token ou o SSO já o recusava.

        Raises:
            SsoPdpjIndisponivelError: Quando o SSO não responde ou responde
                com erro do servidor. A sessão pode continuar valendo, e o
                cache e o token desta instância ficam, para tentar de novo.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr(manter_login=True)
            >>> pdpj.sair()
        """
        candidatos = []
        if isinstance(self.session.auth, AuthPdpj):
            candidatos.append(self.session.auth.credencial.refresh_token)
        do_cache = carregar_credencial_cache()
        if do_cache is not None:
            candidatos.append(do_cache.refresh_token)
        revogou = False
        for refresh in dict.fromkeys(r for r in candidatos if r is not None):
            # Um a um, sem parar no primeiro: o do cache pode ser de outro login.
            revogou = revogar(refresh) or revogou
        if apagar_cache():
            logger.info("Cache do token do PDPJ apagado.")
        self.token = None
        self.session.headers.pop("Authorization", None)
        self.session.auth = None
        return revogou


def _com_token_offline(credencial: CredencialPdpj, cookies_do_sso: list[dict[str, Any]]) -> CredencialPdpj:
    """A credencial offline, pedida com os cookies do login; na falha, avisa e devolve a do portal."""
    if not cookies_do_sso:
        motivo = "o navegador fechou antes de os cookies do SSO serem lidos"
    else:
        try:
            return pedir_token_offline(cookies_do_sso)
        except TokenOfflineError as exc:
            motivo = str(exc)
    avisar(
        f"O token offline do PDPJ nao veio: {motivo}. O login segue com o token do portal, que deixa de "
        "renovar quando a sessao do SSO acaba (numa medicao, antes de 9,8 h de login); para tentar de novo, "
        "chame auth_govbr(manter_login=True)."
    )
    return credencial


def _credencial_do_refresh_no_ambiente() -> CredencialPdpj | None:
    """Troca o refresh token de ``PDPJ_REFRESH`` por um access token; na falha, avisa e devolve ``None``.

    Medido em 25/12/2026: o refresh offline continua renovando depois de trocado por outro, então o
    mesmo valor serve a várias máquinas e a vários processos. O ``sair()`` encerra a sessão de todos.
    """
    valor = os.environ.get(NOME_ENV_REFRESH, "").strip()
    if not valor:
        return None
    try:
        return renovar(valor)
    except ErroSsoPdpj as exc:
        # A mensagem do erro e a do SSO, sem o token.
        avisar(f"O token de renovacao em {NOME_ENV_REFRESH} nao serviu: {exc} Ele foi ignorado.")
        return None


def _salvar_sem_derrubar(credencial: CredencialPdpj) -> bool:
    """Grava o cache e diz se deu certo; a falha vira aviso, porque a credencial já está em uso."""
    try:
        caminho = salvar_credencial(credencial)
    except OSError as exc:
        # Loga o erro de disco, nunca o token.
        logger.warning(  # nosemgrep: python-logger-credential-disclosure
            "Nao foi possivel gravar o cache do token do PDPJ: %s", exc,
        )
        return False
    # Loga o caminho do cache, nunca o token.
    logger.info("Token do PDPJ gravado em %s.", caminho)  # nosemgrep: python-logger-credential-disclosure
    return True
