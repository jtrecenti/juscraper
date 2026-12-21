"""Raspador do Tribunal de Justiça do Estado da Bahia (TJBA)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cposg
from juscraper.utils.opcoes import CatalogosLidos
from juscraper.utils.pagination import Retomada

from .download import cjsg_download
from .parse import cjsg_parse
from .schemas import InputCJSGTJBA


class TJBAScraper(CjsgScraper[InputCJSGTJBA]):
    """Raspador do Tribunal de Justiça do Estado da Bahia."""

    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJBA
    _cjsg_download = staticmethod(cjsg_download)
    _cjsg_parse = staticmethod(cjsg_parse)

    BASE_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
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
        super().__init__("TJBA", sleep_time=sleep_time, politica=politica)
        self._catalogos = CatalogosLidos()

    def _baixar_cjsg(self, inp: InputCJSGTJBA, retomada: Retomada | None) -> list:
        return self._cjsg_download(
            inp,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            retomada=retomada,
            catalogos=self._catalogos,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJBA, porque o portal exige captcha.

        A consulta pública do PJe de 1º grau (pje1g-consulta.tjba.jus.br) exige um
        Tencent Captcha de arrastar, validado no servidor, que pede uma pessoa
        (revalidado em 10/12/2026, issue #370).

        Raises:
            NotImplementedError: Sempre; a mensagem explica o captcha.
        """
        raise NotImplementedError(
            "Consulta de processos de 1º grau não implementada para o TJBA: a consulta pública do PJe "
            "(pje1g-consulta.tjba.jus.br) exige um Tencent Captcha de arrastar, validado no servidor, que "
            "pede uma pessoa, também num navegador controlado por automação; sem ele, a API responde "
            "'A verificação de segurança (captcha) não foi validada' (revalidado em 10/12/2026, issue #370)."
        )

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJBA.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas 1-based; ``None`` baixa todas. O portal entrega só
                os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.qmd#InputCJSGTJBA) de :class:`InputCJSGTJBA`.

        Com ``paginas=None`` e ``auto_chunk``, a busca acima do teto é dividida
        por data de publicação, da mais recente para a mais antiga, a partir de
        01/02/1980 sem data inicial; a soma pode diferir do total inicial,
        porque o portal segue indexando. O dia que sozinho passa do teto vem até
        10.000 resultados, com ``UserWarning``.

        ``relatores`` é conferido na lista de relatores do portal, lida na
        primeira busca que a usa e guardada na instância do raspador, sem
        validade: para a lista nova, crie outro raspador.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além do teto de 10.000 resultados, antes da
                requisição; nome de ``relatores`` fora da lista de relatores do
                portal, com os mais parecidos, antes da busca; ou erro na
                resposta da API GraphQL.
            InvalidJSONResponseError: Resposta sem JSON (corpo vazio ou HTML)
                depois das tentativas do perfil ``"cjsg"``, ou JSON que não é objeto.
            PaginaInesperadaError: Lista de relatores do portal que não vem,
                lida antes da busca com ``relatores``; primeira página sem
                ``itemCount``; ou página dentro do total vazia ou com as
                decisões de outra.
            ColetaParcialError: Falha depois de outra página baixada, também na
                divisão por data; ``.resultado`` traz o que foi baixado, e a
                mensagem, o intervalo ou as páginas que faltam.

        Avisos:
            ``UserWarning``: Na primeira divisão por data, com o total e o número
            aproximado de requisições, e, com ``auto_chunk=False``, quando a
            coleta para no teto.

        Returns:
            Uma linha por decisão. A ``ementa`` é o campo que a API chama assim,
                e costuma ser a decisão inteira, com cabeçalho, partes e às vezes
                o relatório (mediana de cerca de 8.300 caracteres em 30/11/2026);
                procure a ementa dentro dele se a análise precisar só dela.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
