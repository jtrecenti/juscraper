"""Portal de dados abertos falso, com os samples da Segunda Seção: o catálogo e os arquivos que ele lista."""
from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Any

import requests
import responses

import juscraper as jus
from juscraper.courts.stj.catalogo import CATALOGO_URL
from juscraper.courts.stj.inteiro_teor import INTEIRO_TEOR_URL
from tests._helpers import load_sample, load_sample_bytes

HISTORICO, REPETIDO, MES, SEM_LANCAMENTOS, NOVOS = (
    "20220508.zip", "20220531.json", "20221130.json", "20240229.json", "20261130.json",
)
_SAMPLES = {
    REPETIDO: "mes_repetido.json", MES: "mes.json", SEM_LANCAMENTOS: "sem_lancamentos.json",
    NOVOS: "mes_com_campos_novos.json",
}


def zipado(conteudo: bytes, nome: str = "20051231.json") -> bytes:
    """O ``.zip`` do histórico com um JSON dentro."""
    destino = io.BytesIO()
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as pacote:
        pacote.writestr(zipfile.ZipInfo(nome), conteudo)
    return destino.getvalue()


def espelhos(sample: str) -> list[dict[str, Any]]:
    """Os espelhos de um sample."""
    lidos: list[dict[str, Any]] = json.loads(load_sample("stj", f"listar_decisoes/{sample}"))
    return lidos


class Portal:
    """O portal com os arquivos de um órgão, que o teste acrescenta, altera ou derruba no meio.

    Attributes:
        recursos: Os recursos do catálogo, por nome do arquivo na URL.
        conteudo: O corpo servido de cada arquivo, por nome.
        no_lugar: O corpo que sai no lugar do arquivo, por nome, sem mudar o tamanho que o catálogo informa.
        cortes: Quantos bytes as próximas respostas de cada arquivo entregam antes de a conexão cair.
        catalogos: O conjunto de cada pedido do catálogo.
        pedidos: Os arquivos pedidos, com o ``Range`` de cada pedido.
        aceita_range: Se o portal continua o download do meio.
    """

    def __init__(self) -> None:
        self.catalogo: dict[str, Any] = json.loads(load_sample("stj", "listar_decisoes/catalogo.json"))
        lista = self.catalogo["result"]["resources"]
        self.recursos: dict[str, dict[str, Any]] = {r["url"].rsplit("/", 1)[1]: r for r in lista}
        self.conteudo: dict[str, bytes] = {
            HISTORICO: zipado(load_sample_bytes("stj", "listar_decisoes/historico.json")),
            **{nome: load_sample_bytes("stj", f"listar_decisoes/{sample}") for nome, sample in _SAMPLES.items()},
        }
        self.no_lugar: dict[str, bytes] = {}
        self.cortes: dict[str, list[int]] = {}
        self.pedidos: list[tuple[str, str | None]] = []
        self.catalogos: list[str] = []
        self.aceita_range = True

    def registrar(self) -> Portal:
        """Registra as rotas no ``responses`` ativo."""
        responses.add_callback(responses.GET, CATALOGO_URL, self._responder_catalogo)
        responses.add_callback(responses.GET, re.compile(r".*/resource/.*/download/.*"), self._responder_arquivo)
        return self

    def alterar(self, nome: str, conteudo: bytes, versao: str) -> None:
        """Publica outra versão do arquivo."""
        self.conteudo[nome] = conteudo
        self.recursos[nome]["last_modified"] = versao

    def _responder_catalogo(self, pedido: requests.PreparedRequest) -> tuple[int, dict[str, str], str]:
        self.catalogos.append(pedido.params["id"])  # type: ignore[attr-defined]  # do responses
        for nome, corpo in self.conteudo.items():
            if nome in self.recursos:
                self.recursos[nome]["size"] = len(corpo)
        self.catalogo["result"]["resources"] = list(self.recursos.values())
        return 200, {"Content-Type": "application/json"}, json.dumps(self.catalogo)

    def _responder_arquivo(self, pedido: requests.PreparedRequest) -> tuple[int, dict[str, str], Any]:
        nome = str(pedido.url).rsplit("/", 1)[1]
        faixa = pedido.headers.get("Range")
        self.pedidos.append((nome, faixa))
        inicio = int(re.findall(r"\d+", faixa)[0]) if faixa and self.aceita_range else 0
        corpo = self.no_lugar.get(nome, self.conteudo[nome])[inicio:]
        cortes = self.cortes.get(nome)
        saida = _CorpoQueCai(corpo[: cortes.pop(0)]) if cortes else corpo
        return 206 if inicio else 200, {}, saida


class _CorpoQueCai(io.BufferedReader):
    """O corpo cuja conexão cai depois do último byte; ``BufferedReader`` é o corpo que o ``responses`` não copia."""

    def __init__(self, corpo: bytes) -> None:
        super().__init__(io.BytesIO(corpo))

    def read(self, tamanho: int | None = -1, /) -> bytes:
        if lido := super().read(tamanho):
            return lido
        raise ConnectionResetError("conexão derrubada no meio do arquivo")


def raspador(pasta: object, **kwargs: Any) -> Any:
    """Raspador novo, sem pausa, com o cache em ``pasta``."""
    return jus.scraper("stj", cache_path=pasta, sleep_time=0, **kwargs)


def registrar_pdf(**kwargs: Any) -> None:
    """A rota do inteiro teor com o PDF do sample."""
    kwargs.setdefault("body", load_sample_bytes("stj", "inteiro_teor/acordao.pdf"))
    responses.add(responses.GET, INTEIRO_TEOR_URL, **kwargs)
