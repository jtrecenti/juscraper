"""Raspador da busca de jurisprudência do Supremo Tribunal Federal (STF)."""
from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any, ClassVar, TypeVar

import numpy as np
import pandas as pd
import requests
from pydantic import ValidationError

from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.parse_utils import coerce_date_columns, corpo_json_objeto, exigir_json
from juscraper.core.waf import USER_AGENT, WAF_COOKIE, WafDoPortal, obter_waf_token, requisitar_com_renovacao
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina
from juscraper.utils.params import (
    converter_intervalo_usuario,
    normalize_datas,
    normalize_paginas,
    pop_datas_canonicas,
    raise_on_extra_kwargs,
)

from ._coleta import COLUNAS_DE_DATA, Coleta, LimitesDatas
from ._tls import _STFTLSAdapter
from .download import BASE_URL, build_payload
from .parse import parse_contagem, validate_search_response
from .schemas import InputContarDecisoesSTF, InputListarDecisoesSTF, _InputFiltrosSTF

# A página que o AWS WAF protege, aberta no Chromium quando o portal desafia
# (:func:`juscraper.core.waf.obter_waf_token`). Desde novembro de 2026 o portal
# responde sem desafio e não emite o cookie ``aws-waf-token``, que vale por
# cerca de quatro dias.
PAGINA_BUSCA = "https://jurisprudencia.stf.jus.br/pages/search"

_Input = TypeVar("_Input", bound=_InputFiltrosSTF)

_RESPOSTA_DA_BUSCA = PaginaEsperada(
    "STF", "busca", lambda dados: isinstance(dados, dict) and isinstance(dados.get("result"), dict),
    "o objeto JSON da busca",
    "o portal respondeu um corpo de erro; tente de novo mais tarde",
)


def _levantar_limite_da_api(resp: requests.Response, pagina: int | None = None) -> None:
    """Converte o 403 de limite da API em ``BuscaRecusadaError``, sem nova tentativa.

    ``HTTPScraper`` repete todo 403, que em outros tribunais é bloqueio
    passageiro de WAF. Aqui o 403 com ``detail`` é regra fixa da API (250 por
    página, 10.000 por busca), e repetir não muda a resposta.
    """
    if resp.status_code != 403:
        return
    detalhe = corpo_json_objeto(resp).get("detail")
    if detalhe:
        raise BuscaRecusadaError(str(detalhe), tribunal="STF", etapa="busca", pagina=pagina, url=resp.url)


def search_input(
    schema: type[_Input], method: str, pesquisa: str | None, kwargs: dict[str, Any],
) -> tuple[_Input, LimitesDatas]:
    """Valida a entrada sem completar os limites de data ausentes, que o STF aceita abertos.

    Devolve também os limites lidos, em ``date``, para a divisão por data da
    coleta, que assim não relê o texto já convertido para o ``BACKEND_DATE_FORMAT``.
    """
    dates = normalize_datas(**kwargs)
    pop_datas_canonicas(kwargs)
    limites = {
        eixo: converter_intervalo_usuario(dates, f"data_{eixo}", schema.BACKEND_DATE_FORMAT)
        for eixo in ("julgamento", "publicacao")
    }
    try:
        # ``model_validate``, e não o construtor: para o mypy, ``pesquisa`` do construtor é ``str``, sem ``None``.
        entrada = schema.model_validate(
            {"pesquisa": pesquisa, **{key: value for key, value in dates.items() if value is not None}, **kwargs}
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method, schema_cls=schema)
        raise
    return entrada, limites


