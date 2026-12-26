"""Raspador do Tribunal de Justiça de Roraima (TJRR)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

from requests.cookies import remove_cookie_by_name

from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import Retomada

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRR


class TJRRScraper(CjsgScraper[InputCJSGTJRR]):
    """Raspador do Tribunal de Justiça de Roraima (TJRR).

    Usa a busca de jurisprudência em JSF/PrimeFaces de ``jurisprudencia.tjrr.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJRR
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjrr.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes dos perfis HTTP ``formulario`` e ``cjsg``.
        """
        super().__init__("TJRR", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca acórdãos e decisões monocráticas no TJRR.

        Args:
            pesquisa: Termo de busca livre, procurado na ementa.
            paginas: Páginas 1-based; ``None`` baixa todas. Acórdãos e
                monocráticas têm paginação própria no portal: a página ``n``
                traz a página ``n`` de cada tabela (até 10 + 10 linhas), e
                ``None`` vai até o fim da mais longa.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRR) de :class:`InputCJSGTJRR`.

        ``relator`` e ``classe`` seguem a regra dos [filtros pelo nome da
        opção](../api-conventions.md#filtros-pelo-nome-da-opcao), nas opções
        do formulário; o portal tem um intervalo de datas só.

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
            ValueError: ``relator`` ou ``classe`` fora do formulário, ou ``classe``
                que casa com mais de uma opção.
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
                busca e sai num ``UserWarning`` ao fim.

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
        remove_cookie_by_name(self.session.cookies, "JSESSIONID")
