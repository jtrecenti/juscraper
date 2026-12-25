"""Raspador do Tribunal de Justiça do Piauí (TJPI)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPI


class TJPIScraper(CjsgScraper[InputCJSGTJPI]):
    """Raspador do Tribunal de Justiça do Piauí (TJPI).

    Usa a busca do JusPI em ``jurisprudencia.tjpi.jus.br``. Os resultados vêm
    em HTML montado no servidor, lido com ``lxml.html``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPI
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjpi.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes do perfil HTTP ``cjsg``.
        """
        super().__init__("TJPI", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPI.

        Args:
            pesquisa: Termo de busca livre; obrigatório.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPI) de :class:`InputCJSGTJPI`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_publicacao_*``.
            ValidationError: Filtro inválido, ou ``pesquisa`` vazia: sem termo,
                o portal devolve só a moldura da página, também com os filtros.
            ValueError: A menor página pedida não permite fixar o total de
                páginas (casos em :func:`juscraper.utils.pagination.resolve_total_pages`).

        Returns:
            Uma linha por decisão, com ``data_publicacao``; o portal não mostra a
                data de julgamento. ``inteiro_teor`` é o texto que o portal dá para copiar,
                com a citação no fim: a decisão inteira nas decisões terminativas, e
                só a ementa nos acórdãos. O acórdão com o relatório e o voto está na
                página da decisão no portal, pelo ``id_documento``:
                ``https://jurisprudencia.tjpi.jus.br/jurisprudences/<id_documento>/public``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
