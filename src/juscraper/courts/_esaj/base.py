"""Base class for eSAJ cjsg scrapers.

Absorbs the constructor + ``cjsg``/``cjsg_download``/``cjsg_parse`` template
shared by TJAC/TJAL/TJAM/TJCE/TJMS. Subclasses set ``BASE_URL`` and the
pydantic input schema; TJSP swaps the headers of the eSAJ requests for Chrome's (``headers_por_perfil``).

Hooks a subclass may override:

* ``_configure_session`` — mount custom HTTPAdapter (TJCE TLS).
* ``INPUT_CJSG`` — swap ``InputCJSGEsajPuro`` for a tribunal-specific
  schema (TJSP uses ``InputCJSGTJSP``).
"""
from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, cast, overload

from juscraper.common.sob_demanda import (
    atributo_sob_demanda,
    modulo_sob_demanda,
    np,
    pd,
    requests,
    valor_sob_demanda,
)

from ...common.avisos import avisar
from ...common.celula import texto_da_celula
from ...common.contagem_previa import TotalDeResultados, avisar_se_inexato
from ...common.escopo import EscopoDoCjsg
from ...common.lacunas import LacunaDaBusca, avisar_lacunas
from ...core.base import PastaDeDownloadMixin
from ...core.failures import EntradaInvalidaError
from ...core.http import HTTPScraper, RequestPolicy
from ...utils.lote import DownloadEmLote, baixar_em_lote
from ...utils.pagination._chamada import Chamada
from .outro_sistema import OutroSistema, sinal_nao_encontrado
from .pessoas import ListasDosPopupsMixin

if TYPE_CHECKING:
    from pydantic import BaseModel

    from ...common import datas as _datas
    from ...schemas import RetomadaMixin
    from ...utils import params as _params
    from ...utils.pagination.retomada import Retomada
    from . import classes as _classes
    from . import download as _download
    from . import forms as _forms
    from . import janelas as _janelas
    from . import parse as _parse
    from . import retomada as _retomada
    from .janelas import BuscaDoEsaj, Janela
    from .schemas import InputCJSGEsajBase, InputCJSGEsajPuro
else:
    _datas = modulo_sob_demanda("juscraper.common.datas")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _classes = modulo_sob_demanda("juscraper.courts._esaj.classes")
    _download = modulo_sob_demanda("juscraper.courts._esaj.download")
    _forms = modulo_sob_demanda("juscraper.courts._esaj.forms")
    _janelas = modulo_sob_demanda("juscraper.courts._esaj.janelas")
    _parse = modulo_sob_demanda("juscraper.courts._esaj.parse")
    _retomada = modulo_sob_demanda("juscraper.courts._esaj.retomada")

    def __getattr__(nome: str) -> object:
        """Mantém ``ler_pasta_do_esaj`` acessível para patches em testes sem carregar ``retomada`` no import."""
        if nome == "ler_pasta_do_esaj":
            valor = _retomada.ler_pasta_do_esaj
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

logger = logging.getLogger("juscraper._esaj.base")


def _headers_por_perfil_esaj() -> Mapping[str, Mapping[str, str]]:
    """Headers de todo perfil do eSAJ, resolvidos no primeiro pedido (sem ler ``importlib.metadata`` no import)."""
    headers: Mapping[str, str] = import_module("juscraper.courts._esaj.download").HEADERS_DO_ESAJ
    return dict.fromkeys(EsajSearchScraper.perfis_http, headers)


