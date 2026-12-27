"""Baixa resultados brutos da pesquisa de jurisprudência do TJMT."""
import requests

from juscraper.common.avisos import avisar
from juscraper.common.datas import OPEN_ENDED_DATE_FLOOR_DATE
from juscraper.common.exceptions import MonocraticasDeForaWarning
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import TRECHO_DO_CORPO, InvalidJSONResponseError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, Retomada, recusar_alem_do_teto

from .parse import cjsg_tabela
from .schemas import CODIGOS_TIPO_PROCESSO, MAX_RESULTS, InputCJSGTJMT, normalizar_nome

# A API responde sem token, sem ``Accept`` e sem ``Referer`` (medido em
# 17/12/2026, acórdãos e decisões monocráticas). Até dezembro de 2026, o portal
# publicava nos scripts um token que a API exigia.
PRODUCTION_API_URL = "https://hellsgate.tjmt.jus.br/jurisprudencia"
# Início das janelas quando a busca dividida por data não informa
# ``data_publicacao_inicio``: o mesmo piso que a biblioteca dá à busca que só
# informa a data final (``OPEN_ENDED_DATE_FLOOR_DATE``). Medido em 29/11/2026: sem termo, nenhum acórdão até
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

    Subclasse dos dois erros, para que o ``except`` de qualquer um o capture;
    atributos, mensagem e pickle vêm de ``InvalidJSONResponseError``.
    """


def _build_params(
    inp: InputCJSGTJMT, filtros: dict[str, str], *, pagina: int, inicio: str | None, fim: str | None
) -> dict:
    """Monta os parâmetros da query para o endpoint de consulta.

    Args:
        inp: Entrada validada.
        filtros: Os filtros na forma da API (:func:`_filtros_da_api`).
        pagina: Índice da página, 0-based, como a API conta.
        inicio: Data inicial de publicação em ISO, ou ``None``.
        fim: Data final como a API a recebe (:func:`_to_end_of_day`), ou ``None``.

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


def _avisar_das_monocraticas(pagina: dict) -> None:
    """Avisa de quantas monocráticas a busca só de acórdãos deixa de fora, pela contagem que a resposta já traz."""
    total = pagina["value"].get("countDecisaoMonocratica")
    if isinstance(total, int) and total > 0:
        avisar(
            f"TJMT: a busca traz só acórdãos, e a mesma busca tem {f'{total:,}'.replace(',', '.')} decisões "
            'monocráticas. Para tê-las, busque também com tipo_consulta="DecisaoMonocratica".',
            MonocraticasDeForaWarning,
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
    return ",".join(normalizar_nome(nome).replace(",", _VIRGULA_NO_NOME) for nome in value)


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

    ``tipo_processo`` vai no código da API
    (:data:`~juscraper.courts.tjmt.schemas.CODIGOS_TIPO_PROCESSO`).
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

    Recusa antes de qualquer requisição a página pedida além do teto.

    Args:
        inp: Entrada validada, com as datas de publicação em ISO; a validação é
            toda do schema.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.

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
    # Uma vez por busca, e só com a contagem do período inteiro: a coleta retomada pode começar por uma janela dele.
    periodo = (inp.data_publicacao_inicio, inp.data_publicacao_fim)
    falta_avisar = "tipo_consulta" not in inp.model_fields_set

    def _fetch_page(inicio: str | None, fim: str | None, pagina: int) -> dict:
        """A página 1-based da consulta; a API conta as páginas a partir de 0."""
        nonlocal falta_avisar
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
        validada = _validate_response(data, resp, resposta)
        if falta_avisar and (inicio, fim) == periodo:
            falta_avisar = False
            _avisar_das_monocraticas(validada)
        return validada

    return BuscaComTeto(
        tribunal="TJMT",
        rotulo="data_publicacao",
        teto=MAX_RESULTS,
        por_pagina=quantidade,
        piso=PISO_DATA_PUBLICACAO,
        buscar=_fetch_page,
        **leitores_json(resposta),
        parse=cjsg_tabela,
        sleep_time=sleep_time,
    )


def baixar_cjsg(inp: InputCJSGTJMT, busca: BuscaComTeto[dict], *, retomada: Retomada | None = None) -> list:
    """Baixa resultados JSON brutos da API de jurisprudência do TJMT.

    Args:
        inp: A mesma entrada de :func:`montar_busca`.
        busca: A busca de ``inp``, de :func:`montar_busca`.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Returns:
        Um dicionário JSON bruto por página.

    Raises:
        PaginaInesperadaError: Página dentro do total vazia ou com os resultados
            de outra, ou a primeira com mais resultados que a contagem.
    """
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_publicacao_inicio,
        inp.data_publicacao_fim,
        OpcoesDaColeta(
            auto_chunk=inp.auto_chunk,
            retomada=retomada,
        ),
    )
