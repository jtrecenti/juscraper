"""Busca de jurisprudência dos tribunais com download por páginas e retomada."""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any, ClassVar, Generic, NoReturn, TypeVar

from juscraper.common.lacunas import LacunaDaBusca, avisar_lacunas
from juscraper.common.sob_demanda import modulo_sob_demanda, np, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.http import HTTPScraper
from juscraper.utils.pagination._chamada import PastaDeRetomada

if TYPE_CHECKING:
    from juscraper.common import opcoes as _opcoes
    from juscraper.common.opcoes import CatalogosLidos
    from juscraper.schemas import SearchBase
    from juscraper.utils import pagination as _pagination
    from juscraper.utils import params as _params
    from juscraper.utils.pagination.retomada import OpcoesDaPasta, Retomada
else:
    _opcoes = modulo_sob_demanda("juscraper.common.opcoes")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")

    def __getattr__(nome: str) -> object:
        """Mantém ``baixar_com_retomada`` e ``tabela_da_retomada`` acessíveis sem carregar ``pagination``."""
        if nome in {"baixar_com_retomada", "tabela_da_retomada"}:
            valor = getattr(_pagination, nome)
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

_Entrada = TypeVar("_Entrada", bound="SearchBase")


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


class ConstrutorMixin(HTTPScraper):
    """Construtor do raspador que só acrescenta a sigla, declarada em ``TRIBUNAL_NAME``."""

    TRIBUNAL_NAME: str

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira e entre uma busca e a seguinte. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador, os de
                ``perfis_http`` (ver :class:`~juscraper.core.http.RequestPolicy`),
                por exemplo ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__(self.TRIBUNAL_NAME, sleep_time=sleep_time, politica=politica)


class ConstrutorComPastaMixin(PastaDeDownloadMixin, HTTPScraper):
    """O construtor de :class:`ConstrutorMixin`, com a pasta dos inteiros teores."""

    TRIBUNAL_NAME: str

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira, entre uma busca e a seguinte e entre dois inteiros
                teores. Default 1.
            download_path: Pasta de ``baixar_acordaos``. ``None`` usa um
                diretório temporário.
            politica: Ajustes por campo dos perfis HTTP do raspador, os de
                ``perfis_http`` (ver :class:`~juscraper.core.http.RequestPolicy`),
                por exemplo ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__(self.TRIBUNAL_NAME, sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)


def com_tipo_da_decisao(tabela: pd.DataFrame, tipos: Mapping[str, str | None]) -> pd.DataFrame:
    """A tabela com o tipo comum também nas páginas que a pasta de ``retomada`` da 0.7.0 guardou com o rótulo do portal.

    O rótulo delas passa para ``tipo_decisao_portal``, a coluna que as páginas novas já trazem.

    Args:
        tabela: A tabela do ``cjsg``.
        tipos: O valor de ``tipo_decisao`` para cada rótulo do portal; ``None`` quando a página guardada não basta
            para dizê-lo.
    """
    if not tipos or "tipo_decisao" not in tabela.columns:
        return tabela
    atual = tabela["tipo_decisao"]
    antigas = atual.isin(list(tipos))
    if not antigas.any():
        return tabela
    novos = [tipos.get(valor, valor) for valor in atual]
    rotulos = atual.where(antigas, tabela.get("tipo_decisao_portal"))
    return tabela.assign(
        tipo_decisao=pd.Series(novos, index=tabela.index, dtype=object), tipo_decisao_portal=rotulos.astype(object)
    )


