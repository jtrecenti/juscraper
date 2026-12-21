"""Scraper for the Tribunal de Justica do Estado da Bahia (TJBA)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cposg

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
        """Pesquisa jurisprudência do TJBA (download + parse).

        Devolve um DataFrame pronto para análise.

        A coluna ``ementa`` traz o campo que a API chama de ementa, sem
        alteração, e ele costuma ser a decisão inteira: em 30/11/2026, nos 12
        acórdãos de ``cjsg('"apostas online"')``, a mediana foi de cerca de
        8.300 caracteres, começando pelo cabeçalho do tribunal e pelas partes,
        e metade trazia o relatório. Trate a coluna como o texto da decisão e
        procure a ementa dentro dele se a análise precisar só dela.

        Args:
            pesquisa: Termo de busca.
            paginas: Páginas a baixar (1-based). ``int``: ``paginas=3`` baixa as
                páginas 1 a 3. ``range``: ``range(1, 4)`` baixa as páginas 1 a 3.
                ``None``: baixa todas.
                O portal só entrega os 10.000 primeiros resultados de uma busca
                (1000 páginas de 10): página pedida além desse teto levanta
                ``ValueError`` antes de qualquer requisição, e ``None`` numa busca
                maior divide a busca por data de publicação (ver ``auto_chunk``).
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``numero_recurso`` (str | None): Número do processo/recurso.
                * ``orgaos`` (list | None): Lista de IDs de órgão julgador.
                * ``relatores`` (str | list[str] | None): Nome do relator, ou lista deles, como a
                  coluna ``relator`` os traz. O nome casa com a lista de relatores do portal sem
                  diferença de acento, de caixa e de espaços, e vai à busca como a lista o escreve
                  (completo e em maiúsculas, a forma que o portal compara). Nome fora da lista, que
                  o portal responderia com 0 resultados, levanta ``ValueError`` com os mais
                  parecidos, antes da busca; o id do relator é recusado no schema. Custa um pedido
                  a mais, o da lista.
                * ``classe`` (list | None): Lista de IDs de classe.
                * ``data_publicacao_inicio`` (str | date | None): Data inicial de publicação: ``DD/MM/AAAA``,
                  ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou
                  ``datetime``.
                * ``data_publicacao_fim`` (str | date | None): Data final de publicação (mesmos formatos).
                * ``segundo_grau`` (bool): Inclui resultados do segundo grau (default ``True``).
                * ``turmas_recursais`` (bool): Inclui resultados das turmas recursais (default
                  ``True``).
                * ``tipo_acordaos`` (bool): ``True`` (default) traz os acórdãos; ``False`` traz só as
                  decisões monocráticas, que o portal não mistura aos acórdãos.
                * ``ordenado_por`` (Literal["dataPublicacao", "relevancia"]):
                  ``"dataPublicacao"`` (default) ou ``"relevancia"``.
                * ``tamanho_pagina`` (int): Resultados por página (default 10).
                * ``auto_chunk`` (bool): Default ``True``. Com ``paginas=None``, a busca com mais de
                  10.000 resultados é dividida em janelas de data de publicação que
                  cabem no teto do portal, da mais recente para a mais antiga, e todas
                  são baixadas; a soma pode diferir do total inicial, porque o portal
                  segue indexando. A primeira divisão emite ``UserWarning`` com o
                  total e o número aproximado de requisições (~1 s cada). O dia que
                  sozinho passa do teto vem até o teto, com ``UserWarning``. Se uma
                  requisição falha depois de outra página baixada, levanta
                  ``ColetaParcialError``, com a busca dividida ou não:
                  ``.resultado`` traz o DataFrame do que foi baixado (também em
                  ``cjsg_download``), e a mensagem diz o intervalo de datas ou as
                  páginas que faltam. Com ``False``, ``None`` baixa as páginas até
                  o teto e emite ``UserWarning``. Sem efeito com ``paginas``
                  explícito.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando todos os erros são kwargs desconhecidos.
            ValidationError: Para os demais erros de validação do schema.
            ValueError: Quando uma página pedida passa do teto de 10.000 resultados
                do portal, quando um nome de ``relatores`` não está na lista de
                relatores do portal, ou quando a API GraphQL responde com erros.
            PaginaInesperadaError: Quando a lista de relatores do portal, lida
                antes da busca com ``relatores``, não vem, ou quando a primeira
                página não traz a contagem de resultados.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não;
                ``.resultado`` traz o que foi baixado.

        Returns:
            Resultados de jurisprudência, uma linha por decisão.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjba = jus.scraper("tjba")
            >>> df = tjba.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
