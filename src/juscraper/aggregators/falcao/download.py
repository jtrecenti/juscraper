"""Download do Falcao: a querystring do ``/no-auth/pesquisa`` e as respostas que o backend recusa.

O endpoint é um GET paginado (``page`` 0-based, ``size``) que devolve ``documentos`` e ``quantidadeTotal``
(que para em 10000). O backend exige ``sessionId`` e, no WAF, ``Origin``/``Referer`` do site (403 sem
eles), bloqueia o IP por horas com 429 e devolve ao acaso um 400 que some ao repetir o pedido.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from juscraper.common.sob_demanda import pd, requests

from ...common.opcoes import Opcao, Opcoes
from ...core.corpo_json import corpo_json_objeto
from ...core.download import gravar_arquivo
from ...core.exceptions import BotChallengeBlockedError, BuscaRecusadaError, PaginaInesperadaError
from ...utils.catalogo import opcoes_do_portal
from .schemas import DATA_INICIO_PISO, em_csv

if TYPE_CHECKING:
    from .schemas import InputContarPorTribunalFalcao, InputListarDecisoesFalcao

logger = logging.getLogger(__name__)

BASE_URL = "https://jurisprudencia.jt.jus.br/jurisprudencia-nacional-backend/api"
SEARCH_URL = f"{BASE_URL}/no-auth/pesquisa"
#: As listas de opções que o site mostra ao lado da busca, com as contagens de cada nome.
FILTROS_URL = f"{SEARCH_URL}/filtros"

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

    É :class:`~juscraper.core.exceptions.BuscaRecusadaError` e ``requests.HTTPError`` (motivo de falha
    ``http_400``). A mensagem traz só a ``userMessage``; o ``developerMessage`` fica em ``.response``.
    """

    def __init__(self, mensagem_do_portal: str, *, response: requests.Response, pagina: int | None = None) -> None:
        """Guarda a ``userMessage`` do backend, a resposta HTTP 400 e a página, quando conhecida."""
        super().__init__(mensagem_do_portal, tribunal="Falcao", etapa="pesquisa", pagina=pagina, url=response.url)
        # O ``__init__`` do ``requests.HTTPError`` não roda no MRO: os atributos dele vêm daqui.
        self.response = response
        self.request = response.request


class FalhaPassageiraDoBackendError(requests.HTTPError):
    """HTTP 400 com ``developerMessage`` :data:`FALHA_PASSAGEIRA`: falha do backend, não da busca.

    O cliente repete o pedido; a exceção só chega a quem chama quando a falha persiste em todas as tentativas.
    """


def verificar_resposta(resp: requests.Response, *, pagina: int | None = None) -> None:
    """Callback ``on_response``: converte em erro, sem retry, as recusas que repetir não resolve.

    O 403 do CloudFront vira :class:`BotChallengeBlockedError`; o 403 JSON com ``userMessage``,
    :class:`~juscraper.core.exceptions.BuscaRecusadaError`; o 429 com espera acima de
    ``_ESPERA_MAXIMA_RETRY``, ``requests.HTTPError`` com o tempo até a liberação; o 400 JSON, o erro
    de ``_verificar_400``. O 429 de espera curta ganha ``Retry-After``, que o retry do core lê.
    """
    _verificar_400(resp, pagina)
    if resp.status_code == 403:
        content_type = resp.headers.get("Content-Type", "")
        if "json" in content_type:
            mensagem = corpo_json_objeto(resp).get("userMessage")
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


def _verificar_400(resp: requests.Response, pagina: int | None) -> None:
    """Levanta o 400 JSON do backend com as mensagens dele; o 400 sem JSON segue para ``raise_for_status``."""
    if resp.status_code != 400:
        return
    envelope = corpo_json_objeto(resp)  # ``userMessage`` e ``developerMessage`` do backend
    if envelope.get("developerMessage") == FALHA_PASSAGEIRA:
        raise FalhaPassageiraDoBackendError(
            f"O backend do Falcao falhou ao executar a busca (HTTP 400, {FALHA_PASSAGEIRA!r}) em {resp.url}. "
            "A falha é do backend, não dos filtros, e some ao repetir o pedido.",
            response=resp,
        )
    mensagem = envelope.get("userMessage")
    if mensagem:
        raise BuscaRecusadaPeloBackendError(str(mensagem), response=resp, pagina=pagina)


