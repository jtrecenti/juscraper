"""Busca de jurisprudência dos tribunais com download por páginas e retomada."""

from collections.abc import Callable
from typing import Any, ClassVar, Generic, NoReturn, TypeVar

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper
from juscraper.schemas import SearchBase
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.pagination.retomada import Retomada
from juscraper.utils.params import apply_input_pipeline_search

_Entrada = TypeVar("_Entrada", bound=SearchBase)


def sem_cpopg(self: HTTPScraper, id_cnj: str | list[str]) -> NoReturn:
    """Consulta processual de primeiro grau não implementada.

    Raises:
        NotImplementedError: Sempre, pois este raspador não oferece a consulta.
    """
    raise NotImplementedError(f"Consulta de processos de 1º grau não implementada para {self.tribunal_name}.")


def sem_cposg(self: HTTPScraper, id_cnj: str | list[str]) -> NoReturn:
    """Consulta processual de segundo grau não implementada.

    Raises:
        NotImplementedError: Sempre, pois este raspador não oferece a consulta.
    """
    raise NotImplementedError(f"Consulta de processos de 2º grau não implementada para {self.tribunal_name}.")


class CjsgDownloadScraper(HTTPScraper, Generic[_Entrada]):
    """Valida os filtros e abre a retomada antes de chamar o download do tribunal.

    Declare o schema em ``INPUT_CJSG`` e a função de download em ``_cjsg_download``
    com ``staticmethod``. Se o portal exige outra assinatura, implemente ``_baixar_cjsg``.
    """

    INPUT_CJSG: type[_Entrada]
    _cjsg_download: Callable[..., list]
    _padrao_se_none: ClassVar[tuple[str, ...]] = ()

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa os resultados brutos da pesquisa de jurisprudência.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas a baixar. Com ``None``, baixa todas.
            **kwargs: Filtros do tribunal, descritos em :meth:`cjsg`.

        Raises:
            TypeError: Quando os únicos erros são nomes de filtros desconhecidos.
            ValidationError: Para os demais erros do schema.

        Returns:
            Lista de respostas do portal ou, com ``retomada``, o caminho da
                pasta da coleta. :meth:`cjsg_parse` aceita os dois formatos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> paginas = tjba.cjsg_download("dano moral", paginas=1)
        """
        for nome in self._padrao_se_none:
            if kwargs.get(nome) is None:
                kwargs.pop(nome, None)
        inp = apply_input_pipeline_search(
            self.INPUT_CJSG,
            f"{type(self).__name__}.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
        )
        return baixar_com_retomada(
            inp, tribunal=self.tribunal_name, metodo="cjsg", baixar=lambda retomada: self._baixar_cjsg(inp, retomada)
        )

    def _baixar_cjsg(self, inp: _Entrada, retomada: Retomada | None) -> list:
        return self._cjsg_download(
            inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
        )


class CjsgScraper(CjsgDownloadScraper[_Entrada]):
    """Busca cujo parser recebe apenas a lista de resultados."""

    _cjsg_parse: Callable[[list], pd.DataFrame]

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os resultados de :meth:`cjsg_download` em tabela.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download` ou
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, com as colunas descritas em :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, self._cjsg_parse, tribunal=self.tribunal_name, metodo="cjsg")


class CjsgComDiretorioScraper(CjsgScraper[_Entrada]):
    """Raspadores de jurisprudência que recebem nível de log e pasta no construtor."""

    TRIBUNAL_NAME: ClassVar[str]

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
            self.TRIBUNAL_NAME,
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )
