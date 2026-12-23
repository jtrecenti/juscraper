"""Raspador do Tribunal de Justiça de Rondônia (TJRO)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg

from .download import CJSG_HEADERS, SITE_URL, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRO


class TJROScraper(CjsgScraper[InputCJSGTJRO]):
    """Raspador do Tribunal de Justiça de Rondônia (TJRO).

    Usa o backend do JURIS, sobre Elasticsearch, em ``juris-back.tjro.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJRO
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = SITE_URL  # a página do JURIS; a busca vai a ``download.BASE_URL``, no backend

    def _configure_session(self, session: requests.Session) -> None:
        """Os cabeçalhos da página do JURIS, sem os quais o WAF bloqueia a busca (ver ``CJSG_HEADERS``)."""
        session.headers.update(CJSG_HEADERS)

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes do perfil HTTP ``cjsg``.
        """
        super().__init__("TJRO", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRO.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based, de 10 decisões; ``None`` baixa todas. O
                portal entrega só os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJRO) de :class:`InputCJSGTJRO`.

        Com ``paginas=None`` e ``auto_chunk``, a busca com mais de 10.000
        resultados é dividida por data de julgamento, a partir de 01/01/1990 sem
        data inicial, com ``UserWarning`` na primeira divisão; a ordem por
        relevância vale dentro de cada janela, e a soma pode diferir do total
        inicial, porque o portal segue indexando. O dia que sozinho passa do
        teto vem até o teto, também com aviso. Com ``auto_chunk=False``, ``None``
        baixa as 1.000 primeiras páginas, com aviso.

        Raises:
            BotChallengeBlockedError: O firewall serve a "Página Bloqueada" no
                lugar do JSON, sem nova tentativa. Ele também bloqueia por
                alguns minutos o IP que faz muitos pedidos seguidos; a mensagem
                diz o que fazer.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além da 1.000, antes da requisição.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data; ``.resultado`` traz o que foi baixado, e a
                mensagem, o intervalo ou as páginas que faltam.

        Returns:
            Uma linha por documento; ``id_documento`` é a chave dele no portal.
                O portal indexa algumas decisões duas vezes, com conteúdo igual:
                as linhas só diferem em ``id_documento``, e nenhuma é removida.
                ``data_publicacao`` só vem nos documentos do sistema antigo
                (``sistema_origem`` ``SDSG_ACORDAO`` e ``SDSG_DECISAO``): nos do
                PJe, o que inclui toda ementa, o tipo padrão, o portal não a
                informa, e ela sai vazia (``NaT``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjro = jus.scraper("tjro")
            >>> df = tjro.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
