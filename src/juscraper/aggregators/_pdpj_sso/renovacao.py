"""Renovação do access token pelo refresh token do SSO do PJe."""
from __future__ import annotations

from collections.abc import Callable

import jwt
import requests

from ...core.corpo_json import corpo_json_objeto
from ...core.exceptions import FalhaDeAutenticacaoError
from ...core.sessao import CompressaoNaoSuportadaError, nova_sessao
from .credencial import MARGEM_RENOVACAO, CredencialPdpj, ler_exp, vigente

# Endpoints OpenID Connect do SSO do PJe.
URL_SSO = "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect"
# O que emite e renova o access token.
URL_EMISSAO = f"{URL_SSO}/token"
# O que encerra a sessao do refresh token, que deixa de renovar.
URL_LOGOUT = f"{URL_SSO}/logout"
# Cliente publico do portal de servicos: o Keycloak nao exige segredo na troca.
CLIENT_ID = "portalexterno-frontend"


class ErroSsoPdpj(FalhaDeAutenticacaoError, RuntimeError):
    """Falha ao renovar o token no SSO do PJe.

    Não herda de ``requests.RequestException`` de propósito: os downloads a tratariam
    como falha do documento ou do processo, em silêncio.
    """

    interrupcao = "da falha do SSO"


class RenovacaoPdpjError(ErroSsoPdpj):
    """O SSO recusou a renovação: a sessão acabou e só um novo login resolve."""


class SsoPdpjIndisponivelError(ErroSsoPdpj):
    """O SSO não respondeu ou respondeu com erro transitório; repetir a chamada pode resolver.

    Para o lote, como toda falha de autenticação, mas é ``passageira``: com ``retomada=``,
    a falha depois de alguma unidade gravada vira ``ColetaParcialError``.
    """

    passageira = True


# Status com que o Keycloak recusa um refresh token vencido, revogado ou
# desconhecido (``invalid_grant``). Qualquer outro erro e tratado como
# transitorio e a proxima requisicao tenta de novo.
_STATUS_RECUSA = frozenset({400, 401})
_MENSAGEM_RECUSA = "O SSO do PJe recusou a renovacao do token. A sessao expirou: chame auth_govbr() de novo."


def renovar(refresh_token: str, timeout: float = 30.0) -> CredencialPdpj:
    """Troca o refresh token por um access token novo, numa sessão avulsa (sem :class:`AuthPdpj`).

    Raises:
        RenovacaoPdpjError: Quando o SSO recusa o refresh token (HTTP 400 ou 401) ou não devolve access.
        SsoPdpjIndisponivelError: Em erro de rede ou outro erro HTTP do SSO, transitório.
        ErroSsoPdpj: Quando o corpo vem comprimido numa codificação que o urllib3 não descomprime.
    """
    try:
        with nova_sessao() as sessao:
            resposta = sessao.post(
                URL_EMISSAO,
                data={"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": CLIENT_ID},
                timeout=timeout,
            )
    except requests.RequestException as exc:
        raise SsoPdpjIndisponivelError(
            f"O SSO do PJe nao respondeu ao renovar o token ({type(exc).__name__}); tente de novo."
        ) from exc
    except CompressaoNaoSuportadaError as exc:
        raise ErroSsoPdpj(f"O SSO do PJe respondeu a renovacao do token num corpo ilegivel: {exc}") from exc
    if resposta.status_code in _STATUS_RECUSA:
        raise RenovacaoPdpjError(f"{_MENSAGEM_RECUSA} (HTTP {resposta.status_code})")
    if not resposta.ok:
        raise SsoPdpjIndisponivelError(
            f"O SSO do PJe respondeu HTTP {resposta.status_code} ao renovar o token; tente de novo."
        )
    dados = corpo_json_objeto(resposta)
    access = dados.get("access_token")
    if not isinstance(access, str) or not access:
        raise RenovacaoPdpjError(f"{_MENSAGEM_RECUSA} (resposta sem access_token)")
    # O Keycloak pode rotacionar o refresh token; sem um novo, o antigo segue valendo.
    return CredencialPdpj(access, dados.get("refresh_token") or refresh_token)


