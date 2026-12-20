"""Scraper for the Tribunal de Justica de Santa Catarina (TJSC)."""
from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg

from .download import PERFIL_CJSG, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJSC


class TJSCScraper(CjsgComDiretorioScraper[InputCJSGTJSC]):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJSC"
    INPUT_CJSG = InputCJSGTJSC
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)
    _padrao_se_none = ("buscar_em",)

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o ``HTTPScraper`` não
    #: repete sozinho nessa queda (#440); o perfil liga a nova tentativa.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(timeout=60, retry_on_connection_error=True),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJSC.

        Args:
            pesquisa: Termo de busca livre, procurado no campo indicado
                por ``buscar_em``.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``buscar_em`` (Literal["ementa", "inteiro_teor"]): Onde procurar ``pesquisa``: ``"ementa"``
                  (default; ``None`` também) ou ``"inteiro_teor"`` (texto
                  integral da decisão, que inclui a ementa). Outro valor levanta
                  ``ValidationError``.
                * ``processo`` (str | None): Filtro por número do processo.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Mapeado para ``dt_decisao_*`` no backend, que recebe
                  ``DD/MM/YYYY``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando a página lida não traz "N documentos encontrados",
                por exemplo depois de uma mudança de markup do portal, também
                com ``paginas=1``.
            RuntimeError: Quando o portal redireciona a busca (mudança de endereço).
            requests.ConnectionError: Quando o portal derruba a conexão em
                todas as tentativas do perfil HTTP ``"cjsg"`` (ajustável com
                ``politica={"cjsg": {...}}`` no construtor).

        Avisos:
            ``UserWarning``: Quando algum registro sai sem número de processo
                (nem link nem texto ``<numero>/TJSC``); a coluna ``processo``
                fica vazia nessas linhas.

        Returns:
            DataFrame com as decisões. ``data_julgamento`` sai vazia quando
                o portal grava 01/01/1900, a data que ele põe no lugar da que
                falta.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJSC` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
