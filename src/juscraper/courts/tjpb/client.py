"""Scraper for the Tribunal de Justica da Paraiba (TJPB)."""
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search, ler_data_usuario

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import IdOrigem, InputCJSGTJPB


def _to_date(value: object, fallback: date) -> date:
    """A data do usuário como ``date``, para o pós-filtro local, por :func:`ler_data_usuario`.

    Devolve ``fallback`` quando a entrada é ``None``, vazia ou ilegível, para o
    ``DataFrame.between`` ficar aberto do lado que o usuário não informou.
    """
    return ler_data_usuario(value) or fallback


def _na_janela_de_julgamento(df: pd.DataFrame, raw_inicio: object, raw_fim: object) -> pd.DataFrame:
    """As linhas com ``data_julgamento`` na janela pedida (o pós-filtro do ``cjsg``, também no parcial).

    O filtro ``dt_inicio``/``dt_fim`` do backend age sobre uma data interna de
    disponibilização, não sobre ``dt_ementa``, e volta linhas com
    ``dt_ementa`` longe da janela pedida. Os limites abertos
    (``date.min``/``date.max``) mantêm o filtro quando só um lado da janela
    foi passado (refs #195).
    """
    if df.empty or "data_julgamento" not in df.columns:
        return df
    mask = df["data_julgamento"].between(_to_date(raw_inicio, date.min), _to_date(raw_fim, date.max))
    return df[mask].reset_index(drop=True)


class TJPBScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça da Paraíba (TJPB).

    Usa a busca de jurisprudência do PJe em ``pje-jurisprudencia.tjpb.jus.br``,
    na mesma plataforma desenvolvida pelo TJRN (Laravel e Elasticsearch).
    """

    BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "classes": RequestPolicy(timeout=30),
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
        super().__init__("TJPB", sleep_time=sleep_time, politica=politica)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJPB.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJPB.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPB.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJPB.")

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        numero_processo: str | None = None,
        id_classe: str | None = None,
        id_orgao_julgador: str | None = None,
        id_relator: str | None = None,
        id_origem: IdOrigem = "8,2",
        *,
        decisoes: bool = False,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPB.

        Args:
            pesquisa: Termo de busca livre (busca na ementa).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal só entrega os 10.000
                primeiros resultados de uma busca (1000 páginas): página
                pedida além da 1000 levanta ``ValueError`` antes de qualquer
                requisição, e ``None`` numa busca maior divide a busca por
                data (ver ``auto_chunk``).
            numero_processo: Número CNJ do processo.
            id_classe: ID da classe judicial.
            id_orgao_julgador: ID do órgão julgador.
            id_relator: ID do relator.
            id_origem: Filtro de origem. ``"8,2"`` para todos (default),
                ``"8"`` para Turmas Recursais, ``"2"`` para Tribunal Pleno/Câmaras.
            decisoes: Se ``True``, inclui decisões monocráticas.
            auto_chunk: Default ``True``. Com ``paginas=None``, a busca
                com mais de 10.000 resultados é dividida em janelas da data
                que o backend filtra em ``data_julgamento_*`` (a de
                disponibilização, ver abaixo), que cabem no teto do portal,
                da mais recente para a mais antiga, e todas são baixadas: a
                ordem por relevância vale dentro de cada janela, não entre
                elas, e a soma pode diferir do total inicial, porque o portal
                segue indexando. A primeira divisão emite ``UserWarning`` com
                o total e o número aproximado de requisições (~1 s cada, 10
                resultados por página). A busca sem data é dividida de
                01/01/1990 até hoje. O dia que sozinho passa do teto vem até
                o teto, com ``UserWarning``. Com ``False``, ``None`` baixa as
                1000 primeiras páginas e emite ``UserWarning``. Sem efeito
                com ``paginas`` explícito.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJPB`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/YYYY``, ``DD-MM-YYYY``,
                  ``YYYY-MM-DD``, ``YYYY/MM/DD``, ``date`` ou ``datetime``. Convertido para
                  ``DD/MM/YYYY`` antes do envio ao backend. O backend filtra
                  por uma data interna de disponibilização (não por
                  ``dt_ementa``); o cliente aplica um post-filter local sobre
                  ``data_julgamento`` para garantir que a janela pedida bate
                  com o que é devolvido (refs #195).
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ColetaParcialError: Quando uma página falha depois de outra pedida
                já baixada, ou uma requisição falha depois de a busca ter sido
                dividida por data; ``resultado`` traz o que foi baixado, com o
                mesmo pós-filtro de ``data_julgamento``, e a mensagem diz as
                páginas ou o intervalo que falta.

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpb = jus.scraper("tjpb")
            >>> df = tjpb.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJPB` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        # Lookup passivo das datas para o post-filter local. Sem `pop`: o
        # pipeline em `cjsg_download` e quem as valida.
        raw_inicio = kwargs.get("data_julgamento_inicio")
        raw_fim = kwargs.get("data_julgamento_fim")

        try:
            brutos = self.cjsg_download(
                pesquisa=pesquisa,
                paginas=paginas,
                numero_processo=numero_processo,
                id_classe=id_classe,
                id_orgao_julgador=id_orgao_julgador,
                id_relator=id_relator,
                id_origem=id_origem,
                decisoes=decisoes,
                auto_chunk=auto_chunk,
                **kwargs,
            )
        except ColetaParcialError as exc:
            exc.ajustar_resultado(lambda tabela: _na_janela_de_julgamento(tabela, raw_inicio, raw_fim))
            raise
        return _na_janela_de_julgamento(self.cjsg_parse(brutos), raw_inicio, raw_fim)

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        numero_processo: str | None = None,
        id_classe: str | None = None,
        id_orgao_julgador: str | None = None,
        id_relator: str | None = None,
        id_origem: IdOrigem = "8,2",
        *,
        decisoes: bool = False,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas JSON brutas da busca de jurisprudência do TJPB.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista de respostas JSON cruas (uma por página); com ``retomada``,
                a pasta, que :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJPB,
            "TJPBScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            numero_processo=numero_processo,
            id_classe=id_classe,
            id_orgao_julgador=id_orgao_julgador,
            id_relator=id_relator,
            id_origem=id_origem,
            decisoes=decisoes,
            auto_chunk=auto_chunk,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJPB",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_manager(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
            ),
        )

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Parse downloaded CJSG JSON responses.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas. O
                pós-filtro de ``data_julgamento`` de :meth:`cjsg` não é
                aplicado aqui.

        Returns:
            DataFrame com as decisões.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager)
