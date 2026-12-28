"""Raspador do que o próprio CNJ publica: a base do Justiça em Números e os atos normativos."""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterable, Mapping
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd

from ...common.caminhos import pasta_de_cache
from ...core.http import HTTPScraper, RequestPolicy

if TYPE_CHECKING:
    import requests

    from ...common import opcoes as _opcoes
    from ...core import download as _download
    from ...core import failures as _failures
    from ...utils import consulta_em_lote as _consulta_em_lote
    from ...utils import lote as _lote
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils.lote import LinhasDoItem
    from ...utils.pagination import _chamada
    from . import atos_download as _atos_download
    from . import atos_parse as _atos_parse
    from . import justica_em_numeros as _jn
    from .schemas import (
        InputDetalharAtosCNJ,
        InputListarAtosCNJ,
        InputListarIndicadoresCNJ,
        InputListarJusticaEmNumerosCNJ,
    )
else:
    _opcoes = modulo_sob_demanda("juscraper.common.opcoes")
    _download = modulo_sob_demanda("juscraper.core.download")
    _failures = modulo_sob_demanda("juscraper.core.failures")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _lote = modulo_sob_demanda("juscraper.utils.lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _chamada = modulo_sob_demanda("juscraper.utils.pagination._chamada")
    _atos_download = modulo_sob_demanda("juscraper.aggregators.cnj.atos_download")
    _atos_parse = modulo_sob_demanda("juscraper.aggregators.cnj.atos_parse")
    _jn = modulo_sob_demanda("juscraper.aggregators.cnj.justica_em_numeros")

logger = logging.getLogger("juscraper.cnj")


def _ato_sem_dados(id_ato: str | None, motivo: str | None) -> LinhasDoItem:
    return _lote.LinhasDoItem([{"id_ato": id_ato or None, _failures.COLUNA_MOTIVO_FALHA: motivo}], motivo)


class CNJScraper(HTTPScraper):
    """Raspador do que o próprio CNJ publica: a base do Justiça em Números e os atos normativos."""

    if TYPE_CHECKING:
        INPUT_LISTAR_JUSTICA_EM_NUMEROS: type[InputListarJusticaEmNumerosCNJ]
        INPUT_LISTAR_INDICADORES: type[InputListarIndicadoresCNJ]
        INPUT_LISTAR_ATOS: type[InputListarAtosCNJ]
        INPUT_DETALHAR_ATOS: type[InputDetalharAtosCNJ]
    else:
        INPUT_LISTAR_JUSTICA_EM_NUMEROS = atributo_sob_demanda(
            "juscraper.aggregators.cnj.schemas:InputListarJusticaEmNumerosCNJ"
        )
        INPUT_LISTAR_INDICADORES = atributo_sob_demanda("juscraper.aggregators.cnj.schemas:InputListarIndicadoresCNJ")
        INPUT_LISTAR_ATOS = atributo_sob_demanda("juscraper.aggregators.cnj.schemas:InputListarAtosCNJ")
        INPUT_DETALHAR_ATOS = atributo_sob_demanda("juscraper.aggregators.cnj.schemas:InputDetalharAtosCNJ")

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

    def _pedir(self, metodo: str, url: str, **kwargs: Any) -> requests.Response:
        """O pedido, com a pausa desde o anterior deste raspador."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(metodo, url, **kwargs)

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
        return _jn.ler_link(self._pedir("GET", _jn.PAGINA_URL, perfil="listagem").content)

    def _baixar_zip(self) -> bytes:
        conteudo = self._pedir("GET", self._url_da_base, perfil="documento").content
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

    @cached_property
    def _catalogos(self) -> _opcoes.CatalogosLidos:
        return _opcoes.CatalogosLidos()

    def listar_atos(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista os atos normativos do CNJ: resoluções, recomendações, portarias, provimentos e outros.

        É a busca de https://atos.cnj.jus.br/atos, com 10 atos por pedido, tamanho
        que o portal não deixa mudar. A primeira busca com ``tipo``, ``situacao``,
        ``origem`` ou ``tema`` custa um pedido a mais, o da lista de opções.
        Sem filtro nenhum, vem a base inteira, em cerca de 680 pedidos.

        Args:
            pesquisa: Frase exata, na ementa e no texto do ato, sem diferença de
                caixa e acento. A ordem das palavras conta: ``"audiência de custódia"``.
            paginas: Páginas 1-based; ``None`` traz todas.
            **kwargs: [Filtros](../filtros.md#InputListarAtosCNJ) de :class:`InputListarAtosCNJ`.

        Returns:
            Uma linha por ato, do ano mais recente para o mais antigo, com ``id_ato``, que
                vai para :meth:`detalhar_atos`, ``tipo``, ``numero``, ``data``,
                ``origem``, ``situacao``, ``ementa`` e ``url``. O texto do ato
                custa um pedido por ato, em :meth:`detalhar_atos`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: ``tipo``, ``situacao``, ``origem`` ou ``tema`` fora da lista
                do portal, com os mais parecidos, antes da busca.
            PaginaInesperadaError: Resposta que não é a lista de atos, ou página
                vazia ou repetida dentro do total.
            ColetaParcialError: Falha depois de outra página lida;
                ``.resultado`` traz o que veio.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> cnj = jus.scraper("cnj")
            >>> df = cnj.listar_atos("audiência de custódia", tipo=["Resolução", "Recomendação"])
        """
        inp = _params.validar_entrada(
            self.INPUT_LISTAR_ATOS,
            "CNJScraper.listar_atos()",
            {"pesquisa": pesquisa or "", "paginas": _params.normalize_paginas(paginas), **kwargs},
        )
        baixar_com_retomada = _pagination.baixar_com_retomada
        brutos = baixar_com_retomada(
            inp,
            tribunal="CNJ",
            metodo="listar_atos",
            baixar=lambda retomada: _atos_download.baixar_atos(
                inp,
                request_fn=self._pedir,
                sleep_time=self.sleep_time,
                catalogos=self._catalogos,
                retomada=retomada,
            ),
        )
        return _pagination.tabela_da_retomada(
            brutos, _atos_parse.tabela_de_atos, tribunal="CNJ", metodo="listar_atos"
        )

    def _detalhar_ato(self, id_ato: str) -> LinhasDoItem:
        """A linha de um ato, com o motivo se a página dele falhar."""
        with _failures.capturar_falha_do_item() as falha:
            pagina = self._pedir("GET", _atos_parse.url_do_ato(id_ato), perfil="listagem")
            return _lote.LinhasDoItem([_atos_parse.ler_ato(pagina.text, id_ato)], None)
        logger.warning("CNJ: erro ao ler o ato %s: %s", id_ato, falha.exc)
        ausente = _failures.e_status(falha.exc, 404)
        return _ato_sem_dados(id_ato, _failures.MOTIVO_NAO_ENCONTRADO if ausente else falha.motivo)

    def detalhar_atos(
        self, id_ato: str | Iterable[str | int | None], *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Traz o texto e a ficha de cada ato normativo, num pedido por ato.

        Args:
            id_ato: Um id ou uma coleção deles, como a coluna ``id_ato`` de
                :meth:`listar_atos`.
            retomada: Pasta da coleta retomável: repetir a chamada pede só os
                atos que faltam ou que falharam por motivo passageiro.

        Returns:
            Uma linha por ato, na ordem pedida. ``texto`` é a redação de hoje, sem
                os trechos que a página risca, os que outro ato alterou ou revogou;
                ``texto_com_riscado`` traz tudo, sem marcar o que está riscado. No ato
                revogado, a página costuma riscar o texto inteiro, e ``texto`` fica
                quase vazio. A redação original e a compilada estão nos PDFs de
                ``url_original`` e ``url_compilado``, que nem todo ato tem.
                ``alteracao`` diz que atos mudaram este, e ``legislacao_correlata``,
                as normas ligadas a ele. O ato que falha sai numa linha só com o
                ``id_ato`` e ``motivo_falha``, num ``UserWarning`` ao fim.

        Raises:
            TypeError: ``id_ato`` que não é id nem coleção.
            PastaRecusadaError: Pasta de ``retomada`` de outra coleta.
            ColetaParcialError: Com ``retomada``, o lote que parou antes do fim.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> cnj = jus.scraper("cnj")
            >>> atos = cnj.listar_atos("audiência de custódia", tipo="Resolução")
            >>> textos = cnj.detalhar_atos(atos["id_ato"])
        """
        inp = _params.validar_entrada(
            self.INPUT_DETALHAR_ATOS, "CNJScraper.detalhar_atos()", {"id_ato": id_ato, "retomada": retomada}
        )
        coletar_linhas_por_item = _lote.coletar_linhas_por_item
        tabela = coletar_linhas_por_item(
            inp.id_ato,
            _lote.ColetaPorItem(
                _consulta_em_lote.LoteDeItens(
                    self._detalhar_ato,
                    _ato_sem_dados,
                    sleep_time=0,  # a pausa é a do ``_pedir``
                    valido=lambda item: bool(item) and item.isascii() and item.isdecimal(),
                ),
                _atos_parse.tabela_dos_detalhes,
                chamada=_chamada.Chamada("CNJ", "detalhar_atos"),
            ),
            inp=inp,
        )
        _failures.avisar_falhas(
            [
                f"ato {id_do_ato}: {motivo}"
                for id_do_ato, motivo in zip(tabela["id_ato"], tabela[_failures.COLUNA_MOTIVO_FALHA], strict=True)
                if isinstance(motivo, str)
            ],
            "CNJScraper.detalhar_atos",
            "consulta(s) de atos",
            "Esses atos saem numa linha só com o id_ato e o motivo_falha.",
            sinal_nao_encontrado="o portal não tem ato com esse id_ato",
        )
        return tabela
