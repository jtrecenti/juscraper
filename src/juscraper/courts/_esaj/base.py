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

from ...core.avisos import avisar
from ...core.http import HTTPScraper, RequestPolicy
from ...core.parse_utils import ler_data_br
from ...utils.pagination.retomada import Retomada
from ...utils.params import (
    apply_input_pipeline_search,
    fins_da_retomada_ou_da_pasta,
    ler_data_usuario,
    normalize_pesquisa,
    to_br_date,
    validate_intervalo_datas,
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
    baixar_janelas,
    dividir_em_janelas,
    ler_e_apagar_pasta,
    somar_contagens_por_janela,
)
from .parse import (
    CJSG_RESULTADOS_POR_PAGINA,
    cjsg_ler_paginas,
    cjsg_n_results,
    cjsg_parse_manager,
    parse_arvore,
)
from .pessoas import JUIZES_PROLATORES_CJSG, RELATORES_CJSG, PopupDePessoas, listar_pessoas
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


class EsajSearchScraper(HTTPScraper):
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

    # Popups de pessoa do formulario, no padrao de TREE_ENDPOINTS (o cjpg acrescenta o de 1o grau).
    POPUPS_DE_PESSOAS: ClassVar[dict[str, PopupDePessoas]] = {
        "relatores_2": RELATORES_CJSG,
        "juizes_prolatores_2": JUIZES_PROLATORES_CJSG,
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
        fins_da_retomada: Mapping[str, str] | None = None,
    ) -> pd.DataFrame | int:
        """Template Method que orquestra um endpoint de busca eSAJ (refs #205).

        Compartilhado por :meth:`cjsg` e :meth:`EsajCjpgScraper.cjpg`: probe
        ``count_only``, divisão em janelas, download, leitura e remoção da
        pasta temporária. O que diverge entre os endpoints vem na ``busca``
        (:class:`~juscraper.courts._esaj.janelas.BuscaDoEsaj`), com os ganchos
        privados da família, e nunca os métodos públicos: o raspador que os
        sobrescreve (o ``fonte`` do TJSP) não é chamado de novo a cada janela,
        download ou leitura.

        Args:
            busca: O endpoint (``_busca_cjsg()``, ``_busca_cjpg()``).
            pesquisa: Termo de busca, repassado ao endpoint.
            paginas: Paginas 1-based; ``None`` busca todas.
            kwargs: Filtros do endpoint, ainda nao validados; com
                ``count_only=True``, so conta os resultados.
            fins_da_retomada: O ``*_fim`` aberto que a primeira sessão da
                ``retomada`` preencheu. ``None`` (default) o lê da pasta de
                ``retomada``; o TJSP com ``fonte="ambos"`` passa o da chamada,
                o mesmo da parte do eproc.

        Returns:
            ``pd.DataFrame`` com os resultados parseados, ou ``int`` quando
                ``count_only=True``. Com ``busca.coluna_data``, a linha que o
                portal devolve com ela fora do intervalo pedido entra num
                ``UserWarning``, uma vez por busca (:func:`_avisar_datas_fora_do_intervalo`).
        """
        # count_only=True: probe leve antes da divisão em janelas (issue #92).
        # auto_chunk soma DataFrames com dedup; count_only soma ints brutos.
        if kwargs.get("count_only", False):
            return busca.contar(pesquisa=pesquisa, paginas=paginas, **kwargs)

        # Lido antes de ``dividir_em_janelas``, que tira as datas de ``kwargs``.
        coluna = busca.coluna_data
        intervalo = (
            (ler_data_usuario(kwargs.get(f"{coluna}_inicio")), ler_data_usuario(kwargs.get(f"{coluna}_fim")))
            if coluna
            else None
        )
        # Lido uma vez por chamada, para a divisão e para o download da janela única.
        fins = fins_da_retomada_ou_da_pasta(fins_da_retomada, kwargs)
        divisao = dividir_em_janelas(
            input_cls=busca.input_cls,
            method_label=f"{type(self).__name__}.{busca.endpoint}()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            fins_da_retomada=fins,
        )
        if divisao is not None:
            resultado = baixar_janelas(busca, *divisao, tribunal=self.tribunal_name)
        else:
            path = busca.download(pesquisa=pesquisa, paginas=paginas, fins_da_retomada=fins, **kwargs)
            # A pasta da retomada fica: é ela que a próxima chamada retoma.
            com_retomada = kwargs.get("retomada") is not None
            resultado = busca.parse(path) if com_retomada else ler_e_apagar_pasta(busca.parse, path)
        if coluna and intervalo:
            _avisar_datas_fora_do_intervalo(resultado, coluna, *intervalo, self.tribunal_name)
        return resultado

    def _busca_cjsg(self) -> BuscaDoEsaj:
        """O ``cjsg`` para o :meth:`_run_search`, pelos ganchos privados da família."""
        return BuscaDoEsaj(
            endpoint="cjsg",
            input_cls=self.INPUT_CJSG,
            dedup_key="cd_acordao",
            download=self._cjsg_download,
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
                  comarca(s); com lista, as de qualquer uma. No TJMS e no TJSP,
                  o ``id`` de nível 1 de ``listar_varas()``. Backend:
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

    def _cjsg_count_only(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None,
        **kwargs: Any,
    ) -> int:
        """Probe leve para ``cjsg(count_only=True)`` — refs #92.

        Faz POST + GET da primeira pagina por janela, extrai ``n_results``
        via :func:`cjsg_n_results` e retorna a soma. ``paginas`` e
        ignorado (count_only sempre olha a pagina 1).

        Multi-janela: se o intervalo ``data_julgamento_*`` excede 1 ano
        e ``auto_chunk=True`` (default), itera janelas disjuntas
        (:func:`iter_date_windows`) e soma. ``auto_chunk=False`` + janela
        > 1 ano levanta :class:`ValueError` (mesmo comportamento do
        caminho normal). Intervalo ``data_publicacao_*`` > 1 ano tambem
        levanta :class:`ValueError` em qualquer ``auto_chunk`` — auto-chunk
        so pivota em ``data_julgamento``, entao publicacao precisa ser
        validada explicitamente para consistencia com o caminho normal.

        **Fail-fast no auto-chunk**: o caminho normal (:func:`~.janelas.baixar_janelas`)
        tenta todas as janelas e levanta
        :class:`~juscraper.core.exceptions.ColetaParcialError` com o parcial;
        este probe usa ``sum()``, e a primeira janela que falha aborta a
        iteracao. Contagem parcial nao tem uso, entao nao vale carrega-la.
        """
        if paginas is not None:
            avisar(
                "paginas e ignorado quando count_only=True (probe sempre olha so a pagina 1).",
                UserWarning,
            )

        # Validacao do schema com max_dias=None — vamos iterar janelas
        # manualmente ou disparar ValueError abaixo conforme auto_chunk.
        # ``conferir_pesquisa=True`` deixa o helper conferir ``pesquisa``;
        # sem ``nullable_pesquisa``
        # porque o caminho normal de cjsg tambem nao aceita pesquisa vazia
        # sem filtro (excecao TJSP, onde a chamada parte com ``pesquisa=""``
        # e seguiria pelo mesmo fluxo do caminho normal).
        input_model = apply_input_pipeline_search(
            self.INPUT_CJSG,
            f"{type(self).__name__}.cjsg(count_only=True)",
            pesquisa=pesquisa,
            paginas=None,
            kwargs=kwargs,
            conferir_pesquisa=True,
            max_dias=None,
            origem_mensagem="O eSAJ",
        )

        di = input_model.data_julgamento_inicio
        df_ = input_model.data_julgamento_fim
        auto_chunk = input_model.auto_chunk
        tipo_decisao = input_model.tipo_decisao

        # ``data_publicacao_*`` existe so em InputCJSGEsajPuro (via
        # DataPublicacaoMixin); InputCJSGTJSP nao herda. ``getattr`` cobre
        # ambos os schemas sem ramo if/else.
        dp_i = getattr(input_model, "data_publicacao_inicio", None)
        dp_f = getattr(input_model, "data_publicacao_fim", None)

        # auto_chunk=False + janela > 1 ano: replicar o ValueError do caminho
        # normal para consistencia. validate_intervalo_datas tolera None.
        # ``data_julgamento`` so quando auto_chunk=False (auto_chunk=True
        # divide em janelas). ``data_publicacao`` sempre, porque auto-chunk
        # nao pivota em publicacao — caminho normal valida nos dois fluxos.
        if not auto_chunk:
            validate_intervalo_datas(
                di, df_, max_anos=ESAJ_JANELA_ANOS, rotulo="data_julgamento", origem="O eSAJ",
            )
        validate_intervalo_datas(
            dp_i, dp_f, max_anos=ESAJ_JANELA_ANOS, rotulo="data_publicacao", origem="O eSAJ",
        )

        def _probe(win_i: str | None, win_f: str | None) -> int:
            body_input = input_model.model_copy(update={
                "data_julgamento_inicio": win_i,
                "data_julgamento_fim": win_f,
            })
            body = self._build_cjsg_body(body_input)
            html = fetch_cjsg_first_page(scraper=self, body=body, tipo_decisao=tipo_decisao)
            return cjsg_n_results(html, tribunal=self.tribunal_name)

        if not auto_chunk or di is None or df_ is None:
            return _probe(di, df_)

        return somar_contagens_por_janela(_probe, di, df_)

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
        # ``fins_da_retomada=None`` explícito: o mesmo nome em ``kwargs`` sai como ``TypeError``, e não passa calado.
        return self._cjsg_download(pesquisa, paginas, diretorio, fins_da_retomada=None, **kwargs)

    def _cjsg_download(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        *,
        fins_da_retomada: Mapping[str, str] | None = None,
        **kwargs: Any,
    ) -> str:
        """O :meth:`cjsg_download` da família, que o :meth:`_run_search` chama sem passar pelo método público.

        ``fins_da_retomada`` é o do :meth:`_run_search`: ``None`` lê o fim aberto da pasta de ``retomada``.
        """
        pesquisa = normalize_pesquisa(pesquisa)

        input_model = apply_input_pipeline_search(
            self.INPUT_CJSG,
            f"{type(self).__name__}.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            max_anos=ESAJ_JANELA_ANOS,
            origem_mensagem="O eSAJ",
            fins_da_retomada=fins_da_retomada,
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

    def listar_relatores(self, *, grau: str = "2") -> "pd.DataFrame":
        """Lista os relatores, com o id aceito pelo filtro ``relator`` de :meth:`cjsg` (popup "Relatores").

        Args:
            grau: ``"2"`` (cjsg, default) ou ``"1"``, os magistrados do ``relator``
                do ``cjpg``, só nos tribunais com ``cjpg`` (TJSP e TJMS).

        Raises:
            ValueError: Quando ``grau`` não está disponível neste tribunal.

        Returns:
            Uma linha por pessoa, colunas ``id`` e ``nome``. No TJSP, o juiz
                do Colégio Recursal tem linha própria ("- Colégio Recursal").

        Examples: Exemplo
            >>> import juscraper as jus
            >>> relatores = jus.scraper("tjsp").listar_relatores()
        """
        return listar_pessoas(self, f"relatores_{grau}")

    def listar_juizes_prolatores(self) -> "pd.DataFrame":
        """Lista os juízes de primeiro grau, com o id aceito pelo filtro ``juiz_prolator`` de :meth:`cjsg`.

        Returns:
            Uma linha por pessoa, colunas ``id`` e ``nome``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> juizes = jus.scraper("tjsp").listar_juizes_prolatores()
        """
        return listar_pessoas(self, "juizes_prolatores_2")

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
