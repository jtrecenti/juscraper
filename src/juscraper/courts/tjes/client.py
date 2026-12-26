"""Raspador do Tribunal de Justiça do Espírito Santo (TJES)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.pagination.retomada import Retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download
from .parse import CJPG_CORE, cjpg_parse, cjsg_parse
from .schemas import TAMANHO_PAGINA_PADRAO, InputCJPGTJES, InputCJSGTJES


class TJESScraper(CjsgScraper[InputCJSGTJES]):
    """Raspador do Tribunal de Justiça do Espírito Santo."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJES
    INPUT_CJPG = InputCJPGTJES
    _cjsg_parse = staticmethod(cjsg_parse)

    BASE_URL = "https://sistemas.tjes.jus.br/consulta-jurisprudencia/api"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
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
        super().__init__("TJES", sleep_time=sleep_time, politica=politica)

    def _baixar_cjsg(self, inp: InputCJSGTJES, retomada: Retomada | None) -> list:
        return cjsg_download(
            inp,
            core=inp.core,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            retomada=retomada,
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência de 2º grau do TJES.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJES) de :class:`InputCJSGTJES`.

        O TJES aplica o intervalo de ``data_julgamento_*`` a ``dt_juntada``, com
        o dia em UTC, e ``dt_juntada`` sai no dia de Brasília: a juntada das 21:00
        às 23:59 de Brasília entra na janela do dia seguinte. Para o 1º grau, use
        :meth:`cjpg`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_publicacao_*``.
            ValidationError: Filtro inválido, ``core`` fora dos de 2º grau,
                ``ordenacao`` de outro core ou filtro que o core não tem, que o
                Solr trataria como busca no texto.
            PaginaInesperadaError: Primeira página sem ``total``, ou página
                dentro do total sem ``docs``, vazia ou com os de outra.

        Returns:
            Uma linha por decisão. O texto sai em ``ementa`` e ``acordao`` no
                ``pje2g`` e em ``inteiro_teor`` no ``pje2g_mono``. ``dt_juntada``
                é a juntada do documento, distinta de ``data_julgamento``, e
                ``data_hora_juntada``, a juntada com a hora de Brasília; nos
                cores legados, a data vem só em ``data_julgamento`` (e em
                ``data_publicacao``, no ``legado``). No ``turma_recursal_legado``,
                ``processo`` sai no formato CNJ, completado com os zeros à
                esquerda que o portal tira, quando o número completado é do TJES
                e o dígito verificador confere. No ``legado``, ``processo`` traz
                só o CNJ, e ``numero_antigo``, os outros números que o portal
                junta a ele (o anterior ao CNJ e, em parte das decisões, o do
                inquérito ou o de origem), separados por ``" | "``; sem outro
                número, ``None``. As colunas de nome saem sem o
                espaço nas pontas que o índice guarda em parte dos nomes.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjes = jus.scraper("tjes")
            >>> df = tjes.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    # --- cjpg (1º grau) ---

    def _cjpg_download_internal(
        self,
        pesquisa: str | None,
        paginas: int | np.integer | list | range | None,
        kwargs: dict,
        *,
        tamanho_pagina: int,
    ) -> list[dict] | str:
        """Corpo de :meth:`cjpg_download` e :meth:`cjpg`: o download do ``cjsg`` no core ``pje1g``.

        Com ``retomada``, devolve a pasta, gravada como do ``cjpg``.
        """
        inp = apply_input_pipeline_search(
            self.INPUT_CJPG,
            "TJESScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            tamanho_pagina=tamanho_pagina,
        )

        return baixar_com_retomada(
            inp,
            tribunal="TJES",
            metodo="cjpg",
            baixar=lambda retomada: cjsg_download(
                inp,
                core=CJPG_CORE,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            ),
        )

    def cjpg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = TAMANHO_PAGINA_PADRAO,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas JSON de :meth:`cjpg`, sem montar a tabela.

        Returns:
            Respostas JSON brutas, uma por página; com ``retomada``, a pasta,
                que :meth:`cjpg_parse` lê.
        """
        resultados: list | str = self._cjpg_download_internal(
            pesquisa, paginas, kwargs, tamanho_pagina=tamanho_pagina
        )
        return resultados

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjpg_download`.

        Args:
            resultados_brutos: Respostas de :meth:`cjpg_download`, ou a pasta de
                ``retomada``.

        Returns:
            O DataFrame de :meth:`cjpg`.
        """
        return tabela_da_retomada(resultados_brutos, cjpg_parse, tribunal="TJES", metodo="cjpg")

    def cjpg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tamanho_pagina: int = TAMANHO_PAGINA_PADRAO,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca sentenças de 1º grau do TJES, no core ``pje1g``.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas 1-based; ``None`` baixa todas.
            tamanho_pagina: Resultados por página.
            **kwargs: [Filtros](../filtros.md#InputCJPGTJES) de :class:`InputCJPGTJES`.

        O TJES aplica o intervalo de ``data_julgamento_*`` a ``dt_juntada``, com
        o dia em UTC; ``dt_juntada`` e ``data_hora_juntada`` saem no horário de
        Brasília, como em :meth:`cjsg`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_publicacao_*``,
                ``core`` e ``jurisdicao``.
            ValidationError: Filtro inválido.
            PaginaInesperadaError: Primeira página sem ``total``, ou página
                dentro do total sem ``docs``, vazia ou com os de outra.

        Returns:
            Uma linha por sentença, com o texto em ``inteiro_teor``, a comarca
                em ``comarca`` e ``id_comarca`` e as colunas de nome sem o espaço
                nas pontas que o índice guarda em parte dos nomes.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjes = jus.scraper("tjes")
            >>> df = tjes.cjpg("dano moral", paginas=1, busca_exata=True)
        """
        brutos = self._cjpg_download_internal(pesquisa, paginas, kwargs, tamanho_pagina=tamanho_pagina)
        return tabela_da_retomada(brutos, cjpg_parse, tribunal="TJES", metodo="cjpg")
