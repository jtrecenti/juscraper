"""Scraper for the Tribunal de Justica do Rio Grande do Norte (TJRN)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.deprecacao import resolve_deprecated_alias
from juscraper.utils.params import apply_input_pipeline_search, to_br_date

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import Decisoes, Grau, InputCJSGTJRN, Jurisdicoes, Sistema


def _to_tjrn_date(date_str: str | None) -> str:
    """Convert BR or ISO dates to TJRN's DD-MM-YYYY format.

    The UI at jurisprudencia.tjrn.jus.br sends ``dt_inicio``/``dt_fim`` as
    ``DD-MM-YYYY`` (dashes, not slashes); slashes are silently ignored and
    the backend returns unfiltered results.
    """
    if not date_str:
        return ""
    br = to_br_date(date_str)
    return br.replace("/", "-") if br else ""


class TJRNScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

    Usa a API JSON do TJRN, sobre Elasticsearch, em ``jurisprudencia.tjrn.jus.br``.
    """

    BASE_URL = "https://jurisprudencia.tjrn.jus.br"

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
            "TJRN",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJRN.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1o grau nao implementada para TJRN.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJRN.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2o grau nao implementada para TJRN.")

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        numero_processo: str | None = None,
        id_classe: str | None = None,
        id_orgao_julgador: str | None = None,
        id_relator: str | None = None,
        id_colegiado: str | None = None,
        sistema: Sistema | None = None,
        decisoes: Decisoes | None = None,
        jurisdicoes: Jurisdicoes | None = None,
        grau: Grau | None = None,
        buscar_em: BuscarEm = "ementa",
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRN.

        Args:
            pesquisa: Termo de busca, procurado no campo indicado por
                ``buscar_em`` (por padrão, a ementa).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            numero_processo: Número CNJ do processo. Aceita o alias
                deprecado ``nr_processo``.
            id_classe: ID da classe judicial. Aceita o alias deprecado
                ``id_classe_judicial`` (refs #129).
            id_orgao_julgador: ID do órgão julgador.
            id_relator: ID do relator.
            id_colegiado: ID do colegiado.
            sistema: Sistema processual, com os valores do portal:
                ``"PJE"``, ``"SAJ"`` ou vazio para todos. Outro valor (inclusive
                ``"pje"``) levanta ``ValidationError``.
            decisoes: Tipo de decisão, com os valores do portal:
                ``"Decisão"`` (monocráticas), ``"Acórdão"`` (colegiadas),
                ``"Sentença"`` ou vazio para todas. Outro valor levanta
                ``ValidationError``. ``"Sentença"`` só existe no 1o grau e
                ``"Acórdão"`` só no 2o; ``"Decisão"`` existe nos dois. Como o
                portal não devolve resultados para as combinações cruzadas,
                ``"Sentença"`` com ``grau="2"``, ``"TJ"`` ou ``"TR"`` e
                ``"Acórdão"`` com ``grau="1"`` levantam ``ValidationError``.
                Por padrão, ``pesquisa`` busca na ementa, e no portal só os
                acórdãos têm ementa: com termo na ementa, ``"Sentença"`` e
                ``"Decisão"`` com ``jurisdicoes`` ou ``sistema="PJE"`` levantam
                ``ValidationError``. ``"Decisão"`` sem esses filtros segue
                aceita, mas só algumas monocráticas do SAJ, de 2008, têm
                ementa. Para buscar termo nesses tipos, ver ``buscar_em``.
            jurisdicoes: Jurisdição, com os valores do portal: ``"TJ"``
                (órgãos do Tribunal de Justiça), ``"TR"`` (Turmas Recursais e
                Turma de Uniformização) ou vazio para todas. Outro valor
                levanta ``ValidationError``. ``"TJ"`` e ``"TR"`` só trazem
                decisões de 2o grau: com ``grau="1"`` ou
                ``decisoes="Sentença"``, em que o portal não devolve
                resultados, levantam ``ValidationError``.
            grau: ``"1"`` (primeiro), ``"2"`` (segundo) ou vazio para
                todos, sempre como texto. Outro valor (inclusive o inteiro
                ``2``) levanta ``ValidationError``. ``grau="1"`` com
                ``decisoes="Acórdão"`` e ``grau="2"`` com
                ``decisoes="Sentença"`` também levantam, porque o portal não
                devolve resultados para elas. Decisões de 1o grau não tem
                ementa: ``grau="1"`` com termo na ementa levanta
                ``ValidationError``; buscar o termo com
                ``buscar_em="inteiro_teor"``.
            buscar_em: Onde procurar ``pesquisa``: ``"ementa"``
                (default) ou ``"inteiro_teor"`` (texto integral da decisão,
                campo "Inteiro teor" do portal). No portal só os acórdãos têm
                ementa; o inteiro teor existe em acórdãos, monocráticas e
                sentenças. Outro valor levanta ``ValidationError``. Com
                ``"ementa"`` e termo, ``decisoes="Sentença"``, ``grau="1"`` e
                ``decisoes="Decisão"`` com ``jurisdicoes`` ou
                ``sistema="PJE"`` levantam ``ValidationError``, porque o
                portal não devolve resultados. O portal ignora as preposições
                e as conjunções ``"e"`` e ``"ou"`` em minúsculas: termo só com
                elas (``"a"``, ``"de"``) conta como busca vazia e não levanta.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJRN`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Convertido para ``DD-MM-YYYY`` antes do
                  envio ao backend.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``nr_processo`` -> ``numero_processo``
            * ``id_classe_judicial`` -> ``id_classe``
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

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrn = jus.scraper("tjrn")
            >>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")

        See Also:
            :class:`InputCJSGTJRN` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            numero_processo=numero_processo,
            id_classe=id_classe,
            id_orgao_julgador=id_orgao_julgador,
            id_relator=id_relator,
            id_colegiado=id_colegiado,
            sistema=sistema,
            decisoes=decisoes,
            jurisdicoes=jurisdicoes,
            grau=grau,
            buscar_em=buscar_em,
            **kwargs,
        ))

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        numero_processo: str | None = None,
        id_classe: str | None = None,
        id_orgao_julgador: str | None = None,
        id_relator: str | None = None,
        id_colegiado: str | None = None,
        sistema: Sistema | None = None,
        decisoes: Decisoes | None = None,
        jurisdicoes: Jurisdicoes | None = None,
        grau: Grau | None = None,
        buscar_em: BuscarEm = "ementa",
        **kwargs: Any,
    ) -> list:
        """Baixa as respostas JSON brutas da CJSG do TJRN.

        Aceita os mesmos parâmetros e aliases deprecados de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista das respostas JSON brutas, uma por página.
        """
        numero_processo = resolve_deprecated_alias(
            kwargs, "nr_processo", "numero_processo", numero_processo
        )
        id_classe = resolve_deprecated_alias(
            kwargs, "id_classe_judicial", "id_classe", id_classe
        )
        inp = apply_input_pipeline_search(
            InputCJSGTJRN,
            "TJRNScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            consume_pesquisa_aliases=True,
            numero_processo=numero_processo,
            id_classe=id_classe,
            id_orgao_julgador=id_orgao_julgador,
            id_relator=id_relator,
            id_colegiado=id_colegiado,
            sistema=sistema,
            decisoes=decisoes,
            jurisdicoes=jurisdicoes,
            grau=grau,
            buscar_em=buscar_em,
        )
        return cjsg_download_manager(
            pesquisa=inp.pesquisa,
            buscar_em=inp.buscar_em,
            paginas=inp.paginas_normalizadas,
            request_fn=self._request_with_retry,
            sleep_time=self.sleep_time,
            nr_processo=inp.numero_processo or "",
            id_classe=inp.id_classe or "",
            id_orgao_julgador=inp.id_orgao_julgador or "",
            id_relator=inp.id_relator or "",
            id_colegiado=inp.id_colegiado or "",
            dt_inicio=_to_tjrn_date(inp.data_julgamento_inicio),
            dt_fim=_to_tjrn_date(inp.data_julgamento_fim),
            sistema=inp.sistema or "",
            decisoes=inp.decisoes or "",
            jurisdicoes=inp.jurisdicoes or "",
            grau=inp.grau or "",
        )

    def cjsg_parse(self, resultados_brutos: list) -> pd.DataFrame:
        """Converte as respostas JSON baixadas da CJSG em DataFrame.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`.

        Returns:
            Uma linha por decisão.
        """
        return cjsg_parse_manager(resultados_brutos)
