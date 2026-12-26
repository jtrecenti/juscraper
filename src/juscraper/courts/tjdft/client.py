"""Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import Retomada

from .download import cjsg_download
from .parse import cjsg_tabela
from .schemas import InputCJSGTJDFT


class TJDFTScraper(CjsgScraper[InputCJSGTJDFT]):
    """Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT)."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJDFT
    _cjsg_parse = staticmethod(cjsg_tabela)

    BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=10, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página do ``cjsg``
                depois da primeira.
            politica: Ajustes do perfil HTTP ``cjsg``.
        """
        super().__init__("TJDFT", sleep_time=sleep_time, politica=politica)

    def _baixar_cjsg(self, inp: InputCJSGTJDFT, retomada: Retomada | None) -> list:
        return cjsg_download(
            inp,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            base_url=self.BASE_URL,
            retomada=retomada,
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência na API do ``jurisdf.tjdft.jus.br``.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJDFT) de :class:`InputCJSGTJDFT`.

        Cada intervalo de data vai à API só com as duas pontas: a que falta é
        preenchida, o fim com a data atual e o início com 01/01/1990. A API
        compara a data em UTC do instante que guarda, e as colunas de data saem
        no horário de Brasília: a publicação das 21:00 às 23:59 de Brasília entra
        na janela do dia seguinte e sai com o dia em que foi publicada.

        Raises:
            TypeError: ``pesquisa`` ausente, ou filtro desconhecido.
            ValueError: Data inválida, ou início posterior ao fim.
            ValidationError: Filtro inválido, como ``tamanho_pagina`` acima de 40.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            PaginaInesperadaError: Primeira página sem ``hits.value``, ou página
                dentro do total sem ``registros``, vazia ou com os de outra.

        Avisos:
            ``UserWarning``: Intervalo de datas com uma ponta só.

        Returns:
            Uma linha por acórdão ou decisão monocrática; as chaves da API sem
                nome canônico (``decisao``, ``codigoClasseCnj``,
                ``turmaRecursal``...) saem com o nome da API, e os códigos
                (``codigoClasseCnj``...) em ``Int64``, mesmo quando a API os manda
                em texto. As datas são as do
                instante da API no horário de Brasília (``2026-10-28T03:00:00.000Z``
                vira 28/10/2026, e ``2026-11-14T00:56:36.000Z``, 13/11/2026 21:56:36
                em ``data_hora_publicacao``); nas monocráticas (``base == "decisoes"``),
                ``data_julgamento`` fica vazia. ``inteiro_teor`` traz o texto inteiro
                do acórdão, um parágrafo por linha, ou da monocrática, numa linha só,
                como a API a manda, até a assinatura; fica vazio no acórdão que a API
                marca com ``possuiInteiroTeor=False``.
                No acórdão, ``ementa`` é a ementa, e ``decisao``, só a linha do
                resultado ("NEGAR PROVIMENTO. UNÂNIME."); na monocrática, ``ementa``
                repete o texto inteiro, numa linha só.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjdft = jus.scraper("tjdft")
            >>> df = tjdft.cjsg(
            ...     "lucros cessantes",
            ...     paginas=1,
            ...     data_julgamento_inicio="01/01/2024",
            ...     data_julgamento_fim="31/03/2024",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
