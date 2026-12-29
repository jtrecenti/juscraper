"""Raspador do que o próprio CNJ publica sobre o Judiciário: a base do Justiça em Números."""
from __future__ import annotations

import contextlib
from collections.abc import Mapping
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, pd

from ...common.caminhos import pasta_de_cache
from ...core.http import HTTPScraper, RequestPolicy

if TYPE_CHECKING:
    from ...core import download as _download
    from ...utils import params as _params
    from . import justica_em_numeros as _jn
    from .schemas import InputListarIndicadoresCNJ, InputListarJusticaEmNumerosCNJ
else:
    _download = modulo_sob_demanda("juscraper.core.download")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _jn = modulo_sob_demanda("juscraper.aggregators.cnj.justica_em_numeros")


class CNJScraper(HTTPScraper):
    """Raspador do que o próprio CNJ publica sobre o Judiciário."""

    if TYPE_CHECKING:
        INPUT_LISTAR_JUSTICA_EM_NUMEROS: type[InputListarJusticaEmNumerosCNJ]
        INPUT_LISTAR_INDICADORES: type[InputListarIndicadoresCNJ]
    else:
        INPUT_LISTAR_JUSTICA_EM_NUMEROS = atributo_sob_demanda(
            "juscraper.aggregators.cnj.schemas:InputListarJusticaEmNumerosCNJ"
        )
        INPUT_LISTAR_INDICADORES = atributo_sob_demanda("juscraper.aggregators.cnj.schemas:InputListarIndicadoresCNJ")

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=60.0),
        # O ZIP de 4,2 MB veio em menos de 1 s (28/12/2026).
        "documento": RequestPolicy(timeout=120.0),
    }

    def __init__(
        self,
        *,
        cache_path: str | Path | None = None,
        sleep_time: float = 1.0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            cache_path: Pasta da cópia da base do Justiça em Números. Default
                ``~/.cache/juscraper/cnj`` (ou em ``$XDG_CACHE_HOME``).
            sleep_time: Pausa, em segundos, entre dois pedidos. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"documento": {"timeout": 300}}``.
        """
        super().__init__("CNJ", sleep_time=sleep_time, politica=politica)
        self.cache_path = Path(cache_path).expanduser() if cache_path is not None else pasta_de_cache("cnj")

    def listar_justica_em_numeros(
        self,
        *,
        ano: int | list[int] | range | None = None,
        ramo: str | list[str] | None = None,
        tribunal: str | list[str] | None = None,
        indicadores: str | list[str] | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista a base do Justiça em Números, com uma linha por tribunal e ano, desde 2009.

        É o arquivo "Base de dados para download" de
        https://www.cnj.jus.br/pesquisas-judiciarias/justica-em-numeros/, com casos
        novos, pendentes, magistrados, servidores, despesas e mais de mil outros
        indicadores. A primeira chamada baixa o arquivo (4 MB) para ``cache_path``;
        as de outra sessão só leem a página, num pedido, e o baixam de novo quando
        ela liga para outro. O CNJ revê a base, também nos anos passados: cite a
        ``data_versao`` e o ``arquivo_versao`` do resultado.

        Args:
            ano: Um ano, uma lista ou um ``range``. ``None`` traz todos.
            ramo: Ramo da Justiça, como ``"Estadual"`` ou ``["Federal", "Trabalho"]``.
            tribunal: Sigla do tribunal, como ``"TJSP"``, ou uma lista.
            indicadores: Siglas dos indicadores, como ``["ch", "mag"]``; a lista delas, com a
                descrição, está em :meth:`listar_indicadores`. ``None`` traz todos.
            **kwargs: ``totais`` e ``atualizar``, dos
                [Filtros](../filtros.md#InputListarJusticaEmNumerosCNJ) de
                :class:`InputListarJusticaEmNumerosCNJ`.

        Returns:
            As colunas ``ano``, ``ramo``, ``tribunal`` e ``nome_tribunal``, uma por
                indicador, com o nome da sigla, e as da versão. O ``nd`` (não
                disponível) e o ``n/a`` do CNJ saem vazios, e não zero. As linhas
                em que o CNJ soma o ramo inteiro ficam de fora, para a soma da
                coluna não contar tudo duas vezes; ``totais=True`` as traz.

        Raises:
            TypeError: Parâmetro desconhecido.
            ValidationError: Parâmetro de tipo errado.
            ValueError: Ano, ramo, tribunal ou indicador que não está na base.
            BaseForaDoCacheError: Com ``atualizar=False``, a base não está no computador.
            PaginaInesperadaError: A página do CNJ não tem o link da base, ou o arquivo não é o esperado.
            ErroDeGravacaoError: Falha ao gravar a cópia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> cnj = jus.scraper("cnj")
            >>> df = cnj.listar_justica_em_numeros(ano=range(2020, 2026), ramo="Estadual", indicadores=["ch", "mag"])
        """
        inp = _params.validar_entrada(
            self.INPUT_LISTAR_JUSTICA_EM_NUMEROS,
            "CNJScraper.listar_justica_em_numeros()",
            {"ano": ano, "ramo": ramo, "tribunal": tribunal, "indicadores": indicadores, **kwargs},
        )
        return _jn.ler_base(self._arquivo_da_base(atualizar=inp.atualizar), inp)

    def listar_indicadores(self, *, atualizar: bool = True) -> pd.DataFrame:
        """Lista os indicadores do Justiça em Números: a sigla e a descrição de cada coluna da base.

        Vem no mesmo arquivo da base, e não custa outro download.

        Args:
            atualizar: ``False`` lê a cópia que já está em ``cache_path``, sem nenhum pedido.

        Returns:
            Uma linha por indicador, com ``indicador``, ``descricao`` e as colunas da versão.

        Raises:
            ValidationError: Parâmetro de tipo errado.
            BaseForaDoCacheError: Com ``atualizar=False``, a base não está no computador.
            PaginaInesperadaError: Como em :meth:`listar_justica_em_numeros`.
            ErroDeGravacaoError: Falha ao gravar a cópia.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> indicadores = jus.scraper("cnj").listar_indicadores()
            >>> indicadores[indicadores["descricao"].str.contains("Magistrados")]
        """
        inp = _params.validar_entrada(
            self.INPUT_LISTAR_INDICADORES, "CNJScraper.listar_indicadores()", {"atualizar": atualizar}
        )
        return _jn.ler_indicadores(self._arquivo_da_base(atualizar=inp.atualizar))

    @cached_property
    def _url_da_base(self) -> str:
        """O ZIP que a página do CNJ liga, lida uma vez por raspador."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            pagina = self._request_with_retry("GET", _jn.PAGINA_URL, perfil="listagem")
        return _jn.ler_link(pagina.content)

    def _baixar_zip(self) -> bytes:
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            conteudo = self._request_with_retry("GET", self._url_da_base, perfil="documento").content
        _jn.conferir_zip(conteudo, self._url_da_base)
        return conteudo

    def _arquivo_da_base(self, *, atualizar: bool) -> Path:
        """O ZIP da base na pasta local: o que a página liga agora ou, sem ``atualizar``, o último usado."""
        pasta = self.cache_path / "justica_em_numeros"
        if not atualizar:
            return _jn.ultima_baixada(pasta)
        arquivo = pasta / _jn.nome_do_arquivo(self._url_da_base)
        _download.baixar_arquivo(arquivo, self._baixar_zip)
        with contextlib.suppress(OSError):  # a pasta só de leitura
            arquivo.touch()  # ``atualizar=False`` lê o mais recente, mesmo que o CNJ volte a uma versão anterior
        return arquivo
