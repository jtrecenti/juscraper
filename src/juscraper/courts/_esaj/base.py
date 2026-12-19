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

import functools
import logging
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any, ClassVar, Literal, cast, overload

import numpy as np
import pandas as pd
import requests
from pydantic import BaseModel

from ...core.avisos import avisar
from ...core.http import HTTPScraper, RequestPolicy
from ...core.parse_utils import ler_data_br
from ...utils.pagination.retomada import Retomada
from ...utils.params import (
    apply_input_pipeline_search,
    ler_data_usuario,
    normalize_pesquisa,
    to_br_date,
)
from .download import (
    HEADERS_DO_ESAJ,
    download_cjsg_pages,
    fetch_cjsg_first_page,
)
from .forms import build_cjsg_form_body
from .janelas import (
    ESAJ_JANELA_ANOS,
    BuscaDoEsaj,
    Janela,
    baixar_janelas,
    dividir_em_janelas,
    ler_e_apagar_pasta,
    somar_contagens_por_janela,
    validar_intervalo_do_esaj,
)
from .parse import (
    CJSG_RESULTADOS_POR_PAGINA,
    cjsg_ler_paginas,
    cjsg_n_results,
    cjsg_parse_manager,
    parse_arvore,
)
from .pessoas import ListasDosPopupsMixin
from .retomada import baixar_no_esaj, ler_pasta_do_esaj
from .schemas import InputCJSGEsajBase, InputCJSGEsajPuro

logger = logging.getLogger("juscraper._esaj.base")


def _avisar_datas_fora_do_intervalo(
    df: pd.DataFrame, coluna: str, inicio: date | None, fim: date | None, tribunal: str,
) -> None:
    """Avisa quantas linhas têm ``coluna`` fora do intervalo pedido, sem mexer nelas.

    O filtro de data é aplicado pelo portal, e no TJSP parte dos acórdãos casa
    com ele no dia seguinte ao da ``data_julgamento`` mostrada (medido em
    30/11/2026; ver "Portal behaviors that look like bugs" em
    ``docs/api-conventions.qmd``).
    """
    if (inicio is None and fim is None) or coluna not in df.columns:
        return
    datas = [data for data in map(ler_data_br, df[coluna]) if data is not None]
    antes = sum(data < inicio for data in datas) if inicio else 0
    depois = sum(data > fim for data in datas) if fim else 0
    if not antes + depois:
        return
    pedido = " a ".join(to_br_date(d.isoformat() if d else None) or "…" for d in (inicio, fim))
    avisar(
        f"{tribunal}: {antes + depois} de {len(df)} linhas têm {coluna} fora do intervalo pedido ({pedido}): "
        f"{antes} antes do início e {depois} depois do fim. O filtro de data é aplicado pelo portal, que casa "
        f"parte das decisões com um dia diferente do mostrado em {coluna}; as linhas vêm como ele as devolve. "
        f"Para recortar pela data mostrada, peça um dia a mais no fim e filtre {coluna} localmente."
    )


