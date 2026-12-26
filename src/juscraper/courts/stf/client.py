"""Raspador da busca de jurisprudência e das peças dos autos do Supremo Tribunal Federal (STF)."""
from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, TypeVar

import requests
from pydantic import ValidationError

from juscraper.common.celula import texto_da_celula
from juscraper.common.datas import converter_intervalo_usuario
from juscraper.common.sob_demanda import np, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.corpo_json import corpo_json_objeto, exigir_json
from juscraper.core.download import baixar_arquivo
from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    avisar_falhas,
    capturar_falha_do_item,
    falhas_de_processos,
)
from juscraper.core.http import HTTPScraper, RequestPolicy
from juscraper.core.tabelas import tabela
from juscraper.core.waf import USER_AGENT, WAF_COOKIE, WafDoPortal, obter_waf_token, requisitar_com_renovacao
from juscraper.utils.consulta_em_lote import LoteDeItens
from juscraper.utils.lote import (
    ColetaPorItem,
    DownloadEmLote,
    LinhasDoItem,
    baixar_em_lote,
    coletar_linhas_por_item,
    rotulo_da_linha,
)
from juscraper.utils.pagination import Chamada, PaginaEsperada, exigir_pagina
from juscraper.utils.params import (
    normalize_datas,
    normalize_paginas,
    pop_datas_canonicas,
    raise_on_extra_kwargs,
)

from ._coleta import Coleta, LimitesDatas
from ._tls import _STFTLSAdapter
from .download import BASE_URL, build_contagem_payload, build_payload
from .parse import parse_contagem, parse_facetas, validate_search_response
from .pecas import (
    BUSCA_POR_NUMERO_URL,
    COLUNAS_PECAS,
    HOST_DOS_AUTOS,
    VISUALIZADOR_URL,
    Pedido,
    endereco_e_nome,
    exigir_pedido,
    incidente_da_resposta,
    ler_pedido,
    parse_pecas,
    pdf_da_resposta,
)
from .schemas import (
    InputBaixarPecasSTF,
    InputContarDecisoesSTF,
    InputListarDecisoesSTF,
    InputListarFacetasSTF,
    InputListarPecasSTF,
    _InputFiltrosSTF,
)

logger = logging.getLogger("juscraper.stf")

# A página que o AWS WAF protege, aberta no Chromium quando o portal desafia
# (:func:`juscraper.core.waf.obter_waf_token`); o cookie vale por cerca de quatro dias.
PAGINA_BUSCA = "https://jurisprudencia.stf.jus.br/pages/search"
_HOST_DA_BUSCA = "jurisprudencia.stf.jus.br"

_LOTE_PECAS = DownloadEmLote(
    origem="listar_pecas",
    colunas=("url_peca",),
    coluna_caminho="caminho_peca",
    descricao="download(s) de peça",
    logger=logger,
    rotulo=lambda linha: rotulo_da_linha(linha, "url_peca", "titulo", "processo"),
)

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


# Tira os cabeçalhos da API de jurisprudência, que a sessão manda por padrão.
_HEADERS_DE_PAGINA = {"Accept": "text/html,application/pdf,*/*;q=0.8", "Origin": None, "Referer": None}


def _sem_pecas(entrada: object, motivo: str | None) -> LinhasDoItem:
    """A linha do processo sem peças a listar, com o texto da entrada em ``processo``."""
    return LinhasDoItem([{"processo": texto_da_celula(entrada) or None, COLUNA_MOTIVO_FALHA: motivo}], motivo)


