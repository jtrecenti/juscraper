"""Baixa resultados brutos da pesquisa de jurisprudência do TJMT."""
import requests

from juscraper.core.exceptions import TRECHO_DO_CORPO, InvalidJSONResponseError
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, Retomada, recusar_alem_do_teto
from juscraper.utils.params import OPEN_ENDED_DATE_FLOOR_DATE

from .parse import cjsg_tabela
from .schemas import CODIGOS_TIPO_PROCESSO, MAX_RESULTS, InputCJSGTJMT, normalizar_nome

# A API responde sem token, sem ``Accept`` e sem ``Referer`` (medido em
# 17/12/2026, acórdãos e decisões monocráticas). Até dezembro de 2026, o portal
# publicava nos scripts um token que a API exigia.
PRODUCTION_API_URL = "https://hellsgate.tjmt.jus.br/jurisprudencia"
# Início das janelas quando a busca dividida por data não informa
# ``data_publicacao_inicio``: o mesmo piso que a biblioteca dá à busca que só
# informa a data final (``OPEN_ENDED_DATE_FLOOR``). Medido em 29/11/2026: sem termo, nenhum acórdão até
# 31/12/1989 e 207 até 31/12/1999; em "dano moral", nenhum até 31/12/1999. As
# decisões monocráticas sem data de publicação (2.620 sem termo) vêm com
# ``dataPublicacao`` 0001-01-01 e não caem em janela nenhuma.
PISO_DATA_PUBLICACAO = OPEN_ENDED_DATE_FLOOR_DATE
# Onde a resposta traz os resultados e o id de cada um, e a contagem, que muda com o tipo de consulta.
_RESPOSTAS = {
    "Acordao": RespostaJson(("value", "countAcordaoDocumento"), ("value", "resultados"), "id"),
    "DecisaoMonocratica": RespostaJson(("value", "countDecisaoMonocratica"), ("value", "resultados"), "id"),
}


class TJMTResponseError(ValueError):
    """Indica que a API de jurisprudência retornou uma resposta inválida.

    A mensagem traz a URL, o status, o ``errorMessage`` da API, se houver,
    e o começo do corpo da resposta.
    """


class TJMTJSONInvalidoError(TJMTResponseError, InvalidJSONResponseError):
    """O corpo da API do TJMT não é JSON, ou é JSON que não é objeto.

    É ao mesmo tempo o ``TJMTResponseError`` publicado pelo raspador e o
    ``InvalidJSONResponseError`` dos demais portais JSON: o ``except`` de
    qualquer um dos dois, ou de ``ValueError``, o captura, e ``motivo_falha``
    o classifica como ``json_invalido``. Construção, atributos (``url``,
    ``status_code``, ``attempts``, ``content_type``, ``snippet``,
    ``forma_errada``), mensagem e pickle vêm de ``InvalidJSONResponseError``.
    """


def _build_params(
    inp: InputCJSGTJMT, filtros: dict[str, str], *, pagina: int, inicio: str | None, fim: str | None
) -> dict:
    """Monta os parâmetros da query para o endpoint de consulta.

    Args:
        inp: Entrada validada; daqui saem o tamanho da página, o tipo de
            consulta, o termo e o ``thesaurus``.
        filtros: Os filtros de relator, órgão, tipo e classe na forma da API
            (:func:`_filtros_da_api`).
        pagina: Índice da página, 0-based, como a API conta.
        inicio: Data inicial de publicação em ISO, ou ``None``.
        fim: Data final de publicação como a API a recebe
            (:func:`_to_end_of_day`), ou ``None``.

    Returns:
        Os parâmetros, na ordem em que vão na URL.
    """
    params = {
        "indicePagina": pagina,
        "quantidadePagina": inp.tamanho_pagina,
        "tipoConsulta": {"Acordao": "1", "DecisaoMonocratica": "2"}[inp.tipo_consulta],
        "termoDeBusca": inp.pesquisa,
        "tipoBusca": "1",
        "OrdenarPor": "Relevancia",
        "Decrescente": "true",
        "thesaurus": str(inp.thesaurus).lower(),
        "exibirArquivados": "true",
    }
    if inicio is not None:
        params["periodoDataDe"] = inicio
    if fim is not None:
        params["periodoDataAte"] = fim
    params.update(filtros)
    return params


