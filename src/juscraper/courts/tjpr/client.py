"""Raspador do Tribunal de Justiça do Paraná (TJPR)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, Retomada, tabela_da_retomada
from juscraper.utils.params import normalize_pesquisa

from .download import cjsg_download
from .parse import ajustar_tabela_gravada, cjsg_parse
from .schemas import InputCJSGTJPR, exigir_bool_incluir_corte_idh


class TJPRScraper(CjsgDownloadScraper[InputCJSGTJPR]):
    """Raspador do Tribunal de Justiça do Paraná."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPR

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36 Edg/135.0.0.0"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "ementa": RequestPolicy(timeout=30),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador do TJPR.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
            politica: Ajuste dos perfis HTTP ``"cjsg"`` (home e busca) e
                ``"ementa"`` (ementa completa), como ``{"cjsg": {"timeout": 120}}``.
        """
        super().__init__("TJPR", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        """O portal recusa pedidos sem o User-Agent do Chrome."""
        session.headers.update({"User-Agent": self.USER_AGENT})

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa o HTML das páginas de :meth:`cjsg`, sem ``incluir_corte_idh``.

        Returns:
            Um HTML por página, que :meth:`cjsg_parse` lê; com ``retomada``, a
                pasta, gravada sem as linhas da Corte IDH.

        Raises:
            TypeError: Com ``incluir_corte_idh``: as páginas sempre trazem a Corte
                IDH; para mantê-la, passe a opção a :meth:`cjsg_parse`.
            ValueError: A primeira página baixada não permite fixar o total de
                páginas (:func:`juscraper.utils.pagination.resolve_total_pages`).
            PaginaInesperadaError: Resposta que não é a página de resultados (a
                da intranet, uma página de erro), ou página dentro do total vazia
                ou repetida.
            ColetaParcialError: Falha depois de outras páginas, como em
                :meth:`cjsg`.
        """
        if "incluir_corte_idh" in kwargs:
            raise TypeError(
                "TJPRScraper.cjsg_download() não usa incluir_corte_idh: as páginas "
                "brutas sempre trazem as linhas da Corte IDH. Passe "
                "incluir_corte_idh a cjsg_parse()."
            )
        return super().cjsg_download(pesquisa, paginas, **kwargs)

    def _baixar_cjsg(self, inp: InputCJSGTJPR, retomada: Retomada | None) -> list:
        # Sem ``retomada``, a leitura do parcial não faz requisição, e as
        # ementas longas ficam truncadas. Com ela, cada página gravada é a
        # tabela de ``cjsg_parse``, com a ementa completa.
        request_fn = None if retomada is None else self._request_with_retry
        return cjsg_download(
            inp,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            ler_parcial=lambda paginas: cjsg_parse(
                paginas, inp.pesquisa, request_fn=request_fn, incluir_corte_idh=inp.incluir_corte_idh
            ),
            retomada=retomada,
        )

    def cjsg_parse(
        self,
        resultados_brutos: list | PastaDeRetomada,
        criterio: str | None = None,
        *,
        incluir_corte_idh: bool = False,
    ) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`, completando as ementas truncadas.

        Args:
            resultados_brutos: HTMLs de :meth:`cjsg_download`, ou a pasta de
                ``retomada``, já com as ementas completas.
            criterio: Termo da busca, repassado ao portal ao buscar a ementa
                completa; só muda o destaque, que o texto descarta.
            incluir_corte_idh: Mantém os precedentes da Corte IDH, como em
                :meth:`cjsg`.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`.

        Raises:
            TypeError: ``incluir_corte_idh`` que não é ``bool``.
            PaginaInesperadaError: HTML que não é página de resultados.
            ValueError: ``incluir_corte_idh=True`` com uma pasta de ``retomada``
                coletada sem a Corte IDH.
        """
        exigir_bool_incluir_corte_idh(incluir_corte_idh)
        tabela = tabela_da_retomada(
            resultados_brutos,
            lambda paginas: cjsg_parse(
                paginas, criterio, request_fn=self._request_with_retry, incluir_corte_idh=incluir_corte_idh
            ),
            tribunal="TJPR",
            metodo="cjsg",
        )
        if isinstance(resultados_brutos, list):
            return tabela
        return ajustar_tabela_gravada(tabela, incluir_corte_idh=incluir_corte_idh)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJPR.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` busca todas.
            **kwargs: [Filtros](../filtros.qmd#InputCJSGTJPR) de :class:`InputCJSGTJPR`.

        O portal mistura à tabela até 10 precedentes da Corte IDH por página.
        Por padrão eles ficam de fora, e a página rende menos de 50 linhas: a
        contagem do portal soma as duas fontes. Com ``retomada``, cada página
        gravada já traz as ementas completas (uma requisição por linha
        truncada) e a Corte IDH só se ``incluir_corte_idh`` estava ligado; a
        mesma pasta não serve às duas opções.

        Raises:
            TypeError: Filtro desconhecido, ou ``incluir_corte_idh`` que não é ``bool``.
            ValidationError: Filtro inválido.
            ValueError: A primeira página baixada não permite fixar o total de
                páginas; ver :meth:`cjsg_download`.
            PaginaInesperadaError: Resposta que não é a página de resultados, ou
                página dentro do total vazia ou repetida.
            ColetaParcialError: Falha depois de outras páginas baixadas.
                ``resultado`` traz as anteriores, com as ementas longas
                truncadas em "Leia mais.." (com ``retomada``, completas), e a
                mensagem diz as que faltam. Na primeira requisição, sobe a
                exceção original.

        Avisos:
            ``EmentaPendenteWarning``: Decisões cuja ementa o portal ainda não
            liberou ("Conteúdo pendente de análise e liberação para consulta
            pública."), com a contagem; é comum (79 das 100 primeiras linhas de
            ``cjsg('"apostas online"')`` em 30/11/2026). Subclasse de
            ``UserWarning``, em ``juscraper.courts.tjpr.exceptions``.

        Returns:
            Uma linha por decisão, mais ``fonte`` e ``caso`` com
                ``incluir_corte_idh=True``. ``ementa`` é ``None`` na decisão
                monocrática, que o portal publica sem ementa, e na que tem a
                ementa pendente.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpr = jus.scraper("tjpr")
            >>> df = tjpr.cjsg("dano moral", paginas=1, incluir_corte_idh=True)
            >>> corte_idh = df[df["fonte"] == "Corte IDH"]
        """
        pesquisa = normalize_pesquisa(pesquisa)
        brutos = super().cjsg_download(pesquisa, paginas, **kwargs)
        return self.cjsg_parse(brutos, pesquisa, incluir_corte_idh=kwargs.get("incluir_corte_idh", False))
