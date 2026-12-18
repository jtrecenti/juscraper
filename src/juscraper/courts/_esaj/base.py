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
import shutil
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any, ClassVar, Literal, cast, overload

import numpy as np
import pandas as pd
import requests
from pydantic import BaseModel, ValidationError

from ...core.avisos import avisar
from ...core.http import USER_AGENT_DO_JUSCRAPER, HTTPScraper, RequestPolicy
from ...core.parse_utils import ler_data_br
from ...utils.pagination.retomada import (
    Retomada,
    fins_abertos_da_pasta,
)
from ...utils.params import (
    apply_input_pipeline_search,
    converter_intervalo_usuario,
    fill_open_ended_dates,
    iter_date_windows,
    juntar_janelas,
    ler_data_usuario,
    normalize_datas,
    normalize_pesquisa,
    pop_datas_canonicas,
    raise_on_extra_kwargs,
    recusar_paginas_na_divisao,
    to_br_date,
    validate_intervalo_datas,
)
from .download import (
    citar_pasta,
    download_cjsg_pages,
    fetch_cjsg_first_page,
)
from .forms import build_cjsg_form_body
from .parse import (
    CJSG_RESULTADOS_POR_PAGINA,
    cjsg_ler_paginas,
    cjsg_n_results,
    cjsg_parse_manager,
    parse_arvore,
)
from .pessoas import JUIZES_PROLATORES_CJSG, RELATORES_CJSG, PopupDePessoas, listar_pessoas
from .retomada import JanelasNaRetomada, baixar_no_esaj, ler_pasta_do_esaj
from .schemas import InputCJSGEsajBase, InputCJSGEsajPuro

logger = logging.getLogger("juscraper._esaj.base")

# Janela do auto-chunk em anos de calendário. O eSAJ aceita
# ``fim < inicio + 1 ano`` e responde 404 em ``trocaDePagina.do`` fora
# disso (probe TJAC 2026-10: 01/01/2013-01/01/2014 falha; 01/03/2015-
# 29/02/2016 passa). Em dias fixos o limite varia entre 364 e 365 conforme o
# intervalo contenha 29/02, e 366 gerava janelas sempre recusadas. A mesma
# regra trava ``auto_chunk=False`` e ``data_publicacao_*`` (probe TJAC 2026-10:
# publicacao 01/01/2013-01/01/2014 tambem da 404).
ESAJ_JANELA_ANOS = 1


# Ligado enquanto :func:`run_auto_chunk` baixa uma de suas janelas: a data de
# cada linha é conferida contra o intervalo de quem chamou, uma vez, e não
# contra a janela interna, cujos limites o usuário não pediu.
_DENTRO_DA_DIVISAO: ContextVar[bool] = ContextVar("_DENTRO_DA_DIVISAO", default=False)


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


def _normalize_auto_chunk_dates(
    input_cls: type[BaseModel],
    kwargs: dict,
) -> tuple[dict[str, Any], str, bool]:
    """Normalize and coerce dates without consuming the caller's ``kwargs``."""
    date_format = getattr(input_cls, "BACKEND_DATE_FORMAT", "%d/%m/%Y")
    schema_field_names = set(input_cls.model_fields)
    has_data_publicacao = {
        "data_publicacao_inicio",
        "data_publicacao_fim",
    }.issubset(schema_field_names)

    # ``normalize_datas`` sees a copy created by ``**kwargs``, leaving the caller's dictionary intact.
    sniff = normalize_datas(**kwargs)

    # Antes do preenchimento: o limite ilegível não ganha o outro lado nem o aviso de "assumindo".
    # ``data_publicacao`` só no schema que a declara; nos demais, sai como ``extra_forbidden``.
    converter_intervalo_usuario(sniff, "data_julgamento", date_format)
    if has_data_publicacao:
        converter_intervalo_usuario(sniff, "data_publicacao", date_format)

    return sniff, date_format, has_data_publicacao


def _propagate_auto_chunk_noop_dates(kwargs: dict, sniff: dict[str, Any]) -> None:
    """Canonicalize dates in ``kwargs`` before the downstream noop path."""
    kwargs["data_julgamento_inicio"] = sniff["data_julgamento_inicio"]
    kwargs["data_julgamento_fim"] = sniff["data_julgamento_fim"]
    for key in ("data_publicacao_inicio", "data_publicacao_fim"):
        if sniff.get(key) is not None:
            kwargs[key] = sniff[key]


