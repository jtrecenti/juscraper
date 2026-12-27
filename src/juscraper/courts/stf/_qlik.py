"""O painel "Dados abertos" do Corte Aberta (Qlik Sense): as tabelas que ele oferece e a exportação de uma delas.

A página não tem link fixo para os CSV. O botão "csv" pede ao servidor do Qlik,
por WebSocket, que exporte a tabela, e baixa o arquivo temporário que ele cria.
Aqui vai o mesmo pedido, sem o navegador.
"""
from __future__ import annotations

import itertools
import json
import re
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import requests
from requests.utils import DEFAULT_CA_BUNDLE_PATH
from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync.client import ClientConnection, connect
from websockets.typing import Origin

from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError

HOST = "transparencia.stf.jus.br"
PAINEL_URL = f"https://{HOST}/extensions/dados_abertos/dados_abertos.html"
CATALOGO_URL = f"https://{HOST}/extensions/dados_abertos/qliksense.js"
"""O script da página, com o endereço de cada tabela; pedi-lo também abre a sessão do Qlik."""

_PRAZO_DA_CONEXAO = 30
# O servidor monta o CSV inteiro antes de responder; 14 MB levaram 3 s, e há tabela muito maior.
_PRAZO_DA_RESPOSTA = 600

_APP = re.compile(r"\bidApp(\w*?)Prod:\s*'([\w-]+)'")
_OBJETOS = re.compile(r"\bobjetosExport(\w+):\s*\{([^}]*)\}")
_OBJETO = re.compile(r"(\w+):\s*'([\w-]+)'")

Tipo = Literal["texto", "numero", "data"]
# O que o Qlik diz do formato da coluna; o que falta aqui (``U``, desconhecido) é texto.
_TIPOS: dict[str, Tipo] = {"D": "data", "TS": "data", "I": "numero", "R": "numero", "F": "numero", "M": "numero"}


@dataclass(frozen=True)
class TabelaDoPainel:
    """O endereço de uma tabela no Qlik."""

    nome: str
    app: str
    objeto: str


@dataclass(frozen=True)
class Descricao:
    """O que o Qlik diz da tabela, sem exportá-la.

    Attributes:
        versao: Quando o STF recarregou os dados do painel, em ISO.
        linhas: Quantas linhas a tabela tem.
        tipos: O tipo de cada coluna, pelo título.
    """

    versao: str
    linhas: int
    tipos: dict[str, Tipo]


def _nome(grupo: str, chave: str) -> str:
    """``("ControleConcentrado", "legitimados")`` em ``"controle_concentrado_legitimados"``."""
    grupo = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", grupo).lower()
    return chave if chave.startswith(f"{grupo}_") else f"{grupo}_{chave}"


def ler_catalogo(resposta: requests.Response) -> list[TabelaDoPainel]:
    """As tabelas do script do painel; a tabela nova de cada ano aparece aqui sem mudar o raspador.

    Raises:
        PaginaInesperadaError: O script não traz nenhuma tabela.
    """
    # O app do acervo é o do próprio painel, e o nome dele não diz o grupo.
    apps = {grupo or "Acervo": app for grupo, app in _APP.findall(resposta.text)}
    tabelas = [
        TabelaDoPainel(_nome(grupo, chave), apps[grupo], objeto)
        for grupo, objetos in _OBJETOS.findall(resposta.text) if grupo in apps
        for chave, objeto in _OBJETO.findall(objetos)
    ]
    if not tabelas:
        raise _inesperado("o painel de dados abertos veio sem a lista de tabelas", resposta.url)
    return tabelas


def levantar_recusa(status: int, url: str) -> None:
    """Levanta no 403, sem nova tentativa: o portal passa a recusar o IP que faz muitos pedidos."""
    if status == requests.codes.forbidden:
        raise BotChallengeBlockedError("STF", url, bot_manager="WAF")


