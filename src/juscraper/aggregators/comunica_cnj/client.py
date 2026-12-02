"""Client publico do agregador ComunicaCNJ.

Wrapper sobre a API publica de Comunicacoes Processuais do CNJ
(``https://comunicaapi.pje.jus.br/api/v1/comunicacao``). O metodo
:meth:`ComunicaCNJScraper.listar_comunicacoes` aceita um termo de busca
obrigatorio (``pesquisa``) e filtros opcionais por intervalo de
disponibilizacao (``data_disponibilizacao_inicio``/``_fim``), pagina o
resultado e devolve um ``pandas.DataFrame``.
"""
from __future__ import annotations

import functools
import logging
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError

from ...core.http import HTTPScraper, RequestPolicy
from ...core.parse_utils import ler_data_iso, tabela
from ...utils.cnj import clean_cnj
from ...utils.divisao_por_data import BuscaComTeto, baixar_dividindo_por_data, leitores_json
from ...utils.pagination import (
    Contagem,
    ContagemComTeto,
    PaginaEsperada,
    Retomada,
    abrir_retomada,
    avisar_contagem_no_teto,
    baixar_paginas_pedidas,
    exigir_pagina,
    menor_pagina,
    tabela_da_retomada,
)
from ...utils.params import converter_intervalo_usuario, informado, normalize_paginas, raise_on_extra_kwargs
from .download import BASE_URL, DEFAULT_HEADERS, build_listar_comunicacoes_params
from .parse import RESPOSTA, ler_resposta, parse_items
from .schemas import InputListarComunicacoesComunicaCNJ

logger = logging.getLogger(__name__)

# A API para o ``count`` em 10000 (medido em 28/11/2026): acima disso, o total
# real não é informado, e a busca para na página que fecha os 10000. A página
# além dela só responde logo depois da anterior; o salto direto até ela dá
# HTTP 500 ("O sistema está muito ocupado").
_TETO = ContagemComTeto("ComunicaCNJ", 10000, "data_disponibilizacao")
# Início das janelas da busca dividida sem data inicial. Medido em 28/11/2026:
# "resolucao" e "intimação" não têm comunicação antes de 2020 (18 no primeiro
# semestre de 2020, milhares no último trimestre). O piso fica em 2000, com
# folga: as janelas vazias antes de 2020 custam umas três requisições.
PISO_DATA_DISPONIBILIZACAO = date(2000, 1, 1)

_LISTA = PaginaEsperada(
    "ComunicaCNJ",
    "listar_comunicacoes",
    RESPOSTA.tem_lista,
    descricao="a lista de comunicações (JSON com 'items')",
    motivo="a API devolveu a resposta de erro ou um corpo que não é JSON",
)


