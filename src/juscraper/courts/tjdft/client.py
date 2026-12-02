"""Module for the scraper of the Court of Justice of the Federal District and Territories (TJDFT)."""

from collections.abc import Mapping
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.schemas import BuscarEm
from juscraper.utils.pagination import PastaDeRetomada, abrir_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import cjsg_download
from .parse import cjsg_tabela
from .schemas import InputCJSGTJDFT


class TJDFTScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Distrito Federal e dos Territórios (TJDFT)."""

    BASE_URL = "https://jurisdf.tjdft.jus.br/api/v1/pesquisa"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=10, expect_json=True),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Configura o raspador.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página do ``cjsg``
                depois da primeira.
            politica: Ajustes do perfil HTTP ``cjsg``.
        """
        super().__init__("TJDFT", sleep_time=sleep_time, politica=politica)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJDFT.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJDFT does not implement cpopg.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJDFT.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("TJDFT does not implement cposg.")

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        *,
        sinonimos: bool = True,
        espelho: bool = True,
        buscar_em: BuscarEm | None = None,
        tamanho_pagina: int | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as respostas cruas da pesquisa de jurisprudência do TJDFT.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None``
                busca todas.
            sinonimos: Inclui sinônimos do termo na busca.
            espelho: Pesquisa no espelho do acórdão.
            buscar_em: ``"ementa"`` (default; ``None`` também)
                ou ``"inteiro_teor"``. Ver :meth:`cjsg`.
            tamanho_pagina: Resultados por página, de 1 a 40
                (acima disso a API responde HTTP 400). ``None`` usa 10.
            **kwargs: Filtros aceitos por :meth:`cjsg`; veja lá.

        Returns:
            Os registros do JSON da API, um por acórdão; com ``retomada``, a
                pasta, que :meth:`cjsg_parse` lê.
        """
        # ``None`` deixa valer o default do schema.
        if tamanho_pagina is not None:
            kwargs["tamanho_pagina"] = tamanho_pagina
        if buscar_em is not None:
            kwargs["buscar_em"] = buscar_em
        inp = apply_input_pipeline_search(
            InputCJSGTJDFT,
            "TJDFTScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            sinonimos=sinonimos,
            espelho=espelho,
        )
        with abrir_retomada(inp, tribunal="TJDFT", metodo="cjsg") as retomada:
            brutos: list = cjsg_download(
                inp,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                base_url=self.BASE_URL,
                retomada=retomada,
            )
        return brutos if retomada is None else retomada.caminho

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Converte os registros brutos da API no DataFrame de :meth:`cjsg`.

        Args:
            resultados_brutos: Registros devolvidos por
                :meth:`cjsg_download`, ou a pasta de ``retomada``, cujas
                tabelas são juntadas.

        Returns:
            O mesmo DataFrame de :meth:`cjsg`, uma linha por registro, com as
                colunas e as datas descritas lá.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_tabela)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJDFT (download + parse).

        Consulta a API REST do portal ``jurisdf.tjdft.jus.br``. Os filtros de
        data viram entradas de ``termosAcessorios`` no JSON enviado à API.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None``
                busca todas. ``paginas=3`` baixa as páginas 1 a 3.
            **kwargs: Filtros aceitos por :class:`InputCJSGTJDFT`:

                * ``sinonimos`` (bool): Inclui sinônimos do termo na busca.
                  Default ``True``. Backend: ``sinonimos``.
                * ``espelho`` (bool): Pesquisa no espelho do acórdão.
                  Default ``True``. Backend: ``espelho``.
                * ``buscar_em`` (Literal["ementa", "inteiro_teor"]): Onde procurar ``pesquisa``.
                  ``"ementa"`` (default) busca no espelho do acórdão, que traz
                  a ementa, quando ``espelho=True``. ``"inteiro_teor"`` busca
                  também no inteiro teor, o que amplia o resultado. Outro
                  valor levanta ``ValidationError``. Backend: ``inteiroTeor``.
                * ``tamanho_pagina`` (int): Resultados por página, de 1 a 40;
                  acima de 40 a API responde HTTP 400, e o schema recusa
                  antes da requisição. Default ``10``.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de julgamento. Aceita
                  ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``. ``None`` não
                  filtra. Backend: ``dataJulgamento``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Intervalo de publicação, nos mesmos
                  formatos. ``None`` não filtra. Backend: ``dataPublicacao``.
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
            TypeError: Quando ``pesquisa`` falta ou quando todos os erros são
                kwargs desconhecidos.
            ValueError: Quando uma data é inválida ou o início é posterior ao
                fim.
            ValidationError: Para os demais erros de validação do schema,
                como ``tamanho_pagina`` acima de 40.

        Avisos:
            ``UserWarning``: Quando um intervalo de datas vem só com o início
                ou só com o fim. O fim que falta vira a data atual; o início
                que falta vira 01/01/1990.

        Returns:
            Uma linha por acórdão ou decisão monocrática, com ``processo``,
                ``ementa``, ``relator``, ``orgao_julgador``,
                ``data_julgamento`` e ``data_publicacao``; as demais chaves do
                JSON da API (``decisao``, ``codigoClasseCnj``,
                ``turmaRecursal``...) saem com o nome da API. As duas datas
                saem como ``datetime.date``, a data em UTC do instante que a
                API devolve (``2026-10-28T03:00:00.000Z`` vira 28/10/2026), a
                mesma que os filtros ``data_*`` usam. Decisões monocráticas
                (``base == "decisoes"``) não têm data de julgamento:
                ``data_julgamento`` fica vazia nelas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjdft = jus.scraper("tjdft")
            >>> df = tjdft.cjsg(
            ...     "lucros cessantes",
            ...     paginas=1,
            ...     data_julgamento_inicio="01/01/2024",
            ...     data_julgamento_fim="31/03/2024",
            ... )

        See Also:
            :class:`InputCJSGTJDFT`: fonte dos filtros aceitos.
        """
        return self.cjsg_parse(self.cjsg_download(pesquisa=pesquisa, paginas=paginas, **kwargs))
