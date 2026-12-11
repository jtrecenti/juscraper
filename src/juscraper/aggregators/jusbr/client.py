"""Cliente público do JusBR para a Plataforma Digital do Poder Judiciário."""

import logging
import urllib.parse
from collections.abc import Callable, Hashable, Iterator, Mapping
from functools import partial
from itertools import groupby
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError

from ...core.auth import validar_jwt
from ...core.avisos import avisar
from ...core.celula import texto_da_celula
from ...core.exceptions import ExtraAusenteError, importando_extra
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    STATUS_CONSULTA_FALHA,
    anotar_falhas_anteriores,
    avisar_falhas,
    motivo_de_varios_pedidos,
    motivo_do_item,
)
from ...core.http import RETRYABLE_STATUSES, HTTPScraper, RequestPolicy
from ...core.lote import LinhasDoItem, coletar_linhas_por_item, impressao_das_linhas
from ...core.parse_utils import clean_document_text, corpo_json_objeto
from ...utils.cnj import clean_cnj
from ...utils.params import raise_on_extra_kwargs
from .._pdpj_sso import CredencialPdpj, PdpjSsoMixin
from .._pdpj_sso.renovacao import INTERRUPCAO_DO_SSO, ErroSsoPdpj
from .download import USER_AGENT, fetch_document_binary, fetch_document_text, fetch_process_details, fetch_process_list
from .parse import parse_process_details_response, parse_process_list_response
from .schemas import InputAuthGovbrJusBR, InputAuthJusBR, InputCPOPGJusBR, InputDownloadDocumentsJusBR

logger = logging.getLogger(__name__)

_MENSAGEM_SEM_AUTH = (
    "Autenticacao necessaria. Chame auth_govbr() para entrar pelo gov.br, auth(token) com um JWT "
    "ja obtido, ou defina a variavel de ambiente PDPJ_JWT."
)

_PREFERRED_DOCUMENT_COLUMNS = (
    'numero_processo', 'idDocumento', 'idCodex', 'sequencia', 'descricao', 'nome',
    'tipoDocumento', 'tipo', 'dataHoraJuntada', 'dataJuntada', 'nivelSigilo',
    'hrefTexto', 'hrefBinario', 'texto', '_raw_text_api', '_raw_binary_api', COLUNA_MOTIVO_FALHA,
)

# O JusBR bate nos serviços da PDPJ, onde o 403 nega um recurso (uma peça
# sigilosa, por exemplo) com token válido: retentar só repete a negativa.
_STATUS_RETENTAVEIS = RETRYABLE_STATUSES - {403}

# Descrição das falhas no aviso agregado e na nota do 401 de cada método.
_DESCRICAO_FALHAS_CPOPG = "consulta(s) de processo"
_DESCRICAO_FALHAS_DOCUMENTOS = "download(s) de documento"


def _coerce_document_metadata_container(
    metadata: object,
    location: str,
    numero_processo: str,
) -> list[Any] | None:
    """Coage uma coleção externa ou sinaliza que o próximo fallback deve ser tentado."""
    if isinstance(metadata, np.ndarray):
        metadata = metadata.tolist()
    if metadata is None or (isinstance(metadata, list) and not metadata):
        return None
    if isinstance(metadata, list):
        return metadata
    logger.warning(
        "Metadados em %s não são uma lista para o processo %s. Conteúdo: %s",
        location,
        numero_processo,
        str(metadata)[:100],
    )
    return None


def _iter_document_metadata(
    detalhes: dict[str, Any],
    numero_processo: str,
) -> Iterator[dict[str, Any]]:
    """Itera a primeira coleção válida na precedência exposta pelo JusBR."""
    dados_basicos = detalhes.get('dadosBasicos')
    tramitacao_atual = detalhes.get('tramitacaoAtual')
    candidates = (
        ('dadosBasicos.documentos', dados_basicos.get('documentos') if isinstance(dados_basicos, dict) else None),
        ('documentos', detalhes.get('documentos')),
        (
            'tramitacaoAtual.documentos',
            tramitacao_atual.get('documentos') if isinstance(tramitacao_atual, dict) else None,
        ),
    )
    for location, metadata in candidates:
        metadata_list = _coerce_document_metadata_container(
            metadata,
            location,
            numero_processo,
        )
        if metadata_list is None:
            continue
        found_document = False
        for item in metadata_list:
            if not isinstance(item, dict):
                logger.warning(
                    "Item na lista de documentos não é um dicionário para o processo %s. Item: %s",
                    numero_processo,
                    str(item)[:100],
                )
                continue
            found_document = True
            yield item
        if found_document:
            return

    logger.warning(
        "Lista válida de metadados de documentos não encontrada para o processo %s. "
        "Conteúdo de 'detalhes' (início): %s",
        numero_processo,
        str(detalhes)[:200],
    )


