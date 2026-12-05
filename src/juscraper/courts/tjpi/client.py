"""Scraper for the Tribunal de Justica do Piaui (TJPI)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, abrir_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPI


class TJPIScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Piauí (TJPI).

    Usa a busca do JusPI em ``jurisprudencia.tjpi.jus.br``. Os resultados vêm
    em HTML montado no servidor, lido com o BeautifulSoup.
    """

    BASE_URL = "https://jurisprudencia.tjpi.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
    }

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
                como ``politica``; nome desconhecido levanta ``TypeError``.
        """
        super().__init__(
            "TJPI",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJPI.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJPI.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPI.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJPI.")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo: str | None = None,
        relator: str | None = None,
        classe: str | None = None,
        orgao: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPI.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            tipo: Tipo de decisão. Opções: ``"Acordao"``,
                ``"Decisao Terminativa"``, ``"Sumula"``.
            relator: Nome do relator (deve bater com o valor do dropdown).
            classe: Classe processual (deve bater com o valor do dropdown).
            orgao: Órgão julgador (deve bater com o valor do dropdown).
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJPI`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Mapeado para ``data_min``/``data_max`` no
                  GET (refs #94).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (inclusive
                ``data_publicacao_*``, que o backend não expõe).
            ValidationError: Quando um filtro tem formato inválido, ou
                ``pesquisa`` está vazia: sem termo, o portal devolve só a
                moldura da página, também com os filtros.
            ValueError: Quando a menor página pedida (a 1, com
                ``paginas=None``) não permite fixar o total de páginas; os casos estão em
                :func:`juscraper.utils.pagination.resolve_total_pages`. O
                scraper levanta em vez de estimar.

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpi = jus.scraper("tjpi")
            >>> df = tjpi.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPI` — schema pydantic é a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo=tipo,
            relator=relator,
            classe=classe,
            orgao=orgao,
            **kwargs,
        ))

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo: str | None = None,
        relator: str | None = None,
        classe: str | None = None,
        orgao: str | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML brutas do TJPI.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista do HTML bruto, uma string por página; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.

        Raises:
            ValueError: Quando a menor página pedida (a 1, com ``paginas=None``)
                não permite fixar o total de páginas; ver :meth:`cjsg`.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJPI,
            "TJPIScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            tipo=tipo,
            relator=relator,
            classe=classe,
            orgao=orgao,
        )
        with abrir_retomada(inp, tribunal="TJPI", metodo="cjsg") as retomada:
            brutos = cjsg_download_manager(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
            )
        return brutos if retomada is None else retomada.caminho

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte as páginas HTML baixadas em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager)
