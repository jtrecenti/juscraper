"""Scraper for the Tribunal de Justica de Santa Catarina (TJSC)."""
from collections.abc import Mapping
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.deprecacao import resolve_buscar_em
from juscraper.utils.params import apply_input_pipeline_search

from .download import PERFIL_CJSG, RDO_CAMPO, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJSC

#: Valores do alias deprecado ``campo`` -> ``buscar_em``.
_CAMPO_PARA_BUSCAR_EM = {campo: buscar_em for buscar_em, campo in RDO_CAMPO.items()}
#: ``buscar_em`` mais os valores de ``campo`` (convertidos, com aviso) e ``None`` (default do schema).
BuscarEmAceito = BuscarEm | Literal["E", "I"] | None


class TJSCScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    """

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada.
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        PERFIL_CJSG: RequestPolicy(timeout=60, retry_on_connection_error=True),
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
            "TJSC",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJSC.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJSC.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJSC.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJSC.")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        buscar_em: BuscarEmAceito = None,
        processo: str | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJSC.

        Args:
            pesquisa: Termo de busca livre, procurado no campo indicado
                por ``buscar_em``.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            buscar_em: Onde procurar ``pesquisa``: ``"ementa"``
                (default; ``None`` também) ou ``"inteiro_teor"`` (texto
                integral da decisão, que inclui a ementa). Outro valor levanta
                ``ValidationError``.
            processo: Filtro por número do processo.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJSC`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Mapeado para ``dt_decisao_*`` no backend, que recebe
                  ``DD/MM/YYYY``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_publicacao_de`` / ``data_publicacao_ate`` -> ``data_publicacao_inicio`` / ``data_publicacao_fim``
            * ``campo`` -> ``buscar_em``: ``campo="E"`` vira
              ``buscar_em="ementa"`` e ``campo="I"``, ``buscar_em="inteiro_teor"``.
              ``"E"`` e ``"I"`` em ``buscar_em`` (``campo`` por posição)
              também são convertidos, com aviso

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando ``campo`` e ``buscar_em`` são passados juntos,
                ou quando a página lida não traz "N documentos encontrados",
                por exemplo depois de uma mudança de markup do portal, também
                com ``paginas=1``.
            RuntimeError: Quando o portal redireciona a busca (mudança de endereço).
            requests.ConnectionError: Quando o portal derruba a conexão em
                todas as tentativas do perfil HTTP ``"cjsg"`` (ajustável com
                ``politica={"cjsg": {...}}`` no construtor).

        Avisos:
            ``UserWarning``: Quando algum registro sai sem número de processo
                (nem link nem texto ``<numero>/TJSC``); a coluna ``processo``
                fica vazia nessas linhas.

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjsc = jus.scraper("tjsc")
            >>> df = tjsc.cjsg("dano moral", paginas=1,
            ...                data_publicacao_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJSC` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            buscar_em=buscar_em,
            processo=processo,
            **kwargs,
        ))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        buscar_em: BuscarEmAceito = None,
        processo: str | None = None,
        **kwargs: Any,
    ) -> list:
        """Baixa as páginas HTML brutas do TJSC.

        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista do HTML bruto, uma string por página.
        """
        resolve_buscar_em(kwargs, "campo", buscar_em, _CAMPO_PARA_BUSCAR_EM)
        inp = apply_input_pipeline_search(
            InputCJSGTJSC,
            "TJSCScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            consume_pesquisa_aliases=True,
            processo=processo,
        )
        return cjsg_download_manager(
            pesquisa=inp.pesquisa,
            paginas=inp.paginas_normalizadas,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            buscar_em=inp.buscar_em,
            processo=inp.processo or "",
            dt_decisao_inicio=inp.data_julgamento_inicio or "",
            dt_decisao_fim=inp.data_julgamento_fim or "",
            dt_publicacao_inicio=inp.data_publicacao_inicio or "",
            dt_publicacao_fim=inp.data_publicacao_fim or "",
        )

    def cjsg_parse(self, resultados_brutos: list) -> pd.DataFrame:
        """Converte as páginas HTML baixadas em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`.

        Returns:
            Uma linha por decisão.
        """
        return cjsg_parse_manager(resultados_brutos)
