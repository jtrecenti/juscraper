"""Scraper do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

from collections.abc import Mapping
from functools import partial
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, Retomada, tabela_da_retomada

from .download import PRODUCTION_API_URL, _get_api_config, baixar_cjsg, montar_busca
from .parse import cjsg_tabela
from .schemas import InputCJSGTJMT


class TJMTScraper(CjsgDownloadScraper[InputCJSGTJMT]):
    """Scraper do Tribunal de Justiça do Estado de Mato Grosso (TJMT)."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJMT

    BASE_URL = PRODUCTION_API_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "configuracao": RequestPolicy(timeout=30),
        "busca": RequestPolicy(timeout=60, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJMT", sleep_time=sleep_time, politica=politica)
        self._api_config: dict[str, str] = {"api_url": PRODUCTION_API_URL}

    def _get_cached_api_config(self, *, force_refresh: bool = False) -> dict[str, str]:
        """A configuração da API em cache: ``PRODUCTION_API_URL`` sem token até a primeira recusa.

        ``force_refresh=True`` (depois de um 401/403) a lê no portal. A
        leitura não envia o token em cache: ``headers={"token": None}`` o
        retira só dessas requisições, sem mexer na sessão.
        """
        if force_refresh:
            sem_token = {"token": None}  # nosec B105  # remove o header, não é senha
            self._api_config = _get_api_config(partial(self._request_with_retry, headers=sem_token))
        return self._api_config

    def _baixar_cjsg(self, inp: InputCJSGTJMT, retomada: Retomada | None) -> list:
        busca = montar_busca(
            inp,
            request_fn=self._request_with_retry,
            session=self.session,
            api_config_provider=self._get_cached_api_config,
            sleep_time=self.sleep_time,
        )
        return baixar_cjsg(inp, busca, retomada=retomada)

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada, tipo_consulta: str = "Acordao") -> pd.DataFrame:
        """Converte as respostas de :meth:`cjsg_download` no DataFrame de :meth:`cjsg`.

        Args:
            resultados_brutos: Respostas JSON brutas, uma por
                página, ou a pasta de ``retomada``, cujas tabelas são
                juntadas.
            tipo_consulta: ``"Acordao"`` ou ``"DecisaoMonocratica"``.
                Mantido por compatibilidade; a resposta da API já traz o
                tipo de cada documento.

        Returns:
            O mesmo DataFrame de :meth:`cjsg`, uma linha por documento, com
                as colunas de ``CJSG_COLUMNS`` e as datas descritas lá. Sem
                resultados, sai vazio com as mesmas colunas.
        """
        return tabela_da_retomada(
            resultados_brutos, partial(cjsg_tabela, tipo_consulta=tipo_consulta), tribunal="TJMT", metodo="cjsg",
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJMT (acórdãos ou decisões monocráticas).

        Delega para :meth:`cjsg_download` e :meth:`cjsg_parse`. Consulta a
        API sem token: desde dezembro de 2026, o portal não o publica e a API
        responde sem ele. Se a API recusar a consulta (HTTP 401 ou 403), lê a
        configuração pública do portal (URL da API e, se houver, token) nos
        scripts de ``jurisprudencia.tjmt.jus.br``, repete a consulta e
        reutiliza a configuração nas buscas seguintes da instância; se a
        recusa persistir, propaga ``requests.HTTPError`` ou
        ``RetryExhaustedError``.

        A API devolve no máximo os 10.000 primeiros resultados de uma
        consulta; páginas além desse teto respondem HTTP 500. Com
        ``paginas=None``, a busca maior é dividida por data de publicação e
        vem inteira (ver ``auto_chunk``).

        Args:
            pesquisa: Termo livre buscado no documento.
            paginas: Páginas 1-based; ``None``
                baixa todas (ver ``auto_chunk``). Página pedida além do teto
                de 10.000 resultados levanta ``ValueError``.
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``tipo_consulta`` (Literal["Acordao", "DecisaoMonocratica"]): ``"Acordao"`` (default) ou
                  ``"DecisaoMonocratica"``.
                * ``relator`` (str | None): Nome do relator. A API casa só o nome
                  exato; acentos, espaços repetidos e caixa são normalizados
                  (``"João da Silva"`` vai como ``"JOAO DA SILVA"``). A API
                  atual não aceita mais o identificador numérico, que é
                  rejeitado antes da rede. Nome com vírgula levanta
                  ``ValidationError``, porque a API a lê como separador e somaria
                  os resultados de cada parte. ``None`` não filtra.
                * ``orgao_julgador`` (str | None): Nome do órgão julgador, como
                  aparece na coluna ``orgao_julgador`` (ex.:
                  ``"PRIMEIRA CÂMARA DE DIREITO PRIVADO"``), com a mesma
                  normalização de ``relator`` e a mesma recusa de vírgula.
                  ``None`` não filtra.
                * ``tipo_processo`` (Literal["Criminal", "Civel", "Cível"] | None): ``"Civel"``, ``"Cível"`` ou
                  ``"Criminal"``; outro valor levanta ``ValidationError``.
                  ``None`` não filtra.
                * ``thesaurus`` (bool): Se ``True``, a API amplia a busca com
                  sinônimos. Default ``False``.
                * ``tamanho_pagina`` (int): Documentos por página, de 1 a 10.000.
                  Default 10.
                * ``data_publicacao_inicio`` (str | date | None): Início do intervalo
                  de publicação: ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``. Com só
                  ``data_publicacao_fim``, assume o piso
                  ``OPEN_ENDED_DATE_FLOOR`` e emite ``UserWarning``.
                * ``data_publicacao_fim`` (str | date | None): Fim do intervalo de
                  publicação, nos mesmos formatos, inclusivo: o dia informado
                  entra inteiro. Com só ``data_publicacao_inicio``, assume a
                  data de hoje e emite ``UserWarning``.
                * ``classe`` (str | list[str] | None): Nome da classe processual, como
                  aparece na coluna ``classe`` (ex.: ``"Apelação Cível"``), com
                  a mesma normalização de ``relator``. A API casa só o nome
                  exato: ``"Apelação"`` e ``"Apelação Cível"`` são classes
                  distintas, e nome que não existe devolve busca vazia. Uma
                  lista soma as classes
                  (``["Apelação Cível", "Agravo de Instrumento"]``); nela, o
                  nome que não existe é ignorado, sem aviso. Texto com vírgula
                  levanta ``ValidationError``: a classe com vírgula no nome vai
                  dentro de uma lista
                  (``["Exceção de Incompetência, Suspeição e Impedimento"]``),
                  e chega à API com a vírgula trocada por U+FF0C, a forma que
                  filtrou essas classes em 16/11/2026. Lista sem nomes levanta
                  ``ValidationError``. ``None`` não filtra.
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``, a busca
                  com mais de 10.000 resultados é dividida em janelas de data de
                  publicação que cabem no teto da API, da mais recente para a
                  mais antiga, e todas são baixadas: a ordem por relevância vale
                  dentro de cada janela, não entre elas, e a soma pode diferir
                  do total inicial, porque o portal segue indexando. A primeira
                  divisão emite ``UserWarning`` com o total e o número
                  aproximado de requisições (~1 s cada, ``tamanho_pagina``
                  resultados por página). A busca sem data é dividida de
                  01/01/1990 até hoje; a decisão monocrática sem data de
                  publicação fica de fora, e um ``UserWarning`` ao fim diz
                  quantos resultados as janelas não alcançaram. O dia que
                  sozinho passa do teto vem até o teto, com ``UserWarning``.
                  Com ``False``, ``None`` baixa até o teto e emite
                  ``UserWarning``. Sem efeito com ``paginas`` explícito.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Kwarg desconhecido ou sem suporte na API
                (``data_julgamento_*``).
            ValidationError: Para os demais erros de validação do schema
                (subclasse de ``ValueError``): ``relator``,
                ``orgao_julgador`` ou ``classe`` passados como número ou só
                com dígitos; ``relator``, ``orgao_julgador`` ou ``classe``
                em texto com vírgula; ``classe`` em lista sem nomes;
                ``tipo_consulta`` ou ``tipo_processo`` desconhecido;
                ``tamanho_pagina`` menor que 1, acima de 10.000 ou booleano.
            ValueError: Data inválida ou início depois do fim; página além do
                teto de 10.000 resultados.
            TJMTConfigError: Depois de um 401/403 da API, a configuração
                pública do portal não foi encontrada ou aponta para outra API.
            TJMTResponseError: A API respondeu com erro no envelope ou sem a
                lista ou a contagem de resultados. A mensagem traz a URL, o
                status e o começo do corpo.
            TJMTJSONInvalidoError: Subclasse de ``TJMTResponseError`` e de
                ``InvalidJSONResponseError`` (``json_invalido`` em
                ``motivo_falha``), quando o corpo não é JSON, também depois
                das novas tentativas, ou é JSON que não é objeto.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não.
                ``.resultado`` traz o DataFrame do que foi baixado, também em
                ``cjsg_download``, e a mensagem diz o intervalo de datas ou as
                páginas que faltam.

        Avisos:
            ``UserWarning``: com ``paginas=None``, quando a consulta tem mais
            de 10.000 resultados: na primeira divisão por data ou, com
            ``auto_chunk=False``, ao parar no teto, com o total de páginas
            da busca e quantas a API entrega. Também quando só um dos
            lados do intervalo de publicação é informado.

        Returns:
            Uma linha por documento, com as colunas de
                ``CJSG_COLUMNS`` em :mod:`juscraper.courts.tjmt.parse`
                (``processo``, ``ementa``, ``relator``, ``orgao_julgador``,
                ``data_julgamento``, ``data_publicacao`` e outras, descritas em
                :class:`OutputCJSGTJMT`). Datas vêm como ``datetime.date``. Busca
                sem resultados devolve DataFrame vazio com as mesmas colunas.
                ``id`` vem ``0`` em decisões monocráticas antigas
                (``origem="Proteus"``); para deduplicar, use ``uuid``,
                distinto em cada documento.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjmt = jus.scraper("tjmt")
            >>> df = tjmt.cjsg(
            ...     "dano moral",
            ...     paginas=1,
            ...     data_publicacao_inicio="2025-03-10",
            ...     data_publicacao_fim="2025-03-10",
            ... )

        See Also:
            :class:`InputCJSGTJMT`: fonte dos filtros aceitos.
        """
        brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        return self.cjsg_parse(brutos, tipo_consulta=kwargs.get("tipo_consulta", "Acordao"))
