"""Scraper for the Brazilian Supreme Court (STF) jurisprudence search."""
from __future__ import annotations

from collections.abc import Mapping
from functools import partial
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import requests

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.parse_utils import coerce_date_columns, corpo_json, exigir_json
from juscraper.core.waf import requisitar_com_renovacao
from juscraper.utils.deprecacao import resolver_checkpoint_deprecado
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina
from juscraper.utils.params import normalize_paginas

from ._checkpoint import AVISO_PASTA_LEGADA, pasta_legada
from ._coleta import COLUNAS_DE_DATA, Coleta
from ._collection import Collection
from ._input import search_input
from ._tls import _STFTLSAdapter
from ._waf import PAGINA_BUSCA, USER_AGENT, WAF_COOKIE, obter_waf_token
from .download import BASE_URL, build_payload
from .parse import parse_contagem, validate_search_response
from .schemas import InputContarDecisoesSTF, InputListarDecisoesSTF

_RESPOSTA_DA_BUSCA = PaginaEsperada(
    "STF", "busca", lambda dados: isinstance(dados, dict) and isinstance(dados.get("result"), dict),
    "o objeto JSON da busca",
    "o portal respondeu um corpo de erro; tente de novo mais tarde",
)


def _pesquisa_ou_tudo(pesquisa: str | None) -> str:
    """Sem termo, a busca vai com ``"*"``."""
    return "*" if pesquisa is None else pesquisa


