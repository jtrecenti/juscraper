"""Client publico do agregador ComunicaCNJ.

Wrapper sobre a API publica de Comunicacoes Processuais do CNJ
(``https://comunicaapi.pje.jus.br/api/v1/comunicacao``). O metodo
:meth:`ComunicaCNJScraper.listar_comunicacoes` aceita um termo de busca
obrigatorio (``pesquisa``) e filtros opcionais por intervalo de
disponibilizacao (``data_disponibilizacao_inicio``/``_fim``), pagina o
resultado e devolve um ``pandas.DataFrame``.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, ClassVar, cast

import pandas as pd
import requests
from pydantic import ValidationError

from ...core.avisos import avisar
from ...core.http import HTTPScraper, RequestPolicy
from ...core.parse_utils import tabela
from ...utils.cnj import clean_cnj
from ...utils.pagination import (
    PaginaEsperada,
    Paginas,
    RespostaJson,
    baixar_paginas_pedidas,
    exigir_pagina,
    maior_pagina,
)
from ...utils.params import normalize_paginas, raise_on_extra_kwargs, to_iso_date, validate_intervalo_datas
from .download import BASE_URL, DEFAULT_HEADERS, build_listar_comunicacoes_params
from .parse import ler_resposta, parse_items
from .schemas import InputListarComunicacoesComunicaCNJ

logger = logging.getLogger(__name__)

# A API para o ``count`` em 10000 (medido em 28/11/2026): acima disso, o total
# real não é informado, e a busca para na página que fecha os 10000.
_MAX_RESULTADOS = 10000

# Onde a resposta decodificada por ``ler_resposta`` traz a contagem, as comunicações e o ``id`` de cada uma.
_RESPOSTA = RespostaJson(("count",), ("items",), "id")

_LISTA = PaginaEsperada(
    "ComunicaCNJ",
    "listar_comunicacoes",
    lambda dados: _RESPOSTA.lista(dados) is not None,
    descricao="a lista de comunicações (JSON com 'items')",
    motivo="a API devolveu a resposta de erro ou um corpo que não é JSON",
)


def _exigir_pesquisa_ou_numero(pesquisa: str | None, numero_processo: str | None) -> None:
    """Levanta antes do schema e da rede quando falta o filtro principal.

    O schema aceita os dois vazios (``pesquisa`` tem o tipo canônico ``str``,
    com ``""`` como ausência), então a exigência de um dos dois mora aqui.
    """
    # Número sem dígitos iria como ``numeroProcesso=""``, uma consulta sem filtro.
    if not pesquisa and not (numero_processo and clean_cnj(numero_processo)):
        raise ValueError(
            "ComunicaCNJScraper.listar_comunicacoes(): informe pesquisa, numero_processo ou os dois."
        )


class ComunicaCNJScraper(HTTPScraper):
    """Raspador da API pública de Comunicações Processuais do CNJ."""

    INPUT_LISTAR_COMUNICACOES = InputListarComunicacoesComunicaCNJ

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=30.0),
    }

    def __init__(
        self,
        verbose: int = 1,
        sleep_time: float = 0.5,
        *,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ):
        super().__init__("ComunicaCNJ", verbose=verbose, sleep_time=sleep_time, politica=politica)
        logger.info("ComunicaCNJScraper initialized.")

    def _configure_session(self, session: requests.Session) -> None:
        # API publica do CNJ espera User-Agent firefox-like e os
        # Origin/Referer do frontend oficial em comunica.pje.jus.br.
        session.headers.update(DEFAULT_HEADERS)

    def listar_comunicacoes(
        self,
        pesquisa: str | None = None,
        paginas: int | list | range | None = None,
        **kwargs,
    ) -> pd.DataFrame:
        """Lista comunicações processuais publicadas pelos tribunais via PJe.

        Args:
            pesquisa: Termo livre buscado no texto da comunicação
                (parâmetro ``texto`` da API). Opcional quando
                ``numero_processo`` é passado.
            paginas: Intervalo 1-based. Aceita ``int`` (``3`` ->
                ``range(1, 4)``), ``list``, ``range`` ou ``None``
                (default = todas as páginas). A API para a contagem
                (``count``) em 10000: quando ela chega lá, ``None`` baixa
                só as páginas desses 10000 resultados e emite
                ``UserWarning``, assim como a seleção que passa da última
                delas.
            **kwargs: Filtros opcionais aceitos pelo schema
                :class:`InputListarComunicacoesComunicaCNJ`:

                * ``numero_processo`` (str | None): Número CNJ, com ou sem
                  formatação; vai a API como ``numeroProcesso``, só com os
                  dígitos. Use este filtro para as comunicações de um
                  processo: o termo livre não encontra o processo pelo
                  número.
                * ``data_disponibilizacao_inicio`` (str | None): Início do
                  intervalo de ``dataDisponibilizacao``. Aceita ISO
                  ``YYYY-MM-DD`` ou formato brasileiro ``DD/MM/YYYY``
                  (convertido para ISO antes do schema).
                * ``data_disponibilizacao_fim`` (str | None): Fim do intervalo de
                  ``dataDisponibilizacao``. Mesmos formatos aceitos.
                * ``itens_por_pagina`` (int): Resultados por requisição
                  (5-100, default 100). Abaixo de 5, a API serve 5 por
                  página assim mesmo, e o valor é recusado.

        Returns:
            DataFrame com uma linha por comunicação. As colunas refletem
                o JSON ``items`` da API (campos como ``numero_processo``,
                ``siglaTribunal``, ``texto``, ``link``, etc.).

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando nem ``pesquisa`` nem ``numero_processo`` são
                informados.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando o intervalo de datas é inválido (fim antes
                de início, formato divergente do backend).
            PaginaInesperadaError: Quando uma resposta não traz a lista
                ``items`` (resposta de erro da API, corpo que não é JSON),
                a primeira não traz a contagem ``count``, uma página dentro
                do total vem sem comunicações ou repete os ``id`` de outra.
                Herda de ``ValueError``; depois de outra página lida, vem no ``ColetaParcialError``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> s = jus.scraper("comunica_cnj")
            >>> df = s.listar_comunicacoes(
            ...     pesquisa="resolucao",
            ...     data_disponibilizacao_inicio="2024-01-01",
            ...     data_disponibilizacao_fim="2024-01-31",
            ...     paginas=range(1, 4),
            ... )

        See Also:
            :class:`InputListarComunicacoesComunicaCNJ` -- schema pydantic
            e a fonte da verdade dos filtros aceitos.
        """
        _exigir_pesquisa_ou_numero(pesquisa, kwargs.get("numero_processo"))
        # Aceita ``DD/MM/YYYY`` na entrada por conveniencia, mas a API
        # espera ISO ``YYYY-MM-DD``. ``to_iso_date`` e idempotente para
        # strings ja em ISO.
        for nome in ("data_disponibilizacao_inicio", "data_disponibilizacao_fim"):
            if kwargs.get(nome) is not None:
                kwargs[nome] = to_iso_date(kwargs[nome])

        try:
            inp = InputListarComunicacoesComunicaCNJ(
                pesquisa=pesquisa or "",
                paginas=normalize_paginas(paginas),
                **kwargs,
            )
        except ValidationError as exc:
            raise_on_extra_kwargs(
                exc,
                "ComunicaCNJScraper.listar_comunicacoes()",
                schema_cls=InputListarComunicacoesComunicaCNJ,
            )
            raise

        validate_intervalo_datas(
            inp.data_disponibilizacao_inicio,
            inp.data_disponibilizacao_fim,
            rotulo="data_disponibilizacao",
            max_dias=None,
            origem="O ComunicaCNJ",
            formato="%Y-%m-%d",
        )

        def _params_para_pagina(pagina: int) -> dict:
            return build_listar_comunicacoes_params(
                pesquisa=inp.pesquisa,
                numero_processo=inp.numero_processo,
                pagina=pagina,
                itens_por_pagina=inp.itens_por_pagina,
                data_disponibilizacao_inicio=inp.data_disponibilizacao_inicio,
                data_disponibilizacao_fim=inp.data_disponibilizacao_fim,
            )

        def _buscar(pagina: int) -> object:
            resp = self._request_with_retry("GET", BASE_URL, params=_params_para_pagina(pagina), perfil="listagem")
            return exigir_pagina(ler_resposta(resp), _LISTA, pagina=pagina, url=resp.url)

        def _total_paginas(dados: object) -> int:
            total_paginas = _RESPOSTA.n_pags(dados, resultados_por_pagina=inp.itens_por_pagina, tribunal="ComunicaCNJ")
            total = cast(int, _RESPOSTA.n_resultados(dados))  # sem a contagem, ``n_pags`` já levantou
            if self.verbose:
                logger.info("ComunicaCNJ: %d resultados em %d paginas.", total, total_paginas)
            _avisar_teto(inp.paginas_normalizadas, total, total_paginas)
            return total_paginas

        # O total vem em toda página: a menor pedida sai primeiro e o informa.
        respostas = baixar_paginas_pedidas(
            inp.paginas_normalizadas,
            _buscar,
            _total_paginas,
            tribunal="ComunicaCNJ",
            ler_parcial=_comunicacoes,
            sleep_time=self.sleep_time,
            n_itens=_RESPOSTA.n_itens,
            chaves=_RESPOSTA.chaves,
            contar_resultados=_RESPOSTA.n_resultados,
            itens="comunicações",
        )
        return _comunicacoes(respostas)


def _comunicacoes(respostas: list[object]) -> pd.DataFrame:
    """Uma linha por comunicação das respostas de ``listar_comunicacoes``, na ordem das páginas.

    Com resultados, as colunas são as chaves de cada item da API; sem resultado,
    as de :data:`COLUNAS_BUSCA_VAZIA`.
    """
    return tabela([item for dados in respostas for item in parse_items(dados)], COLUNAS_BUSCA_VAZIA)


#: Colunas da busca sem resultado: a coluna garantida de ``OutputListarComunicacoesComunicaCNJ``.
COLUNAS_BUSCA_VAZIA = ["numero_processo"]


def _avisar_teto(paginas: Paginas | None, total: int, total_paginas: int) -> None:
    """Avisa quando a contagem bate no teto e a coleta pode parar antes do fim da busca.

    Com o ``count`` em 10000, o total real é desconhecido: ``paginas=None``
    para na última página dos 10000, e a página pedida além dela vai para o
    log como fora do intervalo. Como o aviso do Falcão.
    """
    if total < _MAX_RESULTADOS or (paginas is not None and maior_pagina(paginas) <= total_paginas):
        return
    avisar(
        f"A busca atingiu o teto de {_MAX_RESULTADOS} resultados da contagem do ComunicaCNJ; a API "
        f"não informa o total real, e a coleta para na página {total_paginas}, com o resultado "
        "possivelmente incompleto. Divida a busca em janelas de "
        "data_disponibilizacao_inicio/data_disponibilizacao_fim.",
        UserWarning,
    )
