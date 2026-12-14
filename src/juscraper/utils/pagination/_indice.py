"""O ``indice.jsonl`` da pasta de ``retomada=``: as unidades concluídas, as janelas e a conferência dos arquivos.

Cada linha de unidade grava o arquivo da tabela com o tamanho e o sha256 do
conteúdo, tirados dos bytes que vão para o disco, sem reler o arquivo
(:func:`conferencia_do_arquivo`). Ao abrir a pasta, :meth:`Indice.danificados`
confere os dois nos arquivos das unidades que valem: o arquivo
truncado, trocado ou corrompido no disco recusa a pasta antes de qualquer
requisição, e não só na leitura final. A unidade que dá várias tabelas (o
``cpopg`` do TJSP) grava em ``tabelas`` o arquivo, o tamanho e o sha256 de
cada uma; a primeira é a principal.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...core.failures import descrever_erro
from ._tabelas import EXTENSAO
from .chaves import chave_canonica

INDICE = "indice.jsonl"


@dataclass(frozen=True)
class ArquivoGravado:
    """Um arquivo de tabela de uma unidade, com o tamanho e o sha256 gravados na linha dela."""

    arquivo: str
    tamanho: int | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class PaginaGravada:
    """Uma unidade concluída: quantos itens, as chaves (canônicas) e o arquivo da tabela.

    Conforme a unidade, também o motivo da falha do item ou o cursor da
    página seguinte; ``tamanho`` e ``sha256`` são os do arquivo gravado. Na
    unidade que dá várias tabelas, ``tabelas`` traz o arquivo de cada uma, por
    nome, na ordem em que foram dadas.
    """

    n_itens: int | None
    chaves: tuple[Hashable, ...]
    arquivo: str
    motivo: str | None = None
    cursor: object = None
    tamanho: int | None = None
    sha256: str | None = None
    tabelas: tuple[tuple[str, ArquivoGravado], ...] = ()

    @classmethod
    def do_registro(cls, registro: dict[str, Any]) -> PaginaGravada:
        """A unidade de uma linha do ``indice.jsonl``, com a chave longa da pasta antiga como o resumo dela."""
        return cls(
            registro["itens"], tuple(chave_canonica(chave) for chave in registro["chaves"]), registro["arquivo"],
            registro.get("motivo"), registro.get("cursor"), registro.get("tamanho"), registro.get("sha256"),
            tuple((nome, ArquivoGravado(**arquivo)) for nome, arquivo in registro.get("tabelas", {}).items()),
        )

    def arquivos(self) -> list[ArquivoGravado]:
        """Os arquivos da unidade: o da tabela, ou o de cada tabela."""
        if self.tabelas:
            return [arquivo for _, arquivo in self.tabelas]
        return [ArquivoGravado(self.arquivo, self.tamanho, self.sha256)]

    def arquivo_de(self, tabela: str | None) -> str | None:
        """O arquivo da ``tabela`` da unidade, ou ``None`` se ela não a tem; a ``tabela`` ``None`` é a principal."""
        if not self.tabelas:
            return self.arquivo if tabela is None else None
        if tabela is None:
            return self.tabelas[0][1].arquivo
        return next((arquivo.arquivo for nome, arquivo in self.tabelas if nome == tabela), None)


def conferencia_do_arquivo(conteudo: bytes) -> dict[str, Any]:
    """O tamanho e o sha256 dos bytes que vão para o arquivo da unidade, para a linha dela no índice."""
    return {"tamanho": len(conteudo), "sha256": hashlib.sha256(conteudo).hexdigest()}


class Indice:
    """O ``indice.jsonl`` de uma pasta: as unidades concluídas, os totais das janelas visitadas e as listas delas."""

    def __init__(self, pasta: Path) -> None:
        # parte -> unidade -> gravada: cada parte se lê sem varrer as unidades das outras. A parte raiz é "".
        self.paginas: dict[str, dict[int, PaginaGravada]] = {}
        self.janelas: dict[str, int] = {}
        self.listas: dict[str, list[str | None]] = {}
        # A ordem em que cada parte (janela, lista ou a raiz) aparece: a ordem da coleta.
        self.partes: dict[str, int] = {}
        # A última linha foi cortada por uma queda: a próxima gravação começa com uma quebra, para não colar nela.
        # Ler o índice não grava nada: a pasta pode ser recusada logo depois.
        self.linha_cortada = False
        arquivo = pasta / INDICE
        if not arquivo.exists():
            return
        texto = arquivo.read_text(encoding="utf-8")
        self.linha_cortada = bool(texto) and not texto.endswith("\n")
        # Uma listagem só, e não um ``exists()`` por linha: em pasta sincronizada, cada consulta custa caro.
        gravados = {
            arquivo.relative_to(pasta).as_posix()
            for sub in ("paginas", "partes")
            for arquivo in (pasta / sub).rglob(f"*{EXTENSAO}")
        }
        for linha in texto.splitlines():
            try:
                registro = json.loads(linha)
            except ValueError:
                continue  # a linha cortada por uma queda no meio da gravação: a unidade é pedida de novo
            if "arquivo" in registro and not gravados.issuperset(
                gravado.arquivo for gravado in PaginaGravada.do_registro(registro).arquivos()
            ):
                continue
            self.aplicar(registro)

    def aplicar(self, registro: dict[str, Any]) -> None:
        """Põe no índice em memória uma linha do ``indice.jsonl``, lida da pasta ou acabada de gravar.

        O total e as listas de uma janela, e a unidade gravada de novo (o item
        que falhou e foi pedido outra vez), valem pelo último registro. O
        registro ``descartar`` tira da parte as unidades gravadas antes dele
        (:meth:`~juscraper.utils.pagination.Retomada.descartar`), ou só a
        ``pagina`` dele, quando a traz.
        """
        parte = registro["janela"] or ""
        if "total" in registro:
            if registro["total"] is None:  # o total esquecido: a parte é contada de novo
                self.janelas.pop(parte, None)
            else:
                self.janelas[parte] = registro["total"]
        elif "listas" in registro:
            self.listas[parte] = registro["listas"]
        elif registro.get("descartar"):
            if "pagina" in registro:  # a unidade que vai ser gravada de novo, por cima do arquivo dela
                self.paginas.get(parte, {}).pop(registro["pagina"], None)
            else:  # a tentativa que recomeça: as unidades gravadas antes saem
                self.paginas.pop(parte, None)
        else:
            self.paginas.setdefault(parte, {})[registro["pagina"]] = PaginaGravada.do_registro(registro)
        self.partes.setdefault(parte, len(self.partes))

    def arquivos(self, ordens: dict[str, list[int]], tabela: str | None = None) -> list[str]:
        """Os arquivos das unidades, relativos à pasta, na ordem da coleta: parte a parte, na ordem em que apareceram.

        Dentro de cada parte, na ``ordens[parte]`` pedida ou crescente; o da
        ``tabela`` (:meth:`PaginaGravada.arquivo_de`).
        """
        arquivos: list[str] = []
        for parte in sorted(self.paginas, key=lambda parte: self.partes.get(parte, len(self.partes))):
            paginas = self.paginas[parte]
            nomes = (paginas[pagina].arquivo_de(tabela) for pagina in na_ordem(paginas, ordens.get(parte, [])))
            arquivos += [nome for nome in nomes if nome is not None]
        return arquivos

    @property
    def n_paginas(self) -> int:
        """Quantas unidades concluídas a pasta tem, somadas as partes."""
        return sum(len(paginas) for paginas in self.paginas.values())

    def danificados(self, pasta: Path) -> dict[str, tuple[str, str]]:
        """Os arquivos das unidades que valem que não conferem com a linha delas: ``{arquivo: (parte, defeito)}``.

        Compara o tamanho (do sistema de arquivos) e, no arquivo de tamanho certo, lido uma vez, o sha256.
        Só as unidades que valem entram: a descartada e a que foi gravada de
        novo não são lidas. O arquivo que sumiu já ficou de fora ao ler o
        índice, e a unidade dele é pedida de novo.
        """
        danificados: dict[str, tuple[str, str]] = {}
        for parte, paginas in self.paginas.items():
            for gravada in paginas.values():
                for gravado in gravada.arquivos():
                    if (defeito := _defeito(pasta / gravado.arquivo, gravado)) is not None:
                        danificados[gravado.arquivo] = (parte, defeito)
        return danificados


def _defeito(caminho: Path, gravada: ArquivoGravado) -> str | None:
    """O que o arquivo da unidade tem de diferente do que a linha dela gravou; ``None`` se confere.

    O tamanho vem do sistema de arquivos, sem ler: o arquivo de outro tamanho não é lido.
    """
    try:
        tamanho = caminho.stat().st_size
        if tamanho != gravada.tamanho:
            return f"tem {tamanho} bytes, e foi gravado com {gravada.tamanho}"
        conteudo = caminho.read_bytes()
    except OSError as exc:
        return f"não pôde ser lido ({descrever_erro(exc)})"
    if hashlib.sha256(conteudo).hexdigest() != gravada.sha256:
        return "o conteúdo não confere com o sha256 gravado"
    return None


def na_ordem(paginas: Iterable[int], ordem: list[int]) -> list[int]:
    """As ``paginas`` na ``ordem`` pedida; as que ela não traz vão depois, em ordem crescente."""
    posicao = {pagina: indice for indice, pagina in enumerate(ordem)}
    return sorted(paginas, key=lambda pagina: posicao.get(pagina, pagina + len(ordem)))
