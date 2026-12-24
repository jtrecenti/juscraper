"""Raspador do Tribunal de Justiça do Tocantins (TJTO)."""
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, Literal

import numpy as np
import pandas as pd
import requests

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.http import RequestPolicy
from juscraper.core.waf import USER_AGENT
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.pagination.retomada import Retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import _fetch_ementa, cjsg_download_manager, eh_bloqueio_waf
from .parse import cjsg_parse_manager
from .schemas import InputCJPGTJTO, InputCJSGTJTO


class TJTOScraper(CjsgScraper[InputCJSGTJTO]):
    """Raspador do Tribunal de Justiça do Tocantins."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJTO
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjto.jus.br/consulta.php"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "ementa": RequestPolicy(timeout=30, expect_json=True),
        "cjsg": RequestPolicy(timeout=60),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes dos perfis HTTP ``ementa`` e ``cjsg``.
        """
        super().__init__("TJTO", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        super()._configure_session(session)
        # O AWS WAF do portal responde 403 ao user agent que não é de navegador.
        session.headers["User-Agent"] = USER_AGENT

    def _levantar_bloqueio_waf(self, resp: requests.Response) -> None:
        """Levanta quando o AWS WAF desafia (HTTP 202 vazio) ou pede CAPTCHA (HTTP 405).

        Do mesmo IP, passam poucas requisições antes do desafio (de 4 a 7 em
        novembro de 2026, mesmo com 1 minuto entre elas), e o cookie
        ``aws-waf-token`` de um navegador só troca o desafio por CAPTCHA. Sem
        esta checagem, o 202 vazio sairia como busca sem resultados.
        """
        if eh_bloqueio_waf(resp):
            raise BotChallengeBlockedError(
                self.tribunal_name, resp.url, bot_manager="AWS WAF",
                mensagem=(
                    f"O AWS WAF do {self.tribunal_name} bloqueou a requisição a {resp.url} (desafio ou CAPTCHA), "
                    "o que acontece depois de algumas buscas seguidas do mesmo IP e o raspador não resolve. "
                    "Aguarde pelo menos 10 minutos antes de tentar de novo."
                ),
            )

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("on_response", self._levantar_bloqueio_waf)
        return super()._request_with_retry(method, url, **kwargs)

    # --- cjsg (2o grau) ---

    def _baixar_cjsg(self, inp: InputCJSGTJTO, retomada: Retomada | None) -> list:
        return cjsg_download_manager(
            inp, instancia="2", request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência de 2º grau no TJTO.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa todas. A menor página
                pedida sai primeiro, e o total dela descarta as páginas além do
                fim da busca, sem pedi-las, com aviso no logger ``juscraper.tjto``.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJTO) de :class:`InputCJSGTJTO`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA, o que
                acontece depois de algumas buscas seguidas do mesmo IP, antes de
                qualquer página.
            ColetaParcialError: Página que falha (o bloqueio do WAF, por
                exemplo) depois de outra baixada; ``.resultado`` traz as
                anteriores, e a mensagem, as que faltam.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem vazia ou repetida.

        Returns:
            Uma linha por decisão, com o texto que a busca já traz, sem pedido
                a mais. Com ``tipo_documento="acordaos"``, a ementa, em
                ``ementa``, igual à de :meth:`cjsg_ementa`, sem o rodapé de
                citação; com ``"decisoes"`` (monocráticas) ou ``"sentencas"``,
                a decisão inteira, até a assinatura, em ``inteiro_teor``, com um
                parágrafo por linha. A outra coluna fica ``None``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    # --- cjpg (1o grau) ---

    def cjpg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML de :meth:`cjpg`, com os mesmos argumentos.

        Returns:
            Uma string HTML por página; com ``retomada``, a pasta, que
                :meth:`cjpg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJPGTJTO,
            "TJTOScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            soementa=soementa,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJTO",
            metodo="cjpg",
            baixar=lambda retomada: cjsg_download_manager(
                inp,
                instancia="1",
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjpg_download`.

        Args:
            resultados_brutos: Lista de :meth:`cjpg_download`, ou a pasta de ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TJTO", metodo="cjpg")

    def cjpg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência de 1º grau no TJTO, com os filtros e as condutas de :meth:`cjsg`.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa todas.
            tipo_documento: Acórdãos, decisões monocráticas ou sentenças.
            ordenacao: ``"DESC"`` (mais recentes), ``"ASC"`` (mais antigos) ou
                ``"RELEV"`` (mais relevantes).
            numero_processo: Número CNJ do processo.
            data_julgamento_inicio: Data inicial de julgamento, como
                ``"01/03/2024"`` ou ``date``.
            data_julgamento_fim: Data final de julgamento, nos mesmos formatos.
            soementa: Se ``True``, busca só no texto da ementa.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJTO) de :class:`InputCJPGTJTO`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA antes de
                qualquer página.
            ColetaParcialError: Página que falha depois de outra baixada;
                ``.resultado`` traz as anteriores.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem vazia ou repetida.

        Returns:
            Uma linha por decisão, com as colunas de :meth:`cjsg`; ``relator``
                traz o juiz. Com ``tipo_documento="sentencas"`` ou
                ``"decisoes"``, a decisão inteira vem em ``inteiro_teor``; com
                ``"acordaos"`` (os das turmas recursais), a ementa, em ``ementa``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjpg("dano moral", paginas=1, tipo_documento="sentencas")
        """
        brutos = self.cjpg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            soementa=soementa,
            **kwargs,
        )
        return self.cjpg_parse(brutos)

    # --- ementa ---

    def cjsg_ementa(self, uuid: str) -> dict:
        """Busca a ementa de um documento pelo UUID, num pedido ao ``ementa.php``.

        O :meth:`cjsg` e o :meth:`cjpg` já trazem o mesmo texto, sem pedido a
        mais: a ementa dos acórdãos em ``ementa`` e a decisão inteira das
        monocráticas e das sentenças em ``inteiro_teor``. Este método serve
        para o documento de que só se tem o ``uuid``, e devolve também o
        rodapé de citação (``rodape_ementa``). Cada pedido conta para o
        bloqueio do AWS WAF, que chega depois de poucas requisições.

        Args:
            uuid: UUID do documento, da coluna ``uuid`` do resultado de
                :meth:`cjsg` ou :meth:`cjpg`.

        Returns:
            Dicionário do ``ementa.php``: ``ementa``, em HTML, ``rodape_ementa``
                e ``numero_processo``; vazio quando o documento não é achado.

        Raises:
            BotChallengeBlockedError: O AWS WAF desafia ou pede CAPTCHA.
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas
                do perfil ``"ementa"``, ou fora da forma
                ``{"response": {"docs": [...]}}``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1)
            >>> ementa = tjto.cjsg_ementa(df["uuid"].iloc[0])
        """
        return _fetch_ementa(self._request_with_retry, uuid)
