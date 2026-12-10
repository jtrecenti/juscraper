"""Funcoes de download para o agregador Falcao (Jurisprudencia Nacional da JT).

O endpoint publico e um GET REST com paginacao ``page``/``size`` (0-based na
querystring). Cada chamada devolve um JSON com:

- ``documentos`` (list[dict]): a pagina atual da colecao consultada.
- ``quantidadeTotal`` (int): total de documentos que casam com o filtro
  (limitado a 10000 pelo backend Elasticsearch). Ao usuário não autenticado, o
  backend só entrega os 200 primeiros (403 na página seguinte; ver ``client.py``).
- ``temasTopFive`` (list[dict]): temas/precedentes destacados (ignorado).

Guardas do backend descobertas por engenharia reversa (ver ``schemas.py``):

- ``sessionId`` e **obrigatorio** — sem ele o backend responde 403
  ``"Tentativa invalida de acesso ao sistema"``. O frontend gera um id
  aleatorio (``"_" + 7 chars base36``) e o guarda num cookie; replicamos.
- ``Origin``/``Referer`` do site oficial sao checados pelo WAF (403 sem eles).
- Rate limit por IP: estourada a janela, o backend responde 429 com
  ``x-rate-limit-retry-after-seconds`` na casa das horas (observado: 20880 s,
  cerca de 5h48). Retentar com backoff de segundos nao adianta; ver
  :func:`verificar_resposta`.
- HTTP 400 passageiro: o backend responde ao acaso 400 com
  ``developerMessage`` :data:`FALHA_PASSAGEIRA`, a qualquer busca, e o mesmo
  pedido repetido passa. Ver :class:`FalhaPassageiraDoBackendError`.
"""
from __future__ import annotations

import json
import logging
import secrets
import string
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from ...core.download import gravar_arquivo
from ...core.exceptions import BotChallengeBlockedError, BuscaRecusadaError
from ...core.parse_utils import corpo_json

if TYPE_CHECKING:
    from .schemas import InputListarDecisoesFalcao

logger = logging.getLogger(__name__)

BASE_URL = "https://jurisprudencia.jt.jus.br/jurisprudencia-nacional-backend/api"
SEARCH_URL = f"{BASE_URL}/no-auth/pesquisa"

_SITE_ORIGIN = "https://jurisprudencia.jt.jus.br"

DEFAULT_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "pt-BR,en-US;q=0.7,en;q=0.3",
    "Origin": _SITE_ORIGIN,
    "Referer": f"{_SITE_ORIGIN}/jurisprudencia-nacional/home",
    # O WAF (CloudFront) do site responde 403 a User-Agents nao-navegador —
    # inclusive o UA padrao do juscraper. Sobrescrevemos com um UA de
    # navegador, como faz o agregador ComunicaCNJ.
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64; rv:139.0) "
        "Gecko/20100101 Firefox/139.0"
    ),
}

# ``developerMessage`` do 400 que o backend devolve ao acaso, em menos de 0,1 s, a qualquer busca.
# Medido em 05/12/2026: 15 de 32 pedidos, com e sem ``ordenacao``, data e filtro, nas cinco
# coleções; o mesmo pedido repetido 1 s depois passou, depois de no máximo 3 falhas seguidas.
# Os pedidos caem em nós diferentes do backend (cada um com seu ``JSESSIONID`` e sua cota), e é
# a mensagem do cliente Elasticsearch de um nó que cancelou a consulta.
FALHA_PASSAGEIRA = "Request execution cancelled"

# Espera acima da qual um 429 deixa de ser retentado: o retry do
# ``HTTPScraper`` espera segundos, e o bloqueio do Falcao dura horas.
_ESPERA_MAXIMA_RETRY = 60

# ``dataFim`` sem ``dataInicio`` devolve HTTP 400 (``For input string: ""``,
# visto em 16/11/2026); ``dataInicio`` sozinho funciona. Quando so o limite
# superior e pedido, este piso vai como ``dataInicio``.
#
# Nao usa ``fill_open_ended_dates`` (``utils/params.py``) de proposito: ele
# tambem preenche o fim com a data de hoje, que mudaria a identidade do
# checkpoint a cada dia, e avisa a cada chamada. 1900-01-01 e o valor
# conferido ao vivo.
DATA_INICIO_PISO_DATE = date(1900, 1, 1)  # Em ``date``, o piso da divisão por data.
DATA_INICIO_PISO = DATA_INICIO_PISO_DATE.isoformat()

