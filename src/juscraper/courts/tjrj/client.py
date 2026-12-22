"""Raspador do Tribunal de Justiça do Rio de Janeiro (TJRJ)."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, ClassVar, Literal

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, tabela_da_retomada

from .download import cjsg_download as _cjsg_download
from .parse import cjsg_parse as _cjsg_parse
from .schemas import Competencia, InputCJSGTJRJ, Origem

# Mais os mesmos códigos em ``int``, que o schema converte para ``str``.
CompetenciaAceita = Competencia | Literal[1, 2, 3]
OrigemAceita = Origem | Literal[1, 2, 3, 4, 5]

logger = logging.getLogger("juscraper.tjrj")


class TJRJScraper(CjsgDownloadScraper[InputCJSGTJRJ]):
    """Raspador do Tribunal de Justiça do Rio de Janeiro.

    O formulário de busca do TJRJ mostra um reCAPTCHA, mas o backend não o
    valida: o fluxo inteiro funciona sem resolver nada.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJRJ
    _cjsg_download = staticmethod(_cjsg_download)

    BASE_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
    }

    def __init__(self, sleep_time: float = 1.0, *, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
            politica: Ajustes por campo dos perfis HTTP
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJRJ", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        Args:
            raw_pages: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`.
        """
        return tabela_da_retomada(raw_pages, _cjsg_parse, tribunal="TJRJ", metodo="cjsg")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos e decisões monocráticas no TJRJ.

        Args:
            pesquisa: Termo de busca livre; obrigatório.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.qmd#InputCJSGTJRJ) de :class:`InputCJSGTJRJ`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_julgamento_*`` e
                ``data_publicacao_*``.
            ValidationError: Filtro inválido, ``ano_inicio`` depois de
                ``ano_fim`` (o portal devolveria zero documentos), ou
                ``pesquisa`` vazia, que o formulário não deixa buscar.
            ValueError: ``ano_inicio``, ``ano_fim`` ou ``competencia`` que o
                formulário da ``origem`` não oferece (como ``ano_inicio=2020``
                com ``origem="2"``), que o portal responderia com HTTP 500.
            PaginaInesperadaError: Formulário sem ``__VIEWSTATE``, página sem
                ``DocumentosConsulta``, primeira sem ``TotalDocs``, ou página
                dentro do total vazia ou repetida.

        Returns:
            Uma linha por decisão; ``cod_documento`` é a chave do portal, e
                ``numero_antigo``, o número anterior ao CNJ.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrj = jus.scraper("tjrj")
            >>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024,
            ...                paginas=range(1, 3))
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
