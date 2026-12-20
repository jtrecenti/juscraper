"""Client publico do agregador PDPJ.

Wrapper sobre a API ``DATALAKE - API Processos`` do PDPJ
(``https://api-processo-integracao.data-lake.pdpj.jus.br/processo-api/api/v1``).
A autenticacao e via JWT no header ``Authorization: Bearer <token>``.
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, cast

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError

from ...core.auth import validar_jwt
from ...core.celula import celula_vazia, rotulo_da_celula, texto_da_celula
from ...core.exceptions import CredencialRecusadaError
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    STATUS_CONSULTA_FALHA,
    anotar_falhas_anteriores,
    avisar_falhas,
    e_status,
    motivo_de_varios_pedidos,
    motivo_do_item,
    recusa_anotada,
)
from ...core.http import HTTPScraper, RequestPolicy
from ...core.lote import LinhasDoItem, coletar_linhas_por_item, impressao_das_linhas
from ...core.parse_utils import clean_document_text, tabela
from ...utils.cnj import clean_cnj, cnj_da_entrada, numero_de_processo_valido
from ...utils.pagination import (
    baixar_com_retomada,
    tabela_da_retomada,
)
from ...utils.params import normalize_paginas, raise_on_extra_kwargs
from .._pdpj_sso import CredencialPdpj, PdpjSsoMixin
from .._pdpj_sso.renovacao import ErroSsoPdpj
from .download import (
    BASE_URL,
    PERFIL_DOCUMENTO,
    PERFIL_LISTAGEM,
    STATUS_SEM_REGISTRO,
    USER_AGENT,
    ProcessoAusenteError,
    buscar_conteudo,
    confirmador_de_ausencia,
    fetch_contar,
    fetch_documento_binario,
    fetch_documento_texto,
    fetch_processo_detalhes,
    fetch_processo_documentos,
    fetch_processo_existe,
    fetch_processo_movimentos,
    fetch_processo_partes,
    ler_pagina_da_pesquisa,
    paginar_pesquisa,
)
from .linhas import (
    Conteudos,
    colunas_download,
    documentos_da_base,
    falhas_de_documentos,
    falhas_de_processos,
    linha_cpopg_vazia,
    linha_documentos,
    linha_processo,
    linha_sem_conteudo,
    na_ordem_das_colunas,
    ordenar_colunas,
    sem_arquivo,
)
from .params import _to_query_params
from .parse import (
    COLUNAS_DOCUMENTO,
    COLUNAS_MOVIMENTO,
    COLUNAS_PARTE,
    COLUNAS_PESQUISA,
    COLUNAS_PROCESSO,
    build_documento_rows,
    build_movimento_rows,
    build_parte_rows,
    build_processo_row,
)
from .schemas import (
    InputAuthGovbrPdpj,
    InputAuthPdpj,
    InputCnjPdpj,
    InputContarPdpj,
    InputDownloadDocumentsPdpj,
    InputPesquisaPdpj,
)

logger = logging.getLogger(__name__)


_ITEM_CONSULTA = "consulta(s) de processo"
_ITEM_DOWNLOAD = "download(s) de documento"
_SINAL_NAO_ENCONTRADO = (
    "a API respondeu 404 no endpoint do processo, ou 500 com 404 na pesquisa por numeroProcesso"
)
"""Sinal do ``nao_encontrado`` no aviso dos métodos por processo; ver :class:`PdpjScraper`."""

# Status retentáveis dos dois perfis: os do core sem o 403. No PDPJ, com token
# válido, o 403 nega um recurso só (um documento sigiloso, por exemplo), e
# retentar gastaria as tentativas numa resposta que não muda.
_STATUS_RETENTAVEIS = frozenset({429, 500, 502, 503, 504})

# 6 tentativas com base 2.0 esperam 2, 4, 8, 16 e 32 s entre elas, perto do
# retry que o agregador tinha antes da política do core. Menos tentativas
# contariam como instabilidade da API o que antes passava na quarta.
_PERFIS_HTTP: dict[str, RequestPolicy] = {
    PERFIL_LISTAGEM: RequestPolicy(
        timeout=30.0,
        max_retries=6,
        base_backoff=2.0,
        retryable_statuses=_STATUS_RETENTAVEIS,
        retry_on_timeout=True,
    ),
    PERFIL_DOCUMENTO: RequestPolicy(
        timeout=60.0,
        max_retries=6,
        base_backoff=2.0,
        retryable_statuses=_STATUS_RETENTAVEIS,
        retry_on_timeout=True,
    ),
}


class PdpjScraper(PdpjSsoMixin, HTTPScraper):
    """Raspador para a API DATALAKE - Processos do PDPJ.

    A API consome JWT do SSO PJe (mesmo provedor do JusBR), então o uso
    típico é: obter o token via portal do PDPJ logado, chamar
    :meth:`auth` e usar os endpoints de consulta/download.

    Os métodos por processo (:meth:`cpopg`, :meth:`documentos`,
    :meth:`movimentos`, :meth:`partes` e :meth:`existe` com lista) e
    :meth:`download_documents` devolvem uma linha de falha quando a requisição
    de um item falha, com o motivo na coluna ``motivo_falha`` (vocabulário em
    :mod:`juscraper.core.failures`) e um ``UserWarning`` agregado ao fim.

    Nos métodos por processo, o processo ausente do data lake sai com o motivo
    ``nao_encontrado``. A API diz isso de duas formas: 404 no endpoint do
    processo, ou 500 no endpoint com 404 na :meth:`pesquisa` por
    ``numeroProcesso``. No primeiro 500 de um processo, o raspador faz essa
    pesquisa, numa tentativa só: com 404, para de retentar; com qualquer outra
    resposta, segue as tentativas do perfil. Assim o processo ausente custa
    duas requisições, e não as seis tentativas do perfil. O 401
    e a falha do SSO ao renovar o token (``ErroSsoPdpj``) interrompem a
    coleta. Métodos sem linha por item (:meth:`existe` com
    ``str``, :meth:`contar` e :meth:`pesquisa`) levantam o erro (na :meth:`pesquisa`,
    depois de página pedida já lida, no ``__cause__`` de um ``ColetaParcialError``).

    As requisições usam os perfis ``"listagem"`` e ``"documento"`` de
    :class:`~juscraper.core.http.RequestPolicy`, ajustáveis no construtor com
    ``politica=``.
    """

    # O 401 é o da credencial de quem usa: sai CredencialRecusadaError, que propaga em todo laço.
    credencial_de_quem_usa: ClassVar[bool] = True
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = _PERFIS_HTTP

    BASE_URL = BASE_URL

    INPUT_AUTH = InputAuthPdpj
    INPUT_AUTH_GOVBR = InputAuthGovbrPdpj
    INPUT_CPOPG = InputCnjPdpj
    INPUT_DOCUMENTOS = InputCnjPdpj
    INPUT_MOVIMENTOS = InputCnjPdpj
    INPUT_PARTES = InputCnjPdpj
    INPUT_EXISTE = InputCnjPdpj
    INPUT_PESQUISA = InputPesquisaPdpj
    INPUT_CONTAR = InputContarPdpj
    INPUT_DOWNLOAD_DOCUMENTS = InputDownloadDocumentsPdpj

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 0.5,
        token: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador; ``token`` passa por :meth:`auth`.

        Args:
            verbose: Nivel de log.
            download_path: Diretorio de download.
            sleep_time: Intervalo minimo, em segundos, entre os pedidos de um
                item (pagina da pesquisa, processo, documento) e os do seguinte.
            token: JWT do SSO da PDPJ, validado por :meth:`auth`. ``None``
                carrega a credencial de ``PDPJ_JWT`` ou do cache de
                :meth:`auth_govbr`; ``""`` e sem nenhuma exigem :meth:`auth`
                antes das consultas.
            politica: Ajustes por campo dos perfis ``"listagem"`` e
                ``"documento"``, como ``{"documento": {"timeout": 20}}``. O
                que nao for passado fica como o raspador declara.

        Raises:
            ValueError: Quando ``politica`` cita perfil ou campo desconhecido
                ou traz valor inválido (``max_retries`` que não é inteiro >= 1,
                ``base_backoff``, ``max_backoff`` ou ``max_retry_after`` que
                não é número positivo e finito, ``expect_json`` que não é
                ``bool``, ``timeout`` que não é ``None``, número positivo e
                finito nem o par ``(conexão, leitura)``), ou quando ``token``
                é inválido ou está expirado.
        """
        super().__init__(
            "pdpj",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            politica=politica,
        )
        self.token: str | None = None
        if token:
            self.auth(token)
        elif token is None:
            self._carregar_credencial_padrao()

    def _configure_session(self, session: requests.Session) -> None:
        # A API recusa User-Agent que não é de navegador; troca o default do
        # HTTPScraper (``juscraper/<version>``).
        session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
        })

    def auth(self, token: str) -> bool:
        """Define o JWT usado em todas as chamadas autenticadas.

        O token passa por :func:`juscraper.core.auth.validar_jwt`, que recusa
        token malformado ou vencido antes do primeiro uso. O conteúdo do JWT
        não é logado.

        Args:
            token: JWT da PDPJ, sem o prefixo ``Bearer``.

        Returns:
            Sempre ``True``; token recusado levanta ``ValueError``.

        Raises:
            ValueError: Quando o token e malformado ou já expirou. O token e o
                header anteriores ficam como estavam.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth("eyJhbGciOi...")
        """
        InputAuthPdpj(token=token)
        validar_jwt(token)
        self._instalar_credencial(CredencialPdpj(token), salvar_renovacao=False)
        if self.verbose:
            logger.info("PDPJ: token JWT aceito.")
        return True

    def _check_auth(self) -> None:
        if not self.token:
            raise RuntimeError(
                "Autenticacao necessaria. Chame auth_govbr() para entrar pelo gov.br, auth(token) "
                "com um JWT ja obtido, ou defina a variavel de ambiente PDPJ_JWT."
            )

    def _coletar_por_processo(  # noqa: PLR0913 - o lote, a pasta e os ganchos das linhas de cada processo
        self,
        origem: str,
        inp: InputCnjPdpj,
        buscar: Callable[..., Any],
        montar: Callable[[Any, str], list[dict[str, Any]]],
        linha_falha: Callable[[str], dict[str, Any]],
        colunas: tuple[str, ...],
    ) -> pd.DataFrame:
        """Uma requisicao por CNJ, pelo laço de itens comum; a que falha vira linha com ``motivo_falha``.

        ``montar`` transforma a resposta nas linhas do processo e
        ``linha_falha`` da as colunas da linha de um processo cuja requisicao
        falhou. O 401 e a falha do SSO ao renovar o token (``ErroSsoPdpj``)
        interrompem, com as falhas anteriores numa nota do erro; com
        ``retomada`` e processo gravado, o SSO fora do ar, que repetir pode
        resolver, sai como ``ColetaParcialError``. O destino de cada falha sai da matriz de falhas
        (``destino_da_falha``), e o bloqueio anti-bot encerra o lote.
        Com ``inp.retomada``, as linhas de cada processo vão para a pasta, e
        o aviso sai das linhas, com ou sem a pasta. O número inválido sai
        ``entrada_invalida`` no laço comum, sem pedido nem espera, e entra na
        nota no lugar dele (``recusa_anotada``).
        """
        cnjs = [cnj_da_entrada(c) for c in inp.id_cnj]
        falhas: list[str] = []
        try:
            df = coletar_linhas_por_item(
                cnjs,
                lambda cnj: self._consultar_processo(cnj, buscar, montar, linha_falha, falhas),
                lambda linhas: ordenar_colunas(linhas, colunas),
                sleep_time=self.sleep_time,
                sem_consulta=lambda cnj, motivo: [{**linha_falha(cnj), COLUNA_MOTIVO_FALHA: motivo}],
                inp=inp,
                tribunal="PDPJ",
                metodo=origem.rsplit(".", 1)[-1],
                ordenar=lambda lida: na_ordem_das_colunas(lida, colunas),
                valido=recusa_anotada(numero_de_processo_valido, falhas),
            )
        except (CredencialRecusadaError, ErroSsoPdpj) as erro:  # o 401 do token ou o SSO: nota das anteriores
            anotar_falhas_anteriores(erro, falhas, _ITEM_CONSULTA)
            raise
        # O aviso sai das linhas, com ou sem a pasta: a lista ``falhas`` é a da nota, e não tem os processos
        # que o encerramento do lote deixou sem pedido.
        avisar_falhas(falhas_de_processos(df), origem, _ITEM_CONSULTA, sinal_nao_encontrado=_SINAL_NAO_ENCONTRADO)
        return df

    @staticmethod
    def _entrada(id_cnj: str | Iterable[str], retomada: str | Path | None, metodo: str) -> InputCnjPdpj:
        """A entrada validada; ``retomada`` só vale com a lista de CNJs, que devolve a tabela."""
        if retomada is not None and isinstance(id_cnj, str):
            raise TypeError(f"PdpjScraper.{metodo}: retomada= exige a lista de CNJs; com um CNJ só, passe [id_cnj].")
        return InputCnjPdpj.model_validate({"id_cnj": id_cnj, "retomada": retomada})

    def _consultar_processo(
        self,
        cnj: str,
        buscar: Callable[..., Any],
        montar: Callable[[Any, str], list[dict[str, Any]]],
        linha_falha: Callable[[str], dict[str, Any]],
        falhas: list[str],
    ) -> LinhasDoItem:
        """Linhas de um CNJ, ou a linha de falha com o motivo; o destino da falha sai da matriz de falhas.

        O 404 do endpoint e o 500 confirmado por :func:`confirmador_de_ausencia`
        saem ``nao_encontrado``; as demais falhas, pelo motivo de
        :func:`~juscraper.core.failures.motivo_do_item`, com o destino de
        :func:`~juscraper.core.failures.destino_da_falha`.
        """
        confirmar = confirmador_de_ausencia(self._request_with_retry, cnj, base_url=self.BASE_URL)
        request_fn = partial(self._request_with_retry, on_response=confirmar)
        try:
            data = buscar(request_fn, cnj, base_url=self.BASE_URL)
            return LinhasDoItem([{**row, COLUNA_MOTIVO_FALHA: None} for row in montar(data, cnj)], None)
        except ProcessoAusenteError:
            motivo = MOTIVO_NAO_ENCONTRADO
        except Exception as exc:  # noqa: BLE001 - motivo_do_item levanta a falha que propaga
            motivo = motivo_do_item(exc)
            if e_status(exc, STATUS_SEM_REGISTRO):
                motivo = MOTIVO_NAO_ENCONTRADO
        falhas.append(f"processo {cnj}: {motivo}")
        # O motivo do bloqueio no item encerra o lote (MOTIVOS_QUE_ENCERRAM).
        return LinhasDoItem([{**linha_falha(cnj), COLUNA_MOTIVO_FALHA: motivo}], motivo)

    def existe(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> bool | pd.DataFrame:
        """Checa presenca de processo(s) no Data Lake.

        Args:
            id_cnj: Número CNJ único (``str``) ou coleção deles.
                O número solto inválido levanta ``ValidationError``; o item
                inválido da coleção sai ``entrada_invalida``, sem pedido.
            retomada: Pasta da coleta retomável (só com lista): repetir a chamada
                consulta só os processos que faltam ou que falharam por motivo
                passageiro. Ver ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            ``bool`` quando ``id_cnj`` e ``str``; ``pd.DataFrame`` com
                colunas ``processo``, ``existe`` e ``motivo_falha`` quando e
                ``list``. Na lista, o processo cuja consulta falhou sai com
                ``existe=None`` e o motivo, ``nao_encontrado`` no processo ausente
                (ver a classe).

        Raises:
            ValidationError: Quando ``id_cnj`` é um número solto inválido; nada é pedido.
            requests.HTTPError: No 401, e com ``str`` em qualquer erro HTTP.
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token; na lista, com as falhas anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.
            RetryExhaustedError: Com ``str``, quando a consulta falha.
            requests.Timeout: Com ``str``, quando a consulta falha.
            requests.ConnectionError: Com ``str``, quando a consulta falha.
            InvalidJSONResponseError: Com ``str``, quando a consulta falha ou a resposta não traz ``true``/``false``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> pdpj.existe("0000000-00.0000.0.00.0000")

        See Also:
            :class:`InputCnjPdpj` -- schema pydantic.
        """
        self._check_auth()
        inp = self._entrada(id_cnj, retomada, "existe")
        if isinstance(id_cnj, str):
            return fetch_processo_existe(self._request_with_retry, clean_cnj(id_cnj), base_url=self.BASE_URL)
        return self._coletar_por_processo(
            "PdpjScraper.existe",
            inp,
            fetch_processo_existe,
            lambda existe, cnj: [{"processo": cnj, "existe": existe}],
            lambda cnj: {"processo": cnj, "existe": None},
            ("processo", "existe"),
        )

    def cpopg(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Recupera os detalhes de processo(s) via API ``/processos/{n}``.

        Args:
            id_cnj: Número CNJ ou coleção deles.
                O número solto inválido levanta ``ValidationError``; o item
                inválido da coleção sai ``entrada_invalida``, sem pedido.
            retomada: Pasta da coleta retomável (só com lista): repetir a chamada
                consulta só os processos que faltam ou que falharam por motivo
                passageiro. Ver ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            DataFrame com uma linha por tramitação do processo. Colunas
                principais: ``processo`` (CNJ pesquisado, dignos de dígito),
                ``numero_processo`` (formatado pela API), ``sigla_tribunal``,
                ``segmento_justica``, ``data_atualizacao``, ``detalhes``
                (dict com a resposta completa) e ``motivo_falha``. A API que
                responde lista vazia gera uma linha com
                ``status_consulta="Nao encontrado"``; a consulta que falha gera
                uma linha com ``status_consulta`` igual a
                :data:`juscraper.core.failures.STATUS_CONSULTA_FALHA` e o motivo.
                O processo ausente do data lake (ver a classe) sai nessa linha,
                com o motivo ``nao_encontrado``. A lista vazia de CNJs devolve
                DataFrame vazio com as colunas da linha encontrada.

        Raises:
            ValidationError: Quando ``id_cnj`` é um número solto inválido; nada é pedido.
            requests.HTTPError: No 401 (token ausente, expirado ou inválido),
                com as falhas anteriores numa nota do erro.
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos uma consulta falhou.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> df = pdpj.cpopg(["0000000-00.0000.0.00.0000"])

        See Also:
            :class:`InputCnjPdpj` -- schema pydantic.
        """
        self._check_auth()
        return self._coletar_por_processo(
            "PdpjScraper.cpopg",
            self._entrada(id_cnj, retomada, "cpopg"),
            fetch_processo_detalhes,
            lambda detalhes, cnj: (
                [build_processo_row(det, cnj) for det in detalhes]
                if detalhes
                else [linha_cpopg_vazia(cnj, "Nao encontrado")]
            ),
            lambda cnj: linha_cpopg_vazia(cnj, STATUS_CONSULTA_FALHA),
            COLUNAS_PROCESSO,
        )

    def documentos(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista documentos do(s) processo(s) (sem baixar conteúdo).

        O processo cuja consulta falha sai numa linha só, com ``processo`` e
        ``motivo_falha`` preenchidos e as demais colunas vazias. O processo
        ausente do data lake sai assim, com ``nao_encontrado``, e não como lista
        sem documentos. O 401 interrompe; ver :meth:`cpopg`.

        Args:
            id_cnj: Número CNJ ou coleção deles, com ou sem formatação.
                O número solto inválido levanta ``ValidationError``; o item
                inválido da coleção sai ``entrada_invalida``, sem pedido.
            retomada: Pasta da coleta retomável (só com lista): repetir a chamada
                consulta só os processos que faltam ou que falharam por motivo
                passageiro. Ver ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            Uma linha por documento, com ``processo`` (CNJ pesquisado),
                ``numero_processo`` e os metadados do documento. Sem
                documento, sai vazio com as mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> docs = pdpj.documentos("0000000-00.0000.0.00.0000")
        """
        self._check_auth()
        return self._coletar_por_processo(
            "PdpjScraper.documentos",
            self._entrada(id_cnj, retomada, "documentos"),
            fetch_processo_documentos,
            build_documento_rows,
            linha_documentos,
            COLUNAS_DOCUMENTO,
        )

    def movimentos(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista movimentos do(s) processo(s).

        Falha por processo como em :meth:`documentos`.

        Args:
            id_cnj: Número CNJ ou coleção deles, com ou sem formatação.
                O número solto inválido levanta ``ValidationError``; o item
                inválido da coleção sai ``entrada_invalida``, sem pedido.
            retomada: Pasta da coleta retomável (só com lista): repetir a chamada
                consulta só os processos que faltam ou que falharam por motivo
                passageiro. Ver ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            Uma linha por movimento, com ``processo`` (CNJ pesquisado),
                ``numero_processo``, ``sequencia``, ``data_hora``,
                ``descricao`` e o tipo do movimento. Sem movimento, sai vazio
                com as mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> movs = pdpj.movimentos("0000000-00.0000.0.00.0000")
        """
        self._check_auth()
        return self._coletar_por_processo(
            "PdpjScraper.movimentos",
            self._entrada(id_cnj, retomada, "movimentos"),
            fetch_processo_movimentos,
            build_movimento_rows,
            linha_processo,
            COLUNAS_MOVIMENTO,
        )

    def partes(self, id_cnj: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista partes do(s) processo(s).

        Falha por processo como em :meth:`documentos`.

        Args:
            id_cnj: Número CNJ ou coleção deles, com ou sem formatação.
                O número solto inválido levanta ``ValidationError``; o item
                inválido da coleção sai ``entrada_invalida``, sem pedido.
            retomada: Pasta da coleta retomável (só com lista): repetir a chamada
                consulta só os processos que faltam ou que falharam por motivo
                passageiro. Ver ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            Uma linha por parte, com ``processo`` (CNJ pesquisado),
                ``numero_processo``, ``polo``, ``tipo_parte``, ``nome`` e o
                documento principal da parte. Sem parte, sai vazio com as
                mesmas colunas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> partes = pdpj.partes("0000000-00.0000.0.00.0000")
        """
        self._check_auth()
        return self._coletar_por_processo(
            "PdpjScraper.partes",
            self._entrada(id_cnj, retomada, "partes"),
            fetch_processo_partes,
            build_parte_rows,
            linha_processo,
            COLUNAS_PARTE,
        )

    def pesquisa(
        self,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca profunda em ``GET /api/v1/processos`` (com paginação).

        Args:
            paginas: Intervalo 1-based. Aceita ``int`` (``3`` -> primeiras
                3 páginas), ``list``, ``range`` ou ``None`` (todas).
            **kwargs: Filtros aceitos por :class:`InputPesquisaPdpj`, todos
                opcionais (``None`` = sem filtro). Os valores citados vêm da
                especificação pública da API (``/processo-api/v2/api-docs``,
                Swagger v1.7.36); o cliente não os valida.

                * ``numero_processo`` (str | None): número do processo
                * ``numero_processo_sintetico`` (str | None): número sintético do processo
                * ``id`` (str | None): id interno do processo no Data Lake
                * ``id_fonte_dados_codex`` (str | None): ``idFonteDadosCodex`` do processo, nome da API
                * ``numero_historico`` (str | None): número histórico da tramitação no STF, como "HC-244185"
                * ``cpf_cnpj_parte`` (str | None): CPF ou CNPJ da parte, com ou sem formatação
                * ``nome_parte`` (str | None): nome da parte
                * ``outro_nome_parte`` (str | None): outro nome da parte
                * ``polo_parte`` (str | None): "ATIVO" ou "PASSIVO"
                * ``situacao_parte`` (str | None): situação da parte
                * ``nome_representante`` (str | None): nome do representante
                * ``oab_representante`` (str | None): OABs separadas por vírgula, como "GO64656,SP12345"
                * ``cpf_representante`` (str | None): CPF do representante, com ou sem formatação
                * ``href`` (str | None): caminho da pessoa no endpoint ``/pessoas``, como
                  "/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09"
                * ``id_classe`` (str | None): códigos numéricos separados por vírgula
                * ``id_assunto_judicial`` (str | None): ids numéricos separados por vírgula
                * ``id_orgao_julgador`` (int | str | list[int | str] | None): id ou lista de ids,
                  que vira texto separado por vírgula; id vazio ou só de espaços, na lista ou
                  entre vírgulas, levanta ``ValidationError``, e texto em branco não filtra
                * ``instancia`` (str | None): "PRIMEIRO_GRAU"/"SEGUNDO_GRAU"/etc.
                * ``segmento_justica`` (str | None): "JUSTICA_FEDERAL"/"JUSTICA_ESTADUAL"/etc.
                * ``tribunal`` (str | None): siglas separadas por vírgula (max 5)
                * ``fase`` (str | None): "CONHECIMENTO", "EXECUÇÃO", "INVÁLIDO", "INVESTIGATÓRIA",
                  "NÃO INFORMADO", "OUTRO" ou "PRÉ-PROCESSUAL"
                * ``situacao_atual`` (str | None): situação do processo, com os acentos e maiúsculas
                  da API, como "Tramitando", "Baixado definitivamente", "Arquivado
                  provisoriamente" ou "Suspenso/sobrestado por Recurso Repetitivo"; a lista
                  completa está na especificação
                * ``tipo_operacao`` (str | None): tipo de operação do processo: "Inserção de
                  processo", "Alteração de documentos", "Alteração de metadados", "Alteração de
                  movimentos", "Alteração de partes", "Exclusão de processo" ou "Identificação
                  de petição inicial"
                * ``data_atualizacao_inicio`` / ``data_atualizacao_fim`` (str | None): atualização
                  no Data Lake, no formato ``yyyy-MM-dd'T'HH:mm:ss.SSS``
                * ``data_primeiro_ajuizamento_inicio`` / ``data_primeiro_ajuizamento_fim`` (str | None):
                  primeiro ajuizamento, no mesmo formato
                * ``campo_ordenacao`` (str | None): campo de ordenação decrescente:
                  "dataHoraUltimoMovimento" (padrão da API), "dataHoraAtualizacao",
                  "dataHoraPrimeiroAjuizamento" ou "dataHoraUltimoAjuizamento"
                * ``itens_por_pagina`` (int): default 100, mínimo 1. Vai a API como
                  ``maxElementsSize``, mas a API ignora o valor: a
                  especificação pública do data lake traz
                  ``maxElementsSize`` só na resposta, como o máximo por
                  consulta, e não declara parâmetro de tamanho de página.
                  Em campo, o pedido de 5 devolveu 100 itens. A página não
                  se corta no cliente, porque o cursor ``searchAfter`` da
                  página seguinte vem da última linha que a API mandou;
                  para limitar o total, use ``paginas``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página vai para ela com o cursor
                  ``searchAfter`` da seguinte, e repetir a chamada com os
                  mesmos parâmetros e a mesma pasta continua do cursor da
                  última página gravada; a busca que chegou ao fim não é
                  pedida de novo. O retorno e o ``resultado`` do
                  ``ColetaParcialError`` trazem a pasta inteira. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            DataFrame com uma linha por processo retornado. A API responde 404
                ("Não foram encontrados registros") a página seguinte a última com
                dados e a busca sem resultado; o 404 encerra a coleta, e a busca
                sem resultado devolve DataFrame vazio com as mesmas colunas.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado ou ``paginas`` tem tipo inválido.
            ValidationError: Quando ``paginas`` (página < 1, vazia, ``range`` descendente) ou um filtro é inválido.
            ColetaParcialError: Quando uma página falha depois de linhas lidas: ``resultado`` traz
                essas linhas, ``falhas`` tem um item ``(None, None, exc)``, ``__cause__`` e a falha da
                página (inclusive o SSO fora do ar, ``SsoPdpjIndisponivelError``, que repetir pode
                resolver; o 401 e a renovação recusada sobem como vieram) e a mensagem diz de onde
                faltam as páginas.
                Antes de alguma linha lida, as falhas abaixo sobem como vieram; com ``retomada`` e
                uma página na pasta (também de sessão anterior, ou não pedida), sobem neste erro,
                com ``resultado`` lido da pasta.
            requests.HTTPError: Quando a requisição falha com status diferente de 404.
            RetryExhaustedError: Quando a requisição falha depois das tentativas.
            requests.Timeout: Quando a requisição estoura o prazo.
            requests.ConnectionError: Quando a conexão falha.
            InvalidJSONResponseError: Quando uma página vem sem JSON válido.
            ErroSsoPdpj: Quando o SSO recusa ou não renova o token.
            PaginaInesperadaError: Quando uma página devolve o mesmo cursor
                ``searchAfter`` que recebeu: o cursor não avançou.
                Herda de ``ValueError``; depois de linhas lidas, vem no ``ColetaParcialError``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> df = pdpj.pesquisa(paginas=1, numero_processo="0000000-00.0000.0.00.0000")

        See Also:
            :class:`InputPesquisaPdpj` -- schema pydantic e a fonte da
            verdade dos filtros aceitos.
        """
        self._check_auth()
        try:
            inp = InputPesquisaPdpj(paginas=normalize_paginas(paginas), **kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(
                exc, "PdpjScraper.pesquisa()", schema_cls=InputPesquisaPdpj,
            )
            raise

        base_data = inp.model_dump(exclude={"paginas", "itens_por_pagina", "retomada"})
        base_params = _to_query_params(base_data)
        # Sem efeito na API hoje (ver ``itens_por_pagina`` no docstring); o
        # parâmetro segue na querystring para não mudar a requisição de quem já
        # o passa, caso a API volte a aceitá-lo.
        base_params["maxElementsSize"] = inp.itens_por_pagina
        coletado = baixar_com_retomada(
            inp,
            tribunal="PDPJ",
            metodo="pesquisa",
            unidade="cursor",
            baixar=lambda retomada: paginar_pesquisa(
                partial(ler_pagina_da_pesquisa, self._request_with_retry, base_params, base_url=self.BASE_URL),
                inp.paginas_normalizadas, retomada, sleep_time=self.sleep_time,
            ),
        )
        if isinstance(coletado, str):
            return tabela_da_retomada(
                coletado, lambda _: tabela([], COLUNAS_PESQUISA), tribunal="PDPJ", metodo="pesquisa",
            )
        return tabela(coletado, COLUNAS_PESQUISA)

    def contar(self, **kwargs: Any) -> int:
        """Total de processos que casam com os filtros (``/processos:contar``).

        Args:
            **kwargs: Filtros aceitos por :class:`InputContarPdpj`, todos
                opcionais (``None`` = sem filtro), com o significado e o formato
                descritos em :meth:`pesquisa`. Ficam de fora paginação,
                ordenação, ``fase``, ``situacao_atual`` e ``tipo_operacao``, que
                a especificação pública da API não declara neste endpoint.

                * ``numero_processo`` / ``numero_processo_sintetico`` / ``id`` (str | None)
                * ``id_fonte_dados_codex`` / ``numero_historico`` / ``href`` (str | None)
                * ``cpf_cnpj_parte`` / ``nome_parte`` / ``outro_nome_parte`` (str | None)
                * ``polo_parte`` / ``situacao_parte`` (str | None)
                * ``nome_representante`` / ``oab_representante`` / ``cpf_representante`` (str | None)
                * ``id_classe`` / ``id_assunto_judicial`` (str | None)
                * ``id_orgao_julgador`` (int | str | list[int | str] | None)
                * ``instancia`` / ``segmento_justica`` / ``tribunal`` (str | None)
                * ``data_atualizacao_inicio`` / ``data_atualizacao_fim`` (str | None)
                * ``data_primeiro_ajuizamento_inicio`` / ``data_primeiro_ajuizamento_fim`` (str | None)

        Returns:
            Total informado pela API.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro é inválido.
            requests.HTTPError: Quando a requisição falha.
            RetryExhaustedError: Quando a requisição falha.
            requests.Timeout: Quando a requisição falha.
            requests.ConnectionError: Quando a requisição falha.
            InvalidJSONResponseError: Quando a resposta não traz um inteiro.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> pdpj.contar(numero_processo="0000000-00.0000.0.00.0000")

        See Also:
            :class:`InputContarPdpj` -- schema pydantic e a fonte da
            verdade dos filtros aceitos.
        """
        self._check_auth()
        try:
            inp = InputContarPdpj(**kwargs)
        except ValidationError as exc:
            raise_on_extra_kwargs(
                exc, "PdpjScraper.contar()", schema_cls=InputContarPdpj,
            )
            raise
        params = _to_query_params(inp.model_dump())
        return fetch_contar(self._request_with_retry, params, base_url=self.BASE_URL)

    def download_documents(
        self,
        base_df: pd.DataFrame,
        max_docs_per_process: int | None = None,
        *,
        with_text: bool = True,
        with_binary: bool = False,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Baixa textos e/ou binários dos documentos listados.

        ``base_df`` pode vir de :meth:`documentos` (uma linha por
        documento, já com ``id_documento`` e ``numero_processo``) ou de
        :meth:`cpopg` (uma linha por processo com ``detalhes`` -- nesse
        caso a lista de documentos e extraída de
        ``detalhes['documentos']`` e de ``documentos`` de cada item de
        ``detalhes['tramitacoes']``, com as mesmas colunas de
        :meth:`documentos`, inclusive ``_raw``).

        Um documento cujo download falha não interrompe a coleta: a linha
        sai com ``texto``/``_raw_texto`` e/ou ``binario`` iguais a ``None``
        e o método segue para o próximo documento. Conta como falha qualquer
        erro HTTP diferente de 401 (inclusive o 403, que a API pode devolver
        para um documento isolado, como um sigiloso, e que por isso não é
        retentado), o retry de 429/5xx/timeout esgotado e o erro de conexão.
        A coluna ``motivo_falha`` guarda o motivo, no vocabulário de
        :mod:`juscraper.core.failures`; com texto e binário, guarda o do texto
        quando o texto falhou, senão o do binário, e o ``None`` de cada coluna
        diz qual conteúdo faltou. Ao fim, um único ``UserWarning`` informa
        quantos downloads falharam e cita alguns, com processo, documento,
        conteúdo e motivo. O 401 propaga, porque token inválido atinge o lote
        inteiro.

        O documento sem arquivo (``arquivo_id`` vazio, na base que traz a
        coluna) não tem conteúdo no data lake, e a API responde 404 ao pedido
        de texto dele. Ele sai com os conteúdos ``None`` e ``motivo_falha``
        ``None``, sem requisição e fora do aviso, e ocupa vaga do limite, como
        qualquer linha devolvida.

        Args:
            base_df: DataFrame fonte das chamadas.
            max_docs_per_process: Limite de linhas devolvidas por processo,
                na ordem de ``base_df``. Linhas sem ``id_documento`` são
                puladas sem ocupar vaga do limite; um documento cujo
                download falhou ocupa vaga, como no JusBR, porque sua linha
                sai no resultado (com conteúdo ``None``) e a requisição já
                foi feita. ``None`` = sem limite; ``0`` devolve DataFrame vazio
                sem fazer requisição.
            with_text: Se ``True`` (default), baixa o texto via
                ``/documentos/{id}/texto``.
            with_binary: Se ``True``, baixa o binário via
                ``/documentos/{id}/binario``. Default ``False`` para não
                consumir banda quando o usuário só quer texto.
            retomada: Pasta da coleta retomável, por processo: repetir a chamada
                com a mesma tabela baixa só os processos que faltam ou que tiveram
                falha passageira; outra tabela levanta ``PastaRecusadaError``. Ver
                ``docs/api-conventions.qmd`` > "Resumable collection".

        Returns:
            DataFrame com uma linha por documento. Inclui colunas
                ``texto`` e ``binario`` (quando solicitados), ``None`` nos
                documentos cujo download falhou, e ``motivo_falha``. Sem
                documento a baixar, sai vazio com as mesmas colunas.

        Raises:
            ValidationError: Quando ``base_df`` não é um DataFrame ou não tem
                coluna ``id_documento`` nem ``detalhes``, quando
                ``max_docs_per_process`` é negativo ou quando ``with_text`` e
                ``with_binary`` são ambos ``False``.
            requests.HTTPError: Quando a API responde 401 (token ausente,
                expirado ou inválido). O erro atinge o lote inteiro, então
                propaga e as linhas já baixadas se perdem; as falhas
                anteriores ao 401 vão numa nota do próprio erro
                (``__notes__``), não no ``UserWarning``.
            ErroSsoPdpj: Quando o SSO do PJe recusa ou não consegue renovar o
                token no meio do lote. Propaga como o 401, com as falhas
                anteriores numa nota do erro. Com ``retomada``, o SSO fora do ar
                (``SsoPdpjIndisponivelError``) depois de um processo gravado sai
                como ``ColetaParcialError``, com a pasta em ``.resultado``.

        Avisos:
            ``UserWarning``: Quando pelo menos um download de documento falhou.
            Um aviso por chamada, com a contagem e alguns exemplos,
            emitido só quando a coleta termina.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> pdpj = jus.scraper("pdpj")
            >>> pdpj.auth_govbr()
            >>> docs = pdpj.documentos("0000000-00.0000.0.00.0000")
            >>> textos = pdpj.download_documents(docs, max_docs_per_process=5)

        See Also:
            :class:`InputDownloadDocumentsPdpj`: schema pydantic e fonte
            da verdade dos parâmetros aceitos.
        """
        self._check_auth()
        # A assinatura não tem ``**kwargs``: o nome desconhecido já é ``TypeError`` do Python.
        inp = InputDownloadDocumentsPdpj(
            base_df=base_df,
            max_docs_per_process=max_docs_per_process,
            with_text=with_text,
            with_binary=with_binary,
            retomada=retomada,
        )
        base_df = inp.base_df
        max_docs_per_process = inp.max_docs_per_process
        conteudos = Conteudos(texto=inp.with_text, binario=inp.with_binary)

        docs_df = documentos_da_base(base_df)
        colunas = colunas_download(docs_df.columns, conteudos)
        if docs_df.empty:
            return pd.DataFrame(columns=colunas)

        falhas: list[str] = []

        def baixar(grupo: tuple[object, pd.DataFrame]) -> LinhasDoItem:
            processo, documentos = grupo
            linhas = self._download_process_documents(documentos, processo, max_docs_per_process, conteudos, falhas)
            # O motivo fica em cada linha; o do bloqueio vai também para o item e encerra o lote.
            return LinhasDoItem.das_linhas(linhas)

        def sem_consulta(grupo: tuple[object, pd.DataFrame], motivo: str | None) -> list[dict[str, Any]]:
            """Os documentos do processo que o encerramento do lote deixou sem pedido, com o motivo.

            Como em :meth:`_download_process_documents`, o documento sem id não
            sai nem ocupa uma vaga do limite.
            """
            linhas = [
                {**{str(coluna): valor for coluna, valor in linha.items()}, COLUNA_MOTIVO_FALHA: motivo}
                for linha in grupo[1].to_dict("records")
                if texto_da_celula(linha.get("id_documento"))
            ]
            return linhas if max_docs_per_process is None else linhas[:max_docs_per_process]

        try:
            df = coletar_linhas_por_item(
                # O processo lido como na identidade (impressao_das_linhas): a tabela de CSV, com ``NaN`` no
                # lugar de ``""`` ou do ``None``, dá os mesmos itens, e a linha sem processo não some do lote.
                list(docs_df.groupby(docs_df["processo"].map(texto_da_celula), sort=False, dropna=False)),
                baixar,
                lambda linhas: tabela(linhas, colunas),
                sleep_time=0,  # o intervalo é por documento, em _download_document
                sem_consulta=sem_consulta,
                inp=inp,
                tribunal="PDPJ",
                metodo="download_documents",
                identidade={"documentos": impressao_das_linhas(docs_df, ("processo", "id_documento"))},
            )
        except (CredencialRecusadaError, ErroSsoPdpj) as erro:  # o 401 do token ou o SSO: nota das anteriores
            anotar_falhas_anteriores(erro, falhas, _ITEM_DOWNLOAD)
            raise
        if inp.retomada is not None:
            falhas = falhas_de_documentos(df)
        avisar_falhas(falhas, "PdpjScraper.download_documents", _ITEM_DOWNLOAD)
        return df

    def _download_process_documents(
        self,
        grupo: pd.DataFrame,
        processo: object,
        max_docs_per_process: int | None,
        conteudos: Conteudos,
        falhas: list[str],
    ) -> list[dict[str, Any]]:
        """Baixa os documentos de um processo ate o limite de linhas devolvidas.

        O limite e conferido antes de cada documento, e nao com ``head(N)``
        sobre ``grupo``: assim uma linha sem ``id_documento``, que
        :meth:`_download_document` pula, nao ocupa uma vaga do limite.
        """
        rows: list[dict[str, Any]] = []
        for _, doc_row in grupo.iterrows():
            if max_docs_per_process is not None and len(rows) >= max_docs_per_process:
                break
            row = self._download_document(doc_row, processo, conteudos, falhas)
            if row is not None:
                rows.append(row)
        return rows

    def _download_document(
        self,
        doc_row: pd.Series,
        processo: object,
        conteudos: Conteudos,
        falhas: list[str],
    ) -> dict[str, Any] | None:
        """Baixa os conteúdos selecionados para uma linha de documento.

        Falha de download de texto ou binario vira ``None`` na coluna e uma
        entrada em ``falhas``; o 401 propaga (ver ``e_token_invalido``).
        """
        row = cast(dict[str, Any], doc_row.to_dict())
        # A célula lida como nos demais lotes: o ``NaN`` que o pandas põe no id
        # ausente (truthy, passaria por ``not``) sai ``""``, e o id, sem espaços.
        id_documento = texto_da_celula(row.get("id_documento"))
        numero_processo = texto_da_celula(row.get("numero_processo")) or processo
        if not id_documento:
            # A linha de falha de ``documentos`` não tem id e já foi contada no
            # aviso daquela chamada; o log fica para o documento que veio sem id.
            if celula_vazia(row.get(COLUNA_MOTIVO_FALHA)):
                logger.warning(
                    "Documento sem id_documento no processo %s; pulando.",
                    numero_processo,
                )
            return None
        if sem_arquivo(row):
            return linha_sem_conteudo(row, conteudos)
        cnj_clean = clean_cnj(str(numero_processo))
        descricao = f"processo {rotulo_da_celula(numero_processo)}, documento {id_documento}"
        motivo_texto = motivo_binario = None
        # O texto e o binário juntos, a ``sleep_time`` ou mais dos pedidos do documento anterior.
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            if conteudos.texto:
                raw, motivo_texto = buscar_conteudo(
                    fetch_documento_texto, self._request_with_retry, cnj_clean, id_documento, self.BASE_URL,
                )
                if motivo_texto is not None:
                    falhas.append(f"{descricao}, texto: {motivo_texto}")
                row["texto"] = clean_document_text(raw)
                row["_raw_texto"] = raw
            if conteudos.binario:
                row["binario"], motivo_binario = buscar_conteudo(
                    fetch_documento_binario, self._request_with_retry, cnj_clean, id_documento, self.BASE_URL,
                )
                if motivo_binario is not None:
                    falhas.append(f"{descricao}, binario: {motivo_binario}")
        # Uma coluna de motivo para duas requisições: o bloqueio, se houve; senão, o texto tem precedência.
        row[COLUNA_MOTIVO_FALHA] = motivo_de_varios_pedidos(motivo_texto, motivo_binario)
        return row