def _validate_response(data: dict, resp: requests.Response, resposta: RespostaJson) -> dict:
    """Valida o envelope da API e a lista e a contagem nos caminhos de ``resposta`` (:data:`_RESPOSTAS`).

    Returns:
        A página, como veio.

    Raises:
        TJMTResponseError: O envelope traz erro, ou faltam a lista ou a
            contagem.
    """
    mensagem = data.get("errorMessage")
    if data.get("success") is not True:
        problema = "API de jurisprudência do TJMT retornou erro."
    elif mensagem is not None:
        problema = "API de jurisprudência do TJMT retornou uma mensagem de erro."
    elif not resposta.tem_lista(data):
        problema = "Resposta da API do TJMT não contém value.resultados válido."
    elif resposta.n_resultados(data) is None:
        problema = f"Resposta da API do TJMT não contém {resposta.total[-1]} válido."
    else:
        return data
    if mensagem is not None:
        # O corpo pode ser cortado antes de ``errorMessage``.
        problema += f" errorMessage: {mensagem!r}."
    raise TJMTResponseError(
        f"{problema} URL: {resp.url} (status {resp.status_code}). "
        f"Início do corpo: {resp.text[:TRECHO_DO_CORPO]!r}"
    )


def _nome_da_api(value: str | None) -> str | None:
    """O nome de relator, órgão julgador ou classe na forma da API (:func:`normalizar_nome`); vazio não filtra."""
    return normalizar_nome(value or "") or None


# Vírgula de largura inteira (U+FF0C). Medido em 16/11/2026 em
# ``fqTipoProcesso``: a API parte o valor na vírgula ASCII e só depois equipara
# as duas, então é assim que um nome de classe com vírgula chega inteiro ao
# índice. Barra, aspas, ``%2C`` e o código da classe não filtram.
_VIRGULA_NO_NOME = "\uff0c"


def _classe_da_api(value: str | list[str] | None) -> str | None:
    """Um nome de classe, ou uma lista deles, para ``fqTipoProcesso``.

    Medido em 16/11/2026: a API parte ``fqTipoProcesso`` na vírgula e soma as
    classes (37.389 + 1.727 = 39.116 em "dano moral"). A lista vai separada
    por vírgula, e a vírgula de dentro de um nome, como
    :data:`_VIRGULA_NO_NOME`.
    """
    if value is None or isinstance(value, str):
        return _nome_da_api(value)
    nomes = (_nome_da_api(nome) for nome in value)
    return ",".join(nome.replace(",", _VIRGULA_NO_NOME) for nome in nomes if nome)


def _to_end_of_day(fim: str | None) -> str | None:
    """A data final inclusiva, em ISO, no último instante desse dia.

    A API compara ``periodoDataAte`` com o instante informado, inclusive, e lê
    uma data sem hora como meia-noite. Enviar só o dia perderia o que foi
    publicado nele depois da meia-noite; somar um dia traria o que foi
    publicado à meia-noite do dia seguinte. A comparação vai até a fração de
    segundo (medido em 29/11/2026: ``T17:31:59.584`` deixa de fora o acórdão
    publicado às 17:31:59.585, e ``T17:31:59.586`` o inclui), então
    ``T23:59:59`` perderia o publicado no último segundo do dia, também entre
    duas janelas da busca dividida por data. ``T23:59:59.9999999``, na
    precisão de 100 ns do ``DateTime`` do .NET, cobre o dia pedido inteiro e
    nada além dele.
    """
    return f"{fim}T23:59:59.9999999" if fim else fim


def _filtros_da_api(inp: InputCJSGTJMT) -> dict[str, str]:
    """Os parâmetros de relator, órgão julgador, tipo de processo e classe, só os informados.

    ``relator``, ``orgao_julgador`` e ``classe`` normalizados
    (:func:`_nome_da_api`, :func:`_classe_da_api`); ``tipo_processo`` no
    código da API (:data:`~juscraper.courts.tjmt.schemas.CODIGOS_TIPO_PROCESSO`).
    Os valores já vêm validados pelo schema.
    """
    filtros = {
        "fqRelator": _nome_da_api(inp.relator),
        "fqOrgaoJulgador": _nome_da_api(inp.orgao_julgador),
        "tipoProcesso": CODIGOS_TIPO_PROCESSO[inp.tipo_processo] if inp.tipo_processo else None,
        # O nome engana: no portal, ``fqTipoProcesso`` é a faceta de classe
        # (``facetTipoProcesso``) e filtra por ``nomeClasse``. ``fqClasse``
        # pertence a outro endpoint do bundle e é ignorado em ``/consulta``.
        "fqTipoProcesso": _classe_da_api(inp.classe),
    }
    return {chave: valor for chave, valor in filtros.items() if valor is not None}


