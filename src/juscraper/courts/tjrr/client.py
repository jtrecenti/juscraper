"""Scraper for the Tribunal de Justica de Roraima (TJRR)."""

from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd
from requests.cookies import remove_cookie_by_name

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRR


class TJRRScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Roraima (TJRR).

    Usa a busca de jurisprudência em JSF/PrimeFaces de ``jurisprudencia.tjrr.jus.br``.
    """

    BASE_URL = "https://jurisprudencia.tjrr.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            verbose: Nível de log; ``0`` silencia as mensagens informativas.
            download_path: Pasta dos arquivos baixados; com ``None``, uma pasta
                temporária é criada no primeiro uso.
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            **kwargs: Demais opções de :class:`~juscraper.core.http.HTTPScraper`,
                como ``politica``; nome desconhecido levanta ``TypeError``.
        """
        super().__init__(
            "TJRR",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJRR.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJRR.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJRR.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJRR.")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: list | None = None,
        orgao_julgador: list | None = None,
        especie: list | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRR.

        Args:
            pesquisa: Termo de busca livre (busca na ementa).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal mostra duas tabelas, cada uma
                com paginador próprio: acórdãos e decisões monocráticas. A
                página ``n`` traz a página ``n`` de cada uma (até 10 + 10
                linhas); com ``None``, o download vai até o fim da mais longa.
            relator: Lista de nomes regimentais de
                magistrados (ex.: ``["ALMIRO PADILHA", "ERICK LINHARES"]``).
                O backend usa um ``SelectManyCheckbox``
                (``menuinicial:relatorList``) cujos values são beans Java
                serializados; o scraper baixa o form GET inicial e resolve
                cada nome regimental para o bean correspondente. Match
                insensível a caixa e diacrítico — ``"cristovao suter"``,
                ``"Cristóvão Suter"`` e ``"CRISTÓVÃO SUTER"`` resolvem
                para o mesmo magistrado. ``ValueError`` se algum nome não
                bater (a mensagem lista os nomes na forma canônica:
                UPPERCASE com acento). Refs #158.
            orgao_julgador: Códigos do órgão julgador
                (ex.: ``["PRIMEIRA_TURMA_CIVEL"]``). Backend:
                ``menuinicial:tipoOrgaoList``.
            especie: Códigos do tipo de decisão
                (ex.: ``["ACORDAO"]``). Backend: ``menuinicial:tipoEspecieList``.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJRR`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Backend: ``menuinicial:datainicial_input``
                  / ``menuinicial:datafinal_input``.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando ``relator`` contém nome não encontrado no form.
            PaginaInesperadaError: Quando a resposta da busca não é a página
                de resultados (formulário, página de erro), também com
                ``paginas=1``; ou, com páginas além da 1: a página de
                resultados não traz tabela, uma tabela vem sem o elemento dela
                ou sem o paginador ("(1 of N)"), a resposta parcial de uma
                página não traz a tabela pedida (sessão JSF expirada), ou uma
                página dentro do total vem sem resultados ou repete outra.
                Subclasse de ``ValueError`` e ``RuntimeError``; com outra
                página pedida já baixada, vem dentro do ``ColetaParcialError``.
            ValidationError: Quando um filtro tem formato inválido.

        Returns:
            DataFrame com as decisões: acórdãos e decisões monocráticas
                juntos. A coluna ``tipo_decisao`` diz a origem de cada linha
                (``"acordao"`` ou ``"monocratica"``).

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrr = jus.scraper("tjrr")
            >>> df = tjrr.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJRR` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            relator=relator,
            orgao_julgador=orgao_julgador,
            especie=especie,
            **kwargs,
        ))

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: list | None = None,
        orgao_julgador: list | None = None,
        especie: list | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        **kwargs: Any,
    ) -> list:
        """Baixa as páginas HTML brutas do TJRR.

        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista do HTML bruto, uma string por página.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJRR,
            "TJRRScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            consume_pesquisa_aliases=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            relator=relator,
            orgao_julgador=orgao_julgador,
            especie=especie,
        )
        self._descartar_sessao_jsf()
        return cjsg_download_manager(
            pesquisa=inp.pesquisa,
            paginas=inp.paginas_normalizadas,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            relator=inp.relator,
            data_inicio=inp.data_julgamento_inicio or "",
            data_fim=inp.data_julgamento_fim or "",
            orgao_julgador=inp.orgao_julgador,
            especie=inp.especie,
        )

    def _descartar_sessao_jsf(self) -> None:
        """Descarta o ``JSESSIONID`` para que a busca comece numa sessão JSF nova.

        O portal guarda a última busca na sessão: com o ``JSESSIONID`` de uma
        busca anterior, o GET inicial devolve a página de resultados, sem o
        form ``menuinicial``, e o POST da busca nova é ignorado em silêncio,
        trazendo os resultados da busca anterior (conferido ao vivo).
        """
        remove_cookie_by_name(self.session.cookies, "JSESSIONID")

    def cjsg_parse(self, resultados_brutos: list) -> pd.DataFrame:
        """Converte as páginas HTML baixadas em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`.

        Returns:
            Uma linha por decisão.
        """
        return cjsg_parse_manager(resultados_brutos)
