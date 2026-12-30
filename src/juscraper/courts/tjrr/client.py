"""Raspador do Tribunal de Justiça de Roraima (TJRR)."""

from __future__ import annotations

from collections.abc import Mapping
from importlib import import_module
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
    from .schemas import InputCJSGTJRR

    _BaseTJRR = CjsgScraper[InputCJSGTJRR]
else:
    _download_mod = modulo_sob_demanda("juscraper.courts.tjrr.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts.tjrr.parse")
    _BaseTJRR = CjsgScraper


def _cjsg_download_tjrr(*args: Any, **kwargs: Any) -> list:
    return _download_mod.cjsg_download_manager(*args, **kwargs)


def _cjsg_parse_tjrr(raw_pages: list) -> pd.DataFrame:
    return _parse_mod.cjsg_parse_manager(raw_pages)


class TJRRScraper(ConstrutorMixin, _BaseTJRR):
    """Raspador do Tribunal de Justiça de Roraima (TJRR).

    Usa a busca de jurisprudência em JSF/PrimeFaces de ``jurisprudencia.tjrr.jus.br``.
    Os perfis de ``politica`` são ``"formulario"`` e ``"cjsg"``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRR"
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGTJRR]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts.tjrr.schemas:InputCJSGTJRR")
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Acórdãos e monocráticas, também da Turma Recursal",
        por_pagina="até 20",
        le_o_termo="Na ementa; todas as palavras; aspas buscam a frase exata",
        monocraticas=True,
        procura="ementa",
    )
    _cjsg_download = staticmethod(_cjsg_download_tjrr)
    _cjsg_parse = staticmethod(_cjsg_parse_tjrr)

    BASE_URL = "https://jurisprudencia.tjrr.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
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
        """Busca acórdãos e decisões monocráticas do 2º grau e da Turma Recursal no TJRR.

        Args:
            pesquisa: Termo de busca livre, procurado na ementa. Palavras
                soltas trazem as decisões com todas elas; aspas buscam a frase
                exata.
            paginas: Páginas 1-based; ``None`` baixa todas. Acórdãos e
                monocráticas têm paginação própria no portal: a página ``n``
                traz a página ``n`` de cada tabela (até 10 + 10 linhas), e
                ``None`` vai até o fim da mais longa.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRR) de :class:`InputCJSGTJRR`.

        ``relator``, ``classe`` e ``orgao_julgador`` seguem a regra dos
        [filtros pelo nome da opção](../api-conventions.md#filtros-pelo-nome-da-opcao),
        nas opções do formulário; ``orgao_julgador`` aceita também o código. O
        portal tem um intervalo de datas só.

        Com ``diretorio``, o PDF do inteiro teor de cada decisão monocrática
        é baixado durante a busca para ``<diretorio>/inteiro_teor/``. O
        portal só dá o PDF na sessão da busca, para a linha que está na
        página corrente da tabela, e o link expira em menos de uma hora; por
        isso não há um ``baixar_acordaos(df)`` para depois. Custa dois pedidos
        por monocrática. O PDF cujo nome não traz o número do processo da
        linha é recusado. Com ``retomada``, a página gravada com um PDF que
        sumiu da pasta ou que falhou é baixada de novo.

        Raises:
            TypeError: Filtro desconhecido.
            ValueError: ``relator``, ``classe`` ou ``orgao_julgador`` fora do
                formulário, ou ``classe`` que casa com mais de uma opção.
            PaginaInesperadaError: O servidor não confirma os relatores, a busca
                não volta a página de resultados, ou, além da página 1, a tabela
                ou o paginador faltam, a sessão JSF expirou ou a página vem
                vazia ou repetida.
            ValidationError: Filtro inválido, ``data_julgamento_*`` e
                ``data_publicacao_*`` juntas, ou data anterior a 01/01/2006, que
                o portal recusa. Só com a data final, a inicial vai como
                01/01/2006.

        Returns:
            Acórdãos e monocráticas juntos; ``tipo_decisao`` diz de que tabela
                veio a linha (``"acordao"`` ou ``"monocratica"``). O texto
                inteiro do acórdão, até a assinatura do relator, vem em
                ``inteiro_teor``, sem pedido a mais, com as quebras de linha
                que o portal marca: de 2015 a 2025, uma por linha do texto;
                em parte dos de 2026, nenhuma. Ficam sem ``inteiro_teor``
                as monocráticas, cujo texto o portal só serve em PDF, e os
                processos em segredo de justiça, que vêm sem o texto. Com
                ``diretorio``, saem também ``caminho_inteiro_teor``, o PDF
                da monocrática (``None`` nos acórdãos, no segredo de justiça
                e na falha), e ``motivo_falha``; a falha não interrompe a
                busca e sai num ``UserWarning`` ao fim. ``instancia``, do nome
                do órgão, diz de quem é a decisão: ``"segundo_grau"`` ou
                ``"turma_recursal"``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrr = jus.scraper("tjrr")
            >>> df = tjrr.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def _baixar_cjsg(self, inp: InputCJSGTJRR, retomada: Retomada | None) -> list:
        self._descartar_sessao_jsf()
        return super()._baixar_cjsg(inp, retomada)

    def _descartar_sessao_jsf(self) -> None:
        """Descarta o ``JSESSIONID`` para que a busca comece numa sessão JSF nova.

        O portal guarda a última busca na sessão: com o ``JSESSIONID`` dela, o
        GET inicial devolve os resultados no lugar do formulário, e o POST da
        busca nova traz, em silêncio, os resultados da anterior.
        """
        import_module("requests.cookies").remove_cookie_by_name(self.session.cookies, "JSESSIONID")