def _exigir_pesquisa_ou_numero(pesquisa: str | None, numero_processo: str | None) -> None:
    """Levanta antes do schema e da rede quando falta o filtro principal.

    O schema aceita os dois vazios (``pesquisa`` tem o tipo canônico ``str``,
    com ``""`` como ausência), então a exigência de um dos dois mora aqui.
    """
    # Número sem dígitos iria como ``numeroProcesso=""``, e termo só com espaços
    # como ``texto=   ``: as duas, uma consulta sem filtro.
    if not informado(pesquisa) and not (numero_processo and clean_cnj(numero_processo)):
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
    ) -> None:
        """Cria o raspador.

        Args:
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 0,5.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"listagem": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("ComunicaCNJ", verbose=verbose, sleep_time=sleep_time, politica=politica)
        logger.info("ComunicaCNJScraper initialized.")

    def _configure_session(self, session: requests.Session) -> None:
        # API publica do CNJ espera User-Agent firefox-like e os
        # Origin/Referer do frontend oficial em comunica.pje.jus.br.
        session.headers.update(DEFAULT_HEADERS)

    def listar_comunicacoes(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista comunicações processuais publicadas pelos tribunais via PJe.

        Args:
            pesquisa: Termo livre buscado no texto da comunicação
                (parâmetro ``texto`` da API). Opcional quando
                ``numero_processo`` é passado.
            paginas: Intervalo 1-based. Aceita ``int`` (``3`` ->
                ``range(1, 4)``), ``list``, ``range`` ou ``None``
                (default = todas as páginas). A API para a contagem
                (``count``) em 10000: quando ela chega lá, ``None`` divide a
                busca por data de disponibilização (ver ``auto_chunk``). Com
                ``auto_chunk=False``, ``None`` baixa só as páginas desses 10000
                resultados e emite ``UserWarning``, assim como a seleção que
                passa da última delas. A página pedida além dessa última não é requisitada e
                vai para o log; se nenhuma pedida fica dentro dela, a página 1
                é requisitada só para ler a contagem.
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
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``
                  e a contagem no teto de 10000, a busca é dividida ao meio
                  por data de disponibilização até cada janela ficar abaixo
                  do teto, e todas são baixadas, da mais recente para a mais
                  antiga; a busca sem data começa em 01/01/2000. Como a
                  contagem não diz o total real, a primeira divisão emite
                  ``UserWarning`` com o mínimo de requisições, e a coleta de
                  um termo amplo pode ser muito longa. O dia que sozinho fica
                  no teto vem até 10000, com ``UserWarning``. A comunicação
                  que reaparece em outra janela sai uma vez só. Se uma
                  requisição falha depois da divisão, levanta
                  ``ColetaParcialError`` com o que foi baixado em
                  ``.resultado`` e, na mensagem, o intervalo que falta. Sem
                  efeito com ``paginas`` explícito.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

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
            ColetaParcialError: Quando uma requisição falha depois de outra
                página lida, ou depois da divisão por data de ``auto_chunk``;
                ``.resultado`` traz o que foi baixado.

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
        # espera o ``BACKEND_DATE_FORMAT`` do schema (ISO ``YYYY-MM-DD``).
        converter_intervalo_usuario(
            kwargs, "data_disponibilizacao", InputListarComunicacoesComunicaCNJ.BACKEND_DATE_FORMAT
        )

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

        with abrir_retomada(inp, tribunal="ComunicaCNJ", metodo="listar_comunicacoes") as retomada:
            if inp.paginas_normalizadas is None and inp.auto_chunk:
                brutos = baixar_dividindo_por_data(self._busca_com_teto(inp), *_datas(inp), retomada=retomada)
            else:
                brutos = self._baixar_paginas(inp, retomada)
        return tabela_da_retomada(brutos if retomada is None else retomada.caminho, _comunicacoes)

    def _buscar(self, inp: InputListarComunicacoesComunicaCNJ, pagina: int) -> object:
        """A página 1-based da busca de ``inp``, conferida antes da leitura."""
        params = build_listar_comunicacoes_params(inp, pagina)
        resp = self._request_with_retry("GET", BASE_URL, params=params, perfil="listagem")
        return exigir_pagina(ler_resposta(resp), _LISTA, pagina=pagina, url=resp.url)

    def _busca_com_teto(self, inp: InputListarComunicacoesComunicaCNJ) -> BuscaComTeto[object]:
        """A busca de ``inp`` para a divisão por data de disponibilização (``auto_chunk``)."""
        return BuscaComTeto(
            **leitores_json(RESPOSTA),
            tribunal=_TETO.tribunal,
            rotulo=_TETO.rotulo,
            teto=_TETO.teto,
            por_pagina=inp.itens_por_pagina,
            piso=PISO_DATA_DISPONIBILIZACAO,
            buscar=lambda inicio, fim, pagina: self._buscar(_janela(inp, inicio, fim), pagina),
            parse=_comunicacoes,
            sleep_time=self.sleep_time,
            contagem_para_no_teto=True,
            data_do_item=_data_disponibilizacao,
        )

    def _baixar_paginas(
        self, inp: InputListarComunicacoesComunicaCNJ, retomada: Retomada | None = None
    ) -> list[object]:
        """As páginas pedidas, ou as dos 10000 primeiros resultados com ``auto_chunk=False``.

        Com ``retomada``, cada página vai para a pasta e a lista volta vazia.
        """
        _buscar = functools.partial(self._buscar, inp)

        def _contagem(dados: object) -> Contagem[int]:
            contagem = RESPOSTA.contagem(dados, resultados_por_pagina=inp.itens_por_pagina, tribunal="ComunicaCNJ")
            if self.verbose:
                logger.info("ComunicaCNJ: %d resultados em %d paginas.", contagem.n_resultados, contagem.n_pags)
            avisar_contagem_no_teto(_TETO, inp.paginas_normalizadas, contagem.n_resultados, contagem.n_pags)
            return contagem

        # O total vem em toda página: a menor pedida sai primeiro e o informa.
        # Se ela passa do teto (ver ``_TETO``), o total é lido na 1, que não entra no resultado: ela
        # só separa a contagem no teto, que avisa, da busca menor, cujas pedidas só vão para o log.
        alem_do_teto = menor_pagina(inp.paginas_normalizadas) > _TETO.ultima_pagina(inp.itens_por_pagina)
        return baixar_paginas_pedidas(
            inp.paginas_normalizadas,
            _buscar,
            _contagem,
            pagina_1=_buscar(1) if alem_do_teto else None,
            tribunal="ComunicaCNJ",
            ler_parcial=_comunicacoes,
            sleep_time=self.sleep_time,
            itens_da_pagina=RESPOSTA.itens_da_pagina,
            itens="comunicações",
            retomada=retomada,
        )


def _data_disponibilizacao(item: dict) -> date | None:
    """O ``data_disponibilizacao`` (ISO) de uma comunicação; ``None`` sem ele ou em outro formato."""
    return ler_data_iso(item.get("data_disponibilizacao"))


def _datas(inp: InputListarComunicacoesComunicaCNJ) -> tuple[str | None, str | None]:
    """O intervalo de disponibilização pedido, em ISO; ``None`` no limite aberto."""
    return inp.data_disponibilizacao_inicio, inp.data_disponibilizacao_fim


def _janela(
    inp: InputListarComunicacoesComunicaCNJ, inicio: str | None, fim: str | None
) -> InputListarComunicacoesComunicaCNJ:
    """A busca restrita à janela de data de disponibilização."""
    return inp.model_copy(update={"data_disponibilizacao_inicio": inicio, "data_disponibilizacao_fim": fim})


def _comunicacoes(respostas: list[object]) -> pd.DataFrame:
    """Uma linha por comunicação das respostas de ``listar_comunicacoes``, na ordem das páginas.

    Com resultados, as colunas são as chaves de cada item da API; sem resultado,
    as de :data:`COLUNAS_BUSCA_VAZIA`.
    """
    return tabela([item for dados in respostas for item in parse_items(dados)], COLUNAS_BUSCA_VAZIA)


#: Colunas da busca sem resultado: a coluna garantida de ``OutputListarComunicacoesComunicaCNJ``.
COLUNAS_BUSCA_VAZIA = ["numero_processo"]
