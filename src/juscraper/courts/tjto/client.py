"""Scraper for the Tribunal de Justica do Tocantins (TJTO)."""
from collections.abc import Mapping
from datetime import date
from typing import Any, ClassVar, Literal, NoReturn

import numpy as np
import pandas as pd
import requests

from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.waf import USER_AGENT
from juscraper.utils.pagination import PastaDeRetomada, abrir_retomada, tabela_da_retomada
from juscraper.utils.params import apply_input_pipeline_search

from .download import _fetch_ementa, cjsg_download_manager, eh_bloqueio_waf
from .parse import cjsg_parse_manager
from .schemas import InputCJPGTJTO, InputCJSGTJTO


class TJTOScraper(HTTPScraper):
    """Raspador do Tribunal de Justiça do Tocantins."""

    BASE_URL = "https://jurisprudencia.tjto.jus.br/consulta.php"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "ementa": RequestPolicy(timeout=30, expect_json=True),
        "cjsg": RequestPolicy(timeout=60),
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
            "TJTO",
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )

    def _configure_session(self, session: requests.Session) -> None:
        super()._configure_session(session)
        # O AWS WAF do portal responde 403 ao user agent que não é de navegador.
        session.headers["User-Agent"] = USER_AGENT

    def _levantar_bloqueio_waf(self, resp: requests.Response) -> None:
        """Levanta quando o AWS WAF desafia (HTTP 202 vazio) ou pede CAPTCHA (HTTP 405).

        Do mesmo IP, passam poucas requisições antes do desafio: cerca de 7
        em 15/11/2026 e 4 em 29/11/2026, mesmo com 1 minuto entre elas. O cookie
        ``aws-waf-token`` obtido por um navegador não adianta: com ele, a busca
        seguinte vira CAPTCHA (prova ao vivo de 15/11/2026, também de IP
        residencial). Sem esta checagem, o 202 vazio sairia como busca sem
        resultados.
        """
        if eh_bloqueio_waf(resp):
            raise BotChallengeBlockedError(
                self.tribunal_name, resp.url, bot_manager="AWS WAF",
                mensagem=(
                    f"O AWS WAF do {self.tribunal_name} bloqueou a requisição a {resp.url} (desafio ou CAPTCHA), "
                    "o que acontece depois de algumas buscas seguidas do mesmo IP e o raspador não resolve. "
                    "Aguarde pelo menos 10 minutos antes de tentar de novo."
                ),
            )

    def _request_with_retry(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("on_response", self._levantar_bloqueio_waf)
        return super()._request_with_retry(method, url, **kwargs)

    def cpopg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de primeiro grau: não implementada para o TJTO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 1 grau nao implementada para TJTO.")

    def cposg(self, id_cnj: str | list[str]) -> NoReturn:
        """Consulta processual de segundo grau: não implementada para o TJTO.

        Raises:
            NotImplementedError: Sempre; o endpoint ainda não existe neste raspador.
        """
        raise NotImplementedError("Consulta de processos de 2 grau nao implementada para TJTO.")

    def _download_internal(self, inp: InputCJSGTJTO | InputCJPGTJTO, instancia: str) -> list | str:
        """Shared download logic for cjsg and cjpg.

        Receives a validated pydantic instance and dispatches to the
        download manager. ``instancia`` is the only field that varies
        between cjsg (``"2"``) and cjpg (``"1"``); it does not live in
        the schema because it is set by the calling method, not the user.
        Com ``retomada``, devolve a pasta; o método (``cjsg`` ou ``cjpg``)
        entra na identidade da busca no lugar da ``instancia``.
        """
        metodo = "cjsg" if instancia == "2" else "cjpg"
        with abrir_retomada(inp, tribunal="TJTO", metodo=metodo) as retomada:
            brutos = cjsg_download_manager(
                inp,
                instancia=instancia,
                request_fn=self._request_with_retry,
                sleep_time=self.sleep_time,
                retomada=retomada,
            )
        return brutos if retomada is None else retomada.caminho

    # --- cjsg (2o grau) ---

    def cjsg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML brutas da busca de jurisprudência de segundo grau do TJTO.

        Aceita os mesmos parâmetros de :meth:`cjsg`; veja lá a
        lista completa.

        Returns:
            Lista de páginas HTML cruas; com ``retomada``, a pasta, que
                :meth:`cjsg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJSGTJTO,
            "TJTOScraper.cjsg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            soementa=soementa,
        )
        return self._download_internal(inp, instancia="2")

    def cjsg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas HTML baixadas por :meth:`cjsg_download`.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjsg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, o mesmo DataFrame de :meth:`cjsg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager)

    def cjsg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência de 2o grau no TJTO (download + parse).

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. A menor página pedida sai primeiro, e o
                total dela descarta as páginas além do fim da busca, sem pedi-las
                ao portal, com aviso no logger ``juscraper.tjto``.
            tipo_documento: ``"acordaos"`` (default), ``"decisoes"`` ou
                ``"sentencas"``.
            ordenacao: ``"DESC"`` (mais recentes, default), ``"ASC"``
                (mais antigos), ``"RELEV"`` (mais relevantes).
            numero_processo: Filtro por número CNJ do processo.
            data_julgamento_inicio: Data inicial.
                Aceita ``DD/MM/YYYY``, ``DD-MM-YYYY``, ``YYYY-MM-DD``,
                ``YYYY/MM/DD``, ``date`` ou ``datetime``.
            data_julgamento_fim: Data final
                (mesmos formatos).
            soementa: Se ``True``, restringe busca ao texto da ementa.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJSGTJTO`:

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            BotChallengeBlockedError: Quando o AWS WAF do portal desafia ou pede
                CAPTCHA, o que acontece depois de algumas buscas seguidas do
                mesmo IP, antes de qualquer página pedida.
            ColetaParcialError: Uma página falhou (o bloqueio do WAF, por
                exemplo) com outra já baixada antes dela. A busca para nessa
                página; ``.resultado`` traz as anteriores, e a mensagem lista
                as que faltam.
            PaginaInesperadaError: A resposta não é a lista de resultados, ou
                uma página dentro do total vem sem documentos ou repete outra.
                Com outra página já baixada, vem dentro do
                ``ColetaParcialError``, como a falha HTTP.

        Returns:
            DataFrame com as decisões.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1,
            ...                data_julgamento_inicio="2024-01-01")

        See Also:
            :class:`InputCJSGTJTO` — schema pydantic e a fonte da verdade dos
            filtros aceitos.
        """
        brutos = self.cjsg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            soementa=soementa,
            **kwargs,
        )
        return self.cjsg_parse(brutos)

    # --- cjpg (1o grau) ---

    def cjpg_download(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> list | str:
        """Baixa as páginas HTML brutas da busca de jurisprudência de primeiro grau do TJTO.

        Aceita os mesmos parâmetros de :meth:`cjpg`; veja lá a
        lista completa. É o download de segundo grau com ``instancia='1'``.

        Returns:
            Lista de páginas HTML cruas; com ``retomada``, a pasta, que
                :meth:`cjpg_parse` lê.
        """
        inp = apply_input_pipeline_search(
            InputCJPGTJTO,
            "TJTOScraper.cjpg_download()",
            pesquisa=pesquisa,
            paginas=paginas,
            kwargs=kwargs,
            conferir_pesquisa=True,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            soementa=soementa,
        )
        return self._download_internal(inp, instancia="1")

    def cjpg_parse(self, resultados_brutos: list | PastaDeRetomada) -> pd.DataFrame:
        """Lê as páginas HTML baixadas por :meth:`cjpg_download`.

        Args:
            resultados_brutos: Lista devolvida por :meth:`cjpg_download`, ou a
                pasta de ``retomada``, cujas tabelas são juntadas.

        Returns:
            Uma linha por decisão, o mesmo DataFrame de :meth:`cjpg`.
        """
        return tabela_da_retomada(resultados_brutos, cjsg_parse_manager)

    def cjpg(  # noqa: PLR0913 - filtros da API pública
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        tipo_documento: Literal["acordaos", "decisoes", "sentencas"] = "acordaos",
        ordenacao: Literal["ASC", "DESC", "RELEV"] = "DESC",
        numero_processo: str | None = None,
        data_julgamento_inicio: str | date | None = None,
        data_julgamento_fim: str | date | None = None,
        *,
        soementa: bool = False,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Busca jurisprudência de 1º grau no TJTO (download e parse).

        Recebe os mesmos parâmetros de :meth:`cjsg`; a única diferença é que
        consulta a instância 1 em vez da 2.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` (default) baixa todas.
            tipo_documento: ``"acordaos"`` (default), ``"decisoes"`` ou
                ``"sentencas"``.
            ordenacao: ``"DESC"`` (mais recentes, default), ``"ASC"``
                (mais antigos) ou ``"RELEV"`` (mais relevantes).
            numero_processo: Número CNJ do processo.
            data_julgamento_inicio: Data inicial, em ``DD/MM/YYYY``,
                ``DD-MM-YYYY``, ``YYYY-MM-DD``, ``YYYY/MM/DD``, ``date`` ou
                ``datetime``.
            data_julgamento_fim: Data final, nos mesmos formatos.
            soementa: Se ``True``, restringe a busca ao texto da ementa.
            **kwargs: Filtros aceitos pelo schema :class:`InputCJPGTJTO`;
                nome desconhecido levanta ``TypeError``:

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada página lida vai para ela, e repetir a
                  chamada com os mesmos parâmetros e a mesma pasta baixa só as
                  páginas que faltam. Exige o pyarrow
                  (``pip install 'juscraper[retomada]'``). Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            BotChallengeBlockedError: Quando o AWS WAF do portal desafia ou
                pede CAPTCHA antes de qualquer página.
            ColetaParcialError: Quando uma página falha depois de outra já
                baixada; ``.resultado`` traz as anteriores.
            PaginaInesperadaError: Quando a resposta não é a lista de
                resultados, ou uma página dentro do total vem sem documentos
                ou repete outra; com outra página já baixada, vem dentro do
                ``ColetaParcialError``.

        Returns:
            Uma linha por decisão, com as colunas de :meth:`cjsg`.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjpg("dano moral", paginas=1, tipo_documento="sentencas")

        See Also:
            :class:`InputCJPGTJTO`: fonte dos filtros aceitos.
        """
        brutos = self.cjpg_download(
            pesquisa=pesquisa,
            paginas=paginas,
            tipo_documento=tipo_documento,
            ordenacao=ordenacao,
            numero_processo=numero_processo,
            data_julgamento_inicio=data_julgamento_inicio,
            data_julgamento_fim=data_julgamento_fim,
            soementa=soementa,
            **kwargs,
        )
        return self.cjpg_parse(brutos)

    # --- ementa ---

    def cjsg_ementa(self, uuid: str) -> dict:
        """Busca a ementa de um documento pelo UUID.

        Args:
            uuid: UUID do documento, da coluna ``uuid`` do resultado de
                :meth:`cjsg` ou :meth:`cjpg`.

        Returns:
            Dicionário com o texto da ementa e o número do processo.

        Raises:
            BotChallengeBlockedError: Quando o AWS WAF do portal desafia ou pede
                CAPTCHA.
            InvalidJSONResponseError: Quando a resposta continua sem JSON (corpo
                vazio ou HTML) depois das tentativas do perfil ``"ementa"``, ou
                traz JSON fora da forma ``{"response": {"docs": [...]}}``.
                Subclasse de ``ValueError``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjto = jus.scraper("tjto")
            >>> df = tjto.cjsg("dano moral", paginas=1)
            >>> ementa = tjto.cjsg_ementa(df["uuid"].iloc[0])
        """
        return _fetch_ementa(self._request_with_retry, uuid)