# Mapeamento nome-canonico (juscraper) -> parametro do backend. Cada valor e
# uma lista no schema; a querystring espera CSV.
_FILTROS_CSV: dict[str, str] = {
    "tribunais": "tribunais",
    "relator": "nomeRelator",
    "orgao_julgador": "orgaoJulgador",
    "classe": "classeProcesso",
    "fase_processual": "faseProcessual",
    "prioridade": "prioridade",
}


# As duas bases já trazem as suas cadeias (a página inesperada e as exceções do ``requests``), e a soma passa
# de ``max-parents`` sem ser hierarquia funda.
class BuscaRecusadaPeloBackendError(BuscaRecusadaError, requests.HTTPError):  # pylint: disable=too-many-ancestors
    """HTTP 400 JSON com ``userMessage``: o backend recusou a busca e disse por quê.

    É a :class:`~juscraper.core.exceptions.BuscaRecusadaError` dos portais e
    também ``requests.HTTPError``, o erro que o 400 levantava antes, com a
    resposta em ``.response``: o ``except`` de quem capturava um ou outro
    continua valendo, e o motivo de falha segue ``http_400``. A mensagem traz
    só a ``userMessage``; o texto interno do backend (``developerMessage``,
    ex.: ``For input string: ""``) fica em ``.response``.
    """

    def __init__(self, mensagem_do_portal: str, *, response: requests.Response, pagina: int | None = None) -> None:
        """Guarda a mensagem do backend e a resposta.

        Args:
            mensagem_do_portal: A ``userMessage`` do corpo do 400.
            response: A resposta HTTP 400.
            pagina: Página da busca, quando conhecida.
        """
        super().__init__(mensagem_do_portal, tribunal="Falcao", etapa="pesquisa", pagina=pagina, url=response.url)
        # O ``__init__`` do ``requests.HTTPError`` não roda no MRO: os atributos dele vêm daqui.
        self.response = response
        self.request = response.request


class FalhaPassageiraDoBackendError(requests.HTTPError):
    """HTTP 400 com ``developerMessage`` :data:`FALHA_PASSAGEIRA`: falha do backend, não da busca.

    ``FalcaoScraper._pedir_repetindo_a_falha_passageira`` (``client.py``)
    repete o pedido; esta exceção só chega a quem chama quando a falha persiste em todas as
    tentativas. É ``requests.HTTPError``, o erro que o 400 levantava antes, com a resposta em
    ``.response``.
    """


def gerar_session_id() -> str:
    """Gera um ``sessionId`` no formato que o frontend usa (``_`` + 7 base36).

    O backend so exige que o parametro exista e tenha esse formato; nao ha
    registro previo. Gerado uma vez por instancia de scraper e reusado em
    todas as paginas (espelha o cookie de 30 dias do frontend).
    """
    alfabeto = string.ascii_lowercase + string.digits
    return "_" + "".join(secrets.choice(alfabeto) for _ in range(7))