def _avisar_datas_fora_do_intervalo(
    df: pd.DataFrame, coluna: str, inicio: date | None, fim: date | None, tribunal: str,
) -> None:
    """Avisa quantas linhas têm ``coluna`` fora do intervalo pedido, sem mexer nelas.

    O filtro de data é aplicado pelo portal, e no TJSP parte dos acórdãos casa
    com ele no dia seguinte ao da ``data_julgamento`` mostrada (medido em
    30/11/2026; ver "Comportamentos do portal que parecem erros" em
    ``docs/api-conventions.md``).
    """
    if (inicio is None and fim is None) or coluna not in df.columns:
        return
    # ``date``, ``NaT`` e o texto ``DD/MM/AAAA`` das páginas gravadas com ``retomada`` antes da 0.8 (#1272)
    datas = [data for data in map(_datas.ler_data_usuario, df[coluna]) if data is not None]
    antes = sum(data < inicio for data in datas) if inicio else 0
    depois = sum(data > fim for data in datas) if fim else 0
    if not antes + depois:
        return
    pedido = " a ".join(_datas.to_br_date(d.isoformat() if d else None) or "…" for d in (inicio, fim))
    avisar(
        f"{tribunal}: {antes + depois} de {len(df)} linhas têm {coluna} fora do intervalo pedido ({pedido}): "
        f"{antes} antes do início e {depois} depois do fim. O filtro de data é aplicado pelo portal, que casa "
        f"parte das decisões com um dia diferente do mostrado em {coluna}; as linhas vêm como ele as devolve. "
        f"Para recortar pela data mostrada, peça um dia a mais no fim e filtre {coluna} localmente."
    )


