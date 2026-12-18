"""Scraper for the Tribunal de Justica do Piaui (TJPI)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPI


class TJPIScraper(CjsgComDiretorioScraper[InputCJSGTJPI]):
    """Raspador do Tribunal de Justiça do Piauí (TJPI).

    Usa a busca do JusPI em ``jurisprudencia.tjpi.jus.br``. Os resultados vêm
    em HTML montado no servidor, lido com ``lxml.html``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJPI"
    INPUT_CJSG = InputCJSGTJPI
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjpi.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPI.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``tipo`` (TipoTJPI | None): Tipo de decisão, com os valores do formulário do portal, acentos
                  inclusive: ``"Acórdão"``, ``"Decisão Terminativa"``, ``"Súmula"`` ou
                  ``"Tese de Turma de Uniformização"``; vazio busca todos.
                * ``relator`` (str | None): Nome do relator (deve bater com o valor do dropdown).
                * ``classe`` (str | None): Classe processual (deve bater com o valor do dropdown).
                * ``orgao`` (str | None): Órgão julgador (deve bater com o valor do dropdown).
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Mapeado para ``data_min``/``data_max`` no
                  GET (refs #94).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (inclusive
                ``data_publicacao_*``, que o backend não expõe).
            ValidationError: Quando um filtro tem formato inválido, ou
                ``pesquisa`` está vazia: sem termo, o portal devolve só a
                moldura da página, também com os filtros.
            ValueError: Quando a menor página pedida (a 1, com
                ``paginas=None``) não permite fixar o total de páginas; os casos estão em
                :func:`juscraper.utils.pagination.resolve_total_pages`. O
                scraper levanta em vez de estimar.

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPI` — schema pydantic é a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
