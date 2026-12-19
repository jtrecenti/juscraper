"""cjpg do eSAJ (consulta de julgados de primeiro grau), comum a TJSP e TJMS.

Os dois portais usam as mesmas rotas e parâmetros de busca e paginação. O
download fica em :mod:`.cjpg_download`, o parse em :mod:`.cjpg_parse` e os
schemas em :mod:`.schemas` (``InputCJPGEsaj``/``OutputCJPGEsaj``). O limite de
120 caracteres de ``pesquisa`` é do TJSP e fica no schema dele (``INPUT_CJPG``).
"""
from __future__ import annotations

import functools
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

import numpy as np
import pandas as pd

from ...core.avisos import avisar
from ...core.exceptions import ColetaParcialError
from ...utils.params import apply_input_pipeline_search, sem_repetidos, validate_intervalo_datas
from .base import EsajSearchScraper
from .cjpg_download import cjpg_download as cjpg_download_mod
from .cjpg_download import fetch_cjpg_first_page
from .cjpg_parse import cjpg_ler_paginas, cjpg_n_results, cjpg_parse_manager
from .janelas import ESAJ_JANELA_ANOS, BuscaDoEsaj, somar_contagens_por_janela
from .pessoas import MAGISTRADOS_CJPG, PopupDePessoas
from .retomada import baixar_no_esaj, ler_pasta_do_esaj
from .schemas import InputCJPGEsaj
from .sentenca import EsajSentencaScraper

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

CHAVE_DA_DECISAO = "cd_documento"
"""A coluna que identifica a decisão do cjpg: o código do documento, do link de inteiro teor (#1089).

O processo (``id_processo``) não serve: um processo tem mais de uma decisão no
cjpg (sentença e embargos de declaração, réus sentenciados em datas
diferentes). Na medição de #1089, 530 decisões de 04/09/2023 eram de 523
processos, e nenhum ``cd_documento`` se repetia entre processos diferentes.
"""