def _levantar_limite_da_api(resp: requests.Response, pagina: int | None = None) -> None:
    """Converte o 403 de limite da API em ``BuscaRecusadaError`` (subclasse de ``ValueError``), sem retry.

    ``HTTPScraper`` repete todo 403 porque, em outros tribunais, ele e bloqueio
    transitorio de WAF. Aqui o 403 com ``detail`` e regra fixa da API (250 por
    pagina, 10.000 por busca), e repetir nao muda a resposta.
    """
    if resp.status_code != 403:
        return
    corpo = corpo_json(resp)
    detalhe = corpo.get("detail") if isinstance(corpo, dict) else None
    if detalhe:
        raise BuscaRecusadaError(str(detalhe), tribunal="STF", etapa="busca", pagina=pagina, url=resp.url)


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
            sleep_time: Intervalo mínimo, em segundos, entre o fim de uma busca
                e o começo da seguinte. Default ``1.0``.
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

    def _buscar(self, payload: dict, pagina: int | None = None) -> dict:
        # O cookie so e obtido quando o WAF desafia: desde novembro de 2026 o portal
        # responde sem desafio e nao emite mais o aws-waf-token.
        resp = requisitar_com_renovacao(
            self._request_with_retry,
            "POST",
            BASE_URL,
            renovar=self._renovar_token,
            tribunal="STF",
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

        Com ``paginas=None``, divide buscas acima do teto em janelas de datas
        disjuntas e devolve todas as linhas ou levanta erro. Compara contagens e
        IDs, sem garantir snapshot: alterações que conservam o total podem passar.
        A ``retomada`` não pede de novo a janela concluída, que fica como
        observação datada; a incompleta é contada de novo e continua de onde
        parou, ou, se a contagem dela mudou desde a sessão anterior, recomeça na
        página 1 com ``UserWarning``, sem unir tentativas.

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
                * ``retomada`` (str | Path | None): Pasta da coleta retomável,
                  no formato comum (cada página em Parquet, cada janela de
                  datas à parte). Sem ela, não grava arquivos. A pasta com a
                  coleta da mesma busca é retomada; a vazia ou ausente começa
                  uma coleta nova; a de outra busca, com o manifesto corrompido ou
                  com outros arquivos levanta ``PastaRecusadaError`` antes de requisitar e
                  nunca é sobrescrita. A pasta no formato antigo do STF
                  (gravada até a 0.6.0) continua sendo lida e retomada, com
                  ``DeprecationWarning``, até a 0.8.0. ``checkpoint_dir`` é o
                  nome antigo, deprecado, e ``resume`` é deprecado e ignorado
                  (os dois com ``DeprecationWarning``).

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            ValueError: Página além do teto, dia saturado, contagem inexata ou
                alterada, IDs inválidos. A subclasse ``PastaRecusadaError`` sai
                quando a pasta de ``retomada`` é de outra busca, tem o
                manifesto corrompido, tem outros arquivos ou guarda IDs duplicados entre
                janelas concluídas.
            ColetaParcialError: Com ``retomada``, quando a coleta para (por
                qualquer dos erros daqui) com alguma página gravada: o
                ``.resultado`` traz o que está na pasta, e o erro original fica
                em ``__cause__``. Repetir a mesma chamada baixa só o que falta.
            InvalidJSONResponseError: Quando o corpo da busca não é JSON
                (página de manutenção ou do proxy) depois das novas tentativas
                do perfil ``cjsg``, ou é JSON que não é objeto (sem nova
                tentativa), com a URL, o status e o começo do corpo. Subclasse
                de ``ValueError``.
            PaginaInesperadaError: Quando o objeto JSON da busca vem sem
                ``result`` (corpo de erro), com a página pedida. Subclasse de
                ``ValueError``. A subclasse ``BuscaRecusadaError`` sai quando a
                API recusa a busca (403 com ``detail``, como o limite de
                documentos por consulta), com a mensagem dela.
            RuntimeError: Quando a busca retorna uma resposta parcial por timeout ou shards
                falhos.
            WafChallengeError: Quando o WAF desafia de novo logo depois da renovação do
                cookie ``aws-waf-token``, ou quando o cookie não pôde ser obtido (navegador
                ausente, cookie não emitido no prazo). Subclasse de
                ``BotChallengeBlockedError``, não de ``RuntimeError``.
            ExtraAusenteError: Quando o WAF desafia e o Playwright não está instalado.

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
        resolver_checkpoint_deprecado(kwargs)
        kwargs["paginas"] = normalize_paginas(paginas)
        inp, limites = search_input(
            InputListarDecisoesSTF, "STFScraper.listar_decisoes()",
            _pesquisa_ou_tudo(pesquisa), kwargs,
        )
        if pasta_legada(inp.retomada):  # o formato antigo do STF, até a 0.8.0
            avisar(AVISO_PASTA_LEGADA.format(pasta=inp.retomada), DeprecationWarning)
            df = Collection(self._buscar, self.sleep_time, inp, limites).run()
        else:
            df = Coleta(self._buscar, self.sleep_time, inp, limites).run()
        coerce_date_columns(df, COLUNAS_DE_DATA)
        return df

    def contar_decisoes(self, pesquisa: str | None = None, **kwargs: Any) -> pd.DataFrame:
        """Conta os resultados de uma busca e devolve as facetas do portal, sem baixar documentos.

        Uma requisição com ``size=0``. Aceita os mesmos filtros de
        :meth:`listar_decisoes`, exceto ``tamanho_pagina`` e ``retomada``.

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

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando um filtro tem formato inválido.
            InvalidJSONResponseError: Quando o corpo da busca não é JSON
                (página de manutenção ou do proxy) depois das novas tentativas
                do perfil ``cjsg``, ou é JSON que não é objeto (sem nova
                tentativa), com a URL, o status e o começo do corpo. Subclasse
                de ``ValueError``.
            PaginaInesperadaError: Quando o objeto JSON da busca vem sem
                ``result`` (corpo de erro). Subclasse de ``ValueError``. A
                subclasse ``BuscaRecusadaError`` sai quando a API recusa a
                busca (403 com ``detail``), com a mensagem dela.
            RuntimeError: Quando a busca retorna uma resposta parcial por timeout ou shards
                falhos.
            WafChallengeError: Quando o WAF desafia de novo logo depois da renovação do
                cookie ``aws-waf-token``, ou quando o cookie não pôde ser obtido (navegador
                ausente, cookie não emitido no prazo). Subclasse de
                ``BotChallengeBlockedError``, não de ``RuntimeError``.
            ExtraAusenteError: Quando o WAF desafia e o Playwright não está instalado.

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
        inp, _ = search_input(
            InputContarDecisoesSTF, "STFScraper.contar_decisoes()",
            _pesquisa_ou_tudo(pesquisa), kwargs,
        )
        resposta = self._buscar(build_payload(inp, tamanho_pagina=0))
        return pd.DataFrame(parse_contagem(resposta), columns=["faceta", "valor", "n"])