class ConexaoDoQlik:
    """Uma tabela aberta no servidor do Qlik; ver :func:`abrir_tabela`."""

    def __init__(self, conexao: ClientConnection, tabela: TabelaDoPainel) -> None:
        """Abre o app e a tabela na ``conexao``."""
        self._conexao = conexao
        self._tabela = tabela
        self._ids = itertools.count(1)
        self._app = self._chamar(-1, "OpenDoc", tabela.app)["qReturn"]["qHandle"]
        self._objeto = self._chamar(self._app, "GetObject", tabela.objeto)["qReturn"]["qHandle"]

    def descrever(self) -> Descricao:
        """A versão, o número de linhas e os tipos das colunas."""
        cubo = self._chamar(self._objeto, "GetLayout")["qLayout"]["qHyperCube"]
        versao = self._chamar(self._app, "GetAppLayout")["qLayout"]["qLastReloadTime"]
        colunas = [*cubo["qDimensionInfo"], *cubo["qMeasureInfo"]]
        tipos = {coluna["qFallbackTitle"]: _TIPOS.get(coluna["qNumFormat"].get("qType"), "texto") for coluna in colunas}
        return Descricao(versao=versao, linhas=cubo["qSize"]["qcy"], tipos=tipos)

    def exportar(self) -> str:
        """Pede o CSV da tabela inteira; devolve o endereço do arquivo temporário."""
        caminho = self._chamar(self._objeto, "ExportData", "CSV_C", "/qHyperCubeDef", self._tabela.nome, "A")["qUrl"]
        if not caminho.startswith("/tempcontent/"):
            raise _inesperado(f"a exportação de {self._tabela.nome} deu um endereço desconhecido: {caminho}")
        return f"https://{HOST}{caminho}"

    def _chamar(self, alvo: int, metodo: str, *params: str) -> dict[str, Any]:
        """O ``result`` da chamada; os avisos que o servidor manda no meio são ignorados."""
        id_ = next(self._ids)
        pedido = {"jsonrpc": "2.0", "id": id_, "handle": alvo, "method": metodo, "params": params}
        self._conexao.send(json.dumps(pedido))
        while (resposta := json.loads(self._conexao.recv(timeout=_PRAZO_DA_RESPOSTA))).get("id") != id_:
            pass
        if erro := resposta.get("error"):
            raise _inesperado(f"o Qlik recusou {metodo} em {self._tabela.nome}: {erro.get('message')}")
        resultado: dict[str, Any] = resposta["result"]
        return resultado


@contextmanager
def abrir_tabela(tabela: TabelaDoPainel, sessao: requests.Session) -> Iterator[ConexaoDoQlik]:
    """Abre a ``tabela`` com o cookie que :data:`CATALOGO_URL` deixou na ``sessao``.

    Raises:
        BotChallengeBlockedError: O portal recusou a conexão (403).
        requests.ConnectionError: A conexão não abriu, caiu ou passou do prazo.
        PaginaInesperadaError: O Qlik recusou o pedido ou respondeu fora do formato.
    """
    url = f"wss://{HOST}/app/{tabela.app}"
    cookies = requests.cookies.get_cookie_header(sessao.cookies, requests.Request("GET", PAINEL_URL).prepare())
    try:
        with connect(
            url,
            origin=Origin(f"https://{HOST}"),
            additional_headers={"Cookie": cookies or ""},
            user_agent_header=str(sessao.headers["User-Agent"]),
            ssl=ssl.create_default_context(cafile=_certificados(sessao)),
            open_timeout=_PRAZO_DA_CONEXAO,
            # A exportação de tabela grande deixa a conexão muda por mais tempo do que o ping espera.
            ping_interval=None,
            max_size=None,
        ) as conexao:
            yield ConexaoDoQlik(conexao, tabela)
    except InvalidStatus as exc:
        resposta = exc.response  # a do websockets, e não a do requests
        levantar_recusa(resposta.status_code, url)
        raise requests.ConnectionError(f"STF: {url} recusou a conexão: {exc}") from exc
    except (WebSocketException, OSError) as exc:
        raise requests.ConnectionError(f"STF: a conexão com {url} não se completou: {exc}") from exc
    except (AttributeError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise _inesperado(f"o Qlik respondeu fora do formato ({type(exc).__name__}: {exc})", url) from exc


def _certificados(sessao: requests.Session) -> str:
    """Os da ``sessao`` (o ``REQUESTS_CA_BUNDLE``) ou os do requests: o Python do macOS vem sem os do sistema."""
    verificar = sessao.merge_environment_settings(PAINEL_URL, {}, None, None, None)["verify"]
    return verificar if isinstance(verificar, str) and Path(verificar).is_file() else DEFAULT_CA_BUNDLE_PATH


def _inesperado(problema: str, url: str = PAINEL_URL) -> PaginaInesperadaError:
    return PaginaInesperadaError(f"STF: {problema}.", tribunal="STF", etapa="dados abertos", url=url)