def somar_contagens_por_janela(probe: Callable[[str | None, str | None], int], di: str, df_: str) -> int:
    """Soma ``probe`` nas janelas do eSAJ e diz, no erro, qual janela falhou.

    ``count_only`` para na primeira falha (contagem parcial nao tem uso), mas
    sem a nota o usuario receberia um 404 cru sem saber que datas repetir.
    """
    total = 0
    for win_i, win_f in iter_date_windows(di, df_, max_anos=ESAJ_JANELA_ANOS):
        try:
            total += probe(win_i, win_f)
        except Exception as exc:
            exc.add_note(f"count_only: falhou a janela de {win_i} a {win_f}.")
            raise
    return total


def _janelas_do_par_completo(
    sniff: dict, rotulos: tuple[str, ...], date_format: str, fins_da_retomada: Mapping[str, str]
) -> tuple[list[tuple[str | None, str | None]], list[str]]:
    """As janelas do auto-chunk, pelo par de datas completo, e os ``*_fim`` que a chamada deixou abertos.

    O par completo decide as janelas, sem aviso e sem mexer em ``sniff``: a
    busca de uma janela só segue com o par aberto, e o pipeline do download o
    completa, avisa uma vez e leva o fim à pasta da retomada. Completar ANTES
    de ``iter_date_windows``: com ``_inicio`` ``None`` e ``_fim`` preenchido,
    ele faria passthrough e o auto-chunk pularia exatamente o caso que precisa
    dividir. A publicação não é dividida: é validada aqui, antes das janelas,
    para o ``ValueError`` sair limpo em vez de repetir em cada janela e virar
    ``ColetaParcialError`` "N de N janelas falharam".
    """
    abertos = [
        f"{rotulo}_fim" for rotulo in rotulos
        if sniff.get(f"{rotulo}_fim") is None and sniff.get(f"{rotulo}_inicio") is not None
    ]
    completo = dict(sniff)
    for rotulo in rotulos:
        fill_open_ended_dates(
            completo, formato=date_format, rotulo=rotulo, fim_da_retomada=fins_da_retomada.get(f"{rotulo}_fim"),
            aviso=False,
        )
    if "data_publicacao" in rotulos:
        validate_intervalo_datas(
            completo["data_publicacao_inicio"], completo["data_publicacao_fim"], max_anos=ESAJ_JANELA_ANOS,
            formato=date_format, rotulo="data_publicacao", origem="O eSAJ",
        )
    janelas = list(
        iter_date_windows(
            completo["data_julgamento_inicio"], completo["data_julgamento_fim"], max_anos=ESAJ_JANELA_ANOS
        )
    )
    return janelas, abertos