def _extract_document_uuid(href: object) -> str | None:
    """Extrai o identificador situado após o segmento ``/documentos/``."""
    if not isinstance(href, str):
        return None
    _, marker, path_after_marker = href.partition('/documentos/')
    if not marker:
        return None
    document_uuid, _, _ = path_after_marker.partition('/')
    return document_uuid or None


def _processo_da_linha(row: pd.Series) -> str | None:
    """O ``numeroProcesso`` limpo de uma linha de ``download_documents``, a chave do limite por processo."""
    numero_processo = texto_da_celula(row.get('numeroProcesso'))
    return clean_cnj(numero_processo) if numero_processo else None


def _tabela_cpopg(linhas: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
    """O DataFrame do ``cpopg``, com ``processo_pesquisado`` na primeira coluna; sem linha, ``processo`` e o motivo."""
    if len(linhas) == 0:
        # As colunas que toda linha traz, de sucesso ou de fallback.
        return pd.DataFrame(columns=['processo', COLUNA_MOTIVO_FALHA])
    df = pd.DataFrame(linhas)
    if 'processo_pesquisado' in df.columns:
        df = df[['processo_pesquisado', *(col for col in df.columns if col != 'processo_pesquisado')]]
    return df


def _falhas_da_tabela(df: pd.DataFrame, coluna: str) -> list[str]:
    """As entradas do aviso lidas da tabela da pasta da retomada: a ``coluna`` do processo e o motivo."""
    if df.empty:
        return []
    return [
        f"processo {processo}: {motivo}"
        for processo, motivo in zip(df[coluna], df[COLUNA_MOTIVO_FALHA], strict=True)
        if isinstance(motivo, str)
    ]


def _build_documents_dataframe(rows: list[dict[str, Any]] | pd.DataFrame) -> pd.DataFrame:
    """Monta o DataFrame preservando a ordem pública e os campos auxiliares."""
    if len(rows) == 0:
        # Segue adiante: o laço abaixo dá ao DataFrame vazio as colunas fixas.
        logger.info("Nenhum documento foi baixado ou processado.")

    dataframe = pd.DataFrame(rows)
    for column in _PREFERRED_DOCUMENT_COLUMNS:
        if column not in dataframe.columns:
            dataframe[column] = None
    # Ordem fixa, com ou sem linhas: as colunas preferidas na ordem declarada,
    # depois as do metadado da peça em ordem alfabética.
    extras = sorted(set(dataframe.columns).difference(_PREFERRED_DOCUMENT_COLUMNS))
    dataframe = dataframe[[*_PREFERRED_DOCUMENT_COLUMNS, *extras]]

    logger.info(
        "Download de documentos finalizado. Total de linhas de documentos: %d.",
        len(dataframe)
    )
    return dataframe


_Conteudos = tuple[str | None, str | None, bytes | None, str | None]
"""Texto bruto, texto limpo, binário e motivo, na ordem de ``_fetch_document_contents``."""

_SEM_CONTEUDO: _Conteudos = (None, None, None, None)


def _linha_documento(document_metadata: dict[str, Any], numero_processo: str, conteudos: _Conteudos) -> dict[str, Any]:
    """Linha de ``download_documents``: o metadado com os conteúdos e o motivo."""
    raw_text, texto, raw_binary, motivo = conteudos
    return {
        **document_metadata,
        'numero_processo': numero_processo,
        'texto': texto,
        '_raw_text_api': raw_text,
        '_raw_binary_api': raw_binary,
        COLUNA_MOTIVO_FALHA: motivo,
    }


def _documentos_sem_pedido(
    grupo: list[tuple[Hashable, pd.Series]], motivo: str | None, max_docs_per_process: int | None,
) -> list[dict[str, Any]]:
    """As linhas dos documentos do processo que o encerramento do lote deixou sem pedido, com o motivo."""
    linhas: list[dict[str, Any]] = []
    for _, row in grupo:
        numero_processo = texto_da_celula(row.get('numeroProcesso'))
        detalhes = row.get('detalhes')
        if not numero_processo or not isinstance(detalhes, dict):
            continue
        documentos = list(_iter_document_metadata(detalhes, numero_processo))[:max_docs_per_process]
        linhas += [_linha_documento(meta, numero_processo, (*_SEM_CONTEUDO[:3], motivo)) for meta in documentos]
    return linhas


def _tentar(buscar: Callable[[], Any], descricao: str, falhas: list[str]) -> tuple[Any, str | None]:
    """Executa ``buscar``; na falha, devolve ``(None, motivo)`` com o motivo de ``motivo_do_item``.

    O motivo entra em ``falhas`` com ``descricao``. O destino da falha é o de
    ``destino_da_falha`` (``juscraper.core.failures``).
    """
    try:
        return buscar(), None
    except Exception as exc:  # noqa: BLE001 - motivo_do_item levanta a falha que propaga
        motivo = motivo_do_item(exc)
        logger.warning("Falha em %s: %s", descricao, motivo)
        falhas.append(f"{descricao}: {motivo}")
        return None, motivo


def _linha_do_cnj_invalido(cnj_input: str) -> dict[str, Any]:
    """A linha do CNJ que não se limpa: ``status_consulta`` ``"CNJ Invalido"``, sem motivo (não houve pedido)."""
    return {
        'processo': cnj_input,
        'processo_pesquisado': cnj_input,
        'status_consulta': 'CNJ Invalido',
        COLUNA_MOTIVO_FALHA: None,
    }


def _cnj_sem_pedido(cnj_input: str, motivo: str | None) -> list[dict[str, Any]]:
    """A linha do CNJ que o encerramento do lote deixou sem pedido, como a de :meth:`JusbrScraper._consultar_cnj`.

    O CNJ vai limpo, e o inválido sai como sairia consultado: sem pedido e sem motivo.
    """
    cnj_cleaned = clean_cnj(cnj_input)
    if not cnj_cleaned:
        return [_linha_do_cnj_invalido(cnj_input)]
    return [{
        'processo': cnj_cleaned, 'processo_pesquisado': cnj_cleaned,
        'status_consulta': STATUS_CONSULTA_FALHA, COLUNA_MOTIVO_FALHA: motivo,
    }]


class JusbrScraper(PdpjSsoMixin, HTTPScraper):
    """Raspador para o JusBR (consulta unificada da PDPJ-CNJ).

    Este scraper interage com a API da Plataforma Digital do Poder Judiciário (PDPJ).
    """

    BASE_API_URL_V2 = "https://portaldeservicos.pdpj.jus.br/api/v2/processos/"
    BASE_API_URL_V1_DOCS = (
        "https://api-processo.data-lake.pdpj.jus.br/processo-api/api/v1/processos/"
    )

    # Schemas pydantic da API publica (``extra="forbid"``). Expostos como
    # atributos de classe — fonte da verdade dos parametros aceitos (mesmo
    # padrao do agregador irmao PDPJ).
    INPUT_AUTH = InputAuthJusBR
    INPUT_AUTH_GOVBR = InputAuthGovbrJusBR
    INPUT_CPOPG = InputCPOPGJusBR
    INPUT_DOWNLOAD_DOCUMENTS = InputDownloadDocumentsJusBR

    # ``JUSBR_JWT`` segue aceita porque o script de captura de fixtures ja a usa.
    NOMES_ENV_TOKEN = ("PDPJ_JWT", "JUSBR_JWT")

    # "listagem" serve à lista de processos e aos detalhes, que são JSON;
    # "documento", ao texto e ao binário, que são maiores e mais lentos. O
    # usuário ajusta qualquer campo com ``politica=`` no construtor.
    # O 401 é o da credencial de quem usa: sai CredencialRecusadaError, que propaga em todo laço.
    credencial_de_quem_usa: ClassVar[bool] = True
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(
            timeout=15, retryable_statuses=_STATUS_RETENTAVEIS, retry_on_timeout=True, expect_json=True,
        ),
        "documento": RequestPolicy(timeout=30, retryable_statuses=_STATUS_RETENTAVEIS, retry_on_timeout=True),
    }

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 0.5,
        token: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; com ``token=``, valida-o por :meth:`auth`.

        Args:
            verbose: Nível de log.
            download_path: Diretório de download.
            sleep_time: Intervalo mínimo, em segundos, entre os pedidos de um
                processo e os do seguinte, e entre os de um documento e os do
                seguinte (o documento sem arquivo não faz pedido nem espera).
            token: JWT do SSO da PDPJ. ``None`` carrega a credencial de
                ``PDPJ_JWT``, de ``JUSBR_JWT`` ou do cache de :meth:`auth_govbr`;
                sem nenhuma, exige :meth:`auth` antes das consultas.
            politica: Ajustes por campo dos perfis ``"listagem"`` e
                ``"documento"``, como ``{"documento": {"timeout": 10}}``. Ver
                ``RequestPolicy`` em ``juscraper.core.http``.

        Raises:
            ValueError: Quando ``token`` é inválido ou está expirado, ou quando
                ``politica`` cita perfil ou campo desconhecido ou traz valor
                inválido (``max_retries`` que não é inteiro >= 1,
                ``base_backoff``, ``max_backoff`` ou ``max_retry_after`` que
                não é número positivo e finito, ``expect_json`` que não é
                ``bool``, ``timeout`` que não é ``None``, número positivo e
                finito nem o par ``(conexão, leitura)``).
        """
        super().__init__(
            "jusbr", verbose=verbose, download_path=download_path, sleep_time=sleep_time, politica=politica,
        )
        self.token: str | None = None
        if token is not None:
            self.auth(token)
        else:
            self._carregar_credencial_padrao()

    def _configure_session(self, session: requests.Session) -> None:
        # PDPJ rejeita User-Agent não-browser; sobrescreve o default do
        # HTTPScraper (``juscraper/<version>``) por uma string Chrome/Edg.
        session.headers.update({'user-agent': USER_AGENT})

    def auth(self, token: str, **kwargs: Any) -> bool:
        """Define o token JWT para autenticação e o decodifica para verificação.

        Um token recusado não muda o estado: o token anterior, se havia, continua
        em ``token`` e no header.

        Args:
            token: JWT da PDPJ, como o que ``auth_govbr()`` obtém.
            **kwargs: Nenhum parâmetro adicional é aceito.

        Returns:
            Sempre ``True``; token recusado levanta ``ValueError``.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputAuthJusBR`, ``extra="forbid"``).
            ValueError: Quando o token é inválido ou está expirado (ver
                :func:`juscraper.core.auth.validar_jwt`).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth("eyJhbGciOi...")
        """
        try:
            inp = self.INPUT_AUTH(token=token, **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, "JusbrScraper.auth()", schema_cls=self.INPUT_AUTH)
            raise
        token = inp.token
        claims = validar_jwt(token)
        # Só depois da validação: um ``auth()`` que falha mantém o token anterior.
        self._instalar_credencial(CredencialPdpj(token), salvar_renovacao=False)
        if self.verbose > 0:
            logger.info("Token JWT definido e decodificado com sucesso!")
            if self.verbose > 1:
                logger.debug("  Token decodificado com %d claims.", len(claims))
        return True

    def auth_firefox(self) -> bool:
        """Obtém o token pela sessão do SSO da PDPJ aberta no Firefox.

        Deprecado a partir da 0.7.0, com remoção prevista na 0.8.0: use
        ``auth_govbr()``, com o extra ``juscraper[govbr]``, que faz o login no
        gov.br, guarda o token em cache e o renova sozinho. Até a remoção,
        este método continua funcionando e emite ``DeprecationWarning``.

        Lê os cookies de ``sso.cloud.pje.jus.br`` do perfil do Firefox, pede um
        código de autorização ao SSO e o troca por um token, que passa por
        :meth:`auth`. As duas requisições usam o ``timeout`` do perfil
        ``"listagem"``. Exige o extra ``juscraper[firefox]``. O refresh token
        não é aproveitado: o token obtido aqui não é renovado sozinho.

        Returns:
            ``True`` quando o token foi aceito.

        Raises:
            ExtraAusenteError: Quando o ``browser_cookie3`` (extra
                ``juscraper[firefox]``) não está instalado.
            RuntimeError: Quando os cookies do Firefox não podem ser lidos
                (sem perfil do Firefox), ou quando a resposta do SSO não traz o
                cabeçalho ``Location``, o ``code`` no fragmento ou o
                ``access_token``; em geral, sessão do Firefox ausente ou
                vencida. A mensagem diz onde fazer login.
            ValueError: Quando o token devolvido é inválido ou está expirado.
            requests.RequestException: Falha de rede ao falar com o SSO.

        Avisos:
            ``DeprecationWarning``: Em toda chamada, com a migração para
            ``auth_govbr()``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_firefox()
        """
        avisar(
            "JusbrScraper.auth_firefox() está deprecado e vai deixar de existir. "
            "Use auth_govbr(), com o extra juscraper[govbr]: ele faz o login no gov.br e renova o token sozinho.",
            DeprecationWarning,
        )
        with importando_extra(ExtraAusenteError(
            "browser_cookie3", "firefox", uso="o `auth_firefox()`", tribunal="JusBR",
            complemento="Sem o extra, passe um token já obtido em `auth(token)` ou use `auth_govbr()`.",
        )):
            import browser_cookie3  # noqa: PLC0415 - extra [firefox]

        u = (
            "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/"
            "openid-connect/auth?client_id=portalexterno-frontend"
            "&redirect_uri=https://portaldeservicos.pdpj.jus.br/home?state=meu_state"
            "&session_state=1234&state=1234&response_mode=fragment&response_type=code"
            "&scope=openid&nonce=1234&prompt=none"
        )
        timeout = self._perfis_http["listagem"].timeout

        orientacao_login = (
            "Faça login em https://portaldeservicos.pdpj.jus.br pelo Firefox e tente de novo, "
            "ou use `auth_govbr()`."
        )
        try:
            cookies = browser_cookie3.firefox(domain_name="sso.cloud.pje.jus.br")
        except browser_cookie3.BrowserCookieError as exc:
            raise RuntimeError(
                "JusBR: não foi possível ler os cookies do Firefox. "
                f"Instale e abra o Firefox para criar um perfil. {orientacao_login}"
            ) from exc
        session = requests.Session()
        session.cookies.update(cookies)

        resp = session.get(u, allow_redirects=False, timeout=timeout)
        location_url = resp.headers.get("Location")
        if location_url is None:
            raise RuntimeError(f"JusBR: cabeçalho 'Location' ausente na resposta de auth. {orientacao_login}")
        fragment = urllib.parse.urlparse(location_url).fragment
        params = urllib.parse.parse_qs(fragment)
        codes = params.get("code", [])
        if not codes:
            raise RuntimeError(
                f"JusBR: sessão do Firefox ausente ou vencida, 'code' não recebido do SSO. {orientacao_login}"
            )
        code = codes[0]
        # URL do endpoint de token do SSO, não uma senha.
        token_url = "https://sso.cloud.pje.jus.br/auth/realms/pje/protocol/openid-connect/token"  # nosec  # noqa: S105
        data = {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": "portalexterno-frontend",
            "redirect_uri": (
                "https://portaldeservicos.pdpj.jus.br/home?state=meu_state&session_state=1234"
            )
        }
        resp = session.post(token_url, data=data, timeout=timeout)
        token = corpo_json_objeto(resp).get("access_token")
        if not isinstance(token, str) or not token:
            raise RuntimeError(
                f"JusBR: 'access_token' ausente na resposta do SSO (HTTP {resp.status_code}). "
                "Tente de novo ou use `auth_govbr()`."
            )
        return self.auth(token)

    def cpopg(self, id_cnj: str | list[str], **kwargs: Any) -> pd.DataFrame:
        """Consulta processos pelo número CNJ (ou lista de números CNJ) via API nacional.

        Uma consulta que falha não interrompe o lote: a linha sai com
        ``status_consulta`` igual a ``STATUS_CONSULTA_FALHA`` (de
        ``juscraper.core.failures``) e o motivo na coluna
        ``motivo_falha`` (``http_<status>``, ``retry_esgotado_<status>``,
        ``timeout``, ``conexao`` ou ``json_invalido``). O CNJ que a listagem
        responde com 404 sai "Nao encontrado na lista inicial", com
        ``motivo_falha`` ``None``; o 404 nos detalhes é falha (``http_404``).

        O 403 na listagem sai ``http_403``, e o motivo não diz a causa. Em
        campo, ele apareceu junto de processo ausente do data lake da PDPJ,
        mas também pode ser negativa real de acesso. Este raspador não
        consulta a PDPJ para separar os dois casos; quem precisa separar cruza
        o resultado com :class:`~juscraper.aggregators.pdpj.client.PdpjScraper`,
        que marca o processo ausente com ``nao_encontrado``.

        Args:
            id_cnj: Número CNJ, com ou sem máscara, ou lista de números.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e repetir a
                  chamada com os mesmos CNJs e a mesma pasta consulta só o que falta
                  ou falhou por motivo passageiro; a tabela devolvida é a da
                  pasta. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

        Returns:
            Uma linha por processo encontrado (ou por CNJ, quando a consulta
                falha ou não acha o processo), com ``processo_pesquisado`` na
                primeira coluna, ``status_consulta``, ``motivo_falha`` e os
                detalhes do processo. Sem nenhuma linha, um DataFrame vazio com
                ``processo`` e ``motivo_falha``, as colunas que toda linha traz.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputCPOPGJusBR`, ``extra="forbid"``).
            ValidationError: Quando ``id_cnj`` não é texto nem lista de textos.
            RuntimeError: Quando ``auth(token)`` não foi chamado antes.
            requests.HTTPError: Quando a API responde 401 (token ausente,
                expirado ou inválido). As linhas já obtidas se perdem, e as
                falhas anteriores vão numa nota do próprio erro (``__notes__``).
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos uma consulta falhou; um aviso por
            chamada, com a contagem e alguns exemplos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_govbr()
            >>> df = jusbr.cpopg("0000000-00.0000.0.00.0000")
        """
        try:
            inp = self.INPUT_CPOPG(id_cnj=id_cnj, **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, "JusbrScraper.cpopg()", schema_cls=self.INPUT_CPOPG)
            raise
        id_cnj = inp.id_cnj
        if not self.token:
            raise RuntimeError(_MENSAGEM_SEM_AUTH)

        id_cnj_list = [id_cnj] if isinstance(id_cnj, str) else id_cnj
        falhas: list[str] = []
        try:
            df = coletar_linhas_por_item(
                id_cnj_list,
                lambda cnj: LinhasDoItem.das_linhas(self._consultar_cnj(cnj, falhas)),
                _tabela_cpopg,
                sleep_time=0,  # o intervalo é por CNJ, em _consultar_cnj
                sem_consulta=_cnj_sem_pedido,
                inp=inp,
                tribunal="JusBR",
                metodo="cpopg",
                ordenar=_tabela_cpopg,
            )
        except requests.HTTPError as erro:
            # Só o 401 chega aqui; as falhas anteriores viram nota do erro.
            anotar_falhas_anteriores(erro, falhas, _DESCRICAO_FALHAS_CPOPG)
            raise
        except ErroSsoPdpj as erro_sso:
            anotar_falhas_anteriores(erro_sso, falhas, _DESCRICAO_FALHAS_CPOPG, interrupcao=INTERRUPCAO_DO_SSO)
            raise
        if inp.retomada is not None:
            falhas = _falhas_da_tabela(df, "processo")
        avisar_falhas(falhas, "JusbrScraper.cpopg", _DESCRICAO_FALHAS_CPOPG)
        return df

    def _consultar_cnj(self, cnj_input: str, falhas: list[str]) -> list[dict[str, Any]]:
        """Consulta um CNJ: listagem e, para cada processo listado, os detalhes.

        Toda linha sai com ``motivo_falha``: ``None`` quando a consulta respondeu
        (inclusive "Nao encontrado na lista inicial", o 404 da listagem), e o
        motivo quando a requisição falhou, com ``status_consulta`` igual a
        ``STATUS_CONSULTA_FALHA``. O 401 propaga.
        """
        cnj_cleaned = clean_cnj(cnj_input)
        if not cnj_cleaned:
            logger.warning("CNJ inválido fornecido e não pôde ser limpo: %s", cnj_input)
            return [_linha_do_cnj_invalido(cnj_input)]

        logger.info("Consultando processo CNJ: %s", cnj_cleaned)
        # A listagem e os detalhes de um CNJ juntos, a ``sleep_time`` ou mais dos pedidos do CNJ anterior.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._linhas_do_cnj(cnj_cleaned, falhas)

    def _linhas_do_cnj(self, cnj_cleaned: str, falhas: list[str]) -> list[dict[str, Any]]:
        """As linhas de :meth:`_consultar_cnj` para o CNJ válido: a listagem e os detalhes de cada processo dela."""
        linha_base = {'processo': cnj_cleaned, 'processo_pesquisado': cnj_cleaned}
        raw_list_data, motivo = _tentar(
            partial(fetch_process_list, self._request_with_retry, cnj_cleaned, self.BASE_API_URL_V2),
            f"processo {cnj_cleaned}, listagem", falhas,
        )
        if motivo is not None:
            return [{**linha_base, 'status_consulta': STATUS_CONSULTA_FALHA, COLUNA_MOTIVO_FALHA: motivo}]

        processos_content = parse_process_list_response(raw_list_data)
        if not processos_content:
            logger.warning("Nenhum processo encontrado para o CNJ: %s", cnj_cleaned)
            return [{
                **linha_base, 'status_consulta': 'Nao encontrado na lista inicial', COLUNA_MOTIVO_FALHA: None,
            }]

        linhas: list[dict[str, Any]] = []
        for processo_item in processos_content:
            numero_processo_oficial = processo_item.get('numeroProcesso')
            if not numero_processo_oficial:
                logger.warning(
                    "Item de processo sem 'numeroProcesso' para CNJ %s. Item: %s",
                    cnj_cleaned, processo_item
                )
                continue
            raw_details_data, motivo = _tentar(
                partial(
                    fetch_process_details, self._request_with_retry, numero_processo_oficial, self.BASE_API_URL_V2
                ),
                f"processo {numero_processo_oficial}, detalhes", falhas,
            )
            if motivo is not None:
                linhas.append({
                    **linha_base,
                    'numeroProcessoOficial': numero_processo_oficial,
                    'status_consulta': STATUS_CONSULTA_FALHA,
                    COLUNA_MOTIVO_FALHA: motivo,
                })
                continue
            parsed_details = parse_process_details_response(raw_details_data, cnj_cleaned)
            linhas.append({**parsed_details, COLUNA_MOTIVO_FALHA: None})
        return linhas

    def _fetch_document_contents(
        self,
        numero_processo: str,
        text_uuid: str | None,
        binary_uuid: str | None,
        falhas: list[str],
    ) -> _Conteudos:
        """Baixa texto e binário de forma independente para um documento.

        Returns:
            Texto bruto, texto limpo, binário e motivo de falha. O motivo é o do
                bloqueio anti-bot, se um dos dois o teve; senão, o do texto quando
                o texto falha, senão o do binário. As duas falhas entram em
                ``falhas``, e o ``None`` de cada conteúdo diz qual faltou.
        """
        numero_processo_clean = clean_cnj(numero_processo)
        descricao = f"processo {numero_processo}"
        raw_text = None
        motivo_texto = None
        if text_uuid:
            logger.debug(
                "Tentando baixar texto do documento UUID %s para processo %s.",
                text_uuid, numero_processo,
            )
            raw_text, motivo_texto = _tentar(
                partial(
                    fetch_document_text,
                    self._request_with_retry,
                    numero_processo_clean,
                    text_uuid,
                    self.BASE_API_URL_V1_DOCS,
                ),
                f"{descricao}, documento {text_uuid}, texto", falhas,
            )
        cleaned_text = clean_document_text(raw_text)

        raw_binary = None
        motivo_binario = None
        if binary_uuid:
            raw_binary, motivo_binario = _tentar(
                partial(
                    fetch_document_binary,
                    self._request_with_retry,
                    numero_processo_clean,
                    binary_uuid,
                    self.BASE_API_URL_V2,
                ),
                f"{descricao}, documento {binary_uuid}, binario", falhas,
            )
        return raw_text, cleaned_text, raw_binary, motivo_de_varios_pedidos(motivo_texto, motivo_binario)

    def _process_single_document(
        self,
        document_metadata: dict[str, Any],
        numero_processo: str,
        falhas: list[str],
    ) -> dict[str, Any] | None:
        """Processa uma metadata já validada e produz no máximo uma linha."""
        text_uuid = _extract_document_uuid(document_metadata.get('hrefTexto'))
        binary_uuid = _extract_document_uuid(document_metadata.get('hrefBinario'))
        if not text_uuid and not binary_uuid:
            logger.warning(
                "Documento sem UUID extraível em hrefTexto nem hrefBinario "
                "para o processo %s. Metadados: %s",
                numero_processo, str(document_metadata)[:200]
            )
            return None

        logger.debug(
            "[JUSBR DEBUG] doc_meta para processo %s: %r",
            numero_processo, document_metadata,
        )
        if not document_metadata.get('arquivo'):
            # A API omite ``arquivo`` na peça sem conteúdo no data lake e
            # responde 404 ao pedido de texto dela: o metadado já diz que não
            # há o que baixar, e a requisição só produziria uma falha falsa.
            logger.debug("Documento sem arquivo no processo %s; sem download.", numero_processo)
            return _linha_documento(document_metadata, numero_processo, _SEM_CONTEUDO)
        # O texto e o binário juntos, a ``sleep_time`` ou mais dos pedidos do documento anterior.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            conteudos = self._fetch_document_contents(numero_processo, text_uuid, binary_uuid, falhas)
        raw_text, cleaned_text, _raw_binary, _motivo = conteudos
        if text_uuid and cleaned_text:
            logger.debug(
                "Sucesso ao baixar e limpar texto do doc UUID %s (processo %s), tamanho limpo: %d",
                text_uuid,
                numero_processo,
                len(cleaned_text),
            )
        elif text_uuid and raw_text:
            logger.debug(
                "Texto baixado para doc UUID %s (processo %s) mas resultou em "
                "None/vazio após limpeza. Raw tamanho: %d",
                text_uuid,
                numero_processo,
                len(raw_text),
            )
        elif text_uuid and raw_text is not None:
            logger.warning(
                "Texto vazio no doc UUID %s (processo %s).",
                text_uuid,
                numero_processo,
            )

        return _linha_documento(document_metadata, numero_processo, conteudos)

    def _download_process_documents(
        self,
        index: Hashable,
        row: pd.Series,
        max_docs_per_process: int | None,
        already_downloaded: int,
        falhas: list[str],
    ) -> list[dict[str, Any]]:
        """Baixa as linhas válidas de um único processo do DataFrame de entrada."""
        numero_processo = texto_da_celula(row.get('numeroProcesso'))
        processo_pesquisado = row.get('processo')
        if not numero_processo:
            logger.warning(
                "Linha %s (CNJ: %s) sem 'numeroProcesso' para download de documentos",
                index, processo_pesquisado,
            )
            return []

        if max_docs_per_process is not None and already_downloaded >= max_docs_per_process:
            logger.info(
                "Limite de %d documentos atingido para o processo %s.",
                max_docs_per_process, numero_processo,
            )
            return []

        detalhes = row.get('detalhes')
        if not isinstance(detalhes, dict):
            logger.warning(
                "Campo 'detalhes' não é um dicionário para o processo %s "
                "(linha %s). Tipo: %s. Pulando documentos.",
                numero_processo, index, type(detalhes).__name__,
            )
            return []

        document_rows: list[dict[str, Any]] = []
        for document_metadata in _iter_document_metadata(detalhes, numero_processo):
            if (
                max_docs_per_process is not None
                and already_downloaded + len(document_rows) >= max_docs_per_process
            ):
                logger.info(
                    "Limite de %d documentos atingido para o processo %s.",
                    max_docs_per_process, numero_processo,
                )
                break
            document_row = self._process_single_document(document_metadata, numero_processo, falhas)
            if document_row is None:
                continue
            document_rows.append(document_row)
        return document_rows

    def download_documents(
        self,
        base_df: pd.DataFrame,
        max_docs_per_process: int | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Baixa e limpa os documentos dos processos de um DataFrame.

        O limite é aplicado ao ``numeroProcesso`` em todo o DataFrame, inclusive
        quando o mesmo processo aparece em mais de uma linha.

        Um download que falha não interrompe o lote: o conteúdo sai ``None`` e a
        coluna ``motivo_falha`` traz o motivo, o do texto quando o texto falha,
        senão o do binário. O ``UserWarning`` agregado cita as duas falhas.

        A peça sem ``arquivo`` no metadado não tem conteúdo no data lake, e a
        API responde 404 ao pedido de texto dela. Ela sai com os metadados,
        ``texto`` e respostas brutas ``None`` e ``motivo_falha`` ``None``, sem
        requisição e fora do aviso: o metadado já diz por que não há texto.

        Args:
            base_df: Processos com as colunas ``numeroProcesso``
                e ``detalhes``, como retornados por :meth:`cpopg`.
            max_docs_per_process: Limite de documentos por processo.
                ``None`` baixa todos; ``0`` não faz downloads. Default ``None``.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada processo, com os documentos dele, vai para ela assim que baixado, e repetir a
                  chamada com a mesma tabela e a mesma pasta baixa só o que falta
                  ou falhou por motivo passageiro; a tabela devolvida é a da
                  pasta. Outra tabela levanta
                  ``PastaRecusadaError``. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (schema
                :class:`InputDownloadDocumentsJusBR`, ``extra="forbid"``).
            ValidationError: Quando ``base_df`` não é um DataFrame ou
                ``max_docs_per_process`` é negativo.
            RuntimeError: Quando ``auth(token)`` não foi chamado antes.
            requests.HTTPError: Quando a API responde 401 (token ausente,
                expirado ou inválido). As linhas já baixadas se perdem, e as
                falhas anteriores vão numa nota do próprio erro (``__notes__``).
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos um download falhou; um aviso por
            chamada, emitido quando a coleta termina.

        Returns:
            Uma linha por documento, com metadados, texto limpo,
                respostas brutas disponíveis e ``motivo_falha``. Sem
                documento a baixar, sai vazio com as colunas fixas da saída.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> jusbr = jus.scraper("jusbr")
            >>> jusbr.auth_govbr()
            >>> processos = jusbr.cpopg("0000000-00.0000.0.00.0000")
            >>> docs = jusbr.download_documents(processos, max_docs_per_process=5)

        See Also:
            :class:`InputDownloadDocumentsJusBR` — schema pydantic e fonte da
            verdade dos parâmetros aceitos.
        """
        try:
            inp = self.INPUT_DOWNLOAD_DOCUMENTS(
                base_df=base_df, max_docs_per_process=max_docs_per_process, **kwargs
            )
        except ValidationError as exc:
            raise_on_extra_kwargs(
                exc, "JusbrScraper.download_documents()", schema_cls=self.INPUT_DOWNLOAD_DOCUMENTS
            )
            raise
        base_df = inp.base_df
        max_docs_per_process = inp.max_docs_per_process
        if not self.token:
            raise RuntimeError(_MENSAGEM_SEM_AUTH)

        downloaded_by_process: dict[str, int] = {}
        logger.info("Iniciando download de documentos para %d processos...", len(base_df))

        falhas: list[str] = []

        def baixar(grupo: list[tuple[Hashable, pd.Series]]) -> LinhasDoItem:
            """As linhas seguidas de um processo: o item da retomada, com o limite somado entre elas."""
            linhas: list[dict[str, Any]] = []
            for index, row in grupo:
                process_key = _processo_da_linha(row)
                already_downloaded = downloaded_by_process.get(process_key, 0) if process_key else 0
                document_rows = self._download_process_documents(
                    index,
                    row,
                    max_docs_per_process,
                    already_downloaded,
                    falhas,
                )
                linhas.extend(document_rows)
                if process_key:
                    downloaded_by_process[process_key] = already_downloaded + len(document_rows)
            return LinhasDoItem.das_linhas(linhas)

        try:
            df = coletar_linhas_por_item(
                [list(grupo) for _, grupo in groupby(base_df.iterrows(), key=lambda par: _processo_da_linha(par[1]))],
                baixar,
                _build_documents_dataframe,
                sleep_time=0,  # o intervalo é por documento, em _process_single_document
                sem_consulta=lambda grupo, motivo: _documentos_sem_pedido(grupo, motivo, max_docs_per_process),
                inp=inp,
                tribunal="JusBR",
                metodo="download_documents",
                identidade={"processos": impressao_das_linhas(base_df, ("processo", "numeroProcesso"))},
                ordenar=_build_documents_dataframe,
            )
        except requests.HTTPError as erro:
            # Só o 401 chega aqui; as falhas anteriores viram nota do erro.
            anotar_falhas_anteriores(erro, falhas, _DESCRICAO_FALHAS_DOCUMENTOS)
            raise
        except ErroSsoPdpj as erro_sso:
            anotar_falhas_anteriores(erro_sso, falhas, _DESCRICAO_FALHAS_DOCUMENTOS, interrupcao=INTERRUPCAO_DO_SSO)
            raise
        if inp.retomada is not None:
            falhas = _falhas_da_tabela(df, "numero_processo")
        avisar_falhas(falhas, "JusbrScraper.download_documents", _DESCRICAO_FALHAS_DOCUMENTOS)
        return df
