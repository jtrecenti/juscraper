"""Raspador da API pública de Comunicações Processuais do CNJ."""
from __future__ import annotations

import functools
import logging
from collections.abc import Mapping
from datetime import date
from functools import cached_property
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import atributo_sob_demanda, modulo_sob_demanda, np, pd, requests

from ...core.http import HTTPScraper, RequestPolicy

if TYPE_CHECKING:
    from ...common import datas as _datas_mod
    from ...common import opcoes as _opcoes_mod
    from ...common.opcoes import CatalogosLidos, Opcoes
    from ...core import corpo_json as _corpo_json
    from ...utils import catalogo as _catalogo
    from ...utils import divisao as _divisao
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils.divisao import BuscaComTeto
    from ...utils.pagination import Contagem, PaginaEsperada, Retomada
    from ...utils.pagination import laco as _laco
    from . import download as _download_mod
    from . import parse as _parse_mod
    from .schemas import InputListarComunicacoesComunicaCNJ
else:
    _datas_mod = modulo_sob_demanda("juscraper.common.datas")
    _opcoes_mod = modulo_sob_demanda("juscraper.common.opcoes")
    _corpo_json = modulo_sob_demanda("juscraper.core.corpo_json")
    _catalogo = modulo_sob_demanda("juscraper.utils.catalogo")
    _divisao = modulo_sob_demanda("juscraper.utils.divisao")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _laco = modulo_sob_demanda("juscraper.utils.pagination.laco")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _download_mod = modulo_sob_demanda("juscraper.aggregators.comunica_cnj.download")
    _parse_mod = modulo_sob_demanda("juscraper.aggregators.comunica_cnj.parse")

logger = logging.getLogger(__name__)

# A API para o ``count`` em 10000 (medido em 28/11/2026): acima disso, o total
# real não é informado, e a busca para na página que fecha os 10000. A página
# além dela só responde logo depois da anterior; o salto direto até ela dá
# HTTP 500 ("O sistema está muito ocupado").
_TETO = 10000
# Início das janelas da busca dividida sem data inicial. Medido em 28/11/2026:
# "resolucao" e "intimação" não têm comunicação antes de 2020 (18 no primeiro
# semestre de 2020, milhares no último trimestre). O piso fica em 2000, com
# folga: as janelas vazias antes de 2020 custam umas três requisições.
PISO_DATA_DISPONIBILIZACAO = date(2000, 1, 1)


@functools.cache
def _lista_esperada() -> PaginaEsperada:
    return _pagination.PaginaEsperada(
        "ComunicaCNJ",
        "listar_comunicacoes",
        _parse_mod.RESPOSTA.tem_lista,
        descricao="a lista de comunicações (JSON com 'items')",
        motivo="a API devolveu a resposta de erro ou um corpo que não é JSON",
    )


