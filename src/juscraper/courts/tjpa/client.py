"""Scraper for the Tribunal de Justica do Estado do Para (TJPA)."""
from collections.abc import Mapping
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPA, QueryType, SortBy


class TJPAScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Estado do Pará."""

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

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJPA.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJPA.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPA.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJPA.")

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: str | None = None,
        orgao_julgador_colegiado: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        origem: list | None = None,
        tipo: list | None = None,
        sort_by: SortBy = "datajulgamento",
        sort_order: Literal["asc", "desc"] = "desc",
        query_type: QueryType = "free",
        buscar_em: BuscarEm | None = None,
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> list | str:
        """Baixa resultados crus da busca de jurisprudência do TJPA (várias páginas).

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Respostas JSON cruas (uma por página); com ``retomada``, a pasta,
                que :meth:`cjsg_parse` lê.

        See Also:
            :class:`InputCJSGTJPA` — fonte da verdade dos filtros aceitos.
        """
        # ``None`` deixa valer o default do schema.
        if buscar_em is not None:
            kwargs["buscar_em"] = buscar_em
        inp = apply_input_pipeline_search(
            InputCJSGTJPA,
            "TJPAScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            relator=relator,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            assunto=assunto,
            origem=origem,
            tipo=tipo,
            sort_by=sort_by,
            sort_order=sort_order,
            query_type=query_type,
            auto_chunk=auto_chunk,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJPA",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_manager(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
            ),
        )

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as respostas brutas baixadas por :meth:`cjsg_download`.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, o mesmo DataFrame de :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TJPA", metodo="cjsg")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        relator: str | None = None,
        orgao_julgador_colegiado: str | None = None,
        classe: str | None = None,
        assunto: str | None = None,
        origem: list | None = None,
        tipo: list | None = None,
        sort_by: SortBy = "datajulgamento",
        sort_order: Literal["asc", "desc"] = "desc",
        query_type: QueryType = "free",
        buscar_em: BuscarEm | None = None,
        *,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPA (download + parse).

        Args:
            pesquisa: Termo de busca livre, procurado no campo indicado
                por ``buscar_em``.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal só entrega os 10.000
                primeiros resultados de uma busca (400 páginas de 25): página
                pedida além da 400 levanta ``ValueError`` antes de qualquer
                requisição, e ``None`` numa busca que chega a esse teto divide
                a busca por data de julgamento (ver ``auto_chunk``).
            relator: Nome do relator.
            orgao_julgador_colegiado: Órgão colegiado.
            classe: Classe processual.
            assunto: Assunto.
            origem: Lista de origens (default backend:
                ``["tribunal de justica do estado do para"]``).
            tipo: Lista de tipos de decisão (default backend:
                ``["acordao", "decisao monocratica"]``).
            sort_by: ``"datajulgamento"`` (default), ``"datapublicacao"``
                ou ``"relevancia"``. O índice do portal tem decisões com data
                de julgamento impossível, como o ano 8201 ou 2106 (observado
                em 15/11/2026), e, com o default (``"datajulgamento"`` em
                ordem ``"desc"``), elas vêm primeiro. O juscraper repassa a
                data como a fonte a entrega; para exclui-las, filtre
                ``data_julgamento_fim``. Outra ordenação só as tira do topo.
            sort_order: ``"asc"`` ou ``"desc"``. Default ``"desc"``.
            query_type: ``"free"`` (default) ou ``"anywords"``.
            buscar_em: Onde procurar ``pesquisa``: ``"ementa"``
                (default; ``None`` também) ou ``"inteiro_teor"`` (texto
                integral da decisão, que inclui a ementa), as duas opções do
                portal. Outro valor levanta ``ValidationError``. Em
                26/11/2026, a API ignorava a escolha, também no site: as duas
                procuravam o termo na ementa e no inteiro teor e traziam o
                mesmo resultado.
            auto_chunk: Default ``True``. Acima de 10.000 resultados, o portal
                informa 10.000 (com ``excedeuLimiteTecnico``) e não diz o total
                real. Com ``paginas=None``, a busca que chega a esse número é
                dividida em janelas de data de julgamento que cabem no teto, da
                mais recente para a mais antiga, e todas são baixadas; a busca
                sem data começa no ano 1, porque o índice tem datas como 0015.
                A ordem pedida em ``sort_by`` vale dentro de cada janela, não
                entre elas. A primeira divisão emite ``UserWarning`` com o
                mínimo de requisições, e a coleta de um termo amplo pode ser
                muito longa. O dia que sozinho fica no teto vem até 10.000
                decisões, com ``UserWarning``: em 01/12/2026, mais de 10.000
                decisões do índice tinham data de julgamento 01/01/1970. Ficam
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
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJPA`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos.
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
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando uma página pedida passa da 400, a última do
                teto de 10.000 resultados do portal.
            PaginaInesperadaError: Quando a resposta não traz a contagem ou a
                lista de decisões, ou quando o portal sinaliza um teto
                diferente de 10.000 resultados. Subclasse de ``ValueError``.
            ColetaParcialError: Quando uma requisição falha depois de outra
                página baixada, com a busca dividida por data ou não;
                ``.resultado`` traz o que foi baixado.

        Returns:
            DataFrame com as decisões. ``ementa`` e ``None`` na decisão
                monocrática, que o portal manda sem ementa.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpa = jus.scraper("tjpa")
            >>> df = tjpa.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPA` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            relator=relator,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            assunto=assunto,
            origem=origem,
            tipo=tipo,
            sort_by=sort_by,
            sort_order=sort_order,
            query_type=query_type,
            buscar_em=buscar_em,
            auto_chunk=auto_chunk,
            **kwargs,
        ))
