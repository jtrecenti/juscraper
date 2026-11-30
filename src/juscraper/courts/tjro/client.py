"""Scraper for the Tribunal de Justica de Rondonia (TJRO)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.deprecacao import posicionais_deprecados, resolve_deprecated_alias
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRO


class TJROScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça de Rondônia (TJRO).

    Usa o backend do JURIS, sobre Elasticsearch, em ``juris-back.tjro.jus.br``.
    """

    BASE_URL = "https://juris.tjro.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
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
            "TJRO",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJRO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJRO.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJRO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJRO.")

    @posicionais_deprecados
    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo: list | None = None,
        numero_processo: str | None = None,
        relator: str | None = None,
        orgao_julgador: int | str | None = None,
        orgao_julgador_colegiado: int | str | None = None,
        classe: str | None = None,
        instancia: list | None = None,
        *,
        termo_exato: bool = False,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRO.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. O portal só entrega os 10.000
                primeiros resultados de uma busca (1000 páginas): página
                pedida além da 1000 levanta ``ValueError`` antes de qualquer
                requisição, e ``None`` numa busca maior divide a busca por
                data de julgamento (ver ``auto_chunk``).
            tipo: Tipos de documento. Default backend
                ``["EMENTA"]``. O backend compara o valor exato, com acento
                e em maiúsculas: ``"EMENTA"``, ``"ACÓRDÃO"``, ``"DECISÃO"``,
                ``"SENTENÇA"`` e ``"VOTO"``. ``"ACORDAO"`` ou ``"ementa"``
                devolvem zero resultados.
            numero_processo: Número CNJ. Aceita o alias deprecado
                ``nr_processo``.
            relator: Nome do relator. Aceita o alias deprecado
                ``magistrado`` (refs #129).
            orgao_julgador: ID do órgão julgador.
            orgao_julgador_colegiado: ID do órgão colegiado.
            classe: Nome da classe judicial. Aceita o alias deprecado
                ``classe_judicial`` (refs #129).
            instancia: Instâncias (ex.: ``[1]``, ``[2]``, ``[1, 2]``).
            termo_exato: Busca por termo exato.
            auto_chunk: Default ``True``. Com ``paginas=None``, a busca
                com mais de 10.000 resultados é dividida em janelas de data de
                julgamento que cabem no teto do portal, da mais recente para a
                mais antiga, e todas são baixadas: a ordem por relevância vale
                dentro de cada janela, não entre elas, e a soma pode diferir
                do total inicial, porque o portal segue indexando. A
                primeira divisão emite ``UserWarning`` com o total e o número
                aproximado de requisições (~1 s cada, 10 resultados por
                página). O dia que sozinho passa do teto vem até o teto, com
                ``UserWarning``. Com ``False``,
                ``None`` baixa as 1000 primeiras páginas e emite
                ``UserWarning``. Sem efeito com ``paginas`` explícito.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJRO`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``nr_processo`` -> ``numero_processo``
            * ``magistrado`` -> ``relator``
            * ``classe_judicial`` -> ``classe``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``

        Raises:
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"cjsg"``, ou
                traz JSON que não é objeto. Subclasse de ``ValueError``.
            TypeError: Quando um kwarg desconhecido é passado.
            ValueError: Quando um canônico e seu alias deprecado são passados
                simultaneamente.
            ValidationError: Quando um filtro tem formato inválido.
            ColetaParcialError: Quando uma requisição falha depois de a busca
                ter sido dividida por data. ``.resultado`` traz o DataFrame
                do que foi baixado, também em ``cjsg_download``, e a mensagem
                diz o intervalo que falta.

        Returns:
            DataFrame com as decisões. ``id_documento`` traz a chave do
                documento no portal (o ``_id`` da resposta). O portal indexa
                algumas decisões duas vezes, como dois documentos de conteúdo
                igual: as linhas saem iguais em todas as outras colunas, e
                nenhuma é removida.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjro = jus.scraper("tjro")
            >>> df = tjro.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJRO` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo=tipo,
            numero_processo=numero_processo,
            relator=relator,
            orgao_julgador=orgao_julgador,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            instancia=instancia,
            termo_exato=termo_exato,
            auto_chunk=auto_chunk,
            **kwargs,
        ))

    @posicionais_deprecados
    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo: list | None = None,
        numero_processo: str | None = None,
        relator: str | None = None,
        orgao_julgador: int | str | None = None,
        orgao_julgador_colegiado: int | str | None = None,
        classe: str | None = None,
        instancia: list | None = None,
        *,
        termo_exato: bool = False,
        auto_chunk: bool = True,
        **kwargs: Any,
    ) -> list:
        """Baixa as respostas JSON brutas da CJSG do TJRO.

        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista das respostas JSON brutas, uma por página.
        """
        numero_processo = resolve_deprecated_alias(
            kwargs, "nr_processo", "numero_processo", numero_processo
        )
        relator = resolve_deprecated_alias(
            kwargs, "magistrado", "relator", relator
        )
        classe = resolve_deprecated_alias(
            kwargs, "classe_judicial", "classe", classe
        )
        inp = apply_input_pipeline_search(
            InputCJSGTJRO,
            "TJROScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            consume_pesquisa_aliases=True,
            tipo=tipo,
            numero_processo=numero_processo,
            relator=relator,
            orgao_julgador=orgao_julgador,
            orgao_julgador_colegiado=orgao_julgador_colegiado,
            classe=classe,
            instancia=instancia,
            termo_exato=termo_exato,
            auto_chunk=auto_chunk,
        )
        return cjsg_download_manager(
            pesquisa=inp.pesquisa,
            paginas=inp.paginas_normalizadas,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            auto_chunk=inp.auto_chunk,
            tipo=inp.tipo,
            nr_processo=inp.numero_processo or "",
            relator=inp.relator or "",
            orgao_julgador=inp.orgao_julgador if inp.orgao_julgador is not None else "",
            orgao_julgador_colegiado=(
                inp.orgao_julgador_colegiado if inp.orgao_julgador_colegiado is not None else ""
            ),
            classe=inp.classe or "",
            data_julgamento_inicio=inp.data_julgamento_inicio or "",
            data_julgamento_fim=inp.data_julgamento_fim or "",
            instancia=inp.instancia,
            termo_exato=inp.termo_exato,
        )

    def cjsg_parse(self, resultados_brutos: list) -> pd.DataFrame:
        """Converte as respostas JSON baixadas da CJSG em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`.

        Returns:
            Uma linha por decisão.
        """
        return cjsg_parse_manager(resultados_brutos)
