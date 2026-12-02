"""Scraper for the Court of Justice of Paraná (TJPR)."""

from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, NoReturn

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.utils.pagination import PastaDeRetomada, abrir_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search, normalize_pesquisa

from .download import cjsg_download
from .parse import ajustar_tabela_gravada, cjsg_parse
from .schemas import InputCJSGTJPR


def _validar_incluir_corte_idh(valor: object) -> None:
    # A opção só vale no parse, e o parser usa a verdade do Python: ``"false"``
    # a ligaria. Daí a checagem aqui, com o contrato do ``StrictBool`` de
    # ``InputCJSGTJPR``, e a recusa em ``cjsg_download``, cujo schema a
    # aceitaria e a ignoraria.
    if not isinstance(valor, bool):
        raise TypeError(f"incluir_corte_idh deve ser bool, recebeu {type(valor).__name__}.")


class TJPRScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Paraná."""

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36 Edg/135.0.0.0"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "ementa": RequestPolicy(timeout=30),
    }

    def __init__(self, *, sleep_time: float = 1.0, politica: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        """Cria o raspador do TJPR.

        Args:
            sleep_time: Pausa, em segundos, antes de cada página depois da
                primeira. Default 1.
            politica: Ajuste dos perfis HTTP ``"cjsg"`` (home e busca) e
                ``"ementa"`` (ementa completa), por exemplo
                ``{"cjsg": {"timeout": 120}}``.
        """
        super().__init__("TJPR", sleep_time=sleep_time, politica=politica)

    def _configure_session(self, session: requests.Session) -> None:
        """TJPR's portal applies User-Agent gating — keep the Chrome UA."""
        session.headers.update({"User-Agent": self.USER_AGENT})

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        data_publicacao_inicio: str | date | None = None,
        data_publicacao_fim: str | date | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas brutas da busca de jurisprudência do TJPR.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a lista completa.

        Returns:
            Os HTMLs das páginas baixadas, um por página, que
                :meth:`cjsg_parse` lê; com ``retomada``, a pasta, gravada sem
                as linhas da Corte IDH.

        Raises:
            TypeError: Com ``incluir_corte_idh``, que não muda o download: as
                páginas brutas sempre trazem as linhas da Corte IDH. Para
                mantê-las, passe ``incluir_corte_idh=True`` a :meth:`cjsg_parse`.
            ValueError: Quando a primeira página baixada (a menor pedida) não
                permite fixar o total de páginas: sem a contagem "N registro(s)
                encontrado(s)", ou com o link "Última Página" divergente dela
                (:func:`juscraper.utils.pagination.resolve_total_pages`). O
                scraper levanta depois da primeira página, em vez de estimar.
            PaginaInesperadaError: A resposta não é a página de resultados
                (a da intranet, uma página de erro), ou uma página dentro do
                total vem sem linhas ou repete outra. Subclasse de
                ``ValueError``; com outra página já baixada, vem dentro do
                ``ColetaParcialError``, como a falha HTTP.
            ColetaParcialError: Uma página falhou depois de outras já
                baixadas, como em :meth:`cjsg`; ``resultado`` traz as
                baixadas já lidas, em DataFrame, sem as linhas da Corte IDH
                e com as ementas longas truncadas (com ``retomada``,
                completas, como em :meth:`cjsg_parse`).
        """
        if "incluir_corte_idh" in kwargs:
            raise TypeError(
                "TJPRScraper.cjsg_download() não usa incluir_corte_idh: as páginas "
                "brutas sempre trazem as linhas da Corte IDH. Passe "
                "incluir_corte_idh a cjsg_parse()."
            )
        return self._baixar(
            pesquisa,
            paginas,
            kwargs,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            data_publicacao_inicio=data_publicacao_inicio,
            data_publicacao_fim=data_publicacao_fim,
        )

    def _baixar(
        self,
        pesquisa: str | None,
        paginas: int | np.integer | list | range | None,
        kwargs: dict[str, Any],
        *,
        incluir_corte_idh: bool = False,
        **datas: Any,
    ) -> list | str:
        """Páginas brutas da busca, ou a pasta de ``retomada``.

        Args:
            pesquisa: Termo de busca, como o método público recebeu.
            paginas: Páginas pedidas, como o método público recebeu.
            kwargs: Os kwargs do método público.
            incluir_corte_idh: Lê o parcial, e as páginas gravadas na
                ``retomada``, mantendo as linhas da Corte IDH. Vai ao schema
                para entrar na identidade da pasta.
            **datas: As quatro datas nominais da assinatura pública, pelo nome
                canônico (``None`` quando não informadas), repassadas ao
                pipeline como argumentos nominais.

        Raises:
            ColetaParcialError: Uma página falhou depois de outras baixadas;
                ``resultado`` traz as baixadas, lidas com ``incluir_corte_idh``.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJPR,
            "TJPRScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs={**kwargs, "incluir_corte_idh": incluir_corte_idh},
            conferir_pesquisa=True,
            **datas,
        )
        with abrir_retomada(inp, tribunal="TJPR", metodo="cjsg") as retomada:
            # Sem ``retomada``, a leitura do parcial não faz requisição, e as
            # ementas longas ficam truncadas. Com ela, cada página gravada é a
            # tabela de ``cjsg_parse``, com a ementa completa.
            request_fn = None if retomada is None else self._request_with_retry
            brutos: list = cjsg_download(
                inp,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                ler_parcial=lambda paginas: cjsg_parse(
                    paginas, inp.pesquisa, request_fn=request_fn, incluir_corte_idh=incluir_corte_idh
                ),
                retomada=retomada,
            )
        return brutos if retomada is None else retomada.caminho

    def cjsg_parse(
        self,
        resultados_brutos: list | PastaDeRetomada,
        criterio: str | None = None,
        *,
        incluir_corte_idh: bool = False,
    ) -> pd.DataFrame:
        """Lê as páginas HTML baixadas por :meth:`cjsg_download`.

        Args:
            resultados_brutos: HTMLs devolvidos por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas (já com as ementas
                completas) são juntadas.
            criterio: Termo da busca, repassado ao portal ao
                buscar a ementa completa das linhas truncadas em "Leia mais..".
                Só muda o destaque do termo, que o texto descarta: sem ele as
                ementas também vêm completas.
            incluir_corte_idh: Mantém os precedentes da Corte IDH que o
                portal mistura à tabela, como em :meth:`cjsg`. Default ``False``.

        Returns:
            Uma linha por decisão, com as colunas descritas em :meth:`cjsg`.

        Raises:
            TypeError: Quando ``incluir_corte_idh`` não é ``bool``.
            PaginaInesperadaError: Quando um HTML não é página de resultados
                (a da intranet, uma página de erro), como no download.
            ValueError: Com ``incluir_corte_idh=True`` e uma pasta de
                ``retomada`` coletada sem as linhas da Corte IDH (por
                :meth:`cjsg_download`, ou por :meth:`cjsg` sem a opção).
        """
        _validar_incluir_corte_idh(incluir_corte_idh)
        tabela = tabela_da_retomada(
            resultados_brutos,
            lambda paginas: cjsg_parse(
                paginas, criterio, request_fn=self._request_with_retry, incluir_corte_idh=incluir_corte_idh
            ),
        )
        if isinstance(resultados_brutos, list):
            return tabela
        return ajustar_tabela_gravada(tabela, incluir_corte_idh=incluir_corte_idh)

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        data_publicacao_inicio: str | date | None = None,
        data_publicacao_fim: str | date | None = None,
        *,
        incluir_corte_idh: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJPR (download e parse) e devolve um DataFrame.

        O portal mistura à tabela até 10 precedentes da Corte Interamericana de
        Direitos Humanos (Corte IDH) por página. Por padrão eles ficam de fora:
        uma página rende menos de 50 linhas e o total fica abaixo da contagem
        "registro(s) encontrado(s)" do portal, que soma as duas fontes.

        ``ementa`` sai ``None`` em dois casos, ambos do portal: a decisão
        monocrática, que ele publica sem ementa, e a decisão cuja ementa ele
        ainda não liberou ao público, que mostra "Conteúdo pendente de análise e
        liberação para consulta pública." no lugar do texto. Este segundo caso
        é comum nas decisões recentes (em 30/11/2026, 79 das 100 primeiras
        linhas de ``cjsg('"apostas online"')``) e gera um ``UserWarning`` com
        a contagem.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; None busca
                todas.
            data_julgamento_inicio: Início do intervalo
                de julgamento. Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``,
                ``AAAA-MM-DD``, ``AAAA/MM/DD``, ``date`` ou ``datetime``.
            data_julgamento_fim: Fim do intervalo de
                julgamento, nos mesmos formatos.
            data_publicacao_inicio: Início do intervalo
                de publicação, nos mesmos formatos.
            data_publicacao_fim: Fim do intervalo de
                publicação, nos mesmos formatos.
            incluir_corte_idh: Mantém os precedentes da Corte IDH no
                resultado. Default ``False``. Ligado, o DataFrame ganha as
                colunas ``fonte`` ("TJPR" ou "Corte IDH") e ``caso`` (nome do
                caso, só nas linhas da Corte IDH); nessas linhas ``processo``,
                ``orgao_julgador`` e ``relator`` ficam vazios, porque o portal
                não os tem. O portal não aplica a esses casos os filtros de
                data: eles vêm com a própria ``data_julgamento``, fora do
                intervalo pedido.
            **kwargs: Opção aceita pelo schema :class:`InputCJSGTJPR` além dos
                parâmetros explícitos; nome desconhecido levanta ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

                Com ``retomada``, a tabela gravada de cada página já traz as
                ementas completas (uma requisição por linha truncada, no
                download) e as linhas da Corte IDH só se ``incluir_corte_idh``
                estava ligado; a mesma pasta não serve às duas opções.

        Raises:
            TypeError: Quando todos os erros são kwargs desconhecidos, ou
                quando ``incluir_corte_idh`` não é ``bool``.
            ValidationError: Para os demais erros de validação do schema.
            ValueError: Quando a primeira página baixada (a menor pedida) não
                permite fixar o total de páginas; ver :meth:`cjsg_download`.
            PaginaInesperadaError: Uma resposta não é a página de resultados,
                ou uma página dentro do total vem sem linhas ou repete outra;
                ver :meth:`cjsg_download`.
            ColetaParcialError: Uma página falhou (prazo estourado, erro HTTP
                depois das tentativas) quando outras já tinham sido baixadas.
                A busca para ali: ``resultado`` traz as páginas anteriores, já
                lidas, e a mensagem diz as que faltam, para pedir de novo com
                ``paginas=``. Nesse parcial as ementas longas ficam truncadas
                em "Leia mais..", porque completá-las custaria uma requisição
                por linha a um portal que acabou de falhar. Com ``retomada``,
                ``resultado`` traz as páginas da pasta, com as ementas
                completas, e a mensagem manda repetir a chamada. Se a falha é
                na primeira requisição, sobe a exceção original.

        Returns:
            Uma linha por decisão, com ``processo``,
                ``orgao_julgador``, ``relator``, ``data_julgamento`` e ``ementa``,
                mais ``fonte`` e ``caso`` quando ``incluir_corte_idh=True``.
                ``ementa`` é ``None`` na decisão monocrática que o portal manda
                sem ementa.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpr = jus.scraper("tjpr")
            >>> df = tjpr.cjsg("dano moral", paginas=1, incluir_corte_idh=True)
            >>> corte_idh = df[df["fonte"] == "Corte IDH"]

        See Also:
            :class:`InputCJSGTJPR`: fonte dos filtros aceitos.
        """
        _validar_incluir_corte_idh(incluir_corte_idh)
        pesquisa_resolved = normalize_pesquisa(pesquisa)
        brutos = self._baixar(
            pesquisa_resolved,
            paginas,
            kwargs,
            incluir_corte_idh=incluir_corte_idh,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            data_publicacao_inicio=data_publicacao_inicio,
            data_publicacao_fim=data_publicacao_fim,
        )
        return self.cjsg_parse(brutos, pesquisa_resolved, incluir_corte_idh=incluir_corte_idh)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJPR.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1º grau não implementada para TJPR.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJPR.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2º grau não implementada para TJPR.")
