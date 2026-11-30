"""Scraper for the Tribunal de Justica do Estado do Para (TJPA)."""
from collections.abc import Mapping
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.deprecacao import resolve_buscar_em
from juscraper.utils.params import apply_input_pipeline_search

from .download import QUERY_SCOPE, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPA, QueryType, SortBy

#: Valores do alias deprecado ``query_scope`` -> ``buscar_em``; ``"inteiroteor"`` e a grafia da docstring antiga.
_QUERY_SCOPE_PARA_BUSCAR_EM = {scope: buscar_em for buscar_em, scope in QUERY_SCOPE.items()} | {
    "inteiroteor": "inteiro_teor",
}
#: ``buscar_em`` mais os valores de ``query_scope`` (convertidos, com aviso) e ``None`` (default do schema).
BuscarEmAceito = BuscarEm | Literal["inteiroTeor", "inteiroteor"] | None


class TJPAScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Estado do Pará."""

    BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJPA", sleep_time=sleep_time, politica=politica)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJPA.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJPA.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPA.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJPA.")

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: str | None = None,
        orgao_julgador_colegiado: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        origem: list | None = None,
        tipo: list | None = None,
        sort_by: SortBy = "datajulgamento",
        sort_order: Literal["asc", "desc"] = "desc",
        query_type: QueryType = "free",
        buscar_em: BuscarEmAceito = None,
        **kwargs: Any,
    ) -> list:
        """Baixa resultados crus da busca de jurisprudência do TJPA (várias páginas).

        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Respostas JSON cruas (uma por página).

        See Also:
            :class:`InputCJSGTJPA` — fonte da verdade dos filtros aceitos.
        """
        resolve_buscar_em(kwargs, "query_scope", buscar_em, _QUERY_SCOPE_PARA_BUSCAR_EM)
        inp = apply_input_pipeline_search(
            InputCJSGTJPA,
            "TJPAScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            consume_pesquisa_aliases=True,
            relator=relator,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            assunto=assunto,
            origem=origem,
            tipo=tipo,
            sort_by=sort_by,
            sort_order=sort_order,
            query_type=query_type,
        )

        return cjsg_download_manager(
            pesquisa=inp.pesquisa,
            paginas=inp.paginas_normalizadas,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            relator=inp.relator,
            orgao_julgador_colegiado=inp.orgao_julgador_colegiado,
            classe=inp.classe,
            assunto=inp.assunto,
            origem=inp.origem,
            tipo=inp.tipo,
            data_julgamento_inicio=inp.data_julgamento_inicio,
            data_julgamento_fim=inp.data_julgamento_fim,
            data_publicacao_inicio=inp.data_publicacao_inicio,
            data_publicacao_fim=inp.data_publicacao_fim,
            sort_by=inp.sort_by,
            sort_order=inp.sort_order,
            query_type=inp.query_type,
            buscar_em=inp.buscar_em,
        )

    def cjsg_parse(self, resultados_brutos: list) -> pd.DataFrame:
        """Lê as respostas brutas baixadas por :meth:`cjsg_download`.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`.

        Returns:
            Uma linha por decisão, o mesmo DataFrame de :meth:`cjsg`.
        """
        return cjsg_parse_manager(resultados_brutos)

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: str | None = None,
        orgao_julgador_colegiado: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        origem: list | None = None,
        tipo: list | None = None,
        sort_by: SortBy = "datajulgamento",
        sort_order: Literal["asc", "desc"] = "desc",
        query_type: QueryType = "free",
        buscar_em: BuscarEmAceito = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPA (download + parse).

        Args:
            pesquisa: Termo de busca livre, procurado no campo indicado
                por ``buscar_em``.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            relator: Nome do relator.
            orgao_julgador_colegiado: Órgão colegiado.
            classe: Classe processual.
            assunto: Assunto.
            origem: Lista de origens (default backend:
                ``["tribunal de justica do estado do para"]``).
            tipo: Lista de tipos de decisão (default backend:
                ``["acordao", "decisao monocratica"]``).
            sort_by: ``"datajulgamento"`` (default), ``"datapublicacao"``
                ou ``"relevancia"``. O índice do portal tem decisões com data
                de julgamento impossível, como o ano 8201 ou 2106 (observado
                em 15/11/2026), e, com o default (``"datajulgamento"`` em
                ordem ``"desc"``), elas vêm primeiro. O juscraper repassa a
                data como a fonte a entrega; para exclui-las, filtre
                ``data_julgamento_fim``. Outra ordenação só as tira do topo.
            sort_order: ``"asc"`` ou ``"desc"``. Default ``"desc"``.
            query_type: ``"free"`` (default) ou ``"anywords"``.
            buscar_em: Onde procurar ``pesquisa``: ``"ementa"``
                (default; ``None`` também) ou ``"inteiro_teor"`` (texto
                integral da decisão, que inclui a ementa), as duas opções do
                portal. Outro valor levanta ``ValidationError``. Em
                26/11/2026, a API ignorava a escolha, também no site: as duas
                procuravam o termo na ementa e no inteiro teor e traziam o
                mesmo resultado.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJPA`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_publicacao_de`` / ``data_publicacao_ate`` -> ``data_publicacao_inicio`` / ``data_publicacao_fim``
            * ``query_scope`` -> ``buscar_em``: ``"ementa"`` continua
              ``"ementa"``; ``"inteiroTeor"`` e ``"inteiroteor"`` viram
              ``"inteiro_teor"``, também quando passados em ``buscar_em``
              (``query_scope`` por posição), com aviso

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando ``query_scope`` e ``buscar_em`` são passados juntos.

        Returns:
            DataFrame com as decisões. ``ementa`` e ``None`` na decisão
                monocrática, que o portal manda sem ementa.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpa = jus.scraper("tjpa")
            >>> df = tjpa.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPA` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            relator=relator,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            assunto=assunto,
            origem=origem,
            tipo=tipo,
            sort_by=sort_by,
            sort_order=sort_order,
            query_type=query_type,
            buscar_em=buscar_em,
            **kwargs,
        ))