class EsajSearchScraper(ListasDosPopupsMixin, HTTPScraper):
    """Shared scaffolding for eSAJ cjsg scrapers.

    Class attributes:
        BASE_URL: eSAJ root, e.g. ``https://esaj.tjac.jus.br/`` (must end
            with ``/``).
        TRIBUNAL_NAME: Used in logs and :attr:`BaseScraper.tribunal_name`.
        INPUT_CJSG: Pydantic model validating ``cjsg`` inputs (subclasse de
            :class:`InputCJSGEsajBase`). Defaults to
            :class:`InputCJSGEsajPuro`. TJSP overrides with its own model.
        CJSG_RESULTADOS_POR_PAGINA: Decisões por página do cjsg do tribunal,
            que dividem a contagem no total de páginas: 20 na maioria, 10 no
            TJAM e 100 no TJMS, iguais nas abas de acórdãos e de monocráticas
            (medido em 28/11/2026). A primeira página de
            uma busca de várias páginas que não vem com esse número de linhas
            levanta ``PaginaInesperadaError`` (:func:`~juscraper.courts._esaj.parse.paginas_da_busca`).

    Session lifecycle (issue #203):
        ``self.session`` é criada por :class:`HTTPScraper.__init__`; o hook
        :meth:`_configure_session` é chamado lá com a mesma assinatura.
        Subclasses que sobrepõem o hook (TJCE para TLS) continuam funcionando
        sem alteração.
    """

    BASE_URL: str = ""
    TRIBUNAL_NAME: str = ""
    INPUT_CJSG: type[InputCJSGEsajBase] = InputCJSGEsajPuro
    CJSG_RESULTADOS_POR_PAGINA: int = CJSG_RESULTADOS_POR_PAGINA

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
    headers_por_perfil: ClassVar[Mapping[str, Mapping[str, str]]] = dict.fromkeys(perfis_http, HEADERS_DO_ESAJ)

    def __init__(
        self,
        verbose: int = 0,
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
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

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
        paginas: int | np.integer | list | range | None,
        kwargs: dict,
    ) -> pd.DataFrame | int:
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
        # Lido antes de ``dividir_em_janelas``, que tira as datas de ``kwargs``.
        coluna = busca.coluna_data
        intervalo = (
            (ler_data_usuario(kwargs.get(f"{coluna}_inicio")), ler_data_usuario(kwargs.get(f"{coluna}_fim")))
            if coluna
            else None
        )
        inp, janelas = dividir_em_janelas(
            input_cls=busca.input_cls,
            method_label=f"{type(self).__name__}.{busca.endpoint}()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            nullable_pesquisa=busca.nullable_pesquisa,
        )
        return self._executar_busca(busca, inp, janelas, intervalo=intervalo)

    def _executar_busca(
        self,
        busca: BuscaDoEsaj,
        inp: BaseModel,
        janelas: list[Janela] | None = None,
        *,
        intervalo: tuple[date | None, date | None] | None = None,
    ) -> pd.DataFrame | int:
        """Executa ``busca`` a partir da entrada ``inp`` já validada, sem passar de novo pelo pipeline.

        Usado por :meth:`_run_search` e pela parte do eSAJ de ``fonte="ambos"``
        no TJSP, que já validou a entrada pública antes de despachar às fontes.
        """
        if janelas is None:
            janelas = validar_intervalo_do_esaj(inp, dividir=True)
        if getattr(inp, "count_only", False):
            if getattr(inp, "paginas", None) is not None:
                avisar("paginas e ignorado quando count_only=True (probe sempre olha so a pagina 1).", UserWarning)
            return somar_contagens_por_janela(busca, inp, janelas)
        if len(janelas) > 1:
            resultado = baixar_janelas(busca, inp, janelas, tribunal=self.tribunal_name)
        else:
            path = baixar_no_esaj(
                inp,
                tribunal=self.tribunal_name,
                metodo=busca.endpoint,
                baixar=functools.partial(busca.baixar, inp),
            )
            # A pasta da retomada fica: é ela que a próxima chamada retoma.
            com_retomada = getattr(inp, "retomada", None) is not None
            resultado = busca.parse(path) if com_retomada else ler_e_apagar_pasta(busca.parse, path)
        if busca.coluna_data and intervalo:
            _avisar_datas_fora_do_intervalo(resultado, busca.coluna_data, *intervalo, self.tribunal_name)
        return resultado

    def _busca_cjsg(self) -> BuscaDoEsaj:
        """O ``cjsg`` para o :meth:`_run_search`, pelos ganchos privados da família."""
        return BuscaDoEsaj(
            endpoint="cjsg",
            input_cls=self.INPUT_CJSG,
            dedup_key="cd_acordao",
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
    ) -> int: ...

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
    ) -> pd.DataFrame | int: ...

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
    ) -> pd.DataFrame | int:
        """Pesquisa jurisprudência de segundo grau do tribunal (CJSG).

        Baixa e lê como :meth:`cjsg_download` e :meth:`cjsg_parse`, pelos ganchos
        privados da família (``_cjsg_download`` e ``_cjsg_parse``), e remove o
        diretório temporário antes de retornar. Se a leitura falha, ou o
        download depois de gravar alguma página, o diretório fica, e o erro
        diz o caminho dele.

        O filtro ``data_julgamento_*`` é aplicado pelo portal. No TJSP, parte
        dos acórdãos de 2019 e 2021 casa com ele no dia seguinte ao da
        ``data_julgamento`` mostrada (em 30/11/2026, a janela de 01/06/2021
        trouxe 8 de 41 acórdãos com data 31/05/2021, que não saíram na janela
        de 31/05/2021). A janela pode trazer linhas da véspera do início e
        deixar de fora as do último dia. As linhas vêm como o portal as
        devolve, e um ``UserWarning`` diz quantas têm ``data_julgamento`` fora
        do intervalo pedido (no intervalo inteiro, também quando
        ``auto_chunk`` o divide). Para recortar pela data mostrada, peça um
        dia a mais no fim e filtre ``data_julgamento`` localmente.
        Outros comportamentos do portal estão em "Portal behaviors that look
        like bugs", na página API Conventions da documentação.

        Args:
            pesquisa: Termo da pesquisa livre do portal, procurado no texto da
                decisão, e não só na ementa; para exigir o termo na ementa,
                use ``ementa``.
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            **kwargs: Filtros aceitos pelo schema configurado em
                :attr:`INPUT_CJSG` (default :class:`InputCJSGEsajPuro`,
                herdado por TJAC/TJAL/TJAM/TJCE/TJMS). Subclasses podem
                trocar ``INPUT_CJSG`` e mudar a lista de filtros — TJSP
                usa :class:`InputCJSGTJSP`. Filtros do schema padrão
                (todos opcionais; ``None`` = sem filtro):

                * ``ementa`` (str | None): Termo buscado especificamente na
                  ementa.
                * ``numero_recurso`` (str | None): Número do recurso.
                * ``classe`` (int | str | list[int | str] | None): ID(s) interno(s)
                  da classe processual. Backend:
                  ``classesTreeSelection.values`` (CSV).
                * ``assunto`` (int | str | list[int | str] | None): ID(s) interno(s)
                  do assunto. Backend: ``assuntosTreeSelection.values``
                  (CSV).
                * ``comarca`` (int | str | list[int | str] | None): ID(s) da(s)
                  comarca(s), a coluna ``id`` de :meth:`listar_comarcas`; com
                  lista, as de qualquer uma. Backend:
                  ``dados.comarcas[<i>].cdComarca``.
                * ``orgao_julgador`` (int | str | list[int | str] | None): ID(s)
                  interno(s) do órgão julgador. Backend:
                  ``secoesTreeSelection.values`` (CSV).
                * ``relator`` (int | str | list[int | str] | None): id(s) do
                  relator, a coluna ``id`` de :meth:`listar_relatores`; com
                  lista, traz as decisões de qualquer um deles. Backend:
                  ``dados.agentes[<i>].codigoTr`` e ``.codigoCr``.
                * ``juiz_prolator`` (int | str | list[int | str] | None): id(s)
                  do juiz de primeiro grau que deu a decisão recorrida, a
                  coluna ``id`` de :meth:`listar_juizes_prolatores`. Backend:
                  ``dados.juizesProlatores[<i>].codigoJuizTr`` e
                  ``.codigoJuizCr``.
                * ``origem`` (Literal["T", "R"]): ``"T"`` (segundo grau,
                  default) ou ``"R"`` (colegio recursal).
                * ``tipo_decisao`` (Literal["acordao", "monocratica"]):
                  Default ``"acordao"``.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de julgamento.
                  Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Intervalo de publicação, nos
                  mesmos formatos.
                * ``auto_chunk`` (bool): Default ``True``. Quando o
                  intervalo ``data_julgamento_*`` excede 1 ano,
                  divide internamente em janelas, baixa cada uma e
                  concatena com dedup por ``cd_acordao``. Veja a seção
                  "Auto-chunking" abaixo.
                * ``count_only`` (bool): Default ``False``. Se ``True``,
                  faz só a chamada inicial da página 1, extrai o total
                  de resultados via ``cjsg_n_results`` e retorna ``int``
                  em vez de ``pd.DataFrame``. Útil pra estimar wall-clock
                  antes de uma coleta longa (issue #92). Com
                  ``auto_chunk=True`` + janela > 1 ano, itera janelas
                  disjuntas e soma — **soma bruta** (sem dedup por
                  ``cd_acordao``), pode divergir ligeiramente de
                  ``len(cjsg(...))`` quando há acórdãos republicados.
                  ``paginas`` é ignorado (emite ``UserWarning``).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam; com ``auto_chunk``, cada janela vai para
                  a sua parte da pasta, e a janela completa não é pedida de
                  novo. Detalhes em ``docs/api-conventions.qmd``,
                  "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado (via
                :func:`raise_on_extra_kwargs`).
            ValidationError: Quando um filtro tem formato inválido.
            ColetaParcialError: Quando parte das páginas baixadas não pode
                ser lida; ``.resultado`` traz o DataFrame das páginas lidas, e
                a mensagem, a pasta em que os arquivos baixados ficaram. Ver
                :meth:`cjsg_parse`.

        Returns:
            Resultados parseados (colunas conforme
                :class:`OutputCJSGEsaj` — ``processo``, ``ementa``, ``relator``
                via mixin, ``data_publicacao`` via mixin, ``cd_acordao``,
                ``cd_foro``); ``int`` com o total de resultados quando
                ``count_only=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjac = jus.scraper("tjac")  # ou outro tribunal eSAJ
            >>> df = tjac.cjsg("dano moral", paginas=range(1, 3),
            ...                data_julgamento_inicio="01/01/2024")
            >>> # Estimativa pre-scraping (issue #92):
            >>> n = tjac.cjsg("dano moral", count_only=True)

        See Also:
            :class:`InputCJSGEsajPuro` (ou
            :class:`~juscraper.courts.tjsp.schemas.InputCJSGTJSP`) —
            schema pydantic e a fonte da verdade dos filtros aceitos.

        Auto-chunking (issue #130):
            Se ``auto_chunk=True`` (default herdado de
            :class:`~juscraper.schemas.AutoChunkMixin`) e o intervalo
            ``data_julgamento_*`` exceder 1 ano, a busca é dividida em
            janelas internas, baixadas e concatenadas com dedup por
            ``cd_acordao``. Janela que falha levanta
            :class:`~juscraper.core.exceptions.ColetaParcialError`, com as
            janelas que passaram em ``.resultado``. ``auto_chunk=True`` + ``paginas != None``
            em janela > 1 ano e :class:`ValueError`. Para o
            comportamento estrito antigo (``ValueError`` em janelas
            longas), passe ``auto_chunk=False``.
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
        html = fetch_cjsg_first_page(scraper=self, body=body, tipo_decisao=inp.tipo_decisao)
        return cjsg_n_results(html, tribunal=self.tribunal_name)

    def cjsg_download(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJSG (sem parsear).

        Faz o GET inicial, extrai o número de páginas, paga o resto e salva todos os
        HTMLs em disco. Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa. Se o download falha depois de gravar alguma página, o
        diretório fica, e o erro leva o caminho dele numa nota.

        Args:
            pesquisa: Termo livre buscado.
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            diretorio: Sobrescreve :attr:`download_path`
                para esta única chamada. Default ``None``.
            **kwargs: Mesmos filtros aceitos por :meth:`cjsg` (validados
                por :attr:`INPUT_CJSG`). Veja a docstring de :meth:`cjsg`
                para a lista detalhada.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjsg_parse` lê.
        """
        return self._cjsg_download(pesquisa, paginas, diretorio, **kwargs)

    def _cjsg_download(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """O :meth:`cjsg_download` da família: valida a chamada e baixa via :func:`baixar_no_esaj`."""
        pesquisa = normalize_pesquisa(pesquisa)

        input_model = apply_input_pipeline_search(
            self.INPUT_CJSG,
            f"{type(self).__name__}.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            max_anos=ESAJ_JANELA_ANOS,
            origem_mensagem="O eSAJ",
        )

        return baixar_no_esaj(
            input_model,
            tribunal=self.tribunal_name,
            metodo="cjsg",
            baixar=functools.partial(self._cjsg_baixar, input_model, diretorio=diretorio),
        )

    def _cjsg_baixar(
        self, inp: InputCJSGEsajBase, retomada: Retomada | None, diretorio: str | Path | None = None
    ) -> str:
        """O download do cjsg com a entrada validada: as páginas HTML ou, com ``retomada``, a pasta (ou parte) dela."""
        return download_cjsg_pages(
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
        return self._cjsg_parse(path)

    def _cjsg_parse(self, path: str | Path) -> pd.DataFrame:
        """O :meth:`cjsg_parse` da família, que o :meth:`_run_search` chama sem passar pelo método público."""
        return ler_pasta_do_esaj(
            path, cjsg_ler_paginas, cjsg_parse_manager, tribunal=self.tribunal_name, metodo="cjsg",
        )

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
        return parse_arvore(resp.text)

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

    @staticmethod
    def _tabela_do_lote(tabela: pd.DataFrame, colunas: tuple[str, ...]) -> pd.DataFrame:
        """A tabela que o download em lote (``baixar_acordaos``, ``baixar_sentencas``) recebe, com as ``colunas`` dele.

        Aqui, como veio; o TJSP completa a do eproc, que não tem os códigos do eSAJ
        (:class:`~juscraper.courts.tjsp.eproc.raspador.EprocTJSPMixin`).
        """
        del colunas  # o gancho do TJSP as usa
        return tabela

    def _build_cjsg_body(self, inp: InputCJSGEsajBase) -> dict:
        """Convert the validated pydantic input into the eSAJ form body.

        Default builder assumes :class:`InputCJSGEsajPuro`. TJSP overrides
        because its body drops ``conversationId``/``dtPublicacao*`` and
        swaps ``origem`` for ``baixar_sg``.
        """
        return build_cjsg_form_body(cast(InputCJSGEsajPuro, inp))