def revogar(refresh_token: str, timeout: float = 30.0) -> bool:
    """Encerra no SSO a sessão do refresh token: as renovações seguintes são recusadas.

    Returns:
        ``True`` quando o SSO revogou a sessão; ``False`` quando ele recusou o
            refresh token (HTTP 400 ou 401), que já não valia.

    Raises:
        SsoPdpjIndisponivelError: Em erro de rede ou outro erro HTTP do SSO; a
            sessão pode continuar valendo, e repetir a chamada pode resolver.
    """
    try:
        with nova_sessao() as sessao:
            resposta = sessao.post(
                URL_LOGOUT, data={"client_id": CLIENT_ID, "refresh_token": refresh_token}, timeout=timeout,
            )
    except (requests.RequestException, CompressaoNaoSuportadaError) as exc:
        raise SsoPdpjIndisponivelError(
            f"O SSO do PJe nao respondeu ao encerrar a sessao ({type(exc).__name__}); tente de novo."
        ) from exc
    # Medido entre 22 e 24/12/2026: o logout que revoga responde 204, e a
    # renovacao seguinte com o mesmo refresh da 400 ``invalid_grant``.
    if resposta.status_code in _STATUS_RECUSA:
        return False
    if not resposta.ok:
        raise SsoPdpjIndisponivelError(
            f"O SSO do PJe respondeu HTTP {resposta.status_code} ao encerrar a sessao; tente de novo."
        )
    return True


class AuthPdpj(requests.auth.AuthBase):
    """Põe o ``Authorization`` em cada requisição e renova o token antes de vencer.

    Fica em ``session.auth``, que o ``requests`` aplica depois de mesclar os cabeçalhos:
    o valor posto aqui vence o da sessão e o de qualquer chamada.
    """

    def __init__(
        self,
        credencial: CredencialPdpj,
        ao_renovar: Callable[[CredencialPdpj], None] | None = None,
        ler_cache: Callable[[], CredencialPdpj | None] | None = None,
    ) -> None:
        self.credencial = credencial
        self.ao_renovar = ao_renovar
        self.ler_cache = ler_cache
        # Refresh tokens que o SSO ja recusou: nao voltam a ser enviados, e a
        # requisicao seguinte levanta sem novo POST. Guardar o token, e nao a
        # falha, deixa um refresh novo gravado no cache por outra instancia ser
        # tentado.
        self._recusados: set[str] = set()
        self._ultima_recusa = _MENSAGEM_RECUSA

    def __call__(self, requisicao: requests.PreparedRequest) -> requests.PreparedRequest:
        """Põe o access token na requisição, renovando-o antes se estiver para vencer."""
        if self.credencial.refresh_token is not None and not vigente(self.credencial.access_token, MARGEM_RENOVACAO):
            self._renovar()
        requisicao.headers["Authorization"] = f"Bearer {self.credencial.access_token}"
        return requisicao

    def _renovar(self) -> None:
        do_cache = self.ler_cache() if self.ler_cache is not None else None
        if do_cache is not None and do_cache.access_token != self.credencial.access_token and _access_vigente(
            do_cache.access_token
        ):
            # Outra instancia (JusBR e PDPJ no mesmo notebook, ou outro processo)
            # ja renovou ou refez o login e gravou o cache. Sem refresh no cache,
            # o proprio segue guardado para quando o access adotado vencer.
            self._trocar(CredencialPdpj(do_cache.access_token, do_cache.refresh_token or self.credencial.refresh_token))
            return
        # O refresh do cache vem primeiro porque o desta instancia pode ter sido
        # rotacionado e revogado; se o SSO recusar o do cache, o proprio ainda e
        # tentado.
        candidatos = [do_cache.refresh_token if do_cache is not None else None, self.credencial.refresh_token]
        for refresh in dict.fromkeys(r for r in candidatos if r is not None and r not in self._recusados):
            try:
                nova = renovar(refresh)
            except RenovacaoPdpjError as exc:
                self._recusados.add(refresh)
                self._ultima_recusa = str(exc)
                continue
            self._trocar(nova)
            return
        # Excecao nova a cada chamada: relevantar sempre o mesmo objeto faria o
        # traceback crescer a cada requisicao de quem captura e segue o laco.
        raise RenovacaoPdpjError(self._ultima_recusa)

    def _trocar(self, nova: CredencialPdpj) -> None:
        self.credencial = nova
        if self.ao_renovar is not None:
            self.ao_renovar(nova)


def _access_vigente(token: str) -> bool:
    """Access token que é JWT e ainda vale além da margem; lixo no cache não conta."""
    try:
        ler_exp(token)
    except jwt.InvalidTokenError:
        return False
    return vigente(token, MARGEM_RENOVACAO)