class ComunicaCNJScraper(HTTPScraper):
    """Raspador da API pública de Comunicações Processuais do CNJ."""

    if TYPE_CHECKING:
        INPUT_LISTAR_COMUNICACOES: type[InputListarComunicacoesComunicaCNJ]
    else:
        INPUT_LISTAR_COMUNICACOES = atributo_sob_demanda(
            "juscraper.aggregators.comunica_cnj.schemas:InputListarComunicacoesComunicaCNJ"
        )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "listagem": RequestPolicy(timeout=60.0),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 0.5,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 0,5.
            politica: Ajustes por campo dos perfis HTTP do raspador (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"listagem": {"timeout": 90, "max_retries": 5}}``.
        """
        super().__init__("ComunicaCNJ", sleep_time=sleep_time, politica=politica)
        logger.info("ComunicaCNJScraper initialized.")

    @cached_property
    def _catalogos(self) -> CatalogosLidos:
        return _opcoes_mod.CatalogosLidos()

    def _configure_session(self, session: requests.Session) -> None:
        # API publica do CNJ espera User-Agent firefox-like e os
        # Origin/Referer do frontend oficial em comunica.pje.jus.br.
        session.headers.update(_download_mod.DEFAULT_HEADERS)

    def listar_comunicacoes(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista comunicações processuais publicadas pelos tribunais via PJe.

        A API para a contagem em 10000. Com ``paginas=None`` e
        ``auto_chunk=True`` (o padrão), a busca que chega lá é dividida ao meio
        por data de disponibilização até cada janela ficar abaixo do teto, da
        mais recente para a mais antiga; sem data inicial, começa em 01/01/2000.
        A primeira divisão emite ``UserWarning`` com o mínimo de requisições, e
        a comunicação repetida entre janelas sai uma vez só. Com
        ``auto_chunk=False`` ou ``paginas`` explícitas, a coleta vai até a
        página dos 10000, com ``UserWarning``.

        Com ``retomada``, cada página vai para a pasta, e repetir a chamada com
        os mesmos parâmetros e a mesma pasta baixa só as que faltam.

        ``sigla_tribunal`` é conferida na lista de siglas do site, sem diferença de
        caixa, num pedido a mais na primeira busca que a usa.

        Args:
            pesquisa: Termo livre buscado no texto da comunicação; dispensável
                com ``numero_processo``. Palavras soltas trazem as comunicações
                com todas elas.
            paginas: Páginas 1-based: ``int`` (``3`` são as três primeiras),
                ``list``, ``range`` ou ``None`` (todas).
            **kwargs: [Filtros](../filtros.md#InputListarComunicacoesComunicaCNJ) de
                :class:`InputListarComunicacoesComunicaCNJ`. ``None`` omite o filtro.

        Returns:
            Uma linha por comunicação, com as chaves do JSON ``items`` da API
                (``siglaTribunal``, ``texto``, ``link``...), menos o número do
                processo, que sai em ``processo``, no formato CNJ;
                ``data_disponibilizacao`` sai em ``date``. O mesmo ato pode sair
                em mais de uma, com o mesmo ``texto`` e outro destinatário: para
                contar atos, junte as de mesmo processo, data e texto.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ou busca sem ``pesquisa`` e sem
                ``numero_processo``.
            ValueError: Data ilegível, início depois do fim ou ``sigla_tribunal``
                que não está na lista do site.
            PaginaInesperadaError: Resposta sem a lista ``items`` ou sem a
                contagem, ou página dentro do total vazia ou repetida. Herda de
                ``ValueError``.
            ColetaParcialError: Falha depois de outra página lida;
                ``.resultado`` traz o que veio, e a mensagem, o que falta.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> s = jus.scraper("comunica_cnj")
            >>> df = s.listar_comunicacoes(
            ...     pesquisa="resolucao",
            ...     data_disponibilizacao_inicio="2024-01-01",
            ...     data_disponibilizacao_fim="2024-01-31",
            ...     paginas=range(1, 4),
            ... )
        """
        # Aceita ``DD/MM/YYYY`` na entrada por conveniencia, mas a API
        # espera o ``BACKEND_DATE_FORMAT`` do schema (ISO ``YYYY-MM-DD``).
        schema = self.INPUT_LISTAR_COMUNICACOES
        _datas_mod.converter_intervalo_usuario(kwargs, "data_disponibilizacao", schema.BACKEND_DATE_FORMAT)

        inp = _params.validar_entrada(
            schema,
            "ComunicaCNJScraper.listar_comunicacoes()",
            {"pesquisa": pesquisa or "", "paginas": _params.normalize_paginas(paginas), **kwargs},
        )

        # A sigla recusada não deixa pasta; a de ``retomada`` que já existe pode estar completa e não pedir nada.
        if inp.sigla_tribunal and not (inp.retomada and _pagination.e_pasta_de_retomada(inp.retomada)):
            self._siglas().valor(inp.sigla_tribunal)

        def baixar(retomada: Retomada | None) -> list:
            # A busca inteira vai ao ponto de entrada comum, que decide entre a divisão e o laço pela página 1; a
            # seleção explícita fica no laço próprio, que não recusa a página além do teto (ver ``_baixar_paginas``).
            if inp.paginas_normalizadas is None:
                busca = self._busca_com_teto(inp)
                baixar_com_teto = _divisao.baixar_com_teto
                return baixar_com_teto(
                    busca, None, *_datas(inp), _divisao.OpcoesDaColeta(auto_chunk=inp.auto_chunk, retomada=retomada)
                )
            return self._baixar_paginas(inp, retomada)

        baixar_com_retomada = _pagination.baixar_com_retomada
        tabela_da_retomada = _pagination.tabela_da_retomada
        brutos = baixar_com_retomada(inp, tribunal="ComunicaCNJ", metodo="listar_comunicacoes", baixar=baixar)
        return tabela_da_retomada(
            brutos, _parse_mod.tabela_de_comunicacoes, tribunal="ComunicaCNJ", metodo="listar_comunicacoes"
        )

    def _buscar(self, inp: InputListarComunicacoesComunicaCNJ, pagina: int) -> object:
        """A página 1-based da busca de ``inp``, conferida antes da leitura."""
        if inp.sigla_tribunal is not None:
            inp = inp.model_copy(update={"sigla_tribunal": self._siglas().valor(inp.sigla_tribunal)})
        params = _download_mod.build_listar_comunicacoes_params(inp, pagina)
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            resp = self._request_with_retry("GET", _download_mod.BASE_URL, params=params, perfil="listagem")
        return _pagination.exigir_pagina(_parse_mod.ler_resposta(resp), _lista_esperada(), pagina=pagina, url=resp.url)

    def _siglas(self) -> Opcoes[str]:
        """As siglas do site, pedidas só na primeira página da primeira busca com ``sigla_tribunal``."""
        def ler() -> dict[str, Opcoes[str]]:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resp = self._request_with_retry("GET", _download_mod.TRIBUNAIS_URL, perfil="listagem")
            return _download_mod.ler_siglas(_corpo_json.exigir_json(resp, list))

        return _catalogo.ler_lista(self._catalogos, "tribunais", "sigla_tribunal", ler)

    def _busca_com_teto(self, inp: InputListarComunicacoesComunicaCNJ) -> BuscaComTeto[object]:
        """A busca de ``inp`` com o teto e a divisão por data de disponibilização (``auto_chunk``)."""
        return _divisao.BuscaComTeto(
            **_divisao.leitores_json(_parse_mod.RESPOSTA),
            tribunal="ComunicaCNJ",
            rotulo="data_disponibilizacao",
            teto=_TETO,
            por_pagina=inp.itens_por_pagina,
            piso=PISO_DATA_DISPONIBILIZACAO,
            buscar=lambda inicio, fim, pagina: self._buscar(_janela(inp, inicio, fim), pagina),
            parse=_parse_mod.tabela_de_comunicacoes,
            sleep_time=self.sleep_time,
            teto_da_contagem=_TETO,
            data_do_item=_data_disponibilizacao,
            nome_dos_itens="comunicações",
        )

    def _baixar_paginas(
        self, inp: InputListarComunicacoesComunicaCNJ, retomada: Retomada | None = None
    ) -> list[object]:
        """As páginas pedidas com ``paginas`` explícito, que não recusa a página além do teto.

        Com ``retomada``, cada página vai para a pasta e a lista volta vazia.
        """
        _buscar = functools.partial(self._buscar, inp)
        busca = self._busca_com_teto(inp)  # o teto e o aviso da contagem parada, como na divisão

        def _contagem(dados: object) -> Contagem[int]:
            contagem = _parse_mod.RESPOSTA.contagem(
                dados, resultados_por_pagina=inp.itens_por_pagina, tribunal="ComunicaCNJ"
            )
            logger.info("ComunicaCNJ: %d resultados em %d paginas.", contagem.n_resultados, contagem.n_pags)
            busca.avisar_contagem_no_teto(inp.paginas_normalizadas, contagem.n_resultados, contagem.n_pags)
            return contagem

        # O total vem em toda página: a menor pedida sai primeiro e o informa.
        # Se ela passa do teto (ver ``_TETO``), o total é lido na 1, que não entra no resultado: ela
        # só separa a contagem no teto, que avisa, da busca menor, cujas pedidas só vão para o log.
        alem_do_teto = _pagination.menor_pagina(inp.paginas_normalizadas) > busca.ultima_pagina
        baixar_paginas_pedidas = _pagination.baixar_paginas_pedidas
        return baixar_paginas_pedidas(
            inp.paginas_normalizadas,
            _buscar,
            _contagem,
            _laco.OpcoesDoLaco(
                pagina_1=_buscar(1) if alem_do_teto else None,
                tribunal="ComunicaCNJ",
                ler_parcial=_parse_mod.tabela_de_comunicacoes,
                sleep_time=self.sleep_time,
                itens_da_pagina=_parse_mod.RESPOSTA.itens_da_pagina,
                itens="comunicações",
                retomada=retomada,
            ),
        )


def _data_disponibilizacao(item: dict) -> date | None:
    """O ``data_disponibilizacao`` (ISO) de uma comunicação; ``None`` sem ele ou em outro formato."""
    return _datas_mod.ler_data_iso(item.get("data_disponibilizacao"))


def _datas(inp: InputListarComunicacoesComunicaCNJ) -> tuple[str | None, str | None]:
    """O intervalo de disponibilização pedido, em ISO; ``None`` no limite aberto."""
    return inp.data_disponibilizacao_inicio, inp.data_disponibilizacao_fim


def _janela(
    inp: InputListarComunicacoesComunicaCNJ, inicio: str | None, fim: str | None
) -> InputListarComunicacoesComunicaCNJ:
    """A busca restrita à janela de data de disponibilização."""
    return inp.model_copy(update={"data_disponibilizacao_inicio": inicio, "data_disponibilizacao_fim": fim})
