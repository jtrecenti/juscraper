"""Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.avisos import avisar
from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, Retomada, tabela_da_retomada

from .download import PRODUCTION_API_URL, baixar_cjsg, montar_busca
from .parse import cjsg_tabela
from .schemas import InputCJSGTJMT


class TJMTScraper(CjsgDownloadScraper[InputCJSGTJMT]):
    """Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJMT

    BASE_URL = PRODUCTION_API_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "busca": RequestPolicy(timeout=60, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
            politica: Ajustes por campo dos perfis HTTP
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"busca": {"timeout": 90, "max_retries": 5}}``.
        """
        super().__init__("TJMT", sleep_time=sleep_time, politica=politica)

    def _baixar_cjsg(self, inp: InputCJSGTJMT, retomada: Retomada | None) -> list:
        busca = montar_busca(inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time)
        return baixar_cjsg(inp, busca, retomada=retomada)

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada, tipo_consulta: str | None = None) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjsg_download`.

        Args:
            resultados_brutos: Respostas de :meth:`cjsg_download`, ou a pasta de ``retomada``.
            tipo_consulta: Deprecado e sem efeito, com ``DeprecationWarning``:
                a API traz o tipo de cada documento, e a tabela não depende
                dele. Sai na 0.9.0.

        Returns:
            O DataFrame de :meth:`cjsg`.
        """
        if tipo_consulta is not None:
            avisar(
                "TJMTScraper.cjsg_parse(tipo_consulta=...) não tem efeito e será removido na 0.9.0: "
                "a tabela não depende do tipo, que a API traz em cada documento. Retire o argumento.",
                DeprecationWarning,
            )
        return tabela_da_retomada(resultados_brutos, cjsg_tabela, tribunal="TJMT", metodo="cjsg")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa acórdãos ou decisões monocráticas do TJMT.

        Args:
            pesquisa: Termo livre buscado no documento.
            paginas: Páginas 1-based; ``None`` baixa todas. A API entrega só os
                10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJMT) de :class:`InputCJSGTJMT`.

        Com só um lado do intervalo de publicação, o outro vira 01/01/1990 ou
        hoje. Com ``paginas=None`` e ``auto_chunk``, a busca acima de 10.000 resultados é
        dividida por data de publicação, a partir de 01/01/1990 sem data; a
        ordem por relevância vale dentro de cada janela, e a decisão
        monocrática sem data de publicação fica de fora, contada num aviso ao
        fim. O dia que sozinho passa do teto vem até o teto.

        Raises:
            TypeError: Filtro desconhecido ou ``data_julgamento_*``, que a API não filtra.
            ValidationError: Filtro inválido; ``relator``, ``orgao_julgador`` ou
                ``classe`` só com dígitos ou em texto com vírgula; ``tamanho_pagina``
                fora de 1 a 10.000.
            ValueError: Data inválida ou início depois do fim; página além do teto
                de 10.000 resultados, antes da requisição.
            TJMTResponseError: Erro no envelope da API, ou resposta sem a lista ou a
                contagem; a mensagem traz a URL, o status e o começo do corpo.
            TJMTJSONInvalidoError: Corpo que não é JSON, ou JSON que não é objeto
                (``json_invalido`` em ``motivo_falha``).
            ColetaParcialError: Falha depois de outra página baixada;
                ``.resultado`` traz o que foi baixado, e a mensagem, o intervalo ou
                as páginas que faltam.

        Avisos:
            ``UserWarning``: Busca acima de 10.000 resultados, na primeira divisão
            por data ou, com ``auto_chunk=False``, ao parar no teto; e intervalo de
            publicação com um lado só.

        Returns:
            Uma linha por documento, com as datas em ``datetime.date``, vazias
                quando a API grava 01/01/0001 no lugar da que falta. ``id`` vem
                ``0`` nas decisões monocráticas antigas (``origem="Proteus"``); para
                deduplicar, use ``uuid``. ``inteiro_teor`` traz o texto inteiro, sem
                HTML e com um parágrafo por linha: nos acórdãos, com o relatório e o
                voto; nas decisões monocráticas, que a API manda sem o acórdão, o
                mesmo texto de ``ementa``, que nelas é a decisão inteira. Parte das
                monocráticas do PJe vem da API sem texto, e o portal não tem outra
                rota para ele: ``ementa`` sai vazia e ``inteiro_teor``, nulo. Em
                24/12/2026, eram assim as 3.451 monocráticas com publicação em
                01/01/0001 e até 980 das 5.802 publicadas em março de 2024 (as que
                a busca por "decisão" não acha).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmt = jus.scraper("tjmt")
            >>> df = tjmt.cjsg(
            ...     "dano moral",
            ...     paginas=1,
            ...     data_publicacao_inicio="2025-03-10",
            ...     data_publicacao_fim="2025-03-10",
            ... )
        """
        brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        return self.cjsg_parse(brutos)