def run_auto_chunk(  # noqa: PLR0913 - recebe a chamada antes do schema, sem inp, e o endpoint
    *,
    method: Callable[..., pd.DataFrame],
    method_label: str,
    input_cls: type[BaseModel],
    dedup_key: str,
    pesquisa: str,
    paginas: object,
    kwargs: dict,
    janelas_na_retomada: JanelasNaRetomada | None = None,
) -> pd.DataFrame | None:
    """Divide a busca do eSAJ em janelas anuais, depois de validar os filtros uma única vez antes da divisão.

    Remove ``auto_chunk`` de ``kwargs``. Se não houver divisão, devolve ``None``
    e deixa as datas normalizadas para o download. Senão, cada janela recebe
    os mesmos filtros de publicação. Com retomada, o fim aberto é o da
    primeira sessão e cada janela grava numa parte da mesma pasta.
    """
    auto_chunk = kwargs.pop("auto_chunk", True)
    if not auto_chunk:
        return None

    sniff, date_format, has_data_publicacao = _normalize_auto_chunk_dates(input_cls, kwargs)
    rotulos = ("data_julgamento", "data_publicacao") if has_data_publicacao else ("data_julgamento",)
    # Com retomada, o fim aberto é o que a primeira sessão da pasta preencheu, e não hoje.
    fins_da_retomada = fins_abertos_da_pasta(kwargs.get("retomada"))
    windows, abertos = _janelas_do_par_completo(sniff, rotulos, date_format, fins_da_retomada)
    if len(windows) <= 1:
        _propagate_auto_chunk_noop_dates(kwargs, sniff)
        return None

    # A busca dividida completa o par aqui, com o ``UserWarning`` uma vez, e não em cada janela.
    for rotulo in rotulos:
        fill_open_ended_dates(
            sniff, formato=date_format, rotulo=rotulo, fim_da_retomada=fins_da_retomada.get(f"{rotulo}_fim")
        )
    dj_i = sniff["data_julgamento_inicio"]
    dj_f = sniff["data_julgamento_fim"]

    pop_datas_canonicas(kwargs)
    extras = {
        k: v for k, v in sniff.items()
        if v is not None and not k.startswith("data_julgamento")
    }

    try:
        inp = input_cls(
            pesquisa=pesquisa,
            paginas=paginas,
            data_julgamento_inicio=dj_i,
            data_julgamento_fim=dj_f,
            **extras,
            **kwargs,
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method_label)
        raise

    recusar_paginas_na_divisao(paginas, max_anos=ESAJ_JANELA_ANOS)
    if janelas_na_retomada is not None and getattr(inp, "retomada", None) is not None:
        inp.registrar_fins_abertos({fim: sniff[fim] for fim in abertos})  # type: ignore[attr-defined]
        return janelas_na_retomada.baixar(inp, windows)

    def _fetch(win_i: str | None, win_f: str | None) -> pd.DataFrame:
        dentro = _DENTRO_DA_DIVISAO.set(True)
        try:
            return method(
                pesquisa=pesquisa,
                paginas=None,
                data_julgamento_inicio=win_i,
                data_julgamento_fim=win_f,
                auto_chunk=False,
                **extras,
                **kwargs,
            )
        finally:
            _DENTRO_DA_DIVISAO.reset(dentro)

    return juntar_janelas(_fetch, windows, dedup_key)


def _ler_e_apagar_pasta(parse: Callable[[str], pd.DataFrame], path: str) -> pd.DataFrame:
    """Lê a pasta baixada e a apaga, menos quando a leitura levanta.

    A pasta fica para abrir ou reler a página perdida, também na interrupção
    manual no meio da leitura, que perderia as páginas já baixadas. O erro
    de :func:`~juscraper.courts._esaj.parse.ler_diretorio` já traz o caminho
    absoluto dela; os demais o recebem numa nota.
    """
    try:
        tabela = parse(path)
    except BaseException as erro:
        citar_pasta(erro, path)
        raise
    shutil.rmtree(path, ignore_errors=True)
    return tabela


