"""Raspador do Tribunal de Justiça de Santa Catarina (TJSC)."""
from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg

from .download import PERFIL_CJSG, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJSC


class TJSCScraper(CjsgScraper[InputCJSGTJSC]):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJSC
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o ``HTTPScraper`` não
    #: repete sozinho nessa queda (#440); o perfil liga a nova tentativa.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(timeout=60, retry_on_connection_error=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes do perfil HTTP ``cjsg``.
        """
        super().__init__("TJSC", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJSC.

        Args:
            pesquisa: Termo de busca livre, procurado no campo de ``buscar_em``.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJSC) de :class:`InputCJSGTJSC`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página sem "N documentos encontrados", como depois de
                uma mudança do portal, também com ``paginas=1``.
            RuntimeError: O portal redireciona a busca (mudança de endereço).
            requests.ConnectionError: O portal derruba a conexão em todas as
                tentativas do perfil ``"cjsg"`` (ajustável com ``politica=``).

        Avisos:
            ``UserWarning``: Registro sem número de processo (nem link nem texto
            ``<numero>/TJSC``), que sai com ``processo`` vazio.

        Returns:
            Uma linha por decisão. O item só com a ``decisao`` a repete em
                ``ementa``, e ``classe`` sai sem o código do portal (``ApCiv -
                Apelação`` vira ``Apelação``). ``data_julgamento`` sai vazia
                quando o portal grava 01/01/1900 no lugar da que falta.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
