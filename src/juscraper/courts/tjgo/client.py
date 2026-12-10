"""Scraper for the Court of Justice of Goiás (TJGO)."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download as _cjsg_download
from .parse import cjsg_parse as _cjsg_parse
from .schemas import IdInstancia, IdServentiaSubtipo, InputCJSGTJGO
from .sessao import autorizar_sessao, ler_jsessionid

logger = logging.getLogger("juscraper.tjgo")

# Codigos do seletor "Orgao", tambem em ``int``, que o schema converte para ``str``.
IdServentiaSubtipoAceito = IdServentiaSubtipo | Literal[
    0, 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 14, 20, 21, 22,
    26, 27, 34, 35, 36, 37, 39, 41, 42, 43, 44, 45, 46,
    47, 49, 58, 60, 61, 63, 64, 66, 67, 68, 69, 70, 71,
    72, 81, 82, 83,
]


class TJGOScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Goiás.

    A busca de jurisprudência do TJGO (Projudi) tem um widget Cloudflare
    Turnstile. Desde 12/11/2026 (Projudi 3.194.1) o servidor só busca numa
    sessão que passou por ele, e o raspador não resolve o widget: a sessão
    autorizada vem de quem usa, em ``jsessionid`` (ver :meth:`__init__`). Sem
    ela, toda busca volta vazia, e ``cjsg``/``cjsg_download`` emitem
    ``UserWarning`` explicando como autorizar.
    """

    BASE_URL = "https://projudi.tjgo.jus.br/ConsultaJurisprudencia"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=90),
        "formulario": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        sleep_time: float = 1.0,
        *,
        jsessionid: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            jsessionid: Valor inteiro do cookie ``JSESSIONID`` de
                ``projudi.tjgo.jus.br`` numa sessão que passou pelo Cloudflare
                Turnstile, como ``"AbC123.cp09:server-cp09-1"``. Para obtê-lo,
                resolva a verificação na busca de jurisprudência do navegador,
                faça uma busca que traga resultados e copie o cookie. ``None``
                lê a variável de ambiente ``TJGO_JSESSIONID``; sem nenhuma das
                duas, toda busca volta vazia, com ``UserWarning``.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.

        Raises:
            ValueError: Quando ``jsessionid`` (ou ``TJGO_JSESSIONID``) não
                termina em ``:server-<id>``, de onde sai o cookie ``WIDPROP``
                que leva cada pedido ao servidor da sessão.
        """
        self._jsessionid = ler_jsessionid(jsessionid)
        super().__init__("TJGO", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT
        if self._jsessionid is not None:
            autorizar_sessao(session, self._jsessionid)

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        id_instancia: IdInstancia = 0,
        id_area: Literal[0, 1, 2, "0", "1", "2"] = 0,
        id_serventia_subtipo: IdServentiaSubtipoAceito = 0,
        numero_processo: str | None = None,
        tamanho_pagina: int = 10,
        data_publicacao_inicio: str | date | None = None,
        data_publicacao_fim: str | date | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Executa a busca no TJGO e devolve o HTML bruto de cada página.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            HTML bruto de cada página baixada; com ``retomada``, a pasta, que
                :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJGO,
            "TJGOScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_publicacao_inicio=data_publicacao_inicio,
            data_publicacao_fim=data_publicacao_fim,
            id_instancia=id_instancia,
            id_area=id_area,
            id_serventia_subtipo=id_serventia_subtipo,
            numero_processo=numero_processo,
            tamanho_pagina=tamanho_pagina,
        )

        return baixar_com_retomada(
            inp,
            tribunal="TJGO",
            metodo="cjsg",
            baixar=lambda retomada: _cjsg_download(
                inp,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
                sessao_informada=self._jsessionid is not None,
            ),
        )

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas HTML baixadas por :meth:`cjsg_download`.

        Args:
            raw_pages: Lista devolvida por :meth:`cjsg_download`, ou a pasta
                de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, o mesmo DataFrame de :meth:`cjsg`.
        """
        return tabela_da_retomada(raw_pages, _cjsg_parse, tribunal="TJGO", metodo="cjsg")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        id_instancia: IdInstancia = 0,
        id_area: Literal[0, 1, 2, "0", "1", "2"] = 0,
        id_serventia_subtipo: IdServentiaSubtipoAceito = 0,
        numero_processo: str | None = None,
        tamanho_pagina: int = 10,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJGO (Projudi).

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            id_instancia: ``0`` todas / ``15`` Tribunal / ``151``
                Turma de Uniformização e Turmas Recursais, as opções do
                seletor "Instancia" do site. Outro valor levanta
                ``ValidationError``; o 1o grau não está no seletor.
            id_area: ``0`` todas / ``1`` cível / ``2`` criminal.
                Com ``id_instancia=151``, só ``0``, como no formulário do site.
            id_serventia_subtipo: Código do seletor "Orgao" do
                site (por exemplo, ``14`` Câmaras Cíveis, ``20`` Câmaras
                Criminais, ``6`` Turma Recursal Cível e Criminal). ``0`` =
                todos. Código fora da lista, ou que o formulário não oferece
                para a instância e a área escolhidas, levanta ``ValidationError``.
            numero_processo: Filtrar por número CNJ específico.
            tamanho_pagina: Itens por página (default 10).
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJGO`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Backend Projudi mapeia
                  para ``DataInicial`` / ``DataFinal`` no form body.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado, **incluindo**
                ``data_julgamento_inicio`` / ``data_julgamento_fim`` — o backend
                Projudi não expõe filtro de data de julgamento; use
                ``data_publicacao_*`` (canônico para o TJGO).
            ValidationError: Quando um filtro tem formato inválido,
                ``id_instancia`` não é ``0``, ``15`` nem ``151``, ou a
                combinação de ``id_instancia``, ``id_area`` e
                ``id_serventia_subtipo`` não existe no formulário do Projudi.
            PaginaInesperadaError: Quando a página 1 traz resultados sem o
                total ("N resultados encontrados"), por exemplo depois de uma
                mudança de markup do portal, também com ``paginas=1``; quando
                uma resposta não é a página da busca; ou quando uma página
                dentro do total vem sem resultados (o bloqueio do Turnstile no
                meio da paginação) ou repete outra. Subclasse de ``ValueError``;
                com outra página pedida já baixada, vem dentro do
                ``ColetaParcialError``.
            SessaoTJGOExpiradaError: Quando a sessão de ``jsessionid`` venceu
                e o portal abriu outra, antes da busca ou no meio da
                paginação. Sobe como veio, sem ``ColetaParcialError``: repetir
                a chamada não resolve sem uma sessão autorizada de novo.

        Returns:
            DataFrame com as decisões (coluna ``texto`` carrega
                o conteúdo do documento; ``ementa`` não é preenchido).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjgo = jus.scraper("tjgo", jsessionid="AbC123.cp09:server-cp09-1")
            >>> df = tjgo.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJGO` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            id_instancia=id_instancia,
            id_area=id_area,
            id_serventia_subtipo=id_serventia_subtipo,
            numero_processo=numero_processo,
            tamanho_pagina=tamanho_pagina,
            **kwargs,
        ))

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJGO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJGO does not implement cpopg.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJGO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJGO does not implement cposg.")