#: Filtro conferido -> o nome da lista dele em :data:`FILTROS_URL`.
LISTAS: dict[str, str] = {
    "relator": "nome_relator",
    "orgao_julgador": "orgao_julgador",
    "classe": "ds_classe_judicial_sigla",
    "prioridade": "prioridade",
}
# A lista de prioridades para em 30 nomes, e as contagens não mostram o corte, porque um documento tem várias. Em
# 26/12/2026, a de ``acordaos`` não trazia "Puérpera", que tinha 2 acórdãos.
_MAXIMO_DE_PRIORIDADES = 30


def params_das_listas(colecao: str, *, session_id: str) -> dict[str, str]:
    """A querystring de :data:`FILTROS_URL`: sem termo, as listas são as da coleção inteira."""
    return {"texto": "", "colecao": colecao, "sessionId": session_id}


def params_da_contagem(inp: InputContarPorTribunalFalcao, *, session_id: str) -> dict[str, str]:
    """A querystring de :data:`FILTROS_URL` com o termo e o período da contagem por tribunal."""
    params = {**params_das_listas(inp.colecao, session_id=session_id), "texto": inp.pesquisa}
    return params | _periodo(inp.data_juntada_inicio, inp.data_juntada_fim)


def _periodo(inicio: str | None, fim: str | None) -> dict[str, str]:
    """``dataInicio`` e ``dataFim``; só com o fim, que o backend recusa sozinho, o início é o piso."""
    if fim is not None and inicio is None:
        inicio = DATA_INICIO_PISO
    return {chave: valor for chave, valor in (("dataInicio", inicio), ("dataFim", fim)) if valor is not None}


def _contagem_dos_itens(itens: Iterable[Mapping[str, Any]]) -> int:
    return sum(item["quantidade"] for item in itens)


def _com_o_apelido_sem_o_zero(orgaos: Opcoes[str]) -> Opcoes[str]:
    """Os órgãos, com os nomes sem o zero à esquerda como apelidos do que o tem.

    O TRT3 numera as nove primeiras turmas com zero (``"05ª Turma"``), e os outros tribunais, sem ele:
    ``"5ª Turma"`` passa a levar as duas grafias, e ``"05ª Turma"``, só a do TRT3.
    O apelido vai em cada caixa que a lista traz: o TRT18 escreve ``"1ª TURMA"``, que também leva a ``"01ª Turma"``.
    """
    grafias: dict[str, list[str]] = {}
    for orgao in orgaos.opcoes:
        grafias.setdefault(orgaos.chave(orgao.nome), []).append(orgao.nome)

    def _com_apelidos(orgao: Opcao[str]) -> Opcao[str]:
        if not orgao.nome.startswith("0"):
            return orgao
        sem_o_zero = orgao.nome.lstrip("0")
        return replace(orgao, apelidos=(sem_o_zero, *grafias.get(orgaos.chave(sem_o_zero), [])))

    return replace(orgaos, opcoes=[_com_apelidos(orgao) for orgao in orgaos.opcoes])


