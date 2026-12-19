"""Scraper for the Tribunal de Justiça do Rio Grande do Sul (TJRS)."""
from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg

from .download import PERFIL_CJSG, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRS


class TJRSScraper(CjsgScraper[InputCJSGTJRS]):
    """Raspador do Tribunal de Justiça do Rio Grande do Sul."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJRS
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://www.tjrs.jus.br/buscas/jurisprudencia/ajax.php"
    DEFAULT_PARAMS: ClassVar[dict[str, str]] = {
        "tipo-busca": "jurisprudencia-mob",
        "client": "tjrs_index",
        "proxystylesheet": "tjrs_index",
        "lr": "lang_pt",
        "oe": "UTF-8",
        "ie": "UTF-8",
        "getfields": "*",
        "filter": "0",
        "entqr": "3",
        "content": "body",
        "accesskey": "p",
        "ulang": "",
        "entqrm": "0",
        "ud": "1",
        "start": "0",
        "aba": "jurisprudencia",
        "sort": "date:D:L:d1"
    }

    #: Perfil HTTP da busca de jurisprudência: nova tentativa em timeout e erro
    #: de conexão, e prazo de conexão curto para o portal fora do ar falhar logo.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(
            timeout=(10, 30),
            retry_on_timeout=True,
            retry_on_connection_error=True,
            expect_json=True,
        ),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajustes por campo do perfil HTTP ``"cjsg"`` (ver
                :class:`~juscraper.core.http.RequestPolicy`), por exemplo
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJRS", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJRS (download + parse).

        Args:
            pesquisa: Termo de busca livre; obrigatório.
            paginas: Páginas 1-based; ``None``
                busca todas. ``paginas=3`` baixa as páginas 1 a 3.
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``classe`` (int | str | None): Código da classe processual (coluna
                  ``cod_classe_cnj`` do resultado; ``460`` é Recurso Inominado).
                * ``assunto`` (int | str | None): Código do assunto (coluna
                  ``cod_assunto_cnj``).
                * ``orgao_julgador`` (int | str | None): Código do órgão julgador
                  (coluna ``cod_org_julg``).
                * ``relator`` (int | str | None): Código do relator (coluna
                  ``cod_relator``); casa com o relator ou com o redator do
                  acórdão. Nestes quatro filtros, o portal aceita só o código:
                  um nome levanta ``ValidationError``.
                * ``data_julgamento_inicio`` (str | date | None): Início do intervalo
                  de julgamento. Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_julgamento_fim`` (str | date | None): Fim do intervalo de
                  julgamento, nos mesmos formatos.
                * ``data_publicacao_inicio`` (str | date | None): Início do intervalo
                  de publicação, nos mesmos formatos.
                * ``data_publicacao_fim`` (str | date | None): Fim do intervalo de
                  publicação, nos mesmos formatos.
                * ``tipo_processo`` (str | None): Tipo de processo.
                * ``secao`` (str | None): ``"civel"``, ``"crime"`` ou ``None`` (as
                  duas), sem distinção de caixa nem de acento (``"Cível"``
                  vale). Outro valor levanta ``ValidationError``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando ``pesquisa`` falta ou quando todos os erros são
                kwargs desconhecidos.
            ValueError: Quando uma data é inválida ou o início é posterior ao
                fim.
            ValidationError: Para os demais erros de validação do schema.
            TJRSBuscaError: Quando o portal responde com erro do Solr no lugar
                dos resultados, como em ``pesquisa`` com aspas sem fechar
                (:class:`juscraper.courts.tjrs.download.TJRSBuscaError`).
            ColetaParcialError: Quando uma página falha depois da primeira
                baixada (erro do Solr, rede depois das tentativas): a busca
                para ali, ``.resultado`` traz as páginas anteriores,
                ``.falhas`` e ``__cause__`` trazem a exceção da página, e a
                mensagem diz as páginas que faltam
                (:class:`juscraper.core.exceptions.ColetaParcialError`).

        Avisos:
            ``UserWarning``: Quando um intervalo de datas vem só com o início
                ou só com o fim. O fim que falta vira a data atual; o início
                que falta vira 01/01/1990.

        Returns:
            Uma linha por decisão, com ``processo``, ``relator``,
                ``orgao_julgador``, ``data_julgamento``, ``data_publicacao``,
                ``classe``, ``assunto`` e ``ementa``, entre outras colunas.
                ``processo`` vem no formato CNJ
                (``5051707-88.2022.8.21.0001``); o número sem 20 dígitos sai
                como o portal o manda.
                ``relator`` é o relator do processo; quando o redator do
                acórdão é outra pessoa, o nome dela vem em ``nome_redator``.

        Examples: Exemplo
            >>> from datetime import date
            >>> import juscraper as jus
            >>> tjrs = jus.scraper("tjrs")
            >>> df = tjrs.cjsg(
            ...     "dano moral",
            ...     paginas=1,
            ...     data_julgamento_inicio=date(2024, 1, 1),
            ...     data_julgamento_fim="31/03/2024",
            ... )

        See Also:
            :class:`InputCJSGTJRS`: fonte dos filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