def montar_busca(
    inp: InputCJSGTJMT,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
) -> BuscaComTeto[dict]:
    """A busca de ``inp`` na API de jurisprudência do TJMT, pronta para :func:`baixar_cjsg`.

    Recusa antes de qualquer requisição a página pedida além do teto. A busca
    consulta ``PRODUCTION_API_URL`` direto, sem token.

    Args:
        inp: Entrada validada pelo método público (:class:`InputCJSGTJMT`).
            ``tipo_consulta`` é ``"Acordao"`` ou ``"DecisaoMonocratica"``;
            ``tamanho_pagina``, no máximo ``MAX_RESULTS``. As datas de
            publicação (fim inclusivo) chegam em ISO, como
            ``apply_input_pipeline_search`` as entrega (o
            ``BACKEND_DATE_FORMAT`` do schema); ``relator``,
            ``orgao_julgador``, ``tipo_processo`` e ``classe`` vão na forma da
            API (:func:`_filtros_da_api`). A validação de entrada é toda do
            schema: aqui não se confere de novo.
        request_fn: Callable HTTP que trata retries e ``raise_for_status``,
            normalmente ``TJMTScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando o backoff exponencial
            para 429/5xx.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira;
            o client passa ``self.sleep_time``.

    Returns:
        A busca, com o teto de ``MAX_RESULTS`` resultados e o piso de data de
            publicação.
    """
    quantidade = inp.tamanho_pagina

    # A API responde HTTP 500 além do teto; a página pedida além dele é
    # recusada aqui, antes de qualquer requisição.
    recusar_alem_do_teto(inp.paginas_normalizadas, MAX_RESULTS // quantidade, tribunal="TJMT")
    filtros = _filtros_da_api(inp)
    resposta = _RESPOSTAS[inp.tipo_consulta]

    def _fetch_page(pagina: int, inicio: str | None, fim: str | None) -> dict:
        """A página 1-based da consulta; a API conta as páginas a partir de 0."""
        params = _build_params(inp, filtros, pagina=pagina - 1, inicio=inicio, fim=_to_end_of_day(fim))
        try:
            # O perfil ``expect_json`` levanta o 200 sem JSON que persiste nas
            # tentativas; ``exigir_json``, o mesmo sem ele e o JSON que não é objeto.
            resp = request_fn("GET", f"{PRODUCTION_API_URL}/consulta", params=params, perfil="busca")
            data = exigir_json(resp, dict)
        except InvalidJSONResponseError as exc:
            raise TJMTJSONInvalidoError(
                exc.url, exc.status_code, exc.attempts, exc.content_type, exc.snippet, forma_errada=exc.forma_errada
            ) from exc
        return _validate_response(data, resp, resposta)

    return BuscaComTeto(
        tribunal="TJMT",
        rotulo="data_publicacao",
        teto=MAX_RESULTS,
        por_pagina=quantidade,
        piso=PISO_DATA_PUBLICACAO,
        buscar=lambda inicio, fim, pagina: _fetch_page(pagina, inicio, fim),
        **leitores_json(resposta),
        parse=lambda baixadas: cjsg_tabela(baixadas, inp.tipo_consulta),
        sleep_time=sleep_time,
    )


def baixar_cjsg(inp: InputCJSGTJMT, busca: BuscaComTeto[dict], *, retomada: Retomada | None = None) -> list:
    """Baixa resultados JSON brutos da API de jurisprudência do TJMT.

    Args:
        inp: A mesma entrada de :func:`montar_busca`.
            ``paginas_normalizadas`` diz as páginas a baixar, 1-based; ``None``
            baixa todas, e ``auto_chunk`` divide por data de publicação a busca
            que passa de ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        busca: A busca de ``inp``, de :func:`montar_busca`.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Avisos:
        ``UserWarning``: sem ``paginas`` e com ``auto_chunk=False``, quando a
        consulta passa do teto de ``MAX_RESULTS`` resultados que a API
        devolve; baixa só as páginas que cabem no teto. Com ``auto_chunk``,
        na primeira divisão da busca.

    Returns:
        Lista de dicionários JSON brutos, um por página.

    Raises:
        TJMTResponseError: Quando a API responde com erro no envelope
            (``success`` diferente de ``True`` ou ``errorMessage``), ou sem
            ``value.resultados`` ou a contagem do tipo de consulta
            (``_validate_response``).
        TJMTJSONInvalidoError: Quando o corpo não é JSON, também depois das
            novas tentativas do perfil ``busca``, ou é JSON que não é objeto.
        PaginaInesperadaError: Quando uma página dentro do total vem sem
            resultado ou com os resultados de outra, ou quando a primeira
            traz mais resultados que a contagem.
        ColetaParcialError: Quando uma requisição falha depois de outra
            página baixada, com a busca dividida por data ou não;
            ``resultado`` traz a tabela do que foi baixado.
    """
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_publicacao_inicio,
        inp.data_publicacao_fim,
        auto_chunk=inp.auto_chunk,
        retomada=retomada,
    )
