"""Scraper for the Tribunal de Justica do Estado do Para (TJPA)."""
from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgScraper, sem_cpopg, sem_cposg

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPA


class TJPAScraper(CjsgScraper[InputCJSGTJPA]):
    """Raspador do Tribunal de Justiça do Estado do Pará."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPA
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjpa.jus.br/bff/api/decisoes/buscar"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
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
        super().__init__("TJPA", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPA (download + parse).

        Args:
            pesquisa: Termo de busca livre, procurado na ementa e no inteiro
                teor; o portal não deixa escolher o campo. Palavras soltas
                trazem as decisões com qualquer uma delas; para exigir todas,
                ligue-as com ``E`` (``"furto E roubo"``).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal só entrega os 10.000
                primeiros resultados de uma busca (400 páginas de 25): página
                pedida além da 400 levanta ``ValueError`` antes de qualquer
                requisição, e ``None`` numa busca que chega a esse teto divide
                a busca por data de julgamento (ver ``auto_chunk``).
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``relator`` (str | None): Nome do relator.
                * ``orgao_julgador_colegiado`` (str | None): Órgão colegiado.
                * ``classe`` (str | None): Classe processual.
                * ``assunto`` (str | None): Assunto.
                * ``origem`` (str | list[str] | None): Uma origem ou lista delas:
                  ``"tribunal de justiça do estado do pará"`` (default) e
                  ``"turmas recursais dos juizados especiais"``.
                * ``tipo`` (str | list[str] | None): Um tipo de decisão ou lista
                  deles: ``"acórdão"`` e ``"decisão monocrática"`` (default: os
                  dois). Em ``origem`` e ``tipo``, o valor casa com o do catálogo
                  sem diferença de acento, caixa e espaços (``"acordao"`` vale
                  ``"acórdão"``) e vai ao portal como o catálogo o escreve, porque
                  o portal devolve 0 resultados para o valor sem acento; o valor
                  fora do catálogo levanta ``ValidationError`` antes do pedido,
                  com os mais parecidos.
                * ``sort_by`` (SortBy): ``"datajulgamento"`` (default), ``"datapublicacao"``
                  ou ``"relevancia"``. O índice do portal tem decisões com data
                  de julgamento impossível, como o ano 8201 ou 2106 (observado
                  em 15/11/2026), e, com o default (``"datajulgamento"`` em
                  ordem ``"desc"``), elas vêm primeiro. O juscraper repassa a
                  data como a fonte a entrega; para exclui-las, filtre
                  ``data_julgamento_fim``. Outra ordenação só as tira do topo.
                * ``sort_order`` (Literal["asc", "desc"]): ``"asc"`` ou ``"desc"``. Default ``"desc"``.
                * ``auto_chunk`` (bool): Default ``True``. Acima de 10.000 resultados, o portal
                  informa 10.000 (com ``excedeuLimiteTecnico``) e não diz o total
                  real. Com ``paginas=None``, a busca que chega a esse número é
                  dividida em janelas de data de julgamento que cabem no teto, da
                  mais recente para a mais antiga, e todas são baixadas; a busca
                  sem data começa no ano 1, porque o índice tem datas como 0015.
                  A ordem pedida em ``sort_by`` vale dentro de cada janela, não
                  entre elas. A primeira divisão emite ``UserWarning`` com o
                  mínimo de requisições, e a coleta de um termo amplo pode ser
                  muito longa. O dia que sozinho fica no teto, como 01/01/1970,
                  onde o índice põe a decisão sem data de julgamento (118.505
                  do Tribunal de Justiça em 18/12/2026), é baixado em pedaços
                  restritos por origem, relator, órgão julgador colegiado e
                  classe, com as contagens que o portal manda na resposta, até
                  cada um caber no teto. O pedaço que nenhum desses filtros
                  parte vem até 10.000 decisões, com ``UserWarning``, e as
                  decisões das classes que a contagem do portal não traz (só
                  as 10 mais frequentes) ficam de fora, com outro, ao fim da
                  coleta. Ficam
                  fora de toda janela a decisão sem data de julgamento e a
                  datada depois de hoje (20 em 01/12/2026, como o ano 8201), sem
                  aviso, porque a contagem no teto não permite conferir a soma
                  das janelas. A decisão que reaparece em outra janela sai uma
                  vez só. Se uma requisição falha depois de outra página
                  baixada, levanta ``ColetaParcialError``, com a busca dividida
                  ou não: ``.resultado`` traz o DataFrame do que foi baixado
                  (também em ``cjsg_download``), e a mensagem diz o intervalo de
                  datas ou as páginas que faltam. Com ``False``, ``None`` baixa as 400
                  primeiras páginas e emite ``UserWarning`` quando a contagem
                  chega ao teto. Sem efeito com ``paginas`` explícito.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``. O
                  índice do portal grava a data que falta como 01/01/1970, e
                  quase todas as decisões monocráticas julgadas desde 2022 estão
                  assim (18/12/2026): o filtro as deixa de fora e, com
                  decisões monocráticas no ``tipo``, emite
                  ``FiltroDeDataIncompletoWarning``. A data delas está na coluna
                  ``data_documento``, que o portal não filtra.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos. A maior parte das
                  decisões não tem data de publicação no índice (nos acórdãos,
                  só parte dos publicados em 2026), e o filtro emite
                  ``FiltroDeDataIncompletoWarning``.
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido, quando
                ``tipo`` ou ``origem`` traz valor fora do catálogo do portal, ou
                quando ``tipo`` pede só decisões monocráticas com
                ``data_julgamento_inicio`` de 2023 em diante, busca que o
                portal devolve vazia.
            ValueError: Quando uma página pedida passa da 400, a última do
                teto de 10.000 resultados do portal.
            PaginaInesperadaError: Quando a resposta não traz a contagem ou a
                lista de decisões, ou quando o portal sinaliza um teto
                diferente de 10.000 resultados. Subclasse de ``ValueError``.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não;
                ``.resultado`` traz o que foi baixado.

        Avisos:
            ``FiltroDeDataIncompletoWarning``: Quando o filtro de data deixa de
            fora decisões que o índice guarda sem essa data. Subclasse de
            ``UserWarning``, em ``juscraper.courts.tjpa.exceptions``.

        Returns:
            DataFrame com as decisões. ``ementa`` e ``None`` na decisão
                monocrática, que o portal manda sem ementa. ``data_julgamento``
                e ``data_publicacao`` vêm vazias (``NaT``) quando o índice não
                tem a data, que ele grava como 01/01/1970 ou ``null``: em
                18/12/2026, quase todas as decisões monocráticas julgadas desde
                2022 estavam assim no julgamento. A data delas está em
                ``data_documento``. Não há aviso por linha.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpa = jus.scraper("tjpa")
            >>> df = tjpa.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPA` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