class STFScraper(PastaDeDownloadMixin, HTTPScraper):
    """Raspador do STF: a busca de jurisprudência (acórdãos e monocráticas) e as peças dos autos eletrônicos."""

    BASE_URL = BASE_URL

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60, expect_json=True),
        "pecas": RequestPolicy(timeout=60),
        # O volume digitalizado passa de 6 MB.
        "documento": RequestPolicy(timeout=(30, 180)),
    }

    def __init__(
        self,
        waf_token: str | None = None,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador.

        Args:
            waf_token: Cookie ``aws-waf-token`` da busca de jurisprudência, já obtido (as
                peças ficam noutro endereço e não o usam). Sem ele, as buscas vão
                sem cookie; se o WAF desafiar, o raspador obtém um com o Playwright
                (extra ``juscraper[navegador]``) e o renova a cada novo desafio.
            sleep_time: Intervalo mínimo, em segundos, entre o fim de um pedido
                e o começo do seguinte.
            download_path: Pasta das peças baixadas; ``None`` usa uma temporária.
            **kwargs: Repassados a :class:`~juscraper.core.http.HTTPScraper`
                (``politica``); nome desconhecido levanta ``TypeError``.
        """
        self._waf_token = waf_token
        super().__init__("STF", sleep_time=sleep_time, **kwargs)
        self.set_download_path(download_path)

    def _configure_session(self, session: requests.Session) -> None:
        session.mount("https://jurisprudencia.stf.jus.br", _STFTLSAdapter())
        session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Origin": "https://jurisprudencia.stf.jus.br",
            "Referer": PAGINA_BUSCA,
        })
        if self._waf_token:
            session.cookies.set(WAF_COOKIE, self._waf_token, domain=_HOST_DA_BUSCA)

    def _renovar_token(self) -> None:
        token = obter_waf_token(
            PAGINA_BUSCA,
            tribunal="STF",
            alternativa="Ou passe um cookie ja obtido em `jus.scraper('stf', waf_token=...)`.",
        )
        self.session.cookies.set(WAF_COOKIE, token, domain=_HOST_DA_BUSCA)

    def _renovar_token_dos_autos(self) -> None:
        token = obter_waf_token(VISUALIZADOR_URL, tribunal="STF")
        self.session.cookies.set(WAF_COOKIE, token, domain=HOST_DOS_AUTOS)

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
        """Lista os acórdãos da busca de jurisprudência do STF ou, com ``base="decisoes"``, as decisões monocráticas.

        Cada chamada traz uma das duas bases. Para saber quantos documentos há em
        cada uma, use :meth:`contar_decisoes`.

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
                inteiro das monocráticas sai em ``decisao_texto``. O dos acórdãos
                (ementa, relatório, votos e extrato de ata) sai em
                ``inteiro_teor``, salvo com ``incluir_inteiro_teor=False``; é
                ``None`` em quase todos os julgados até 2011, de que o índice do
                STF não tem o texto. O restante do ``_source`` da API sai com o
                nome dela.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> acordaos = stf.listar_decisoes("pejotização", paginas=1, tamanho_pagina=50)
            >>> monocraticas = stf.listar_decisoes("pejotização", base="decisoes", classe="Rcl",
            ...                                    paginas=1, data_publicacao_fim="20/08/2023")
        """
        kwargs["paginas"] = normalize_paginas(paginas)
        inp, limites = search_input(
            InputListarDecisoesSTF, "STFScraper.listar_decisoes()",
            pesquisa, kwargs,
        )
        return Coleta(self._buscar, self.sleep_time, inp, limites).run()

    def contar_decisoes(self, pesquisa: str | None = None, **kwargs: Any) -> dict[str, int]:
        """Conta os resultados de uma busca, separados por tipo de documento, numa requisição só.

        Args:
            pesquisa: Termos na sintaxe do portal, como em :meth:`listar_decisoes`.
                ``None`` conta tudo o que os filtros selecionam.
            **kwargs: [Filtros](../filtros.md#InputContarDecisoesSTF) de :class:`InputContarDecisoesSTF`.

        Raises:
            TypeError: Filtro desconhecido, inclusive ``base``, porque a contagem traz
                todas.
            ValidationError: Filtro inválido.
            InvalidJSONResponseError: Corpo da busca sem JSON (manutenção ou
                proxy) depois das tentativas do perfil ``cjsg``, ou JSON que não
                é objeto.
            PaginaInesperadaError: Objeto JSON da busca sem ``result`` (corpo de
                erro) ou sem a contagem de algum tipo.
            BuscaRecusadaError: A API recusa a busca (403 com ``detail``).
            RuntimeError: Resposta parcial por timeout ou shards falhos.
            WafChallengeError: O WAF desafia de novo logo depois da renovação do
                cookie ``aws-waf-token``, ou o cookie não pôde ser obtido.
            ExtraAusenteError: O WAF desafia e o Playwright não está instalado.

        Returns:
            Quantos documentos há de cada tipo: ``acordaos``, ``decisoes`` (as
                monocráticas), ``sumulas`` e ``informativos``. Os dois primeiros
                nomes são os valores de ``base`` em :meth:`listar_decisoes`, que
                não lista súmulas nem informativos. As súmulas não têm classe, nem
                os informativos, data de publicação: com esses filtros, saem ``0``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> n = stf.contar_decisoes("pejotização")
            >>> n["acordaos"], n["decisoes"]
        """
        inp, _ = search_input(
            InputContarDecisoesSTF, "STFScraper.contar_decisoes()",
            pesquisa, kwargs,
        )
        return parse_contagem(self._buscar(build_contagem_payload(inp)))

    def listar_facetas(self, pesquisa: str | None = None, **kwargs: Any) -> pd.DataFrame:
        """Conta os acórdãos ou as monocráticas de uma busca por classe, ministro, UF e órgão, numa requisição só.

        São os números que o portal mostra ao lado dos filtros.

        Args:
            pesquisa: Termos na sintaxe do portal, como em :meth:`listar_decisoes`.
                ``None`` conta tudo o que os filtros selecionam.
            **kwargs: [Filtros](../filtros.md#InputListarFacetasSTF) de :class:`InputListarFacetasSTF`.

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
            >>> facetas = stf.listar_facetas("pejotização")
            >>> facetas[facetas["faceta"] == "ministro_facet"]
        """
        inp, _ = search_input(
            InputListarFacetasSTF, "STFScraper.listar_facetas()",
            pesquisa, kwargs,
        )
        resposta = self._buscar(build_payload(inp, tamanho_pagina=0))
        return pd.DataFrame(parse_facetas(resposta), columns=["faceta", "valor", "n"])

    def _pedir_dos_autos(self, url: str, perfil: str, **kwargs: Any) -> requests.Response:
        """GET no visualizador ou no servidor dos PDFs, com o cookie do WAF renovado quando ele desafia."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return requisitar_com_renovacao(
                self._request_with_retry,
                "GET",
                url,
                WafDoPortal(self._renovar_token_dos_autos, "STF"),
                perfil=perfil,
                headers=_HEADERS_DE_PAGINA,
                **kwargs,
            )

    def _incidente(self, pedido: Pedido) -> str:
        if pedido.incidente is not None:
            return pedido.incidente
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            resposta = self._request_with_retry(
                "GET",
                BUSCA_POR_NUMERO_URL,
                params={"classe": pedido.classe, "numeroProcesso": pedido.numero},
                allow_redirects=False,
                perfil="pecas",
                headers=_HEADERS_DE_PAGINA,
            )
        return incidente_da_resposta(resposta, f"{pedido.classe} {pedido.numero}")

    def _pecas_do_processo(self, entrada: object) -> LinhasDoItem:
        """As peças de um processo, ou a linha com o motivo da falha."""
        with capturar_falha_do_item() as falha:
            incidente = self._incidente(exigir_pedido(entrada))
            resposta = self._pedir_dos_autos(VISUALIZADOR_URL, "pecas", params={"seqobjetoincidente": incidente})
            return LinhasDoItem(parse_pecas(resposta.text, incidente), None)
        logger.warning("STF: erro ao listar as peças de %s: %s", entrada, falha.exc)
        return _sem_pecas(entrada, falha.motivo)

    def listar_pecas(
        self, processos: str | Iterable[str | int | None], *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Lista as peças dos autos eletrônicos de cada processo, com o título que o STF dá a elas.

        Um pedido por processo, e mais um para achar o incidente de quem vem
        por classe e número. Para baixar, filtre a tabela pelo título e passe-a a
        :meth:`baixar_pecas`.

        Args:
            processos: Classe e número (``"ADI 3220"``) ou o incidente, o número
                interno do STF que aparece no endereço do processo no portal
                (``"2224694"``), ou uma coleção deles.
            retomada: Pasta da coleta retomável: repetir a chamada pede só os
                processos que faltam ou que falharam por motivo passageiro.

        Raises:
            TypeError: ``processos`` que não é texto nem coleção.
            PastaRecusadaError: Pasta de ``retomada`` de outra coleta.
            ColetaParcialError: Com ``retomada``, o bloqueio do WAF com processos por pedir.
            ExtraAusenteError: O Playwright, que obtém o cookie do WAF, não está
                instalado (extra ``juscraper[navegador]``).

        Returns:
            Uma linha por peça, na ordem dos autos: ``processo``, ``incidente``,
                ``grupo`` (a petição avulsa, o protocolo ou o incidente em que ela está,
                ``None`` nas do próprio processo), ``titulo``, ``situacao``, ``id_peca`` e
                ``url_peca``. A ``situacao`` é ``disponivel``, ``excluida`` (o STF tirou o
                documento; muitas vezes há outro de mesmo título) ou ``indisponivel`` (o
                portal diz só "Ausência de peça eletrônica ou visualização restrita"); as
                duas últimas não têm ``id_peca`` nem ``url_peca``. O processo sem peças sai
                numa linha sem ``titulo``. O processo que falha sai
                numa linha só com a entrada e ``motivo_falha``, num ``UserWarning`` ao fim.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> pecas = stf.listar_pecas(["ADI 3220", "ADPF 623"])
            >>> iniciais = pecas[
            ...     (pecas["situacao"] == "disponivel")
            ...     & pecas["titulo"].str.contains("petição inicial", case=False)
            ... ]
            >>> iniciais = stf.baixar_pecas(iniciais, diretorio="stf")
        """
        inp = InputListarPecasSTF.model_validate({"processos": processos, "retomada": retomada})
        df = coletar_linhas_por_item(
            inp.processos,
            ColetaPorItem[object](
                LoteDeItens(
                    self._pecas_do_processo,
                    _sem_pecas,
                    sleep_time=0,  # o intervalo é por pedido: um processo pode levar dois
                    valido=lambda entrada: ler_pedido(entrada) is not None,
                ),
                lambda linhas: tabela(linhas, COLUNAS_PECAS),
                chamada=Chamada("STF", "listar_pecas"),
            ),
            inp=inp,
        )
        avisar_falhas(
            falhas_de_processos(df, "processo"),
            "STFScraper.listar_pecas",
            "consulta(s) de peças",
            sinal_nao_encontrado="o portal do STF não localizou o processo",
        )
        return df

    def baixar_peca(self, url_peca: str, diretorio: str | Path | None = None) -> str:
        """Baixa o PDF de uma peça dos autos, a de uma linha do :meth:`listar_pecas`.

        O PDF que já está no destino volta sem pedido.

        Args:
            url_peca: A coluna ``url_peca`` do :meth:`listar_pecas`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                PDF vai para ``<diretorio>/pecas/<incidente>_<id_peca>.pdf``.

        Raises:
            EntradaInvalidaError: Endereço fora desse formato, como a célula
                vazia; antes do pedido. Subclasse de ``ValueError``.
            PecaIndisponivelError: O STF respondeu sem PDF, como na peça de
                acesso restrito; nada é gravado.
            WafChallengeError: O WAF desafia de novo logo depois da renovação do
                cookie, ou o cookie não pôde ser obtido.
            ExtraAusenteError: O Playwright não está instalado (extra ``juscraper[navegador]``).

        Returns:
            Caminho do PDF gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> pecas = stf.listar_pecas("ADI 3220")
            >>> caminho = stf.baixar_peca(pecas["url_peca"].dropna().iloc[0])
        """
        url, nome = endereco_e_nome(url_peca)
        destino = Path(diretorio or self.download_path) / "pecas" / nome
        return baixar_arquivo(destino, lambda: pdf_da_resposta(self._pedir_dos_autos(url, "documento"), url))

    def baixar_pecas(
        self, pecas: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o PDF de cada linha do :meth:`listar_pecas`; ver :meth:`baixar_peca`.

        Baixa todas as linhas que recebe: filtre antes a tabela pelas peças que
        quer. A linha cujo PDF já está em ``diretorio`` não faz pedido, e a
        falha de uma linha não interrompe o lote.

        Args:
            pecas: Saída de :meth:`listar_pecas`, inteira ou filtrada, ou tabela com a coluna ``url_peca``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: repetir a chamada pede só as
                linhas que faltam, que falharam por motivo passageiro ou cujo
                PDF não está mais no caminho gravado.

        Raises:
            pydantic.ValidationError: ``pecas`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.
            ExtraAusenteError: O Playwright não está instalado (extra ``juscraper[navegador]``).

        Returns:
            As linhas da entrada com ``caminho_peca`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (linha sem ``url_peca``, a da
                peça excluída ou indisponível), ``nao_pdf`` (como a de acesso restrito) ou um
                motivo de rede de :data:`~juscraper.core.failures.MOTIVOS_FALHA`,
                num ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> stf = jus.scraper("stf")
            >>> pecas = stf.listar_pecas("ADI 3220")
            >>> pecas = stf.baixar_pecas(pecas[pecas["situacao"] == "disponivel"], diretorio="stf")
        """
        inp = InputBaixarPecasSTF(pecas=pecas, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.pecas,
            lambda linha: self.baixar_peca(linha.url_peca, inp.diretorio),
            _LOTE_PECAS,
            Chamada("STF", "STFScraper.baixar_pecas"),
            inp=inp,
        )