def _listas_da_resposta(dados: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    return {lista["nomeDoFiltro"]: lista["valoresFiltro"] or [] for lista in dados.get("filtrosDisponiveis") or []}


def _total_da_colecao(listas: Mapping[str, list[dict[str, Any]]], colecao: str) -> int:
    return _contagem_dos_itens(item for item in listas.get("colecao", []) if item["valor"] == colecao)


def ler_contagem(dados: Mapping[str, Any], colecao: str) -> pd.DataFrame:
    """A tabela ``tribunal`` e ``n`` da resposta de :data:`FILTROS_URL`, com o zero de quem não tem documento.

    Raises:
        PaginaInesperadaError: A resposta não traz a lista de tribunais, ou as contagens deles não somam o total
            da coleção na mesma resposta. As 9 de 28/12/2026, de três coleções e quatro meses, somavam.
    """
    listas = _listas_da_resposta(dados)
    linhas = [{"tribunal": item["valor"], "n": item["quantidade"]} for item in listas.get("tribunal", [])]
    if not linhas:
        raise PaginaInesperadaError(
            "Falcao: a resposta veio sem a lista de tribunais. O site pode ter mudado.",
            tribunal="Falcao", etapa="contagem", url=FILTROS_URL,
        )
    soma, total = sum(linha["n"] for linha in linhas), _total_da_colecao(listas, colecao)
    if soma != total:
        raise PaginaInesperadaError(
            f"Falcao: os tribunais somam {soma} documentos, e a coleção {colecao} tem {total} na mesma resposta. "
            "A contagem por tribunal não é confiável; o site pode ter mudado.",
            tribunal="Falcao", etapa="contagem", url=FILTROS_URL,
        )
    return pd.DataFrame(linhas, columns=["tribunal", "n"])


def ler_listas(dados: Mapping[str, Any], colecao: str) -> dict[str, Opcoes[str]]:
    """As listas de opções de :data:`LISTAS` na resposta de :data:`FILTROS_URL`.

    A lista é completa quando as contagens dela somam os documentos da coleção. Medido em 26/12/2026: a de classes
    e a de órgãos são, em ``acordaos`` e ``recursorevista``; a de relatores para nos que têm mais documentos em
    todas as coleções; e, em ``decisoesmonocraticas``, nenhuma traz os nomes do TST.
    """
    listas = _listas_da_resposta(dados)
    total = _total_da_colecao(listas, colecao)
    dica_da_classe = "A classe vai pela sigla, a da coluna ``classe_sigla``."

    def _opcoes(filtro: str) -> Opcoes[str]:
        itens = listas.get(LISTAS[filtro], [])
        cortada = filtro == "prioridade" and len(itens) >= _MAXIMO_DE_PRIORIDADES
        opcoes = opcoes_do_portal(
            [str(item["valor"]) for item in itens],
            rotulo="Falcao",
            filtro=filtro,
            onde=f"na lista do site para {colecao}",
            completa=0 < total <= _contagem_dos_itens(itens) and not cortada,
        )
        if filtro == "orgao_julgador":
            return _com_o_apelido_sem_o_zero(opcoes)
        return replace(opcoes, dica=f"{opcoes.dica} {dica_da_classe}") if filtro == "classe" else opcoes

    return {filtro: _opcoes(filtro) for filtro in LISTAS}


def _csv_ordenado(valor: str) -> str:
    """Os valores do CSV em ordem: a mesma lista em outra ordem é a mesma busca."""
    return ",".join(sorted(valor.split(",")))


def filtros_ordenados(inp: InputListarDecisoesFalcao) -> dict[str, str | None]:
    """Os filtros multivalorados como a pasta de ``retomada`` os identifica: CSV com os valores ordenados.

    A mesma lista em outra ordem é a mesma busca; a requisição segue a ordem passada.
    """
    return {
        nome: None if valor is None else _csv_ordenado(em_csv(valor))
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


def build_pesquisa_params(
    inp: InputListarDecisoesFalcao, *, session_id: str, pagina: int, nomes: Mapping[str, list[str]] | None = None
) -> dict[str, Any]:
    """Monta a querystring do ``/no-auth/pesquisa``, com ``pagina`` (1-based) no ``page`` 0-based do backend.

    Filtro ``None`` não vai; os multivalorados vão em CSV, com o nome do backend (``_FILTROS_CSV``). ``nomes`` traz
    os de :data:`LISTAS` como o site os escreve; sem ele, vão os de ``inp``.
    """
    params: dict[str, Any] = {
        "texto": inp.pesquisa,
        "colecao": inp.colecao,
        "sessionId": session_id,
        "page": max(0, pagina - 1),
        "size": inp.tamanho_pagina,
    }

    for nome, chave in _FILTROS_CSV.items():
        valor = (nomes or {}).get(nome, getattr(inp, nome))
        if valor is not None:
            params[chave] = em_csv(valor)

    # ``temEmenta`` é a faceta ``possui_ementa``, de valores ``S``/``N``; com
    # ``true``, o backend devolvia 0 documentos. A busca só nas ementas manda
    # também ``temEmenta=S``, como o site; sem ele, 0 (17/12/2026).
    tem_ementa = True if inp.somente_ementa else inp.tem_ementa
    if tem_ementa is not None:
        params["temEmenta"] = "S" if tem_ementa else "N"
    if inp.somente_ementa is not None:
        params["pesquisaSomenteNasEmentas"] = str(inp.somente_ementa).lower()
    if inp.ordenacao is not None:
        params["ordenacao"] = inp.ordenacao
    return params | _periodo(inp.data_juntada_inicio, inp.data_juntada_fim)
