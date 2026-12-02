"""Scraper for the Court of Justice of Rio de Janeiro (TJRJ)."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, abrir_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download as _cjsg_download
from .parse import cjsg_parse as _cjsg_parse
from .schemas import Competencia, InputCJSGTJRJ, Origem

# Mais os mesmos codigos em ``int``, que o schema converte para ``str``.
CompetenciaAceita = Competencia | Literal[1, 2, 3]
OrigemAceita = Origem | Literal[1, 2, 3, 4, 5]

logger = logging.getLogger("juscraper.tjrj")


class TJRJScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Rio de Janeiro.

    O formulário de busca do TJRJ mostra um reCAPTCHA, mas o backend não o
    valida: o fluxo inteiro funciona sem resolver nada.
    """

    BASE_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
    }

    def __init__(self, sleep_time: float = 1.0, *, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJRJ", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        ano_inicio: str | int | None = None,
        ano_fim: str | int | None = None,
        competencia: CompetenciaAceita | None = None,
        origem: OrigemAceita = "1",
        *,
        tipo_acordao: bool = True,
        tipo_monocratica: bool = True,
        magistrado_codigo: str | None = None,
        orgao_codigo: str | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas de resultado da busca de jurisprudência do TJRJ.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            A lista bruta de payloads JSON, uma por página, sem parser; com
                ``retomada``, a pasta, que :meth:`cjsg_parse` lê.

        See Also:
            :class:`InputCJSGTJRJ` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
            :meth:`cjsg` — versão high-level que já parseia para DataFrame.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJRJ,
            "TJRJScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            ano_inicio=ano_inicio,
            ano_fim=ano_fim,
            competencia=competencia,
            origem=origem,
            tipo_acordao=tipo_acordao,
            tipo_monocratica=tipo_monocratica,
            magistrado_codigo=magistrado_codigo,
            orgao_codigo=orgao_codigo,
        )

        with abrir_retomada(inp, tribunal="TJRJ", metodo="cjsg") as retomada:
            brutos = _cjsg_download(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada,
            )
        return brutos if retomada is None else retomada.caminho

    def cjsg_parse(self, raw_pages: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê os payloads JSON baixados por :meth:`cjsg_download`.

        Args:
            raw_pages: Lista devolvida por :meth:`cjsg_download`, ou a pasta
                de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, com as colunas descritas em :meth:`cjsg`.
        """
        return tabela_da_retomada(raw_pages, _cjsg_parse)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência (acórdãos + monocráticas) no TJRJ.

        Submete o form ASPX em ``ConsultarJurisprudencia.aspx`` e segue a
        chamada XHR para ``ProcessarConsJurisES.aspx`` que entrega os
        documentos em JSON.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None``
                baixa todas. Default ``None``.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJRJ`
                (todos opcionais; ``None`` = sem filtro):

                * ``ano_inicio`` / ``ano_fim`` (str | int | None): Ano de
                  julgamento. **Granularidade anual é o único filtro de
                  data exposto pelo backend ASPX** — use estes em vez de
                  ``data_julgamento_*``. ``None`` usa o ano mais recente
                  que o form da origem oferece: o corrente, ou 1998 nos
                  Tribunais de Alçada, que vão de 1975 a 1998. Só
                  ``ano_fim`` informado: ``ano_inicio`` vira o ano mais
                  antigo da origem (1975). ``ano_inicio`` posterior a
                  ``ano_fim`` levanta ``ValidationError``. Backend:
                  ``cmbAnoInicio`` / ``cmbAnoFim``.
                * ``competencia`` (CompetenciaAceita | None): ``"1"`` cível / ``"2"``
                  criminal / ``"3"`` fazendária (só na Turma Recursal).
                  ``None`` (default) usa a primeira competência do form da
                  origem: ``"1"`` na 2a instância, no Alçada Cível e na
                  Turma Recursal, ``"2"`` no Alçada Criminal. O Conselho da
                  Magistratura não tem competência: deixe ``None``.
                  Backend: ``cmbCompetencia``.
                * ``origem`` (OrigemAceita): ``"1"`` 2a instância (default) /
                  ``"2"`` Tribunal de Alçada Cível / ``"3"`` Tribunal de
                  Alçada Criminal / ``"4"`` Turma Recursal / ``"5"``
                  Conselho da Magistratura. Backend: ``cmbOrigem``.
                * ``tipo_acordao`` (bool): Inclui acórdãos. Default
                  ``True``. Backend: ``chkAcordao``.
                * ``tipo_monocratica`` (bool): Inclui decisões
                  monocráticas. Default ``True``. Backend: ``chkDecMon``.
                * ``magistrado_codigo`` (str | None): IDs internos do
                  magistrado, separados por vírgula. Backend:
                  ``hfCodMags``.
                * ``orgao_codigo`` (str | None): IDs internos do órgão
                  julgador, separados por vírgula. Backend:
                  ``hfCodOrgs``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado, **incluindo**
                ``data_julgamento_inicio`` / ``data_julgamento_fim`` /
                ``data_publicacao_inicio`` / ``data_publicacao_fim`` — o
                backend ASPX do TJRJ não expõe esses filtros; use
                ``ano_inicio`` / ``ano_fim`` (granularidade anual apenas).
            ValidationError: Quando um filtro tem formato inválido,
                ``ano_inicio`` e posterior a ``ano_fim``, que o portal
                responderia sem resultados, ou ``pesquisa`` está vazia, que o
                formulário não deixa buscar.
            ValueError: Quando ``ano_inicio``, ``ano_fim`` ou ``competencia``
                não é opção do form da ``origem`` pedida (ex.: ``ano_inicio=2020``
                com ``origem="2"``, ou ``competencia="1"`` com ``origem="5"``),
                que o portal responderia com HTTP 500.
            PaginaInesperadaError: O formulário de busca vem sem
                ``__VIEWSTATE``; a resposta de uma página não traz
                ``DocumentosConsulta``; a primeira não traz ``TotalDocs``; ou
                uma página dentro do total vem sem documentos ou repete outra.
                Subclasse de ``ValueError``; com outra página pedida já
                baixada, vem dentro do ``ColetaParcialError``.

        Returns:
            DataFrame com colunas ``processo``, ``classe``,
                ``orgao_julgador``, ``relator``, ``data_julgamento``,
                ``data_publicacao``, ``ementa``, além de ``cod_documento``,
                ``numero_antigo`` e ``tipo_documento``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrj = jus.scraper("tjrj")
            >>> df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024,
            ...                paginas=range(1, 3))

        See Also:
            :class:`InputCJSGTJRJ` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        raw = self.cjsg_download(pesquisa=pesquisa, paginas=paginas, **kwargs)
        return self.cjsg_parse(raw)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJRJ.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJRJ does not implement cpopg.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJRJ.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJRJ does not implement cposg.")