class STFScraper(HTTPScraper):
    """Raspador da busca de jurisprudência do STF (acórdãos e decisões monocráticas)."""

    BASE_URL = BASE_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
    }

    def __init__(
        self,
        waf_token: str | None = None,
        *,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            waf_token: Cookie ``aws-waf-token`` já obtido. Sem ele, as buscas vão
                sem cookie; se o WAF desafiar, o raspador obtém um com o Playwright
                (extra ``juscraper[navegador]``) e o renova a cada novo desafio.
            sleep_time: Intervalo mínimo, em segundos, entre o fim de uma busca
                e o começo da seguinte.
            **kwargs: Repassados a :class:`~juscraper.core.http.HTTPScraper`
                (``politica``); nome desconhecido levanta ``TypeError``.
        """
        self._waf_token = waf_token
        super().__init__("STF", sleep_time=sleep_time, **kwargs)

    def _configure_session(self, session: requests.Session) -> None:
        session.mount("https://jurisprudencia.stf.jus.br", _STFTLSAdapter())
        session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://jurisprudencia.stf.jus.br",
            "Referer": PAGINA_BUSCA,
        })
        if self._waf_token:
            session.cookies.set(WAF_COOKIE, self._waf_token)

    def _renovar_token(self) -> None:
        token = obter_waf_token(
            PAGINA_BUSCA,
            tribunal="STF",
            alternativa="Ou passe um cookie ja obtido em `jus.scraper('stf', waf_token=...)`.",
        )
        self.session.cookies.set(WAF_COOKIE, token)

    def _buscar(self, payload: dict, pagina: int | None = None) -> dict:
        # O cookie so e obtido quando o WAF desafia: desde novembro de 2026 o portal
        # responde sem desafio e nao emite mais o aws-waf-token.
        resp = requisitar_com_renovacao(
            self._request_with_retry,
            "POST",
            BASE_URL,
            WafDoPortal(self._renovar_token, "STF"),
            on_response=partial(_levantar_limite_da_api, pagina=pagina),
            json=payload,
            perfil="cjsg",
        )
        dados = exigir_pagina(
            exigir_json(resp, dict, url=BASE_URL), _RESPOSTA_DA_BUSCA, pagina=pagina, url=BASE_URL
        )
        validate_search_response(dados)
        return dados

    def listar_decisoes(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Lista acórdãos ou decisões monocráticas da busca de jurisprudência do STF.

        Args:
            pesquisa: Termos na sintaxe do portal: ``$`` como curinga
                (``terceiriz$``), ``ou`` como disjunção, ``AND``/``NOT`` e aspas do
                Elasticsearch. ``None`` busca tudo o que os filtros selecionam.
            paginas: Páginas 1-based; ``None`` baixa todas. A página repetida
                sai uma vez só, e a além do total vai para o log, sem requisição.
            **kwargs: [Filtros](../filtros.md#InputListarDecisoesSTF) de :class:`InputListarDecisoesSTF`.

        Com ``paginas=None``, a busca acima do teto de 10.000 é dividida em
        janelas de data disjuntas, e o resultado traz todas as linhas ou levanta
        erro. A coleta compara contagens e IDs, sem garantir snapshot:
        alteração que conserva o total pode passar. A ``retomada`` grava cada
        página e cada janela num banco SQLite; não pede de novo a janela
        concluída, e a incompleta é contada de novo e continua de onde parou ou,
        se a contagem mudou, recomeça na página 1 com ``UserWarning``.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            ValueError: Página além do teto, dia acima do teto, contagem inexata
                ou alterada, IDs inválidos.
            PastaRecusadaError: Pasta de ``retomada`` de outra busca, com o banco
                corrompido, com outros arquivos ou com IDs repetidos entre
                janelas concluídas; nunca é sobrescrita.
            ColetaParcialError: Com ``retomada``, a coleta que para com alguma
                página gravada; ``.resultado`` traz o que está na pasta, e o erro
                original fica em ``__cause__``.
            InvalidJSONResponseError: Corpo da busca sem JSON (manutenção ou
                proxy) depois das tentativas do perfil ``cjsg``, ou JSON que não
                é objeto.
            PaginaInesperadaError: Objeto JSON da busca sem ``result`` (corpo de
                erro).
            BuscaRecusadaError: A API recusa a busca (403 com ``detail``, como o
                limite de documentos por consulta).
            RuntimeError: Resposta parcial por timeout ou shards falhos.
            WafChallengeError: O WAF desafia de novo logo depois da renovação do
                cookie ``aws-waf-token``, ou o cookie não pôde ser obtido.
            ExtraAusenteError: O WAF desafia e o Playwright não está instalado.

        Returns:
            Uma linha por documento. A ``ementa`` só vem nos acórdãos; o texto
                das monocráticas sai em ``decisao_texto``. O restante do
                ``_source`` da API sai com o nome dela.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> df = stf.listar_decisoes("pejotização", classe="Rcl", paginas=1,
            ...                          data_publicacao_fim="20/08/2023")
        """
        kwargs["paginas"] = normalize_paginas(paginas)
        inp, limites = search_input(
            InputListarDecisoesSTF, "STFScraper.listar_decisoes()",
            pesquisa, kwargs,
        )
        df = Coleta(self._buscar, self.sleep_time, inp, limites).run()
        coerce_date_columns(df, COLUNAS_DE_DATA)
        return df

    def contar_decisoes(self, pesquisa: str | None = None, **kwargs: Any) -> pd.DataFrame:
        """Conta os resultados de uma busca e devolve as facetas do portal, numa requisição só.

        Args:
            pesquisa: Termos na sintaxe do portal, como em :meth:`listar_decisoes`.
                ``None`` conta tudo o que os filtros selecionam.
            **kwargs: [Filtros](../filtros.md#InputContarDecisoesSTF) de :class:`InputContarDecisoesSTF`.

        Raises:
            TypeError: Filtro desconhecido.
            ValidationError: Filtro inválido.
            InvalidJSONResponseError: Corpo da busca sem JSON (manutenção ou
                proxy) depois das tentativas do perfil ``cjsg``, ou JSON que não
                é objeto.
            PaginaInesperadaError: Objeto JSON da busca sem ``result`` (corpo de
                erro).
            BuscaRecusadaError: A API recusa a busca (403 com ``detail``).
            RuntimeError: Resposta parcial por timeout ou shards falhos.
            WafChallengeError: O WAF desafia de novo logo depois da renovação do
                cookie ``aws-waf-token``, ou o cookie não pôde ser obtido.
            ExtraAusenteError: O WAF desafia e o Playwright não está instalado.

        Returns:
            Colunas ``faceta``, ``valor`` e ``n``. A primeira linha é
                ``faceta="total"``, com ``valor=None``; as demais são os baldes das agregações do portal
                (``base``, ``ministro_facet``, classe, UF, órgão julgador e
                indicadores). Com ``classe``, a faceta de classe ignora o próprio
                filtro, como no portal. A soma de ``ministro_facet`` pode passar
                do total: uma decisão pode ter mais de um ministro.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> df = stf.contar_decisoes("pejotização", base="acordaos")
        """
        inp, _ = search_input(
            InputContarDecisoesSTF, "STFScraper.contar_decisoes()",
            pesquisa, kwargs,
        )
        resposta = self._buscar(build_payload(inp, tamanho_pagina=0))
        return pd.DataFrame(parse_contagem(resposta), columns=["faceta", "valor", "n"])
