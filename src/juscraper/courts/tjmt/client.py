"""Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar, Literal, overload

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, ConstrutorMixin, sem_cpopg, sem_cposg
from juscraper.schemas.cjsg import EscopoDoCjsg
from juscraper.utils.pagination import PastaDeRetomada, Retomada, tabela_da_retomada

from .download import PRODUCTION_API_URL, baixar_cjsg, montar_busca
from .parse import cjsg_tabela, com_instancia
from .schemas import InputCJSGTJMT


class TJMTScraper(ConstrutorMixin, CjsgDownloadScraper[InputCJSGTJMT]):
    """Raspador do Tribunal de Justiça do Estado de Mato Grosso (TJMT).

    O perfil de ``politica`` é ``"busca"``, como ``{"busca": {"timeout": 90, "max_retries": 5}}``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJMT"
    INPUT_CJSG = InputCJSGTJMT
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e das turmas recursais (`tipo_consulta`), com um aviso de quantas "
        "monocráticas ficam de fora",
        por_pagina="10",
        le_o_termo="No documento, sem sinônimos; não medido se exige todas as palavras",
        monocraticas=False,
        procura="inteiro teor",
        palavras=None,
        padrao={"tipo_consulta": "Acordao"},
    )

    BASE_URL = PRODUCTION_API_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "busca": RequestPolicy(timeout=60, expect_json=True),
    }

    def _baixar_cjsg(self, inp: InputCJSGTJMT, retomada: Retomada | None) -> list:
        com_pausa = self.intervalo_entre_pedidos.em_cada(self.sleep_time, self._request_with_retry)
        busca = montar_busca(inp, request_fn=com_pausa, sleep_time=self.sleep_time)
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
        return com_instancia(tabela_da_retomada(resultados_brutos, cjsg_tabela, tribunal="TJMT", metodo="cjsg"))

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @com_count_only
    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos no TJMT; decisões monocráticas, só com ``tipo_consulta``, e sem os acórdãos.

        O padrão deixa as monocráticas de fora, e um
        :class:`~juscraper.common.exceptions.MonocraticasDeForaWarning` diz quantas
        a mesma busca tem, pela contagem que já vem na resposta. Para ter os dois
        tipos, busque também com ``tipo_consulta="DecisaoMonocratica"`` e junte as
        tabelas; a coluna ``tipo`` diz o de cada linha. Os dois trazem as decisões
        das turmas recursais.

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
            Uma linha por documento, com ``instancia`` (``"segundo_grau"`` ou
                ``"turma_recursal"``), ``tipo_decisao`` (``"acordao"`` ou
                ``"monocratica"``; ``tipo`` é o nome da API) e as datas em ``datetime.date``, vazias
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