HEADERS_DO_ESAJ: Mapping[str, str] = MappingProxyType({
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "User-Agent": USER_AGENT_DO_JUSCRAPER,
})
"""Os headers de todo pedido do raspador ao eSAJ (``headers_por_perfil`` de :class:`EsajSearchScraper`)."""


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

    def _run_search(  # noqa: PLR0913 - recebe a chamada antes do schema, sem inp, e o endpoint
        self,
        *,
        endpoint: Literal["cjsg", "cjpg"],
        input_cls: type[BaseModel],
        dedup_key: str,
        pesquisa: str,
        paginas: int | np.integer | list | range | None,
        kwargs: dict,
        coluna_data: str | None = None,
    ) -> pd.DataFrame | int:
        """Template Method que orquestra um endpoint de busca eSAJ (refs #205).

        Compartilhado por :meth:`cjsg` e :meth:`EsajCjpgScraper.cjpg`. O fluxo —
        probe ``count_only`` -> auto-chunk -> download -> parse -> cleanup do
        diretorio temporario — e identico entre os dois endpoints. O que
        diverge (schema, chave de dedup, metodos de
        download/parse/count) entra por parametro ou e resolvido por nome via
        ``getattr``, mantendo este metodo agnostico a HTTP e parsing.

        Args:
            endpoint: ``"cjsg"`` ou ``"cjpg"`` — o vocabulario que esta
                infra sabe orquestrar, nao a capability por tribunal (quais
                endpoints cada scraper expoe depende da presenca do metodo:
                ``cjpg`` vem de :class:`~juscraper.courts._esaj.cjpg.EsajCjpgScraper`). Resolve os hooks
                ``<endpoint>_download``, ``<endpoint>_parse`` e
                ``_<endpoint>_count_only`` por ``getattr(self, ...)``.
            input_cls: Schema pydantic do endpoint (``INPUT_CJSG`` /
                ``INPUT_CJPG``), repassado ao auto-chunk.
            dedup_key: Coluna usada para deduplicar resultados cross-janela no
                auto-chunk (``cd_acordao`` no cjsg, ``cd_documento`` no cjpg).
            pesquisa: Termo de busca, repassado ao endpoint.
            paginas: Paginas 1-based; ``None`` busca todas.
            kwargs: Filtros do endpoint, ainda nao validados; com
                ``count_only=True``, so conta os resultados.
            coluna_data: Coluna de data filtrada por ``<coluna_data>_inicio``
                e ``_fim``. A linha que o portal devolve com ela fora do
                intervalo pedido entra num ``UserWarning``, uma vez por busca
                (:func:`_avisar_datas_fora_do_intervalo`). ``None`` não confere.

        Returns:
            ``pd.DataFrame`` com os resultados parseados, ou ``int`` quando
                ``count_only=True``.
        """
        # As janelas do auto-chunk voltam por aqui: o aviso e a conferência das datas valem para a busca pública.
        busca_publica = not _DENTRO_DA_DIVISAO.get()
        if busca_publica:
            self._avisar_cobertura(endpoint, kwargs)
        # count_only=True: probe leve antes do run_auto_chunk (issue #92).
        # auto_chunk soma DataFrames com dedup; count_only soma ints brutos.
        if kwargs.get("count_only", False):
            count_probe: Callable[..., int] = getattr(self, f"_{endpoint}_count_only")
            return count_probe(pesquisa=pesquisa, paginas=paginas, **kwargs)

        # Lido antes de ``run_auto_chunk``, que tira as datas de ``kwargs``.
        intervalo = (
            (ler_data_usuario(kwargs.get(f"{coluna_data}_inicio")), ler_data_usuario(kwargs.get(f"{coluna_data}_fim")))
            if coluna_data and busca_publica
            else None
        )
        download: Callable[..., str] = getattr(self, f"{endpoint}_download")
        parse: Callable[[str], pd.DataFrame] = getattr(self, f"{endpoint}_parse")
        chunked = run_auto_chunk(
            method=getattr(self, endpoint),
            method_label=f"{type(self).__name__}.{endpoint}()",
            input_cls=input_cls,
            dedup_key=dedup_key,
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            janelas_na_retomada=JanelasNaRetomada(
                self.tribunal_name, endpoint, getattr(self, f"_{endpoint}_baixar"), parse, dedup_key
            ),
        )
        if chunked is not None:
            resultado = chunked
        else:
            path = download(pesquisa=pesquisa, paginas=paginas, **kwargs)
            # A pasta da retomada fica: é ela que a próxima chamada retoma.
            resultado = parse(path) if kwargs.get("retomada") is not None else _ler_e_apagar_pasta(parse, path)
        if coluna_data and intervalo:
            _avisar_datas_fora_do_intervalo(resultado, coluna_data, *intervalo, self.tribunal_name)
        return resultado

    def _avisar_cobertura(self, endpoint: Literal["cjsg", "cjpg"], filtros: Mapping[str, Any]) -> None:
        """Gancho: avisa quando parte das decisões pedidas não está no eSAJ; na família, não avisa.

        Chamado por :meth:`_run_search` uma vez por busca, antes da contagem e da
        divisão em janelas, com os filtros ainda sem validação: o aviso sai no
        começo da coleta longa, e também antes do erro da entrada que o schema
        recusa. O TJSP o usa para as decisões dadas no eproc.
        """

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

        Delega para :meth:`cjsg_download` + :meth:`cjsg_parse` e remove o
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
                * ``comarca`` (int | str | None): ID interno da comarca (uma
                  só, não aceita lista). No TJMS e no TJSP, é o ``id`` de
                  nível 1 de ``listar_varas()``. Backend:
                  ``dados.comarcas[0].cdComarca``.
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
        return self._run_search(
            endpoint="cjsg",
            input_cls=self.INPUT_CJSG,
            dedup_key="cd_acordao",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            coluna_data="data_julgamento",
        )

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

        **Fail-fast no auto-chunk**: o caminho normal (:func:`run_auto_chunk`)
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
