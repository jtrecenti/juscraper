"""Métodos de autenticação que JusBR e PDPJ compartilham."""
from __future__ import annotations

import logging
from typing import Any, ClassVar, TypeVar

import pandas as pd
import requests
from pydantic import ValidationError

from ...core.exceptions import CredencialRecusadaError
from ...core.failures import anotar_falhas_anteriores
from ...schemas import RetomadaMixin
from ...utils.lote import ColetaPorItem, coletar_linhas_por_item
from ...utils.params import raise_on_extra_kwargs
from .cache import carregar_credencial_cache, carregar_credencial_padrao, salvar_credencial
from .credencial import CredencialPdpj
from .login import obter_credencial_govbr
from .renovacao import AuthPdpj, ErroSsoPdpj
from .schemas import InputAuthGovbrBase

logger = logging.getLogger(__name__)

_Item = TypeVar("_Item")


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
                "com um JWT ja obtido, ou defina a variavel de ambiente PDPJ_JWT."
            )

    @staticmethod
    def _coletar_com_nota(
        itens: list[_Item], coleta: ColetaPorItem[_Item], *, inp: RetomadaMixin, falhas: list[str], descricao: str,
    ) -> pd.DataFrame:
        """:func:`~juscraper.utils.lote.coletar_linhas_por_item`; o 401 do token e o SSO propagam com as ``falhas``.

        As falhas anteriores vão numa nota do erro, com ``descricao``
        (:func:`~juscraper.core.failures.anotar_falhas_anteriores`).
        """
        try:
            return coletar_linhas_por_item(itens, coleta, inp=inp)
        except (CredencialRecusadaError, ErroSsoPdpj) as erro:
            anotar_falhas_anteriores(erro, falhas, descricao)
            raise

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
        """Autentica com a primeira credencial válida do ambiente ou do cache."""
        encontrada = carregar_credencial_padrao(self.NOMES_ENV_TOKEN)
        if encontrada is None:
            return
        credencial, veio_do_cache = encontrada
        self._instalar_credencial(credencial, salvar_renovacao=veio_do_cache)

    def auth_govbr(
        self,
        timeout: float = 300.0,
        *,
        salvar: bool = True,
        navegador: str | None = None,
        **kwargs: Any,
    ) -> bool:
        """Obtém o token do PDPJ pelo login no gov.br, no Chrome da máquina.

        Abre o portal de serviços do PDPJ no Chrome, Chromium ou Edge
        instalado, com perfil temporário; a pessoa faz o login (CPF, senha,
        captcha e segundo fator) e o método captura o token que o portal
        recebe. Com refresh token, as requisições seguintes renovam o access
        token sozinhas. Exige navegador com janela, então não roda em Colab
        nem em CI; nesses ambientes, use ``auth(token)`` ou a variável
        ``PDPJ_JWT``.

        Args:
            timeout: Segundos para concluir o login. Default ``300``.
            salvar: Grava a credencial em
                ``$XDG_CONFIG_HOME/juscraper/pdpj_token.json`` (ou
                ``~/.config/...``), com permissão ``0600``, para as proximas
                instâncias do JusBR e do PDPJ carregarem sem novo login; as
                renovações também são gravadas. Default ``True``.
            navegador: Executável do Chrome, Chromium ou Edge.
                ``None`` procura um instalado. Default ``None``.
            **kwargs: Nenhum parâmetro adicional é aceito.

        Returns:
            ``True`` quando o token foi aceito.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ExtraAusenteError: Quando falta o extra ``juscraper[navegador]``.
            RuntimeError: Quando não há navegador, a janela é fechada ou o
                prazo acaba sem token.
            ValueError: Quando o token capturado é inválido ou já expirou.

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
            inp = self.INPUT_AUTH_GOVBR(timeout=timeout, salvar=salvar, navegador=navegador, **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, nome, schema_cls=self.INPUT_AUTH_GOVBR)
            raise
        credencial = obter_credencial_govbr(timeout=inp.timeout, navegador=inp.navegador)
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