class CjsgDownloadScraper(HTTPScraper, Generic[_Entrada]):
    """Valida os filtros e abre a retomada antes de chamar o download do tribunal.

    Declare o schema em ``INPUT_CJSG`` e a função de download em ``_cjsg_download``
    com ``staticmethod``. Se o portal exige outra assinatura, implemente ``_baixar_cjsg``.
    O tamanho fixo da página, que o schema não tem, vai em ``_opcoes_da_pasta``: se ele
    mudar, a pasta de ``retomada`` antiga é recusada.
    ``_tipos_da_pasta_antiga`` diz o ``tipo_decisao`` de cada rótulo que a pasta da 0.7.0 guardou na coluna
    (:func:`com_tipo_da_decisao`).
    ``LACUNAS_CJSG`` diz os períodos em que a busca do portal tem poucas decisões: a que alcança um deles avisa.
    """

    INPUT_CJSG: type[_Entrada]
    LACUNAS_CJSG: ClassVar[tuple[LacunaDaBusca, ...]] = ()
    _opcoes_da_pasta: ClassVar[OpcoesDaPasta | None] = None
    _tipos_da_pasta_antiga: ClassVar[Mapping[str, str | None]] = {}
    _cjsg_download: Callable[..., list]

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
            ColetaParcialError: Falha depois de outra página baixada, com o que
                foi baixado em ``resultado``.

        Returns:
            Lista de respostas do portal ou, com ``retomada``, o caminho da
                pasta da coleta. :meth:`cjsg_parse` aceita os dois formatos.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> paginas = tjba.cjsg_download("dano moral", paginas=1)
        """
        inp = _params.apply_input_pipeline_search(
            self.INPUT_CJSG,
            f"{type(self).__name__}.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
        )
        avisar_lacunas(self.tribunal_name, self.LACUNAS_CJSG, inp)
        baixar_com_retomada = globals().get("baixar_com_retomada") or _pagination.baixar_com_retomada
        try:
            return baixar_com_retomada(
                inp,
                tribunal=self.tribunal_name,
                metodo="cjsg",
                baixar=lambda retomada: self._baixar_cjsg(inp, retomada),
                opcoes=self._opcoes_da_pasta,
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(self._com_tipo_da_decisao)
            raise

    def _com_tipo_da_decisao(self, tabela: pd.DataFrame) -> pd.DataFrame:
        return com_tipo_da_decisao(tabela, self._tipos_da_pasta_antiga)

    def _com_pedidos(
        self, baixar: Callable[..., list], *args: Any, **kwargs: Any
    ) -> Callable[[Retomada | None], list]:
        """``baixar`` com ``args``, ``kwargs``, o pedido HTTP e a pausa do raspador; falta só a ``retomada``.

        A função HTTP já espera o ``sleep_time`` em cada pedido, pelo intervalo da instância: a busca de uma página é
        um pedido só, e o intervalo do laço das páginas, novo a cada chamada, não a separa da busca anterior.
        """
        com_pausa = self.intervalo_entre_pedidos.em_cada(self.sleep_time, self._request_with_retry)
        pedidos: dict[str, Any] = {"request_fn": com_pausa, "sleep_time": self.sleep_time, **kwargs}
        return lambda retomada: baixar(*args, retomada=retomada, **pedidos)

    def _baixar_cjsg(self, inp: _Entrada, retomada: Retomada | None) -> list:
        return self._com_pedidos(self._cjsg_download, inp)(retomada)


class CjsgComCatalogos(CjsgDownloadScraper[_Entrada]):
    """Busca que confere filtros nas listas de opções do portal, guardadas nesta instância (``CatalogosLidos``).

    As listas só chegam ao download por :meth:`_com_catalogos`. O pedido da lista sai de dentro do pedido da página,
    que o laço das páginas conta como um só: a pausa entre os dois é a da função HTTP de :meth:`_com_pedidos`.
    """

    @functools.cached_property
    def _catalogos(self) -> CatalogosLidos:
        return _opcoes.CatalogosLidos()

    def _com_catalogos(
        self, baixar: Callable[..., list], *args: Any, **kwargs: Any
    ) -> Callable[[Retomada | None], list]:
        """Como :meth:`_com_pedidos`, com as listas já lidas."""
        return self._com_pedidos(baixar, *args, catalogos=self._catalogos, **kwargs)

    def _baixar_cjsg(self, inp: _Entrada, retomada: Retomada | None) -> list:
        return self._com_catalogos(self._cjsg_download, inp)(retomada)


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
        tabela_da_retomada = globals().get("tabela_da_retomada") or _pagination.tabela_da_retomada
        return self._com_tipo_da_decisao(
            tabela_da_retomada(resultados_brutos, self._cjsg_parse, tribunal=self.tribunal_name, metodo="cjsg")
        )
