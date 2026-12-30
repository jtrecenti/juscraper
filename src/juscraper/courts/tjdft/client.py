"""Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

from juscraper.common.contagem_previa import TotalDeResultados, com_count_only
from juscraper.common.escopo import EscopoDoCjsg
from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, ConstrutorMixin, sem_cpopg, sem_cposg

if TYPE_CHECKING:
    from juscraper.utils.pagination.retomada import Retomada

    from . import download as _download_mod
    from . import parse as _parse_mod
    from .schemas import InputCJSGTJDFT

    _BaseTJDFT = CjsgScraper[InputCJSGTJDFT]
else:
    _download_mod = modulo_sob_demanda("juscraper.courts.tjdft.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjdft.parse")
    _BaseTJDFT = CjsgScraper


def _cjsg_tabela(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_tabela(raw_pages)


class TJDFTScraper(ConstrutorMixin, _BaseTJDFT):
    """Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT)."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJDFT"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJDFT]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjdft.schemas:InputCJSGTJDFT")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Acórdãos e monocráticas, também das turmas recursais; com `data_julgamento_*`, só acórdãos",
        por_pagina="40",
        le_o_termo="Na ementa, com sinônimos; todas as palavras; aspas buscam a frase exata",
        monocraticas=True,
        monocraticas_com_julgamento=False,
        procura="ementa",
    )
    _cjsg_parse = staticmethod(_cjsg_tabela)

    BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=10, expect_json=True),
    }

    def _baixar_cjsg(self, inp: InputCJSGTJDFT, retomada: Retomada | None) -> list:
        return self._com_pedidos(_download_mod.cjsg_download, inp, base_url=self.BASE_URL)(retomada)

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
        """Busca acórdãos e decisões monocráticas no TJDFT; com ``data_julgamento_*``, só acórdãos.

        Args:
            pesquisa: Termo de busca livre. Palavras soltas trazem as decisões
                com todas elas; aspas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJDFT) de :class:`InputCJSGTJDFT`.

        Cada intervalo de data vai à API só com as duas pontas: a que falta é
        preenchida, o fim com a data atual e o início com 01/01/1990. A API
        compara a data em UTC do instante que guarda, e as colunas de data saem
        no horário de Brasília: a publicação das 21:00 às 23:59 de Brasília entra
        na janela do dia seguinte e sai com o dia em que foi publicada.

        ``data_julgamento_*`` traz só acórdãos: a API não preenche a data de
        julgamento das decisões monocráticas, e o filtro as deixa de fora. Para
        ter os dois tipos num período, use só ``data_publicacao_*``.

        Raises:
            TypeError: ``pesquisa`` ausente, ou filtro desconhecido.
            ValueError: Data inválida, ou início posterior ao fim.
            ValidationError: Filtro inválido, como ``tamanho_pagina`` acima de 40.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            PaginaInesperadaError: Primeira página sem ``hits.value``, ou página
                dentro do total sem ``registros``, vazia ou com os de outra.

        Avisos:
            ``MonocraticasSemDataDeJulgamentoWarning``: Busca com
            ``data_julgamento_*``, que deixa de fora as monocráticas (subclasse
            de ``UserWarning``, em ``juscraper.courts.tjdft.exceptions``).
            ``UserWarning``: Intervalo de datas com uma ponta só.

        Returns:
            Uma linha por acórdão ou decisão monocrática; as chaves da API sem
                nome canônico (``decisao``, ``codigoClasseCnj``,
                ``turmaRecursal``...) saem com o nome da API, e os códigos
                (``codigoClasseCnj``...) em ``Int64``, mesmo quando a API os manda
                em texto. As datas são as do
                instante da API no horário de Brasília (``2026-10-28T03:00:00.000Z``
                vira 28/10/2026, e ``2026-11-14T00:56:36.000Z``, 13/11/2026 21:56:36
                em ``data_hora_publicacao``); nas monocráticas (``base == "decisoes"``),
                ``data_julgamento`` fica vazia. ``inteiro_teor`` traz o texto inteiro
                do acórdão, um parágrafo por linha, ou da monocrática, numa linha só,
                como a API a manda, até a assinatura; fica vazio no acórdão que a API
                marca com ``possuiInteiroTeor=False``.
                No acórdão, ``ementa`` é a ementa, e ``decisao``, só a linha do
                resultado ("NEGAR PROVIMENTO. UNÂNIME."); na monocrática, ``ementa``
                repete o texto inteiro, numa linha só. ``instancia``, do nome do
                órgão, diz de quem é a decisão: ``"segundo_grau"`` ou
                ``"turma_recursal"``. O ``turmaRecursal`` da API falta nas
                monocráticas e vem falso nas Turmas Recursais Reunidas.
                ``tipo_decisao`` é ``"acordao"``, ``"monocratica"`` ou, nas
                decisões da Presidência, ``"decisao_presidencia"``, pela base da
                API.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjdft = jus.scraper("tjdft")
            >>> df = tjdft.cjsg(
            ...     "lucros cessantes",
            ...     paginas=1,
            ...     data_publicacao_inicio="01/01/2024",
            ...     data_publicacao_fim="31/03/2024",
            ... )
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
