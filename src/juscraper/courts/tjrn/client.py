"""Scraper for the Tribunal de Justica do Rio Grande do Norte (TJRN)."""

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd

from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgComDiretorioScraper, sem_cpopg, sem_cposg

from .download import cjsg_download_manager
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN


class TJRNScraper(CjsgComDiretorioScraper[InputCJSGTJRN]):
    """Raspador do Tribunal de Justiça do Rio Grande do Norte (TJRN).

    Usa a API JSON do TJRN, sobre Elasticsearch, em ``jurisprudencia.tjrn.jus.br``.
    """

    cpopg = sem_cpopg
    cposg = sem_cposg
    TRIBUNAL_NAME = "TJRN"
    INPUT_CJSG = InputCJSGTJRN
    _cjsg_download = staticmethod(cjsg_download_manager)
    _cjsg_parse = staticmethod(cjsg_parse_manager)

    BASE_URL = "https://jurisprudencia.tjrn.jus.br"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=30, expect_json=True),
    }

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência no TJRN.

        Args:
            pesquisa: Termo de busca, procurado no campo indicado por
                ``buscar_em`` (por padrão, a ementa).
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``.
            **kwargs: Filtros aceitos por nome. Nome desconhecido levanta ``TypeError``.

                * ``numero_processo`` (str | None): Número CNJ do processo.
                * ``classe`` (str | None): Nome da classe judicial, como o portal o mostra
                  (``"APELAÇÃO CÍVEL"``).
                * ``orgao_julgador`` (str | None): Nome do órgão julgador, como o portal o mostra
                  (``"Gabinete 2 da 3ª Turma Recursal"``).
                * ``relator`` (str | None): Nome do relator, como o portal o mostra
                  (``"PAULO LUCIANO MAIA MARQUES"``).
                * ``colegiado`` (str | None): Nome do colegiado, como o portal o mostra
                  (``"Primeira Câmara Cível"``).
                * ``sistema`` (Literal["", "PJE", "SAJ"] | None): Sistema processual, com os valores do portal:
                  ``"PJE"``, ``"SAJ"`` ou vazio para todos. Outro valor (inclusive
                  ``"pje"``) levanta ``ValidationError``.
                * ``decisoes`` (Literal["", "Decisão", "Acórdão", "Sentença"] | None):
                  Tipo de decisão, com os valores do portal:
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
                * ``jurisdicoes`` (Literal["", "TJ", "TR"] | None): Jurisdição, com os valores do portal: ``"TJ"``
                  (órgãos do Tribunal de Justiça), ``"TR"`` (Turmas Recursais e
                  Turma de Uniformização) ou vazio para todas. Outro valor
                  levanta ``ValidationError``. ``"TJ"`` e ``"TR"`` só trazem
                  decisões de 2o grau: com ``grau="1"`` ou
                  ``decisoes="Sentença"``, em que o portal não devolve
                  resultados, levantam ``ValidationError``.
                * ``grau`` (Literal["", "1", "2"] | None): ``"1"`` (primeiro), ``"2"`` (segundo) ou vazio para
                  todos, sempre como texto. Outro valor (inclusive o inteiro
                  ``2``) levanta ``ValidationError``. ``grau="1"`` com
                  ``decisoes="Acórdão"`` e ``grau="2"`` com
                  ``decisoes="Sentença"`` também levantam, porque o portal não
                  devolve resultados para elas. Decisões de 1o grau não tem
                  ementa: ``grau="1"`` com termo na ementa levanta
                  ``ValidationError``; buscar o termo com
                  ``buscar_em="inteiro_teor"``.
                * ``buscar_em`` (Literal["ementa", "inteiro_teor"]): Onde procurar ``pesquisa``: ``"ementa"``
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
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                  ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                  Convertido para ``DD-MM-YYYY`` antes do
                  envio ao backend.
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

        Returns:
            DataFrame com as decisões. ``data_julgamento`` e
                ``data_publicacao`` saem vazias quando o índice grava
                30/12/1899, a data que ele põe no lugar da que falta nas
                decisões do SAJ.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjrn = jus.scraper("tjrn")
            >>> df = tjrn.cjsg("dano moral", paginas=1, buscar_em="inteiro_teor")

        See Also:
            :class:`InputCJSGTJRN` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa, paginas, **kwargs))
