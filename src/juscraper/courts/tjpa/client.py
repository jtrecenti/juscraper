"""Raspador do Tribunal de Justiça do Estado do Pará (TJPA)."""

from __future__ import annotations

import functools
from collections.abc import Mapping
from typing import Any, ClassVar

from juscraper.common.opcoes import CatalogosLidos
from juscraper.common.sob_demanda import np, pd
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination.retomada import OpcoesDaPasta

from .download import RESULTS_PER_PAGE, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPA


class TJPAScraper(CjsgScraper[InputCJSGTJPA]):
    """Raspador do Tribunal de Justiça do Estado do Pará."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPA
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)
    _opcoes_da_pasta = OpcoesDaPasta(identidade={"tamanho_pagina": RESULTS_PER_PAGE})

    BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
            politica: Ajustes por campo dos perfis HTTP
                (:class:`~juscraper.core.http.RequestPolicy`), como
                ``{"cjsg": {"timeout": 60, "max_retries": 5}}``.
        """
        super().__init__("TJPA", sleep_time=sleep_time, politica=politica)
        # As listas do catálogo de filtros lidas do portal ficam nesta instância (``CatalogosLidos``).
        self._cjsg_download = functools.partial(cjsg_download_manager, catalogos=CatalogosLidos())

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência do 2º grau e das turmas recursais no TJPA.

        Args:
            pesquisa: Termo livre, procurado na ementa e no inteiro teor; o portal
                não deixa escolher o campo. Palavras soltas trazem as decisões com
                qualquer uma delas; para exigir todas, ligue-as com ``E``
                (``"furto E roubo"``).
            paginas: Páginas 1-based, de 100 decisões; ``None`` baixa todas. O
                portal entrega só os 10.000 primeiros resultados.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPA) de :class:`InputCJSGTJPA`.

        O índice grava a data que falta como 01/01/1970: quase todas as decisões
        monocráticas julgadas desde 2022 estão assim no julgamento, e a maior
        parte das decisões, na publicação. O filtro de data as deixa de fora; a
        data delas está na coluna ``data_documento``, que o portal não filtra.

        Acima do teto, o portal informa 10.000 e não o total real. Com
        ``paginas=None`` e ``auto_chunk``, a busca que chega a ele é dividida
        por data de julgamento a partir do ano 1 (o índice tem datas como 0015);
        ``sort_by`` vale dentro de cada janela. O dia que sozinho fica no teto,
        como 01/01/1970, é baixado em pedaços por instância, relator, órgão
        colegiado e classe, com as contagens da resposta; o pedaço que nenhum
        deles parte vem até 10.000 decisões, e as classes fora das 10 que a
        contagem traz ficam de fora. A decisão sem data de julgamento ou datada
        depois de hoje fica fora de toda janela, sem aviso.

        Raises:
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas do
                perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido, ``tipo`` fora do
                catálogo do portal, ou só monocráticas com
                ``data_julgamento_inicio`` de 2023 em diante.
            ValueError: Página além da 100, antes da requisição; ``relator``,
                ``orgao_julgador_colegiado`` ou ``classe`` fora do catálogo de
                filtros do portal, ou que casa com mais de uma opção dele,
                antes da busca.
            PaginaInesperadaError: Resposta sem a contagem ou a lista, teto
                diferente de 10.000, ou catálogo de filtros sem a lista.
            ColetaParcialError: Falha depois de outra página baixada;
                ``.resultado`` traz o que foi baixado, e a mensagem, o intervalo
                ou as páginas que faltam.

        Avisos:
            ``FiltroDeDataIncompletoWarning``: Filtro de data que deixa de fora
            decisões guardadas sem essa data (subclasse de ``UserWarning``, em
            ``juscraper.courts.tjpa.exceptions``).
            ``UserWarning``: Primeira divisão por data, com o mínimo de
            requisições, ou busca no teto com ``auto_chunk=False``; pedaço do dia
            que fica no teto e classes que nenhum pedaço alcança.

        Returns:
            Uma linha por decisão; ``instancia`` diz de quem ela é:
                ``"segundo_grau"`` ou ``"turma_recursal"``. ``ementa`` é ``None`` na decisão monocrática,
                que o portal manda sem ela, e ``assunto`` junta os assuntos com
                ``"; "``. ``data_julgamento`` e ``data_publicacao`` vêm vazias
                (``NaT``) quando o índice não tem a data, que ele grava como
                01/01/1970 ou ``null``; ``data_documento`` traz a data dessas
                decisões, como vem.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpa = jus.scraper("tjpa")
            >>> df = tjpa.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
