"""Raspador do Tribunal de Justiça do Rio Grande do Sul (TJRS)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.lacunas import LacunaDaBusca
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComCatalogos, CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg

if TYPE_CHECKING:
    from . import download as _download_mod
    from . import parse as _parse_mod
    from .schemas import InputCJSGTJRS

    _CatalogosTJRS = CjsgComCatalogos[InputCJSGTJRS]
    _BaseTJRS = CjsgScraper[InputCJSGTJRS]
else:
    _download_mod = modulo_sob_demanda("juscraper.courts.tjrs.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjrs.parse")
    _CatalogosTJRS = CjsgComCatalogos
    _BaseTJRS = CjsgScraper

_PERFIL_CJSG = "cjsg"


def _cjsg_download_tjrs(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _cjsg_parse_tjrs(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse_manager(raw_pages)


class TJRSScraper(ConstrutorMixin, _CatalogosTJRS, _BaseTJRS):
    """Raspador do Tribunal de Justiça do Rio Grande do Sul."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRS"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJRS]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjrs.schemas:InputCJSGTJRS")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Sem filtro de tipo nem de instância: inclui as Turmas Recursais (cerca de um quarto) e o antigo "
        "Tribunal de Alçada, separados em `instancia` e em `nome_tribunal`",
        por_pagina="10",
        le_o_termo="Na ementa; todas as palavras; aspas buscam a frase exata, e aspas sem fechar dão erro do portal",
        monocraticas=True,
        procura="ementa",
    )
    _cjsg_download = staticmethod(_cjsg_download_tjrs)
    LACUNAS_CJSG = (
        LacunaDaBusca(
            inicio=date(2026, 10, 2),
            fim=None,
            medida_em=date(2026, 12, 27),
            texto="faltava a maior parte das decisões de 02/10/2026 em diante: 8.986 publicadas em novembro, "
            "contra 62.369 no mesmo mês de 2025, e nenhuma em dezembro",
            data="publicacao",
        ),
    )
    _cjsg_parse = staticmethod(_cjsg_parse_tjrs)

    BASE_URL = "https://www.tjrs.jus.br/buscas/jurisprudencia/ajax.php"
    DEFAULT_PARAMS: ClassVar[dict[str, str]] = {
        "tipo-busca": "jurisprudencia-mob",
        "client": "tjrs_index",
        "proxystylesheet": "tjrs_index",
        "lr": "lang_pt",
        "oe": "UTF-8",
        "ie": "UTF-8",
        "getfields": "*",
        "filter": "0",
        "entqr": "3",
        "content": "body",
        "accesskey": "p",
        "ulang": "",
        "entqrm": "0",
        "ud": "1",
        "start": "0",
        "aba": "jurisprudencia",
        "sort": "date:D:L:d1"
    }

    #: Perfil HTTP da busca de jurisprudência: nova tentativa em timeout e erro
    #: de conexão, e prazo de conexão curto para o portal fora do ar falhar logo.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        _PERFIL_CJSG: RequestPolicy(
            timeout=(10, 30),
            retry_on_timeout=True,
            retry_on_connection_error=True,
            expect_json=True,
        ),
    }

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
        """Busca acórdãos e decisões monocráticas no TJRS, com as turmas recursais e o antigo Tribunal de Alçada.

        Args:
            pesquisa: Termo de busca livre; obrigatório. Palavras soltas trazem
                as decisões com todas elas; aspas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` busca todas. ``paginas=3`` baixa
                as páginas 1 a 3.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRS) de :class:`InputCJSGTJRS`.

        Raises:
            TypeError: ``pesquisa`` ausente, ou só filtros desconhecidos.
            ValueError: Data inválida, ou início depois do fim.
            ValueError: Nome de ``classe``, ``orgao_julgador`` ou ``relator``
                fora da lista do portal, ou que vale para mais de um código;
                ou ``tipo_processo`` que só a lista distingue pelo acento e
                não vem escrito como numa das opções.
            PaginaInesperadaError: Lista do portal sem opções, lida antes da
                busca com um desses nomes ou com ``tipo_processo``.
            ValidationError: Os demais erros de validação.
            TJRSBuscaError: O portal responde com erro do Solr, como em
                ``pesquisa`` com aspas sem fechar.
            ColetaParcialError: Página que falha depois da primeira;
                ``.resultado`` traz as anteriores, e a mensagem, as que faltam.

        Avisos:
            ``UserWarning``: Intervalo de datas só com o início ou só com o fim;
            ``tipo_processo`` fora da lista do portal; ``numero_processo``
            com um CNJ que não começa em 5, que pode ser de um processo do
            Themis, guardado só com o número antigo; e filtro por data de
            publicação que alcança o período anterior a março de 2005, em que
            quase nenhuma decisão tem essa data.
            ``SemInteiroTeorDoEprocWarning``: Busca com
            ``buscar_em="inteiro_teor"`` cujo período chega a março de 2019 ou
            não tem fim: o portal não procura no texto das decisões do eproc.
            Subclasse de ``UserWarning``, em ``juscraper.courts.tjrs.exceptions``.

        Returns:
            Uma linha por decisão. ``processo`` vem no formato CNJ
                (``5051707-88.2022.8.21.0001``). Na decisão do Themis, o
                sistema anterior ao eproc, o número antigo (``70068814219``)
                vai para ``numero_themis``, e ``processo`` traz o CNJ do
                cabeçalho do texto ou, sem ele, o mesmo número.
                ``data_hora_julgamento`` é a data do julgamento com a hora de
                Brasília; quase sempre o portal só grava o dia, e ela sai
                vazia (nos exemplos conferidos, só uma monocrática do Themis,
                de 2016, tem a hora). ``relator`` é o relator do processo;
                quando o redator do acórdão é outra pessoa, o nome dela vem em
                ``nome_redator``. ``ementa`` é a ementa com a referência do
                julgado no fim; ``ementa_text``, a mesma ementa sem ela.
                ``inteiro_teor`` traz o texto da decisão, com um parágrafo por
                linha: no acórdão do eproc, o voto, a ementa com o acórdão e o
                extrato da ata, nessa ordem. ``documento_text`` é esse texto
                como o portal o manda, em Base64 de um HTML nas decisões do
                eproc e em texto puro nas do Themis, e fica pela
                compatibilidade. O texto veio em todas as 158 decisões do eproc
                vistas em 24/12/2026, de 2021 a 2026; nas de 1998, o portal não
                o traz, e ``inteiro_teor`` sai vazio. ``documento_tiff`` é um
                código do portal, preenchido nas decisões de 2005 vistas e
                ``0`` nas de 2010 em diante. ``nome_tribunal`` diz de onde vem
                a decisão: ``"Tribunal de Justiça do RS"``, ``"Turmas
                Recursais"`` ou ``"Tribunal de Alçada do RS"``; a busca traz as
                três. ``instancia`` é ``"segundo_grau"`` na primeira,
                ``"turma_recursal"`` na segunda e vazia na terceira, o tribunal
                extinto em 1998.
                ``tipo_decisao``, tirada de ``tipo_documento``, é ``"acordao"``,
                ``"monocratica"`` ou, na decisão que admite ou não o recurso,
                ``"admissibilidade"``.

        Examples: Exemplo
            >>> from datetime import date
            >>> import juscraper as jus
            >>> tjrs = jus.scraper("tjrs")
            >>> df = tjrs.cjsg(
            ...     "dano moral",
            ...     paginas=1,
            ...     data_julgamento_inicio=date(2024, 1, 1),
            ...     data_julgamento_fim="31/03/2024",
            ... )
            >>> df = tjrs.cjsg("", numero_processo="5009294-05.2019.8.21.0021")
            >>> df = tjrs.cjsg(
            ...     '"voto vencido"',
            ...     paginas=1,
            ...     buscar_em="inteiro_teor",
            ...     data_julgamento_inicio="01/03/2016",
            ...     data_julgamento_fim="31/03/2016",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
