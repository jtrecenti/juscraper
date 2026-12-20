"""Scraper for the Tribunal de Justica de Roraima (TJRR)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
from requests.cookies import remove_cookie_by_name

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import Retomada

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRR


class TJRRScraper(CjsgComDiretorioScraper[InputCJSGTJRR]):
    """Raspador do Tribunal de Justiça de Roraima (TJRR).

    Usa a busca de jurisprudência em JSF/PrimeFaces de ``jurisprudencia.tjrr.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRR"
    INPUT_CJSG = InputCJSGTJRR
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjrr.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "formulario": RequestPolicy(timeout=30),
        "cjsg": RequestPolicy(timeout=60),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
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
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``relator`` (str | list[str] | None): Nome regimental de um
                  magistrado, ou lista deles, como na coluna ``relator`` (ex.:
                  ``"ALMIRO PADILHA"`` ou ``["ALMIRO PADILHA", "ERICK LINHARES"]``). Vale para as três
                  listas do formulário: 2º grau (``menuinicial:relatorList``),
                  Turma Recursal (``relatorList2``) e magistrados aposentados e
                  ex-convocados (``relatorList3``), e nomes de listas diferentes
                  vão juntos. Os values dessas listas são beans Java
                  serializados; o scraper baixa o form GET inicial e resolve
                  cada nome regimental para o bean correspondente. Match
                  sem diferença de acento, caixa e espaços —
                  ``"cristovao suter"``, ``" Cristóvão  Suter "`` e
                  ``"CRISTÓVÃO SUTER"`` resolvem para o mesmo magistrado.
                  ``ValueError`` se algum nome não bater, com os nomes mais
                  parecidos do formulário.
                  Antes da busca, o scraper marca os relatores no servidor
                  com o AJAX que o checkbox de cada lista dispara; sem ele, o
                  servidor ignora o filtro. Refs #158.
                * ``orgao_julgador`` (list | None): Códigos do órgão julgador
                  (ex.: ``["PRIMEIRA_TURMA_CIVEL"]``). Backend:
                  ``menuinicial:tipoOrgaoList``.
                * ``classe`` (str | None): Nome da "Espécie de Recurso", como no
                  formulário (ex.: ``"Apelação Cível"``, que a coluna ``classe``
                  traz como ``"AC - Apelação Cível"``). Mesmo match do
                  ``relator``; ``ValueError`` se o nome não bater ou casar
                  com mais de uma opção. Backend:
                  ``menuinicial:tipoClasseList``, com o código da opção.
                * ``numero_processo`` (str | None): Número do processo, CNJ
                  (20 dígitos) ou SISCOM (13), com ou sem máscara. Backend:
                  ``menuinicial:numProcesso``, só com os dígitos.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Backend: ``menuinicial:datainicial_input``
                  / ``menuinicial:datafinal_input``, com
                  ``menuinicial:tipoProcedimento=JULGAMENTO``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Mesmos formatos. O portal tem um
                  intervalo de datas só: vai nos mesmos campos, com
                  ``menuinicial:tipoProcedimento=PUBLICACAO``, e não pode vir
                  junto com ``data_julgamento_*`` (``ValidationError``).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando ``relator`` ou ``classe`` contém nome não
                encontrado no form, ou a ``classe`` casa com mais de uma opção.
            PaginaInesperadaError: Quando o servidor não confirma os relatores
                escolhidos; quando a resposta da busca não é a página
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
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))

    def _baixar_cjsg(self, inp: InputCJSGTJRR, retomada: Retomada | None) -> list:
        self._descartar_sessao_jsf()
        return super()._baixar_cjsg(inp, retomada)

    def _descartar_sessao_jsf(self) -> None:
        """Descarta o ``JSESSIONID`` para que a busca comece numa sessão JSF nova.

        O portal guarda a última busca na sessão: com o ``JSESSIONID`` de uma
        busca anterior, o GET inicial devolve a página de resultados, sem o
        form ``menuinicial``, e o POST da busca nova é ignorado em silêncio,
        trazendo os resultados da busca anterior (conferido ao vivo).
        """
        remove_cookie_by_name(self.session.cookies, "JSESSIONID")
