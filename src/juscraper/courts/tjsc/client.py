"""Scraper for the Tribunal de Justica de Santa Catarina (TJSC)."""
from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.pagination import PastaDeRetomada, baixar_com_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import PERFIL_CJSG, cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJSC


class TJSCScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Santa Catarina (TJSC).

    Usa a busca de jurisprudência do eproc em ``eprocwebcon.tjsc.jus.br``.
    """

    BASE_URL = "https://eprocwebcon.tjsc.jus.br"

    #: O portal derruba às vezes a conexão keep-alive reaproveitada. A busca é POST, que o ``HTTPScraper`` não
    #: repete sozinho nessa queda (#440); o perfil liga a nova tentativa.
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
        buscar_em: BuscarEm | None = None,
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
                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando a página lida não traz "N documentos encontrados",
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
        buscar_em: BuscarEm | None = None,
        processo: str | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML brutas do TJSC.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.

        Returns:
            Lista do HTML bruto, uma string por página; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.
        """
        if buscar_em is not None:  # ``None`` fica com o default do schema (``"ementa"``)
            kwargs["buscar_em"] = buscar_em
        inp = apply_input_pipeline_search(
            InputCJSGTJSC,
            "TJSCScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            processo=processo,
        )
        return baixar_com_retomada(
            inp,
            tribunal="TJSC",
            metodo="cjsg",
            baixar=lambda retomada: cjsg_download_manager(
                inp, request_fn=self._request_with_retry, sleep_time=self.sleep_time, retomada=retomada
            ),
        )

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte as páginas HTML baixadas em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager, tribunal="TJSC", metodo="cjsg")
