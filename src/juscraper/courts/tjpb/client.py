"""Raspador do Tribunal de Justiça da Paraíba (TJPB)."""
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.pagination import PastaDeRetomada, tabela_da_retomada
from juscraper.utils.params import ler_data_usuario

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJPB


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


class TJPBScraper(CjsgDownloadScraper[InputCJSGTJPB]):
    """Raspador do Tribunal de Justiça da Paraíba (TJPB).

    Usa a busca de jurisprudência do PJe em ``pje-jurisprudencia.tjpb.jus.br``,
    na mesma plataforma desenvolvida pelo TJRN (Laravel e Elasticsearch).
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPB
    _cjsg_download = staticmethod(cjsg_download_manager)

    BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "classes": RequestPolicy(timeout=30),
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
        super().__init__("TJPB", sleep_time=sleep_time, politica=politica)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJPB.

        Args:
            pesquisa: Termo livre, buscado na ementa.
            paginas: Páginas 1-based, de 10 resultados; ``None`` baixa todas. O
                portal entrega só os 10.000 primeiros resultados: a página além
                da 1000 levanta ``ValueError`` antes da requisição.
            **kwargs: [Filtros](../filtros.qmd#InputCJSGTJPB) de :class:`InputCJSGTJPB`.

        O backend aplica ``data_julgamento_*`` a uma data interna de
        disponibilização, não à do julgamento, e devolve decisões fora da
        janela; o ``cjsg`` refiltra o resultado por ``data_julgamento``. Com
        ``paginas=None`` e ``auto_chunk``, a busca acima de 10.000 resultados é
        dividida pela data que o backend filtra, a partir de 01/01/1990 sem data
        inicial; a ordem por relevância vale dentro de cada janela, e o dia que
        sozinho passa do teto vem até o teto.

        Raises:
            InvalidJSONResponseError: Resposta sem JSON depois das tentativas do
                perfil ``"cjsg"``, ou JSON que não é objeto.
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além da 1000.
            ColetaParcialError: Falha depois de outra página baixada;
                ``resultado`` traz o que foi baixado, com o mesmo refiltro por
                data, e a mensagem, as páginas ou o intervalo que faltam.

        Avisos:
            ``UserWarning``: Busca acima de 10.000 resultados, na primeira divisão
            por data ou, com ``auto_chunk=False``, ao parar no teto.

        Returns:
            Uma linha por decisão, só com ``processo``, ``ementa`` e
                ``data_julgamento``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpb = jus.scraper("tjpb")
            >>> df = tjpb.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")
        """
        # Lookup passivo das datas para o post-filter local. Sem `pop`: o
        # pipeline em `cjsg_download` e quem as valida.
        raw_inicio = kwargs.get("data_julgamento_inicio")
        raw_fim = kwargs.get("data_julgamento_fim")

        try:
            brutos = self.cjsg_download(pesquisa, paginas, **kwargs)
        except ColetaParcialError as exc:
            exc.ajustar_resultado(lambda tabela: _na_janela_de_julgamento(tabela, raw_inicio, raw_fim))
            raise
        return _na_janela_de_julgamento(self.cjsg_parse(brutos), raw_inicio, raw_fim)

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as respostas de :meth:`cjsg_download`, sem o refiltro por data de :meth:`cjsg`.

        Args:
            resultados_brutos: Lista de :meth:`cjsg_download`, ou a pasta de ``retomada``.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TJPB", metodo="cjsg")
