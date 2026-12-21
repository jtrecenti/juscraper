"""cjpg do eSAJ (consulta de julgados de primeiro grau), comum a TJSP e TJMS.

Os dois portais usam as mesmas rotas e parâmetros de busca e paginação. O
download fica em :mod:`.cjpg_download`, o parse em :mod:`.cjpg_parse` e os
schemas em :mod:`.schemas` (``InputCJPGEsaj``/``OutputCJPGEsaj``). O limite de
120 caracteres de ``pesquisa`` é do TJSP e fica no schema dele (``INPUT_CJPG``).
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, overload

import numpy as np
import pandas as pd

from ...core.exceptions import ColetaParcialError
from ...utils.params import apply_input_pipeline_search, sem_repetidos
from .base import EsajSearchScraper
from .cjpg_download import cjpg_download as cjpg_download_mod
from .cjpg_download import fetch_cjpg_first_page
from .cjpg_parse import cjpg_ler_paginas, cjpg_n_results, cjpg_parse_manager
from .janelas import ESAJ_JANELA_ANOS, BuscaDoEsaj, baixar_entrada
from .pessoas import MAGISTRADOS_CJPG, PopupDePessoas
from .retomada import ler_pasta_do_esaj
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

        Baixa e lê como :meth:`cjpg_download` e :meth:`cjpg_parse` e remove o
        diretório temporário antes de retornar; se a leitura falha, ou o
        download depois de gravar alguma página, o diretório fica, e o erro
        diz o caminho dele. Cada decisão (``cd_documento``) sai uma vez só,
        ainda que o portal a liste em mais de uma página. Na busca inteira, se
        ainda faltam decisões depois de ``max_passadas``, um ``UserWarning``
        diz quantas.

        O eSAJ aceita até 1 ano entre ``data_julgamento_inicio`` e
        ``data_julgamento_fim``. Com ``auto_chunk`` (o default), o intervalo
        maior é dividido em janelas; com ``count_only=True``, o total é a soma
        das janelas, com as decisões repetidas.

        No TJSP, a busca traz só o que foi decidido no eSAJ, e não o que o
        primeiro grau decide no eproc (o Juizado Especial Cível desde
        31/03/2025, o cível desde 21/07/2025 e a Fazenda Pública de 24/08 a
        16/11/2026); a busca que chega a 31/03/2025, ou que não tem fim, emite
        :class:`~juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning`, uma
        vez por chamada, e o ``fonte`` de
        :meth:`~juscraper.courts.tjsp.client.TJSPScraper.cjpg` busca também
        no eproc. A medição está em ``docs/condutas-dos-sistemas.qmd``.

        Args:
            pesquisa: Termo livre buscado na decisão. Vazio, a busca vai só
                pelos filtros (ex.: as decisões de uma vara num intervalo de
                datas). No TJSP, até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas. Ignorado com
                ``count_only=True``, com ``UserWarning``.
            **kwargs: [Filtros](../filtros.qmd#InputCJPGEsaj) de :class:`InputCJPGEsaj`.

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, ou sem
                termo nem filtro: o eSAJ recusa a busca com "Preencha ao menos
                um campo de pesquisa.".
            ValueError: Quando o intervalo de julgamento passa de 1 ano com
                ``paginas`` (fora de ``count_only``) ou com ``auto_chunk=False``.
            BuscaRecusadaError: Quando o eSAJ recusa a busca mesmo assim; a
                mensagem do portal vai no erro.
            QueryTooLongError: No TJSP, quando ``pesquisa`` passa de 120
                caracteres.
            ColetaParcialError: Quando a coleta para depois de baixar parte
                do resultado, ou parte das páginas baixadas não pode ser lida;
                o que foi lido vai em ``.resultado``.

        Returns:
            Uma linha por decisão, com as colunas de :class:`OutputCJPGEsaj`
                (``id_processo``, ``cd_processo``, ``classe``, ``assunto``,
                ``relator``, ``comarca``, ``foro``, ``vara``,
                ``data_disponibilizacao``, ``decisao``); ``int`` com o total
                de resultados quando ``count_only=True``. ``data_disponibilizacao``
                sai vazia quando o eSAJ grava 30/12/1899, a data que ele põe no
                lugar da que falta.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsp = jus.scraper("tjsp")  # ou o TJMS
            >>> df = tjsp.cjpg("dano moral", paginas=range(1, 3), vara="1-1-1")
            >>> # Só filtros, sem termo:
            >>> df = tjsp.cjpg(paginas=1, classe=12728, assunto=[3607, 5885],
            ...                data_julgamento_inicio="01/01/2024",
            ...                data_julgamento_fim="31/03/2024")
            >>> n = tjsp.cjpg("dano moral", count_only=True)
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
            baixar=self._cjpg_baixar,
            parse=self._cjpg_parse,
            contar=self._cjpg_count_only,
            nullable_pesquisa=True,
        )

    def _cjpg_count_only(self, inp: InputCJPGEsaj) -> int:
        """Probe leve de uma janela para ``cjpg(count_only=True)`` — refs #92.

        Faz o GET inicial da janela em ``inp`` e extrai o total via
        :func:`cjpg_n_results`. A validação e a divisão em janelas ficam em
        :func:`~juscraper.courts._esaj.janelas.dividir_em_janelas` e
        :func:`~juscraper.courts._esaj.janelas.somar_contagens_por_janela`.
        """
        r0 = fetch_cjpg_first_page(
            pesquisa=inp.pesquisa,
            session=self.session,
            u_base=self.BASE_URL,
            classe=inp.classe,
            assunto=inp.assunto,
            vara=inp.vara,
            relator=inp.relator,
            id_processo=inp.id_processo,
            data_inicio=inp.data_julgamento_inicio,
            data_fim=inp.data_julgamento_fim,
            tentativas_no_zero=inp.tentativas_no_zero,
        )
        return cjpg_n_results(r0.content, tribunal=self.tribunal_name)

    def cjpg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """Baixa as páginas HTML brutas do CJPG (sem parsear).

        Recebe os parâmetros de :meth:`cjpg`. Se o download falha depois de
        gravar alguma página, o diretório fica, e o erro leva o caminho dele
        numa nota. No TJSP, as páginas também não trazem o que foi decidido no
        eproc, mas o aviso disso sai só de :meth:`cjpg`.

        Args:
            pesquisa: Termo livre. Default ``""``. No TJSP, até 120 caracteres.
            paginas: Páginas 1-based; ``None`` baixa todas.
            diretorio: Pasta desta chamada, no lugar de :attr:`download_path`.
            **kwargs: Os filtros de :meth:`cjpg`.

        Returns:
            Caminho do diretório onde os HTMLs foram salvos; com ``retomada``,
                a pasta dela, que :meth:`cjpg_parse` lê.
        """
        return self._cjpg_download(pesquisa, paginas, diretorio, **kwargs)

    def _cjpg_download(
        self,
        pesquisa: str = "",
        paginas: int | np.integer | list | range | None = None,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> str:
        """O :meth:`cjpg_download` da família: valida a chamada e baixa por :func:`~.janelas.baixar_entrada`."""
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
        )

        return baixar_entrada(self._busca_cjpg(), inp, tribunal=self.tribunal_name, diretorio=diretorio)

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

        A decisão repetida (``cd_documento``), que a ordem instável do portal
        põe em duas páginas e as novas passadas de :meth:`cjpg_download`
        gravam de novo, sai uma vez, também no ``.resultado`` do erro.

        Args:
            path: Arquivo HTML ou diretório com os arquivos baixados,
                percorrido de forma recursiva, ou a pasta de ``retomada``.

        Returns:
            Uma linha por decisão; vazio quando o diretório não tem arquivo
                HTML ou nenhuma página traz resultados.

        Raises:
            BuscaRecusadaError: Quando o arquivo é a recusa do eSAJ, com a
                mensagem do portal.
            ColetaParcialError: Quando parte das páginas de um diretório não
                pode ser lida; ``.resultado`` traz as demais.
            ValueError: Quando nenhum arquivo do diretório pode ser lido.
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
