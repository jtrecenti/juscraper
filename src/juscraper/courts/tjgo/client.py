"""Raspador do Tribunal de Justiça de Goiás (TJGO)."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import RequestPolicy
from juscraper.core.token_no_navegador import TokenNoNavegadorMixin
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import Retomada

from .download import cjsg_download
from .parse import cjsg_parse
from .schemas import InputCJSGTJGO
from .turnstile import TURNSTILE_DO_TJGO


class TJGOScraper(TokenNoNavegadorMixin, CjsgScraper[InputCJSGTJGO]):
    """Raspador do Tribunal de Justiça de Goiás.

    Cobre a busca de jurisprudência do Projudi (:meth:`cjsg`), que confere o
    token do Cloudflare Turnstile a cada termo buscado. O raspador abre o
    Chrome da máquina (ou o Chromium, ou o Edge) só para gerar os tokens, e o
    deixa aberto até :meth:`close` (ou a saída de ``with jus.scraper("tjgo") as tjgo:``).

    Args:
        sleep_time: Pausa, em segundos, antes de cada página depois da
            primeira. Default 1.
        politica: Ajustes do perfil HTTP ``cjsg``, por campo de
            :class:`~juscraper.core.http.RequestPolicy`.
        navegador: Executável do Chrome, Chromium ou Edge que o :meth:`cjsg`
            abre; ``None`` procura um instalado.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJGO
    _cjsg_parse = staticmethod(cjsg_parse)

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        # O Projudi fecha às vezes a conexão parada entre dois pedidos ("Remote end closed connection",
        # 23/12/2026); a nova tentativa abre outra.
        "cjsg": RequestPolicy(timeout=90, retry_on_connection_error=True),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
        navegador: str | None = None,
    ) -> None:
        """Cria o raspador; os argumentos estão na docstring da classe."""
        super().__init__("TJGO", sleep_time=sleep_time, politica=politica, navegador=navegador)

    def _configure_session(self, session: requests.Session) -> None:
        session.headers["User-Agent"] = self.USER_AGENT

    def _baixar_cjsg(self, inp: InputCJSGTJGO, retomada: Retomada | None) -> list:
        return cjsg_download(
            inp,
            request_fn=self._request_with_retry,
            gerar_token=self._gerador_de_token(TURNSTILE_DO_TJGO),
            sleep_time=self.sleep_time,
            retomada=retomada,
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJGO (Projudi).

        A busca exige um token do Cloudflare Turnstile a cada termo; as
        páginas seguintes do mesmo termo vêm sem token. O raspador abre o
        Chrome da máquina numa janela com perfil temporário, só para gerar
        os tokens; a janela fica aberta para as chamadas seguintes e fecha
        com :meth:`close`, na saída do ``with`` ou no fim do processo. As
        páginas vêm por pedidos HTTP comuns. Precisa do extra ``juscraper[navegador]`` e de um computador
        com tela: não roda no Google Colab nem em CI. Se o Turnstile mostrar
        a caixa "Confirme que é humano" na janela, a coleta para.

        O formulário filtra só pela data de publicação (``data_publicacao_*``);
        a data que a página mostra é a do julgamento.

        Args:
            pesquisa: Termo de busca livre; aspas duplas buscam a frase exata.
            paginas: Páginas 1-based; ``None`` baixa todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJGO) de :class:`InputCJSGTJGO`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``data_julgamento_*``.
            ValidationError: Filtro inválido, inclusive código que os seletores
                do formulário não oferecem para ``id_instancia``, ``id_area`` e
                ``id_serventia_subtipo``, ou combinação deles que o formulário não monta.
            ExtraAusenteError: Sem o Playwright (extra ``juscraper[navegador]``).
            TokenDoCaptchaError: O Chrome não deu o token (pediu o clique de
                uma pessoa, a janela foi fechada, ou não há navegador
                instalado); fica em :mod:`juscraper.core.token_no_navegador`.
            TurnstileRecusadoError: O Projudi recusou o token em todas as
                tentativas de uma página; fica em :mod:`juscraper.courts.tjgo.download`.
            PaginaInesperadaError: A página 1 traz resultados sem o total, uma
                resposta não é a página da busca, ou uma página dentro do total
                vem sem resultados ou repete outra. Com outra página pedida já
                baixada, vem dentro do ``ColetaParcialError``. Com o aviso do
                portal no lugar da busca, sai a subclasse ``BuscaRecusadaError``.

        Returns:
            Uma linha por decisão. ``texto`` traz o conteúdo do documento
                (``ementa`` não é preenchida); ``data_julgamento`` vem do
                "Julgado em" da página; ``id_arquivo`` é o do inteiro teor.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjgo = jus.scraper("tjgo")
            >>> df = tjgo.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