def verificar_resposta(resp: requests.Response, *, pagina: int | None = None) -> None:
    """Callback ``on_response``: converte bloqueios definitivos em erro sem retry.

    ``HTTPScraper._request_with_retry`` repete 403 e 429 porque, em outros
    backends, sao transitorios. No Falcao ha tres respostas que repetir nao
    muda, e cada uma vira um erro que diz o que fazer, e um 400 que repetir
    resolve:

    - 403 HTML servido pelo CloudFront (UA fora do padrao, IP bloqueado):
      :class:`BotChallengeBlockedError`, que o marker ``anti_bot`` dos testes
      de integracao converte em xfail.
    - 403 JSON do proprio backend (``userMessage``, ex.: ``sessionId``
      ausente ou página além do 200º documento):
      :class:`~juscraper.core.exceptions.BuscaRecusadaError` (subclasse de
      ``ValueError``) com a mensagem do backend.
    - 429 com ``x-rate-limit-retry-after-seconds`` acima de
      :data:`_ESPERA_MAXIMA_RETRY`: ``requests.HTTPError`` dizendo quanto
      tempo falta para o IP ser liberado.
    - 400 JSON com ``developerMessage`` :data:`FALHA_PASSAGEIRA`:
      :class:`FalhaPassageiraDoBackendError`, que o client repete.
      Os demais 400 JSON com ``userMessage`` (``dataFim`` sozinho dava
      ``For input string: ""``) viram :class:`BuscaRecusadaPeloBackendError`
      (``BuscaRecusadaError`` e ``requests.HTTPError``) com ela na mensagem,
      sem retry, como o 400 já era; o ``developerMessage`` fica em
      ``.response``.

    Nas esperas curtas, adapta o cabeçalho próprio para ``Retry-After``,
    consumido pelo retry do core, se o backend não enviou o cabeçalho padrão.

    Args:
        resp: A resposta do pedido.
        pagina: Página da busca (1-based), que vai em ``.pagina`` da recusa.
    """
    _verificar_400(resp, pagina)
    if resp.status_code == 403:
        content_type = resp.headers.get("Content-Type", "")
        if "json" in content_type:
            mensagem = _envelope(resp).get("userMessage")
            if mensagem:
                raise BuscaRecusadaError(
                    str(mensagem), tribunal="Falcao", etapa="pesquisa", pagina=pagina, url=resp.url,
                )
            return
        if resp.headers.get("Server", "").lower() == "cloudfront":
            raise BotChallengeBlockedError("Falcao", resp.url, bot_manager="CloudFront")
        return
    if resp.status_code == 429:
        try:
            espera = int(resp.headers.get("x-rate-limit-retry-after-seconds", ""))
        except ValueError:
            return
        if espera > _ESPERA_MAXIMA_RETRY:
            horas, resto = divmod(espera, 3600)
            raise requests.HTTPError(
                "O Falcao bloqueou este IP por excesso de requisições (HTTP 429). "
                f"Liberação em {horas}h{resto // 60:02d}min "
                f"(x-rate-limit-retry-after-seconds={espera}). Aguarde a liberação "
                "antes de tentar outra busca; aumentar sleep_time não remove o bloqueio ativo.",
                response=resp,
            )
        resp.headers.setdefault("Retry-After", str(max(0, espera)))


# O fim do aviso da divisão por data, antes da dica de ``retomada`` comum: a coleta faz muitas requisições,
# e o 429 bloqueia o IP por horas (#350).
NOTA_DO_BLOQUEIO = " O backend bloqueia o IP por horas depois de muitas requisições (HTTP 429)."


def _envelope(resp: requests.Response) -> dict:
    """O envelope de erro do backend (``userMessage``, ``developerMessage``); ``{}`` se o corpo não é um objeto JSON."""
    corpo = corpo_json(resp)
    return corpo if isinstance(corpo, dict) else {}


def _verificar_400(resp: requests.Response, pagina: int | None) -> None:
    """Levanta o 400 JSON do backend com as mensagens dele; o 400 sem JSON segue para ``raise_for_status``."""
    if resp.status_code != 400:
        return
    envelope = _envelope(resp)
    if envelope.get("developerMessage") == FALHA_PASSAGEIRA:
        raise FalhaPassageiraDoBackendError(
            f"O backend do Falcao falhou ao executar a busca (HTTP 400, {FALHA_PASSAGEIRA!r}) em {resp.url}. "
            "A falha é do backend, não dos filtros, e some ao repetir o pedido.",
            response=resp,
        )
    mensagem = envelope.get("userMessage")
    if mensagem:
        raise BuscaRecusadaPeloBackendError(str(mensagem), response=resp, pagina=pagina)


def _csv_ordenado(valor: str) -> str:
    """Os valores do CSV em ordem: a mesma lista em outra ordem é a mesma busca."""
    return ",".join(sorted(valor.split(",")))


def identidade_da_busca(params: dict[str, Any]) -> dict[str, Any]:
    """Parametros que definem a busca de um checkpoint, sem pagina nem sessao.

    Os filtros multivalorados entram com os valores ordenados: a mesma lista
    em outra ordem e a mesma busca, como no checkpoint do STF. A requisicao
    segue com a ordem que o usuario passou.
    """
    identidade = {k: v for k, v in params.items() if k not in ("sessionId", "page")}
    for chave in _FILTROS_CSV.values():
        if chave in identidade:
            identidade[chave] = _csv_ordenado(identidade[chave])
    return identidade