def sem_decisoes_repetidas(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela do cjpg sem a linha que repete outra decisão (``cd_documento``); a linha sem ele fica."""
    return sem_repetidos(tabela, CHAVE_DA_DECISAO)


class EsajCjpgScraper(EsajSentencaScraper):
    """Base eSAJ com ``cjpg`` e o PDF da sentença de cada linha dele (``baixar_sentenca``)."""

    INPUT_CJPG: type[InputCJPGEsaj] = InputCJPGEsaj

    # Alem das arvores de cjsg herdadas de EsajSearchScraper, as de 1o grau
    # (cjpg). Os stems do cjpg sao no SINGULAR (``classeTreeSelect`` etc.),
    # diferente do plural do cjsg. O formulario do cjpg tem as mesmas tres
    # arvores, nas mesmas rotas, no TJSP e no TJMS (samples
    # ``cjpg/results_normal_page_01.html`` dos dois). Refs #228, #487.
    TREE_ENDPOINTS: ClassVar[dict[str, str]] = {
        **EsajSearchScraper.TREE_ENDPOINTS,
        "classes_1": "cjpg/classeTreeSelect.do?campoId=classes",
        "assuntos_1": "cjpg/assuntoTreeSelect.do?campoId=assuntos",
        "varas_1": "cjpg/varasTreeSelect.do?campoId=varas",
    }
    POPUPS_DE_PESSOAS: ClassVar[dict[str, PopupDePessoas]] = {
        **EsajSearchScraper.POPUPS_DE_PESSOAS,
        "relatores_1": MAGISTRADOS_CJPG,
    }

    def listar_varas(self, *, grau: str = "1") -> pd.DataFrame:
        """Lista as varas de primeiro grau disponíveis para filtrar (cjpg).

        Baixa a árvore de varas do eSAJ para descobrir os IDs aceitos pelo
        filtro ``vara`` de :meth:`cjpg`. A árvore agrupa as varas por
        comarca/foro, então ``id_pai``/``caminho`` carregam essa hierarquia.

        Args:
            grau: ``"1"`` (primeiro grau / cjpg). Único valor aceito.

        Raises:
            ValueError: Quando ``grau`` não está disponível.

        Returns:
            Árvore de varas (colunas ``id``, ``nome``,
                ``id_pai``, ``nivel``, ``selecionavel``, ``caminho``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")  # ou o TJMS
            >>> varas = tjsp.listar_varas()
        """
        return self._listar_arvore(f"varas_{grau}")

    # --- cjpg -----------------------------------------------------------
    # A orquestracao (probe count_only -> auto-chunk -> download -> parse)
    # e compartilhada com ``cjsg`` via ``EsajSearchScraper._run_search``
    # (Template Method, #205). Os ganchos privados de download/parse
    # (``cjpg_download.py`` + ``cjpg_parse.py``) entram nele pela
    # ``BuscaDoEsaj`` de :meth:`_busca_cjpg`.

    # Mesmas overloads de ``EsajSearchScraper.cjsg``, pelo ``count_only``.
    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[True],
        **kwargs: Any,
    ) -> int: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: Literal[False],
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        *,
        count_only: bool,
        **kwargs: Any,
    ) -> pd.DataFrame | int: ...

    @overload
    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame: ...

    def cjpg(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame | int:
        """Pesquisa jurisprudência de primeiro grau do tribunal (CJPG).

        Baixa e lê como :meth:`cjpg_download` e :meth:`cjpg_parse`, pelos ganchos
        privados da família (``_cjpg_download`` e ``_cjpg_parse``), e remove
        o diretório temporário antes de retornar. Cada decisão
        (``cd_documento``) sai uma vez só, ainda que o portal a liste em mais
        de uma página. Sem ``paginas``, as decisões distintas são comparadas
        com o total anunciado; se faltam, a busca é percorrida de novo (até
        ``max_passadas``), e um ``UserWarning`` diz quantas ainda faltam depois
        disso. Veja :meth:`cjpg_download`; se a leitura falha, ou o
        download depois de gravar alguma página, o diretório fica, e o erro
        diz o caminho dele. Diferente do CJSG, aqui
        ``pesquisa`` aceita string vazia — o usuário pode buscar só por
        filtros (ex.: todas as decisões de uma vara especifica num
        intervalo de datas).

        No TJSP, a busca traz só o que foi decidido no eSAJ, e não o que o
        primeiro grau decide no eproc (o Juizado Especial Cível desde
        31/03/2025, o cível desde 21/07/2025 e a Fazenda Pública de 24/08 a
        16/11/2026); a busca que chega a 31/03/2025, ou que não tem fim, emite
        :class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`, uma
        vez por chamada; o ``fonte`` do ``cjpg`` do TJSP busca também no eproc
        (:meth:`~juscraper.courts.tjsp.client.TJSPScraper.cjpg`). A medição
        está em ``docs/condutas-dos-sistemas.qmd``.

        Args:
            pesquisa: Termo livre buscado na decisão. Default
                ``""`` (sem termo). No TJSP, limite de 120 caracteres
                (raises ``QueryTooLongError``).
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            **kwargs: Filtros aceitos por :class:`InputCJPGEsaj` (todos
                opcionais; ``None`` = sem filtro):

                * ``classe`` (int | str | list[int | str] | None): ID(s) internos
                  de classe processual. Backend:
                  ``classeTreeSelection.values`` (CSV).
                * ``assunto`` (int | str | list[int | str] | None): ID(s) internos
                  de assunto. Backend: ``assuntoTreeSelection.values``
                  (CSV).
                * ``vara`` (int | str | list[int | str] | None): ID(s) internos de
                  vara, no formato em árvore do eSAJ (ex.: ``"1-1-1"``).
                  Backend: ``varasTreeSelection.values`` (CSV).
                * ``relator`` (int | str | list[int | str] | None): id(s) do
                  magistrado que deu a sentença, a coluna ``id`` de
                  ``listar_relatores(grau="1")``; com lista, traz as decisões
                  de qualquer um deles. Backend: ``dadosConsulta.agentes[<i>].cdAgente``.
                * ``id_processo`` (str | None): Número CNJ formatado para
                  filtrar uma instância especifica. Normalizado via
                  :func:`clean_cnj` antes do envio.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de julgamento.
                  Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``auto_chunk`` (bool): Default ``True``. Quando o
                  intervalo ``data_julgamento_*`` excede 1 ano,
                  divide internamente em janelas, baixa cada uma e
                  concatena com dedup por ``cd_documento``. Veja a seção
                  "Auto-chunking" abaixo.
                * ``count_only`` (bool): Default ``False``. Se ``True``,
                  faz só o GET inicial, extrai o total de resultados via
                  ``cjpg_n_results`` e retorna ``int`` em vez de
                  ``pd.DataFrame``. Útil pra estimar wall-clock antes de
                  coleta longa (issue #92). Com ``auto_chunk=True`` +
                  janela > 1 ano, itera janelas disjuntas e soma —
                  soma bruta (sem dedup por ``cd_documento``). ``paginas``
                  e ignorado (emite ``UserWarning``).
                * ``max_passadas`` (int): Default ``3``, de 1 a 10. Na busca
                  inteira (sem ``paginas``, ``retomada`` nem ``count_only``),
                  as decisões distintas (``cd_documento``) são comparadas com
                  o total anunciado; se faltam, a busca é aberta e percorrida
                  de novo, até chegar ao total, até uma passada inteira não
                  trazer nada novo ou até ``max_passadas`` passadas, contando
                  a primeira. Com a conta fechada na primeira, não há nova
                  passada. ``1`` desliga as novas passadas. O portal embaralha
                  a ordem das sentenças entre as páginas (#1089).
                * ``tentativas_no_zero`` (int): Default ``5``, de 1 a 10.
                  Consultas à busca que volta "Não foi encontrado nenhum
                  resultado", contando a primeira, em todos os caminhos
                  (também ``paginas``, ``retomada`` e ``count_only``). A
                  segunda sai 10 s depois, e as seguintes, com pausas de 30,
                  60, 90 s, enquanto a busca volta zero. Se o último zero
                  chega demorado (25 s ou mais, o tempo estourado do
                  portal), emite ``UserWarning``. ``1`` desliga a
                  confirmação (#1089).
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
            ValidationError: Quando um filtro tem formato inválido, ou sem
                termo nem filtro: o eSAJ recusa a busca com "Preencha ao menos
                um campo de pesquisa.".
            BuscaRecusadaError: Quando o eSAJ recusa a busca mesmo assim; a
                mensagem do portal vai no erro.
            QueryTooLongError: No TJSP, quando ``pesquisa`` excede 120 chars.
            ColetaParcialError: Quando parte das páginas baixadas não pode
                ser lida; ``.resultado`` traz o DataFrame das páginas lidas, e
                a mensagem, a pasta em que os arquivos baixados ficaram. Ver
                :func:`~juscraper.courts._esaj.cjpg_parse.cjpg_parse_manager`.

        Returns:
            Resultados parseados (colunas conforme
                :class:`OutputCJPGEsaj` — ``id_processo``, ``cd_processo`` e
                campos extras emitidos pelo parser via ``extra='allow'`` —
                ``classe``, ``assunto``, ``relator``, ``comarca``,
                ``foro``, ``vara``, ``data_disponibilizacao``, ``decisao``);
                ``int`` com o total de resultados quando ``count_only=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")  # ou o TJMS
            >>> # Busca textual + filtro de vara:
            >>> df = tjsp.cjpg("dano moral", paginas=range(1, 3),
            ...                vara="1-1-1")
            >>> # So filtros (sem termo) — IDs como int ou list:
            >>> df = tjsp.cjpg(paginas=1, classe=12728, assunto=[3607, 5885],
            ...                data_julgamento_inicio="01/01/2024",
            ...                data_julgamento_fim="31/03/2024")
            >>> # Estimativa pre-scraping (issue #92):
            >>> n = tjsp.cjpg("dano moral", count_only=True)

        See Also:
            :class:`~juscraper.courts._esaj.schemas.InputCJPGEsaj` —
            schema pydantic e a fonte da verdade dos filtros aceitos.

        Auto-chunking (issue #130):
            Se ``auto_chunk=True`` (default herdado de
            :class:`~juscraper.schemas.AutoChunkMixin`) e o intervalo
            ``data_julgamento_*`` exceder 1 ano, a busca é dividida em
            janelas internas, baixadas e concatenadas com dedup por
            ``cd_documento`` (antes, ``id_processo``, que deixava só a primeira
            decisão do processo com decisões em janelas diferentes). Janela que falha levanta
            :class:`~juscraper.core.exceptions.ColetaParcialError`, com as
            janelas que passaram em ``.resultado``. ``auto_chunk=True`` + ``paginas != None``
            em janela > 1 ano e :class:`ValueError`.
        """
        # Orquestracao (probe count_only -> auto-chunk -> download -> parse
        # -> cleanup) compartilhada com ``cjsg`` via ``_run_search`` (#205).
        return self._run_search(self._busca_cjpg(), pesquisa=pesquisa, paginas=paginas, kwargs=kwargs)

    def _busca_cjpg(self) -> BuscaDoEsaj:
        """O ``cjpg`` para o :meth:`_run_search`, pelos ganchos privados da família."""
        return BuscaDoEsaj(
            endpoint="cjpg",
            input_cls=self.INPUT_CJPG,
            dedup_key=CHAVE_DA_DECISAO,
            download=self._cjpg_download,
            baixar=self._cjpg_baixar,
            parse=self._cjpg_parse,
            contar=self._cjpg_count_only,
        )

    def _cjpg_count_only(
        self,
        pesquisa: str,
        paginas: int | np.integer | list | range | None,
        **kwargs: Any,
    ) -> int:
        """Probe leve para ``cjpg(count_only=True)`` — refs #92.

        Faz o GET inicial por janela, extrai ``n_results`` via
        :func:`cjpg_n_results` e retorna a soma. ``paginas`` é ignorado.

        Multi-janela: se o intervalo ``data_julgamento_*`` excede 1 ano
        e ``auto_chunk=True``, itera janelas disjuntas via
        :func:`iter_date_windows`. ``auto_chunk=False`` + janela > 1 ano
        levanta :class:`ValueError` (consistencia com caminho normal).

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

        inp = apply_input_pipeline_search(
            self.INPUT_CJPG,
            f"{type(self).__name__}.cjpg(count_only=True)",
            pesquisa=pesquisa,
            paginas=None,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
            max_dias=None,
            origem_mensagem="O eSAJ",
        )
        auto_chunk = inp.auto_chunk
        di = inp.data_julgamento_inicio
        df_ = inp.data_julgamento_fim

        if not auto_chunk:
            validate_intervalo_datas(
                di, df_, max_anos=ESAJ_JANELA_ANOS, rotulo="data_julgamento", origem="O eSAJ",
            )

        def _probe(win_i: str | None, win_f: str | None) -> int:
            r0 = fetch_cjpg_first_page(
                pesquisa=inp.pesquisa,
                session=self.session,
                u_base=self.BASE_URL,
                classe=inp.classe,
                assunto=inp.assunto,
                vara=inp.vara,
                relator=inp.relator,
                id_processo=inp.id_processo,
                data_inicio=win_i,
                data_fim=win_f,
                tentativas_no_zero=inp.tentativas_no_zero,
            )
            return cjpg_n_results(r0.content, tribunal=self.tribunal_name)

        if not auto_chunk or di is None or df_ is None:
            return _probe(di, df_)

        return somar_contagens_por_janela(_probe, di, df_)

    def cjpg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJPG (sem parsear).

        Delega a normalização de ``pesquisa`` ao pipeline (via
        ``conferir_pesquisa=True`` + ``nullable_pesquisa=True`` —
        CJPG admite busca aberta com ``pesquisa=""``). Aceita os mesmos parâmetros de
        :meth:`cjpg`; veja lá a lista completa. Se o download falha depois de
        gravar alguma página, o diretório fica, e o erro leva o caminho dele
        numa nota. No TJSP, as páginas também não trazem o que foi decidido no
        eproc, mas o aviso disso sai só de :meth:`cjpg`.

        Args:
            pesquisa: Termo livre. Default ``""``. No TJSP, limite
                de 120 chars.
            paginas: Páginas 1-based;
                ``None`` baixa todas. Default ``None``.
            diretorio: Sobrescreve :attr:`download_path`
                para esta única chamada. Default ``None``.
            **kwargs: Mesmos filtros aceitos por :meth:`cjpg` (validados
                por :class:`InputCJPGEsaj`).

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, ou sem
                termo nem filtro, como em :meth:`cjpg`.
            BuscaRecusadaError: Quando o eSAJ recusa a busca mesmo assim.
            QueryTooLongError: No TJSP, quando ``pesquisa`` excede 120 chars.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjpg_parse` lê.
        """
        # ``fins_da_retomada=None`` explícito: o mesmo nome em ``kwargs`` sai como ``TypeError``, e não passa calado.
        return self._cjpg_download(pesquisa, paginas, diretorio, fins_da_retomada=None, **kwargs)

    def _cjpg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        *,
        fins_da_retomada: Mapping[str, str] | None = None,
        **kwargs: Any,
    ) -> str:
        """O :meth:`cjpg_download` da família, que o :meth:`_run_search` chama sem passar pelo método público.

        ``fins_da_retomada`` é o do :meth:`_run_search`: ``None`` lê o fim aberto da pasta de ``retomada``.
        """
        inp = apply_input_pipeline_search(
            self.INPUT_CJPG,
            f"{type(self).__name__}.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            nullable_pesquisa=True,
            max_anos=ESAJ_JANELA_ANOS,
            origem_mensagem="O eSAJ",
            fins_da_retomada=fins_da_retomada,
        )

        return baixar_no_esaj(
            inp,
            tribunal=self.tribunal_name,
            metodo="cjpg",
            baixar=functools.partial(self._cjpg_baixar, inp, diretorio=diretorio),
        )

    def _cjpg_baixar(self, inp: InputCJPGEsaj, retomada: Retomada | None, diretorio: str | Path | None = None) -> str:
        """O download do cjpg com a entrada validada: as páginas HTML ou, com ``retomada``, a pasta (ou parte) dela."""
        return cjpg_download_mod(
            pesquisa=inp.pesquisa,
            session=self.session,
            u_base=self.BASE_URL,
            download_path=str(diretorio or self.download_path),
            sleep_time=self.sleep_time,
            classe=inp.classe,
            assunto=inp.assunto,
            vara=inp.vara,
            relator=inp.relator,
            id_processo=inp.id_processo,
            data_inicio=inp.data_julgamento_inicio,
            data_fim=inp.data_julgamento_fim,
            paginas=inp.paginas_normalizadas,
            tribunal=self.tribunal_name,
            retomada=retomada,
            max_passadas=inp.max_passadas,
            tentativas_no_zero=inp.tentativas_no_zero,
        )

    def cjpg_parse(self, path: str | Path) -> pd.DataFrame:
        """Lê os arquivos HTML baixados por :meth:`cjpg_download`, ou a pasta de ``retomada``.

        Página que falha num diretório levanta ``ColetaParcialError``, com o
        DataFrame das demais em ``.resultado``. Ver :func:`cjpg_parse_manager`.
        A decisão repetida (``cd_documento``), que a ordem instável do portal
        põe em duas páginas e as novas passadas de :meth:`cjpg_download`
        gravam de novo, sai, no resultado e no ``.resultado`` do erro.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados,
                percorrido de forma recursiva, ou a pasta de ``retomada``
                que :meth:`cjpg_download` devolve.

        Returns:
            Uma linha por decisão; vazio quando o diretório não tem arquivo
                HTML ou nenhuma página traz resultados.

        Raises:
            BuscaRecusadaError: O arquivo é a recusa do eSAJ, com a mensagem
                do portal; num diretório, a falha da página vai para o
                ``ColetaParcialError`` ou o ``ValueError`` de
                :func:`cjpg_parse_manager`.
            ColetaParcialError: Parte das páginas de um diretório não pôde ser
                lida; ``.resultado`` traz as demais, sem decisão repetida.
        """
        return self._cjpg_parse(path)

    def _cjpg_parse(self, path: str | Path) -> pd.DataFrame:
        """O :meth:`cjpg_parse` da família, que o :meth:`_run_search` chama sem passar pelo método público."""
        try:
            tabela = ler_pasta_do_esaj(
                path, cjpg_ler_paginas, cjpg_parse_manager, tribunal=self.tribunal_name, metodo="cjpg",
            )
        except ColetaParcialError as erro:
            erro.ajustar_resultado(sem_decisoes_repetidas)
            raise
        return sem_decisoes_repetidas(tabela)
