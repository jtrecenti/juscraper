"""Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN


class TJRNScraper(CjsgComDiretorioScraper[InputCJSGTJRN]):
    """Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

    Usa a API JSON do TJRN, sobre Elasticsearch, em ``jurisprudencia.tjrn.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRN"
    INPUT_CJSG = InputCJSGTJRN
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjrn.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRN.

        Args:
            pesquisa: Termo procurado no campo de ``buscar_em`` (por padrão, a
                ementa). O portal ignora as preposições e as conjunções ``e`` e
                ``ou`` em minúsculas: termo só com elas, como ``"de"``, conta
                como busca vazia.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.qmd#InputCJSGTJRN) de :class:`InputCJSGTJRN`.

        No portal, ``"Sentença"`` só existe no 1º grau, ``"Acórdão"`` e as
        jurisdições ``"TJ"`` e ``"TR"`` só no 2º, e só os acórdãos têm ementa.
        As combinações a que o portal responderia zero resultados sem erro
        levantam ``ValidationError``: graus diferentes entre ``decisoes``,
        ``jurisdicoes`` e ``grau`` e, com termo na ementa,
        ``decisoes="Sentença"``, ``grau="1"`` ou ``decisoes="Decisão"`` com
        ``jurisdicoes`` ou ``sistema="PJE"``; nesses casos, busque o termo com
        ``buscar_em="inteiro_teor"``. ``decisoes="Decisão"`` sem esses filtros
        passa, mas só algumas monocráticas do SAJ, de 2008, têm ementa.

        Raises:
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, combinação que o portal não
                atende, ou id no lugar do nome em ``classe``,
                ``orgao_julgador``, ``relator`` ou ``colegiado``.

        Returns:
            Uma linha por decisão. ``relator`` é o juiz na sentença, e
                ``tipo_decisao`` diz se é acórdão, decisão monocrática ou sentença.
                As datas saem vazias quando o índice grava 30/12/1899 no lugar da
                que falta, nas decisões do SAJ.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrn = jus.scraper("tjrn")
            >>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