class EsajSearchScraper(ListasDosPopupsMixin, PastaDeDownloadMixin, HTTPScraper):
    """Base dos raspadores de ``cjsg`` do eSAJ.

    Class attributes:
        BASE_URL: Raiz do eSAJ, terminada em ``/``, como ``https://esaj.tjac.jus.br/``.
        TRIBUNAL_NAME: Sigla nos logs e em :attr:`BaseScraper.tribunal_name`.
        INPUT_CJSG: Schema da entrada do ``cjsg`` (subclasse de
            :class:`InputCJSGEsajBase`): :class:`InputCJSGEsajPuro`, e o
            próprio no TJSP.
        CJSG_RESULTADOS_POR_PAGINA: Decisões por página do cjsg do tribunal,
            que dividem a contagem no total de páginas: 20 na maioria, 10 no
            TJAM e 100 no TJMS, iguais nas abas de acórdãos e de monocráticas
            (medido em 28/11/2026). A primeira página de
            uma busca de várias páginas que não vem com esse número de linhas
            levanta ``PaginaInesperadaError`` (:func:`~juscraper.courts._esaj.parse.paginas_da_busca`).
        FONTES_FORA_DO_ESAJ: Valores da coluna ``fonte`` da linha que não
            veio do eSAJ (``"eproc"`` no TJSP), que o ``baixar_sentencas`` e o
            ``baixar_acordaos_por_processo`` recusam sem pedido
            (:meth:`_baixar_lote`). O ``baixar_acordaos`` do TJSP a leva à rota
            do eproc.
        CPOSG_PATH: Rota da consulta de 2º grau, relativa a ``BASE_URL`` e
            terminada em barra: ``"cposg/"`` no TJSP; ``"cposg5/"`` no TJAC,
            onde ``cposg/`` responde 503, no TJAL, onde ``cposg/`` serve o
            "Portal de Serviços" sem a consulta, no TJCE e no TJMS;
            ``"cposgcr/"`` no TJAM, onde ``cposg/`` responde 503 e ``cposg5/``
            leva ao login do portal.
        TURMAS_RECURSAIS_NO_CPOSG: Se a consulta de 2º grau traz os processos
            das turmas recursais. Onde não traz (TJSP), o
            ``baixar_acordaos_por_processo`` recusa a linha delas sem pedido.
        OUTRO_SISTEMA: O sistema para onde o tribunal leva os processos
            (:class:`~juscraper.courts._esaj.outro_sistema.OutroSistema`), que entra
            no aviso do ``nao_encontrado`` e no da cópia que ficou no eSAJ;
            ``None`` onde não há troca conhecida.

    A sessão vem de :class:`HTTPScraper`, que chama :meth:`_configure_session`
    (o TJCE o sobrepõe para o TLS).

    Um tribunal eSAJ novo herda desta classe e declara ``BASE_URL`` e ``TRIBUNAL_NAME``
    (o caso típico); a particularidade entra por hook ou atributo, nunca por
    ``if tribunal == "X"`` no código compartilhado, e sem encaixe vira raspador próprio:

    - ``_configure_session(session)``: adapters HTTP próprios. O adaptador de TLS herda de
      :class:`~juscraper.core.tls.ContextoTLSAdapter` e define só ``contexto_ssl``, que a base
      aplica na conexão direta e na via proxy (``tests/tjce/test_tls_granular.py``).
    - ``headers_por_perfil``: os headers dos pedidos, por perfil (``HEADERS_DO_ESAJ`` na
      família; o TJSP os troca pelos de Chrome).
    - ``INPUT_CJSG`` e ``INPUT_CJPG``: o schema do tribunal, onde fica a regra de entrada dele
      (TJSP: no máximo 120 caracteres em ``pesquisa``); o auto-chunk o monta antes de dividir
      a busca, e a recusa chega a quem usa, em vez de virar falha de janela.
    - ``_build_cjsg_body(inp)``: o corpo do formulário, quando diverge de ``build_cjsg_form_body``.
    - ``_cjsg_baixar``, ``_cjsg_parse``, ``_cjsg_count_only`` e os do
      ``cjpg``: os ganchos privados que ``_busca_cjsg`` e ``_busca_cjpg`` juntam numa
      ``BuscaDoEsaj``; o template ``_run_search`` chama só eles, nunca os métodos públicos, e
      por isso o raspador pode sobrescrever o método público (o TJSP despacha por ``fonte``).
    - :class:`~juscraper.courts._esaj.cpopg.EsajCpopgScraper`: o mixin do ``cpopg`` dos
      tribunais cuja busca do 1º grau abre sem captcha.
    """

    BASE_URL: str = ""
    TRIBUNAL_NAME: str = ""
    if TYPE_CHECKING:
        INPUT_CJSG: type[InputCJSGEsajBase]
    else:
        INPUT_CJSG = atributo_sob_demanda("juscraper.courts._esaj.schemas:InputCJSGEsajPuro")
    CJSG_RESULTADOS_POR_PAGINA: int = 20
    ESCOPO_CJSG = EscopoDoCjsg(
        traz="Só acórdãos, do 2º grau e das turmas recursais (`tipo_decisao`, `segundo_grau`, `turmas_recursais`)",
        por_pagina=str(CJSG_RESULTADOS_POR_PAGINA),
        le_o_termo="No texto da decisão, com sinônimos; todas as palavras; aspas buscam a frase exata",
        monocraticas=False,
        procura="inteiro teor",
        padrao={"tipo_decisao": "acordao"},
    )
    #: Os períodos em que o ``cjsg`` do portal tem poucas decisões: a busca que alcança um deles avisa.
    LACUNAS_CJSG: ClassVar[tuple[LacunaDaBusca, ...]] = ()
    FONTES_FORA_DO_ESAJ: ClassVar[frozenset[str]] = frozenset()
    CPOSG_PATH: ClassVar[str]
    TURMAS_RECURSAIS_NO_CPOSG: ClassVar[bool] = True
    OUTRO_SISTEMA: ClassVar[OutroSistema | None] = None

    # Arvores de selecao do eSAJ (classes/assuntos/orgaos), uma por chave
    # ``<arvore>_<grau>``, relativas a BASE_URL. O sufixo de grau permite a
    # base do cjpg (``EsajCjpgScraper``) estender com as arvores de 1o grau
    # sem if/else. Todos os
    # tribunais eSAJ expoem as arvores de cjsg (2o grau). Refs #228, #487.
    TREE_ENDPOINTS: ClassVar[dict[str, str]] = {
        "classes_2": "cjsg/classesTreeSelect.do?campoId=classes",
        "assuntos_2": "cjsg/assuntosTreeSelect.do?campoId=assuntos",
        "orgaos_2": "cjsg/secaoTreeSelect.do?campoId=secoes",
    }

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30),
        "documento": RequestPolicy(timeout=60),
        "arvore": RequestPolicy(timeout=60),
    }
    # Os pedidos ao eSAJ levam estes headers, por cima dos da sessão; o TJSP os troca pelos de Chrome.
    if TYPE_CHECKING:
        headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]]
    else:
        headers_por_perfil = valor_sob_demanda(_headers_por_perfil_esaj)

    @property
    def url_cposg(self) -> str:
        """``BASE_URL`` mais ``CPOSG_PATH``: a raiz das páginas do ``cposg``."""
        return f"{self.BASE_URL}{self.CPOSG_PATH}"

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        if not self.BASE_URL:
            raise NotImplementedError(
                f"{type(self).__name__} must set BASE_URL as a class attribute."
            )
        super().__init__(
            self.TRIBUNAL_NAME or type(self).__name__,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.set_download_path(download_path)

    def _sinal_nao_encontrado(self) -> str:
        """O que ``nao_encontrado`` quer dizer neste tribunal, com o sistema de :attr:`OUTRO_SISTEMA`."""
        return sinal_nao_encontrado(self.OUTRO_SISTEMA)

    def _get_espacado(self, url: str, **kwargs: Any) -> requests.Response:
        """GET com retry que guarda ``sleep_time`` desde o pedido anterior.

        Usado pelas rotas de documento (acórdão, sentença), em que um item custa
        vários pedidos: ``sleep_time`` separa pedidos, não itens. A espera é a
        de :class:`~juscraper.core.intervalo.IntervaloEntrePedidos`, por instância.
        """
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry("GET", url, perfil="documento", **kwargs)

    # --- search template ------------------------------------------------

    def _run_search(
        self,
        busca: BuscaDoEsaj,
        *,
        pesquisa: str,
        paginas: object,
        kwargs: dict,
    ) -> pd.DataFrame | TotalDeResultados:
        """Template Method que orquestra um endpoint de busca eSAJ (refs #205).

        Compartilhado por :meth:`cjsg` e :meth:`EsajCjpgScraper.cjpg`: valida a
        entrada uma única vez (:func:`~juscraper.courts._esaj.janelas.dividir_em_janelas`)
        e delega a execução a :meth:`_executar_busca`. O que diverge entre os
        endpoints vem na ``busca`` (:class:`~juscraper.courts._esaj.janelas.BuscaDoEsaj`),
        com os ganchos privados da família, e nunca os métodos públicos: o
        raspador que os sobrescreve (o ``fonte`` do TJSP) não é chamado de novo
        a cada janela, download ou leitura.

        Args:
            busca: O endpoint (``_busca_cjsg()``, ``_busca_cjpg()``).
            pesquisa: Termo de busca, repassado ao endpoint.
            paginas: Paginas 1-based; ``None`` busca todas.
            kwargs: Filtros do endpoint, ainda nao validados; com
                ``count_only=True``, so conta os resultados.

        Returns:
            ``pd.DataFrame`` com os resultados parseados, ou ``int`` quando
                ``count_only=True``. Com ``busca.coluna_data``, a linha que o
                portal devolve com ela fora do intervalo pedido entra num
                ``UserWarning``, uma vez por busca (:func:`_avisar_datas_fora_do_intervalo`).
        """
        intervalo = busca.intervalo_pedido(kwargs)  # antes de ``dividir_em_janelas``, que tira as datas de ``kwargs``
        inp, janelas = _janelas.dividir_em_janelas(
            busca, classe=type(self).__name__, pesquisa=pesquisa, paginas=paginas, kwargs=kwargs,
        )
        self._avisar_lacunas(busca, inp)
        resultado = self._executar_busca(busca, inp, janelas, intervalo=intervalo)
        if isinstance(resultado, TotalDeResultados):
            return avisar_se_inexato(f"{type(self).__name__}.{busca.endpoint}(count_only=True)", resultado)
        return resultado

    def _executar_busca(
        self,
        busca: BuscaDoEsaj,
        inp: BaseModel,
        janelas: list[Janela],
        *,
        intervalo: tuple[date | None, date | None] | None = None,
    ) -> pd.DataFrame | TotalDeResultados:
        """Executa ``busca`` a partir da entrada ``inp`` já validada, sem passar de novo pelo pipeline.

        Usado por :meth:`_run_search` e pela parte do eSAJ de ``fonte="ambos"``
        no TJSP, que já validou a entrada pública antes de despachar às fontes.
        As ``janelas`` vêm de :func:`~juscraper.courts._esaj.janelas.validar_intervalo_do_esaj`.
        """
        if getattr(inp, "count_only", False):
            return _janelas.somar_contagens_por_janela(busca, inp, janelas)
        if len(janelas) > 1:
            resultado = _janelas.baixar_janelas(busca, inp, janelas, tribunal=self.tribunal_name)
        else:
            path = _janelas.baixar_entrada(busca, inp, tribunal=self.tribunal_name)
            # A pasta da retomada fica: é ela que a próxima chamada retoma.
            com_retomada = getattr(inp, "retomada", None) is not None
            resultado = busca.parse(path) if com_retomada else _janelas.ler_e_apagar_pasta(busca.parse, path)
        if busca.coluna_data and intervalo:
            _avisar_datas_fora_do_intervalo(resultado, busca.coluna_data, *intervalo, self.tribunal_name)
        _classes.avisar_classe_sem_separar(resultado, self.tribunal_name)
        return resultado

    def _busca_cjsg(self) -> BuscaDoEsaj:
        """O ``cjsg`` para o :meth:`_run_search`, pelos ganchos privados da família."""
        return _janelas.BuscaDoEsaj(
            endpoint="cjsg",
            input_cls=self.INPUT_CJSG,
            # No TJSP, cada foro numera as suas: em março de 2025, o ``cd_acordao`` estava em 19 milhões no tribunal
            # e em 1,9 milhão no Colégio Recursal, número que o tribunal já tinha usado.
            dedup_key=("cd_acordao", "cd_foro"),
            baixar=self._cjsg_baixar,
            parse=self._cjsg_parse,
            contar=self._cjsg_count_only,
            coluna_data="data_julgamento",
        )

    # --- cjsg -----------------------------------------------------------

    # Overloads só para o verificador de tipos: ``count_only=True`` devolve o
    # ``int`` da contagem; com ``False`` ou sem ``count_only``, o ``DataFrame``.
    # A última não nomeia ``count_only``, para que ``**filtros`` não seja
    # conferido contra ele.
    @overload
    def cjsg(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[False],
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @overload
    def cjsg(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: bool,
        **kwargs: Any,
    ) -> pd.DataFrame | TotalDeResultados: ...

    @overload
    def cjsg(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    def cjsg(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | TotalDeResultados:
        """Busca acórdãos do 2º grau e das turmas recursais (CJSG); monocráticas, só com ``tipo_decisao``.

        Vêm as decisões do tribunal e as do Colégio Recursal (as turmas
        recursais dos juizados), na mesma busca, e a coluna ``instancia`` diz
        de quem é cada uma. ``turmas_recursais=False`` traz só as do tribunal,
        e ``segundo_grau=False``, só as das turmas.

        Baixa e lê como :meth:`cjsg_download` e :meth:`cjsg_parse` e remove o
        diretório temporário antes de retornar. Se a leitura falha, ou o
        download depois de gravar alguma página, o diretório fica, e o erro
        diz o caminho dele.

        O eSAJ aceita até 1 ano entre o início e o fim de cada data. Com
        ``auto_chunk`` (o default), o intervalo de julgamento maior é dividido
        em janelas (o de publicação, não), e o acórdão (``cd_acordao``) que aparece
        em duas sai uma vez; com ``count_only=True``, o total é a soma das
        janelas, com os repetidos.

        O filtro ``data_julgamento_*`` é aplicado pelo portal. No TJSP, parte
        dos acórdãos de 2019 e 2021 casa com ele no dia seguinte ao da
        ``data_julgamento`` mostrada (em 30/11/2026, a janela de 01/06/2021
        trouxe 8 de 41 acórdãos com data 31/05/2021, que não saíram na janela
        de 31/05/2021). A janela pode trazer linhas da véspera do início e
        deixar de fora as do último dia. As linhas vêm como o portal as
        devolve, e um ``UserWarning`` diz quantas têm ``data_julgamento`` fora
        do intervalo pedido. Para recortar pela data mostrada, peça um dia a
        mais no fim e filtre ``data_julgamento`` localmente. Outros
        comportamentos do portal estão em "Comportamentos do portal que
        parecem erros", na página Convenções da API da documentação.

        Args:
            pesquisa: Termo da pesquisa livre do portal, procurado no texto da
                decisão, e não só na ementa; para exigir o termo na ementa, use
                ``ementa``. Palavras soltas trazem as decisões com todas elas;
                aspas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` baixa todas. Ignorado com
                ``count_only=True``, com ``UserWarning``, como ``retomada``.
            **kwargs: [Filtros](../filtros.md#InputCJSGEsajPuro) de :class:`InputCJSGEsajPuro`.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando o intervalo de publicação passa de 1 ano, ou o
                de julgamento, com ``paginas`` (fora de ``count_only``) ou com
                ``auto_chunk=False``.
            ColetaParcialError: Quando a coleta para depois de baixar parte
                do resultado, ou parte das páginas baixadas não pode ser lida;
                o que foi lido vai em ``.resultado``.

        Returns:
            Uma linha por acórdão, com as colunas de :class:`OutputCJSGEsaj`;
                ``int`` com o total de resultados quando ``count_only=True``.
                ``data_julgamento`` e ``data_publicacao`` vêm em ``date``, como
                nos demais tribunais, e saem vazias (``NaT``) quando falta a
                data ou o eSAJ grava 30/12/1899, a data que ele põe no lugar
                da que falta. ``classe`` e ``assunto`` separam o
                ``classe_assunto`` pela lista de classes do portal; onde ela
                não diz onde a classe termina, os dois ficam vazios, e um
                ``UserWarning`` diz em quantas linhas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
            >>> df = tjac.cjsg("dano moral", paginas=range(1, 3),
            ...                data_julgamento_inicio="01/01/2024")
            >>> n = tjac.cjsg("dano moral", count_only=True)
        """
        return self._run_search(self._busca_cjsg(), pesquisa=pesquisa, paginas=paginas, kwargs=kwargs)

    def _cjsg_count_only(self, inp: InputCJSGEsajBase) -> int:
        """Probe leve de uma janela para ``cjsg(count_only=True)`` — refs #92.

        Faz POST + GET da primeira página da janela em ``inp`` e extrai o total
        via :func:`cjsg_n_results`. A validação e a divisão em janelas ficam em
        :func:`~juscraper.courts._esaj.janelas.dividir_em_janelas` e
        :func:`~juscraper.courts._esaj.janelas.somar_contagens_por_janela`.
        """
        body = self._build_cjsg_body(inp)
        html = _download.fetch_cjsg_first_page(scraper=self, body=body, tipo_decisao=inp.tipo_decisao)
        return _parse.cjsg_n_results(html, tribunal=self.tribunal_name)

    def cjsg_download(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJSG (sem parsear).

        Recebe os parâmetros de :meth:`cjsg`. Se o download falha depois de
        gravar alguma página, o diretório fica, e o erro leva o caminho dele
        numa nota.

        Args:
            pesquisa: Termo livre buscado.
            paginas: Páginas 1-based; ``None`` baixa todas.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
                Não combina com ``retomada``.
            **kwargs: Os filtros de :meth:`cjsg`.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjsg_parse` lê.

        Raises:
            ValueError: Quando ``diretorio`` e ``retomada`` vêm juntos, antes de
                qualquer pedido.
        """
        return self._baixar_busca(self._busca_cjsg(), pesquisa, paginas, diretorio, kwargs)

    def _baixar_busca(
        self, busca: BuscaDoEsaj, pesquisa: str, paginas: object, diretorio: str | Path | None, kwargs: dict[str, Any]
    ) -> str:
        """O corpo do ``cjsg_download`` e do ``cjpg_download``: valida a entrada e baixa a janela única."""
        inp = _params.apply_input_pipeline_search(
            busca.input_cls,
            f"{type(self).__name__}.{busca.endpoint}_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=busca.nullable_pesquisa,
            max_anos=_janelas.ESAJ_JANELA_ANOS,
            origem_mensagem="O eSAJ",
        )
        self._avisar_lacunas(busca, inp)
        return _janelas.baixar_entrada(busca, inp, tribunal=self.tribunal_name, diretorio=diretorio)

    def _avisar_lacunas(self, busca: BuscaDoEsaj, inp: BaseModel) -> None:
        """Avisa do período com poucas decisões, também na contagem; as ``LACUNAS_CJSG`` não valem para o ``cjpg``."""
        if busca.endpoint == "cjsg":
            avisar_lacunas(self.tribunal_name, self.LACUNAS_CJSG, inp)

    def _cjsg_baixar(
        self, inp: InputCJSGEsajBase, retomada: Retomada | None, diretorio: str | Path | None = None
    ) -> str:
        """O download do cjsg com a entrada validada: as páginas HTML ou, com ``retomada``, a pasta (ou parte) dela."""
        return _download.download_cjsg_pages(
            scraper=self, inp=inp, body=self._build_cjsg_body(inp), diretorio=diretorio, retomada=retomada,
        )

    def cjsg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados,
                percorrido de forma recursiva; ou a pasta de ``retomada``
                (com ``retomada.sqlite``), lida na ordem da coleta
                (:func:`ler_pasta_do_esaj`). Os acórdãos repetidos entre
                janelas saem no :meth:`cjsg`, e não aqui.

        Returns:
            (pd.DataFrame): Uma linha por acórdão; vazio quando o diretório
                não tem arquivo HTML ou nenhuma página traz resultados.

        Raises:
            ColetaParcialError: Quando parte dos arquivos de um diretório não
                pode ser lida; ``.resultado`` traz o DataFrame das páginas lidas.
            ValueError: Quando nenhum arquivo de um diretório pode ser lido.
            FileNotFoundError: Quando ``path`` não existe.
        """
        tabela = self._cjsg_parse(path)
        _classes.avisar_classe_sem_separar(tabela, self.tribunal_name)
        return tabela

    def _cjsg_parse(self, path: str | Path) -> pd.DataFrame:
        """O :meth:`cjsg_parse` da família, que o :meth:`_run_search` chama sem passar pelo método público."""
        ler_pasta = globals().get("ler_pasta_do_esaj") or _retomada.ler_pasta_do_esaj
        tabela = ler_pasta(
            path, _parse.cjsg_ler_paginas, _parse.cjsg_parse_manager, tribunal=self.tribunal_name, metodo="cjsg",
        )
        return _classes.com_classe_e_assunto(_parse.com_instancia(tabela))

    # --- arvores de selecao (classes/assuntos/orgaos/varas) -------------

    def _listar_arvore(self, tree_key: str) -> "pd.DataFrame":
        """Baixa e parseia uma arvore de selecao do eSAJ.

        Faz um unico GET no endpoint ``*TreeSelect.do`` correspondente a
        ``tree_key`` (a arvore inteira vem numa resposta so) e delega o parse
        para :func:`juscraper.courts._esaj.parse.parse_arvore`.

        Args:
            tree_key: Chave em :attr:`TREE_ENDPOINTS` (ex.: ``"classes_2"``).

        Raises:
            ValueError: Quando ``tree_key`` nao existe em
                :attr:`TREE_ENDPOINTS` deste tribunal (ex.: pedir uma arvore
                de 1o grau num tribunal que so tem cjsg).

        Returns:
            Colunas ``id``, ``nome``, ``id_pai``, ``nivel``,
                ``selecionavel``, ``caminho``.
        """
        rel = self.TREE_ENDPOINTS.get(tree_key)
        if rel is None:
            disponiveis = ", ".join(sorted(self.TREE_ENDPOINTS)) or "(nenhuma)"
            raise ValueError(
                f"{self.tribunal_name} nao expoe a arvore '{tree_key}'. "
                f"Arvores disponiveis: {disponiveis}."
            )
        resp = self._request_with_retry("GET", f"{self.BASE_URL}{rel}", perfil="arvore")
        # Os endpoints *TreeSelect.do mandam UTF-8 no header (diferente das
        # paginas de resultado do cjsg, que sao latin-1). Respeita o header e,
        # se faltar charset, cai no sniff do chardet. Refs #228.
        resp.encoding = resp.encoding or resp.apparent_encoding
        return _parse.parse_arvore(resp.text)

    def listar_classes(self, *, grau: str = "2") -> "pd.DataFrame":
        """Lista as classes processuais disponíveis para filtrar.

        Baixa a árvore de classes do eSAJ para descobrir os IDs aceitos pelo
        filtro ``classe`` de :meth:`cjsg` (e ``classe`` de ``cjpg`` no TJSP e no TJMS).

        Args:
            grau: ``"2"`` (segundo grau / cjsg, default) ou ``"1"`` (primeiro
                grau / cjpg), só nos tribunais com ``cjpg`` (:class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`).

        Raises:
            ValueError: Quando ``grau`` não está disponível neste tribunal.

        Returns:
            Árvore de classes (colunas ``id``, ``nome``,
                ``id_pai``, ``nivel``, ``selecionavel``, ``caminho``). Só as
                linhas com ``selecionavel=True`` valem como filtro.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")
            >>> classes = tjsp.listar_classes()
            >>> classes.loc[classes["selecionavel"], ["id", "nome"]].head()
        """
        return self._listar_arvore(f"classes_{grau}")

    def listar_assuntos(self, *, grau: str = "2") -> "pd.DataFrame":
        """Lista os assuntos disponíveis para filtrar.

        Baixa a árvore de assuntos do eSAJ para descobrir os IDs aceitos pelo
        filtro ``assunto`` de :meth:`cjsg` (e ``assunto`` de ``cjpg`` no TJSP e no TJMS).

        Args:
            grau: ``"2"`` (segundo grau / cjsg, default) ou ``"1"`` (primeiro
                grau / cjpg), só nos tribunais com ``cjpg`` (:class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`).

        Raises:
            ValueError: Quando ``grau`` não está disponível neste tribunal.

        Returns:
            Árvore de assuntos (mesmas colunas de
                :meth:`listar_classes`). Só as linhas com ``selecionavel=True``
                valem como filtro.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
            >>> assuntos = tjac.listar_assuntos(grau="2")
        """
        return self._listar_arvore(f"assuntos_{grau}")

    def listar_orgaos(self, *, grau: str = "2") -> "pd.DataFrame":
        """Lista os órgãos julgadores (seções) de segundo grau.

        Baixa a árvore de seções do eSAJ para descobrir os IDs aceitos pelo
        filtro ``orgao_julgador`` de :meth:`cjsg`. Só existe no segundo grau.

        Args:
            grau: ``"2"`` (segundo grau / cjsg). Único valor aceito.

        Raises:
            ValueError: Quando ``grau`` não está disponível neste tribunal.

        Returns:
            Árvore de órgãos julgadores (mesmas colunas de
                :meth:`listar_classes`).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
            >>> orgaos = tjac.listar_orgaos(grau="2")
        """
        return self._listar_arvore(f"orgaos_{grau}")

    def _baixar_lote(
        self, tabela: pd.DataFrame, baixar: Callable[[Any], str], lote: DownloadEmLote, metodo: str, inp: RetomadaMixin
    ) -> pd.DataFrame:
        """O download em lote das linhas de ``tabela``, com a de :attr:`FONTES_FORA_DO_ESAJ` recusada sem pedido.

        A linha do eproc no TJSP sai ``entrada_invalida``: o documento dela não
        está no eSAJ. A tabela só com essas linhas, sem os códigos do eSAJ,
        ganha vazias as ``lote.colunas`` que faltam: sem elas, o lote a
        recusaria inteira. As demais passam como vieram, e a coluna que falta
        nelas continua recusada.
        """

        def baixar_do_esaj(linha: object) -> str:
            if (fonte := texto_da_celula(getattr(linha, "fonte", None))) in self.FONTES_FORA_DO_ESAJ:
                raise EntradaInvalidaError(f"decisão do {fonte}, cujo documento não está no eSAJ.")
            return baixar(linha)

        if "fonte" in tabela.columns and tabela["fonte"].isin(self.FONTES_FORA_DO_ESAJ).all():
            tabela = tabela.assign(**{coluna: None for coluna in lote.colunas if coluna not in tabela.columns})
        chamada = Chamada(self.tribunal_name, f"{type(self).__name__}.{metodo}")
        return baixar_em_lote(tabela, baixar_do_esaj, lote, chamada, inp=inp)

    def _build_cjsg_body(self, inp: InputCJSGEsajBase) -> dict:
        """Convert the validated pydantic input into the eSAJ form body.

        Default builder assumes :class:`InputCJSGEsajPuro`. TJSP overrides
        because its body drops ``conversationId``/``dtPublicacao*``.
        """
        return _forms.build_cjsg_form_body(cast("InputCJSGEsajPuro", inp))
