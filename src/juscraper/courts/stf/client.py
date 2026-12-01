"""Scraper for the Brazilian Supreme Court (STF) jurisprudence search."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.parse_utils import coerce_date_columns, corpo_json, exigir_json
from juscraper.core.waf import eh_desafio_waf
from juscraper.utils.deprecacao import buscar_em_de_inteiro_teor, resolve_buscar_em
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina
from juscraper.utils.params import SEARCH_ALIASES, normalize_paginas

from ._collection import FILTERS, Collection
from ._input import search_input
from ._tls import _STFTLSAdapter
from ._waf import PAGINA_BUSCA, USER_AGENT, WAF_COOKIE, obter_waf_token
from .download import BASE_URL, build_payload
from .parse import parse_contagem, validate_search_response
from .schemas import InputContarDecisoesSTF, InputListarDecisoesSTF

_RESPOSTA_DA_BUSCA = PaginaEsperada(
    "STF", "busca", lambda dados: isinstance(dados.get("result"), dict),
    "o objeto JSON da busca",
    "o portal respondeu outra coisa (manutenção, página do proxy); tente de novo mais tarde",
)


def _pesquisa_ou_tudo(pesquisa: str | None, kwargs: dict) -> str | None:
    """Sem termo, a busca vai com ``"*"``, salvo quando o termo chega por um alias deprecado."""
    if pesquisa is None and not set(SEARCH_ALIASES) & kwargs.keys():
        return "*"
    return pesquisa


def _levantar_limite_da_api(resp: requests.Response) -> None:
    """Converte o 403 de limite da API em ``ValueError``, sem retry.

    ``HTTPScraper`` repete todo 403 porque, em outros tribunais, ele e bloqueio
    transitorio de WAF. Aqui o 403 com ``detail`` e regra fixa da API (250 por
    pagina, 10.000 por busca), e repetir nao muda a resposta.
    """
    if resp.status_code != 403:
        return
    corpo = corpo_json(resp)
    detalhe = corpo.get("detail") if isinstance(corpo, dict) else None
    if detalhe:
        raise ValueError(f"A API do STF recusou a busca: {detalhe}")


class _DesafioWAF(Exception):
    """Sinal interno de :func:`_conferir_resposta`: ``_buscar`` renova o cookie e repete."""


def _conferir_resposta(resp: requests.Response) -> None:
    """Gancho ``on_response`` da busca: desafio do WAF e limite da API, antes do ``expect_json``.

    O desafio chega como HTTP 202 com HTML; sem este gancho, o ``expect_json``
    do perfil o trataria como corpo inválido e repetiria sem cookie novo.
    """
    if eh_desafio_waf(resp):
        raise _DesafioWAF
    _levantar_limite_da_api(resp)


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
        verbose: int = 0,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o scraper.

        Args:
            waf_token: Cookie ``aws-waf-token`` ja obtido. Sem ele, as
                buscas vao sem cookie; se o WAF desafiar, o scraper obtem um com o
                Playwright (extra ``juscraper[waf]``) e o renova a cada novo desafio.
            verbose: Nivel de log.
            sleep_time: Pausa em segundos entre paginas. Default ``1.0``.
            **kwargs: Repassados a :class:`~juscraper.core.http.HTTPScraper`
                (``download_path`` e ``politica``); nome desconhecido levanta
                ``TypeError``.
        """
        self._waf_token = waf_token
        super().__init__("STF", verbose=verbose, sleep_time=sleep_time, **kwargs)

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
        self.session.cookies.set(WAF_COOKIE, obter_waf_token())

    def _post(self, payload: dict) -> requests.Response:
        return self._request_with_retry(
            "POST", BASE_URL, json=payload, perfil="cjsg", on_response=_conferir_resposta
        )

    def _buscar(self, payload: dict, pagina: int | None = None) -> dict:
        # O cookie so e obtido quando o WAF desafia: desde novembro de 2026 o portal
        # responde sem desafio e nao emite mais o aws-waf-token.
        try:
            resp = self._post(payload)
        except _DesafioWAF:
            self._renovar_token()
            try:
                resp = self._post(payload)
            except _DesafioWAF:
                raise RuntimeError(
                    "O WAF do STF desafiou de novo logo apos a renovacao do cookie aws-waf-token. "
                    "Aguarde alguns minutos antes de tentar outra vez."
                ) from None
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

        Com ``paginas=None``, divide buscas acima do teto em janelas de datas
        disjuntas e devolve todas as linhas ou levanta erro. Compara contagens e
        IDs, sem garantir snapshot: alterações que conservam o total podem passar.
        Checkpoints retomam janelas completas como observações datadas; uma janela
        incompleta reinicia na página 1, sem unir tentativas.

        Args:
            pesquisa: Termos na sintaxe do portal: ``$`` como curinga
                (``terceiriz$``), ``ou`` como disjunção, ``AND``/``NOT`` e aspas do
                Elasticsearch. ``None`` busca tudo o que os filtros selecionam.
            paginas: Páginas 1-based; ``None`` baixa
                todas. Default ``None``. A página repetida sai uma vez só, e a
                além do total vai para o log, sem requisição.
            **kwargs: Filtros aceitos pelo schema :class:`InputListarDecisoesSTF`.
                Listados abaixo (todos opcionais; ``None`` = sem filtro):

                * ``base`` (Literal["decisoes", "acordaos"]): ``"decisoes"`` (monocráticas, default) ou
                  ``"acordaos"``. Backend: ``post_filter`` em ``base``.
                * ``classe`` (str | list[str] | None): Sigla da classe processual (ex.:
                  ``"Rcl"``). Backend:
                  ``processo_classe_processual_unificada_classe_sigla.keyword``.
                * ``buscar_em`` (Literal["ementa", "inteiro_teor"]): Onde procurar ``pesquisa``. ``"ementa"``
                  (default) busca nos campos que o portal usa por padrão: a
                  ementa e também o texto da decisão, a indexação, as partes e
                  outros dados do documento, sem o inteiro teor.
                  ``"inteiro_teor"`` soma a esses campos o inteiro teor, como a
                  opção "pesquisar no inteiro teor" do portal. Outro valor
                  levanta ``ValidationError``.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``,
                  ``AAAA/MM/DD``, ``date`` ou ``datetime``.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): nos mesmos formatos.
                * ``tamanho_pagina`` (int): Documentos por página, de 1 a 250.
                  Default ``250``.
                * ``checkpoint_dir`` (str | Path | None): Diretório opcional de páginas
                  e manifesto. Sem ele, não grava arquivos. Diretório ocupado
                  exige retomada compatível, nunca é sobrescrito por coleta nova.
                * ``resume`` (bool): Retoma o checkpoint compatível. Default ``False``.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_publicacao_de`` / ``data_publicacao_ate`` -> ``data_publicacao_inicio`` / ``data_publicacao_fim``
            * ``inteiro_teor`` -> ``buscar_em``: ``inteiro_teor=True`` vira
              ``buscar_em="inteiro_teor"`` e ``inteiro_teor=False``,
              ``buscar_em="ementa"``

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: ``inteiro_teor`` e ``buscar_em`` juntos, página além do
                teto, dia saturado, contagem inexata ou alterada, IDs inválidos
                ou checkpoint incompatível/corrompido.
            InvalidJSONResponseError: Quando a resposta da busca continua sem
                corpo JSON em objeto (página de manutenção ou do proxy) depois
                das novas tentativas do perfil ``cjsg``, com a URL, o status e o
                começo do corpo. Subclasse de ``ValueError``.
            PaginaInesperadaError: Quando o objeto JSON da busca vem sem
                ``result`` (corpo de erro), com a página pedida. Subclasse de
                ``ValueError``.
            RuntimeError: Quando a busca retorna uma resposta parcial por timeout ou shards
                falhos, ou quando o WAF desafia de novo logo depois da renovação do cookie.
            ImportError: Quando o WAF desafia e o Playwright não está instalado.

        Returns:
            Uma linha por documento, com ``processo``, ``classe``,
                ``relator``, ``data_julgamento``, ``data_publicacao``, ``ementa``
                (acórdãos), ``decisao_texto`` (monocráticas), ``inteiro_teor_url`` e o
                restante do ``_source`` da API.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> df = stf.listar_decisoes("pejotização", classe="Rcl", paginas=1,
            ...                          data_publicacao_fim="20/08/2023")

        See Also:
            :class:`InputListarDecisoesSTF` — schema pydantic e a fonte da verdade
            dos filtros aceitos.
        """
        resolve_buscar_em(kwargs, "inteiro_teor", valores=buscar_em_de_inteiro_teor)
        kwargs["paginas"] = normalize_paginas(paginas)
        inp, limites = search_input(
            InputListarDecisoesSTF, "STFScraper.listar_decisoes()",
            _pesquisa_ou_tudo(pesquisa, kwargs), kwargs,
        )
        df = Collection(self._buscar, self.sleep_time, inp, limites).run()
        coerce_date_columns(df, ["data_julgamento", "data_publicacao"])
        return df

    def contar_decisoes(self, pesquisa: str | None = None, **kwargs: Any) -> pd.DataFrame:
        """Conta os resultados de uma busca e devolve as facetas do portal, sem baixar documentos.

        Uma requisição com ``size=0``. Aceita os mesmos filtros e aliases deprecados de
        :meth:`listar_decisoes`, exceto ``tamanho_pagina``, ``checkpoint_dir`` e ``resume``.

        Args:
            pesquisa: Termos na sintaxe do portal. ``None`` conta tudo o
                que os filtros selecionam.
            **kwargs: Filtros aceitos pelo schema :class:`InputContarDecisoesSTF`,
                com a semântica descrita em :meth:`listar_decisoes`:

                * ``base`` (Literal["decisoes", "acordaos"]): ``"decisoes"``
                  (monocráticas, default) ou ``"acordaos"``.
                * ``classe`` (str | list[str] | None): Sigla da classe
                  processual (``"Rcl"``).
                * ``buscar_em`` (Literal["ementa", "inteiro_teor"]): Onde
                  procurar ``pesquisa``; ``"ementa"`` é o default.
                * ``data_julgamento_inicio`` / ``data_julgamento_fim``
                  (str | date | None): Intervalo de data de julgamento.
                * ``data_publicacao_inicio`` / ``data_publicacao_fim``
                  (str | date | None): Intervalo de data de publicação.

        Aliases deprecados:
            * ``query`` / ``termo`` -> ``pesquisa``
            * ``data_inicio`` / ``data_fim`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_julgamento_de`` / ``data_julgamento_ate`` -> ``data_julgamento_inicio`` / ``data_julgamento_fim``
            * ``data_publicacao_de`` / ``data_publicacao_ate`` -> ``data_publicacao_inicio`` / ``data_publicacao_fim``
            * ``inteiro_teor`` -> ``buscar_em``, como em :meth:`listar_decisoes`

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Quando ``inteiro_teor`` e ``buscar_em`` são passados juntos,
                ou quando um parâmetro canônico e seu alias deprecado são passados juntos.
            InvalidJSONResponseError: Quando a resposta da busca continua sem
                corpo JSON em objeto (página de manutenção ou do proxy) depois
                das novas tentativas do perfil ``cjsg``, com a URL, o status e o
                começo do corpo. Subclasse de ``ValueError``.
            PaginaInesperadaError: Quando o objeto JSON da busca vem sem
                ``result`` (corpo de erro). Subclasse de ``ValueError``.
            RuntimeError: Quando a busca retorna uma resposta parcial por timeout ou shards
                falhos, ou quando o WAF desafia de novo logo depois da renovação do cookie.
            ImportError: Quando o WAF desafia e o Playwright não está instalado.

        Returns:
            Colunas ``faceta``, ``valor`` e ``n``. A primeira linha e
                ``faceta="total"``; as demais vêm das agregações do portal (``base``,
                ``ministro_facet``, ``processo_classe_processual_unificada_classe_sigla``,
                ``procedencia_geografica_uf_sigla``, ``orgao_julgador`` e indicadores).
                Com ``classe``, a faceta de classe ignora o próprio filtro e as outras
                facetas o respeitam, como no portal. Uma decisão pode ter mais de um
                ministro, então a soma de ``ministro_facet`` pode passar do total.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> df = stf.contar_decisoes("pejotização", base="acordaos")
        """
        resolve_buscar_em(kwargs, "inteiro_teor", valores=buscar_em_de_inteiro_teor)
        inp, _ = search_input(
            InputContarDecisoesSTF, "STFScraper.contar_decisoes()",
            _pesquisa_ou_tudo(pesquisa, kwargs), kwargs,
        )
        filtros = inp.model_dump(include=FILTERS)
        resposta = self._buscar(build_payload(inp.pesquisa, tamanho_pagina=0, **filtros))
        return pd.DataFrame(parse_contagem(resposta), columns=["faceta", "valor", "n"])