def filtros_ordenados(inp: InputListarDecisoesFalcao) -> dict[str, str | None]:
    """Os filtros multivalorados como a pasta de ``retomada`` os identifica: CSV com os valores ordenados.

    A mesma lista em outra ordem, ou o valor único em texto e em lista, é a
    mesma busca, como em :func:`identidade_da_busca`; a requisição segue a
    ordem passada. Vai como ``identidade=`` de
    :func:`~juscraper.utils.pagination.baixar_com_retomada`, no lugar dos
    campos do schema de mesmo nome.
    """
    return {
        nome: None if valor is None or valor == [] else _csv_ordenado(_as_csv(valor))
        for nome in _FILTROS_CSV
        for valor in [getattr(inp, nome)]
    }


def janela_da_busca(inp: InputListarDecisoesFalcao, inicio: str | None, fim: str | None) -> InputListarDecisoesFalcao:
    """A busca restrita à janela de data de juntada."""
    return inp.model_copy(update={"data_juntada_inicio": inicio, "data_juntada_fim": fim})


def gravar_json(arquivo: Path, conteudo: dict) -> None:
    """Grava a página JSON por troca atômica: arquivo truncado não passa por página concluída."""
    gravar_arquivo(json.dumps(conteudo, ensure_ascii=False).encode("utf-8"), arquivo)


def apagar_paginas(diretorio: Path, colecao: str) -> None:
    """Apaga as páginas JSON da coleção gravadas na raiz de ``diretorio``."""
    for arquivo in diretorio.glob(f"{colecao}_*.json"):
        arquivo.unlink()


def _as_csv(valor: str | list[str]) -> str:
    """Serializa um filtro (str ou list[str]) para o CSV que o backend espera."""
    if isinstance(valor, (list, tuple)):
        return ",".join(str(v) for v in valor)
    return str(valor)


def build_pesquisa_params(inp: InputListarDecisoesFalcao, *, session_id: str, pagina: int) -> dict[str, Any]:
    """Monta a querystring aceita pelo endpoint ``/no-auth/pesquisa``.

    Args:
        inp: Filtros validados da busca. ``pesquisa`` vai em ``texto``,
            ``colecao`` em ``colecao`` e ``tamanho_pagina`` em ``size``. Os
            filtros multivalorados (``tribunais``, ``relator``,
            ``orgao_julgador``, ``classe``, ``fase_processual``,
            ``prioridade``), texto ou lista, vao serializados como CSV no nome
            do backend (:data:`_FILTROS_CSV`); ``classe`` vai para
            ``classeProcesso``, que so aceita a sigla (``ROT``, ``ATOrd``), e o
            nome por extenso devolve zero resultados sem erro. ``tem_ementa``
            vai em ``temEmenta``, ``somente_ementa`` em
            ``pesquisaSomenteNasEmentas`` e ``ordenacao`` em ``ordenacao``.
            ``data_juntada_inicio``/``_fim`` (ISO ``AAAA-MM-DD``) vao em
            ``dataInicio``/``dataFim``; o backend rejeita ``dataFim`` sozinho,
            e sem ``data_juntada_inicio`` ``dataInicio`` vai com
            :data:`DATA_INICIO_PISO`. Filtro ``None`` omite o parametro.
        session_id: Id de sessao (:func:`gerar_session_id`).
        pagina: Numero da pagina **1-based** da API publica do juscraper —
            convertido aqui para o ``page`` 0-based do backend.
    """
    params: dict[str, Any] = {
        "texto": inp.pesquisa,
        "colecao": inp.colecao,
        "sessionId": session_id,
        "page": max(0, pagina - 1),
        "size": inp.tamanho_pagina,
    }

    for nome, chave in _FILTROS_CSV.items():
        valor = getattr(inp, nome)
        if valor is not None and valor != []:
            params[chave] = _as_csv(valor)

    if inp.tem_ementa is not None:
        params["temEmenta"] = str(inp.tem_ementa).lower()
    if inp.somente_ementa is not None:
        params["pesquisaSomenteNasEmentas"] = str(inp.somente_ementa).lower()
    if inp.ordenacao is not None:
        params["ordenacao"] = inp.ordenacao
    if inp.data_juntada_fim is not None:
        params["dataInicio"] = DATA_INICIO_PISO if inp.data_juntada_inicio is None else inp.data_juntada_inicio
        params["dataFim"] = inp.data_juntada_fim
    elif inp.data_juntada_inicio is not None:
        params["dataInicio"] = inp.data_juntada_inicio

    return params
