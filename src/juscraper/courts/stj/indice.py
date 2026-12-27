"""O índice local dos espelhos de um órgão: um arquivo SQLite, com a busca de texto do FTS5."""
from __future__ import annotations

import contextlib
import json
import sqlite3
import zipfile
import zlib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any, Literal

from juscraper.core.exceptions import PastaRecusadaError
from juscraper.utils.cache_de_arquivos import ArquivoRemoto, CacheDeArquivos

from .parse import linha_do_espelho, texto_da_pesquisa
from .pesquisa import TOKENIZADOR

ARQUIVO = "indice.sqlite"

# Muda quando muda o que o índice guarda, e o índice de outra versão é refeito dos arquivos já baixados.
_VERSAO = 1

# O espelho vai inteiro e comprimido em ``registro``, e o FTS5 guarda só as palavras (``content=''``): na Quinta
# Turma, as colunas em texto puro ocupariam uma vez e meia o disco para poupar milissegundos. O ``n`` nunca se repete
# (AUTOINCREMENT): o do espelho substituído fica no FTS5 sem linha em ``acordaos``, e a busca não o acha.
_TABELAS = f"""
    CREATE TABLE meta (chave TEXT PRIMARY KEY, valor BLOB);
    CREATE TABLE acordaos (
        n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, classe TEXT, relator TEXT,
        data_julgamento TEXT, data_publicacao TEXT, registro BLOB
    );
    CREATE INDEX por_classe ON acordaos (classe);
    CREATE INDEX por_relator ON acordaos (relator);
    CREATE INDEX por_julgamento ON acordaos (data_julgamento);
    CREATE INDEX por_publicacao ON acordaos (data_publicacao);
    CREATE VIRTUAL TABLE texto USING fts5(tudo, content='', columnsize=0, tokenize='{TOKENIZADOR}');
"""

_VALORES = {
    "classe": "SELECT DISTINCT classe FROM acordaos WHERE classe IS NOT NULL",
    "relator": "SELECT DISTINCT relator FROM acordaos WHERE relator IS NOT NULL",
}

_OBRIGATORIOS = {"id", "siglaClasse", "numeroProcesso"}

_MES_SEM_ESPELHOS = "Sem lançamentos para o mês".encode()

_AMOSTRA_DO_DICIONARIO = 50
_TAMANHO_DO_DICIONARIO = 32 * 1024  # a janela do zlib


@dataclass(frozen=True)
class Filtros:
    """O que a busca filtra; ``None`` não filtra.

    Attributes:
        expressao: O termo na sintaxe do FTS5 (:func:`~.pesquisa.traduzir`).
        classe: Classes como o STJ as escreve.
        relator: Relatores como o STJ os escreve.
        julgamento: Início e fim, cada um opcional.
        publicacao: Início e fim, cada um opcional.
    """

    expressao: str | None = None
    classe: Sequence[str] | None = None
    relator: Sequence[str] | None = None
    julgamento: tuple[date | None, date | None] = (None, None)
    publicacao: tuple[date | None, date | None] = (None, None)

    def sql(self) -> tuple[str, list[str]]:
        """O ``FROM ... WHERE`` da busca e os parâmetros dele."""
        condicoes, valores = ["1"], []
        if self.expressao is not None:
            condicoes.append("n IN (SELECT rowid FROM texto WHERE texto MATCH ?)")
            valores.append(self.expressao)
        for coluna, nomes in (("classe", self.classe), ("relator", self.relator)):
            if nomes is not None:
                condicoes.append(f"{coluna} IN ({', '.join('?' * len(nomes))})")
                valores += nomes
        for coluna, limites in (("data_julgamento", self.julgamento), ("data_publicacao", self.publicacao)):
            for operador, limite in zip((">=", "<="), limites, strict=True):
                if limite is not None:
                    condicoes.append(f"{coluna} {operador} ?")
                    valores.append(limite.isoformat())
        return f"FROM acordaos WHERE {' AND '.join(condicoes)}", valores


class IndiceDeEspelhos:
    """O índice dos arquivos de um :class:`CacheDeArquivos`, na mesma pasta."""

    def __init__(self, cache: CacheDeArquivos) -> None:
        """Aponta para o índice da pasta de ``cache``, que só existe depois de :meth:`atualizar`."""
        self.cache = cache
        self.caminho = cache.pasta / ARQUIVO

    def pronto(self) -> bool:
        """Se o órgão já foi baixado inteiro alguma vez: o índice só nasce no fim da primeira atualização."""
        return self.caminho.is_file()

    def em_dia(self) -> bool:
        """Se o índice tem todos os arquivos do cache, nas versões de agora."""
        return self._indexados() == [_chave(arquivo) for arquivo in self._arquivos()]

    def atualizar(self) -> None:
        """Põe no índice os arquivos do cache, com a pasta travada.

        Do espelho repetido entre arquivos vale o do arquivo publicado por
        último. O arquivo mais novo que todos os do índice só acrescenta; o que
        mudou ou sumiu refaz o índice inteiro, a partir dos arquivos locais.
        """
        with self.cache.atualizando():
            self._atualizar_travado()

    def _atualizar_travado(self) -> None:
        arquivos = self._arquivos()
        desejados, indexados = [_chave(arquivo) for arquivo in arquivos], self._indexados()
        if indexados == desejados:
            return
        if indexados is None or desejados[: len(indexados)] != indexados:
            self.caminho.unlink(missing_ok=True)
            indexados = []
        with contextlib.closing(sqlite3.connect(self.caminho, isolation_level=None)) as conn:
            if not indexados:
                conn.execute("PRAGMA page_size = 16384")  # com a de 4 KB, os registros deixam metade da página vazia
            conn.execute("BEGIN IMMEDIATE")  # uma transação só: o índice interrompido volta ao que era
            if not indexados:
                for comando in filter(str.strip, _TABELAS.split(";")):
                    conn.execute(comando)
            ilegiveis = json.loads(_do_meta(conn, "ilegiveis") or b"[]")
            for arquivo in arquivos[len(indexados):]:
                ilegiveis += self._acrescentar(conn, arquivo)
            for chave, valor in (("arquivos", desejados), ("ilegiveis", ilegiveis)):
                conn.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (chave, json.dumps(valor).encode()))
            conn.execute(f"PRAGMA user_version = {_VERSAO}")
            conn.execute("COMMIT")

    def ilegiveis(self) -> list[str]:
        """Os arquivos que o portal publicou com defeito, e cujos espelhos a busca não tem."""
        with self._lendo() as conn:
            return list(json.loads(_do_meta(conn, "ilegiveis")))

    def contar(self, filtros: Filtros) -> int:
        """Quantos espelhos casam com ``filtros``."""
        condicao, valores = filtros.sql()
        with self._lendo() as conn:
            return int(conn.execute(f"SELECT count(*) {condicao}", valores).fetchone()[0])

    def buscar(self, filtros: Filtros) -> Iterator[dict[str, Any]]:
        """Os espelhos que casam com ``filtros``, como o STJ os publica."""
        condicao, valores = filtros.sql()
        with self._lendo() as conn:
            dicionario = _do_meta(conn, "dicionario")
            for (registro,) in conn.execute(f"SELECT registro {condicao}", valores):
                yield json.loads(zlib.decompressobj(zdict=dicionario).decompress(registro))

    def valores(self, coluna: Literal["classe", "relator"]) -> list[str]:
        """Os valores de ``classe`` ou ``relator`` que o órgão tem."""
        with self._lendo() as conn:
            return [valor for (valor,) in conn.execute(_VALORES[coluna])]

    def _arquivos(self) -> list[ArquivoRemoto]:
        """Os arquivos do cache, na ordem de publicação."""
        return sorted(self.cache.gravados(), key=_chave)

    def _indexados(self) -> list[list[str]] | None:
        """As chaves dos arquivos do índice; ``None`` sem índice, com o de outra versão ou o corrompido."""
        if not self.caminho.is_file():
            return None
        try:
            with self._lendo() as conn:
                if conn.execute("PRAGMA user_version").fetchone()[0] != _VERSAO:
                    return None
                return list(json.loads(_do_meta(conn, "arquivos")))
        except sqlite3.DatabaseError:
            return None

    def _lendo(self) -> contextlib.closing[sqlite3.Connection]:
        return contextlib.closing(sqlite3.connect(self.caminho))

    def _acrescentar(self, conn: sqlite3.Connection, arquivo: ArquivoRemoto) -> list[str]:
        """Põe os espelhos do arquivo no índice; devolve os nomes dos JSON dele que não se leem."""
        return [nome for nome, ler in _meses(self.cache.caminho(arquivo)) if not _indexar(conn, ler)]


def _indexar(conn: sqlite3.Connection, ler: Callable[[], bytes]) -> bool:
    """Põe um JSON no índice, ou devolve ``False`` se ele não se lê.

    Lê aqui dentro, para o mês sair da memória antes de o seguinte entrar.
    """
    espelhos = _espelhos(ler())
    if espelhos:
        _inserir(conn, espelhos)
    return espelhos is not None


def _inserir(conn: sqlite3.Connection, espelhos: list[dict[str, Any]]) -> None:
    if not (dicionario := _do_meta(conn, "dicionario")):
        # O começo do primeiro arquivo como dicionário do zlib: o registro sai com menos da metade do tamanho.
        dicionario = b"".join(map(_em_bytes, espelhos[:_AMOSTRA_DO_DICIONARIO]))[-_TAMANHO_DO_DICIONARIO:]
        conn.execute("INSERT INTO meta VALUES ('dicionario', ?)", (dicionario,))
    modelo = zlib.compressobj(zdict=dicionario)
    for espelho in espelhos:
        linha = linha_do_espelho(espelho)
        compressor = modelo.copy()  # montar o dicionário de novo a cada registro custa mais que comprimi-lo
        n = conn.execute(
            "INSERT OR REPLACE INTO acordaos (id, classe, relator, data_julgamento, data_publicacao, registro) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                linha["id_espelho"], linha["classe"], linha["relator"],
                *(linha[data] and linha[data].isoformat() for data in ("data_julgamento", "data_publicacao")),
                compressor.compress(_em_bytes(espelho)) + compressor.flush(),
            ),
        ).lastrowid
        conn.execute("INSERT INTO texto (rowid, tudo) VALUES (?, ?)", (n, texto_da_pesquisa(linha)))


def _chave(arquivo: ArquivoRemoto) -> list[str]:
    """O que identifica o arquivo no índice, na ordem de publicação; lista, como volta do JSON."""
    return [arquivo.versao, arquivo.nome]


def _do_meta(conn: sqlite3.Connection, chave: str) -> bytes:
    """O valor de ``chave`` na tabela ``meta``; vazio quando ela não está lá."""
    linha = conn.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
    return bytes(linha[0]) if linha else b""


def _em_bytes(espelho: dict[str, Any]) -> bytes:
    return json.dumps(espelho, ensure_ascii=False, separators=(",", ":")).encode()


def _meses(caminho: Path) -> Iterator[tuple[str, Callable[[], bytes]]]:
    """O nome e o leitor de cada JSON do arquivo do STJ: o do mês, ou os do histórico, que vêm num ``.zip``."""
    if caminho.suffix != ".zip":
        yield caminho.name, caminho.read_bytes  # sem os parênteses: quem indexa é que lê
        return
    try:
        with zipfile.ZipFile(caminho) as pacote:
            for nome in sorted(pacote.namelist()):
                if nome.lower().endswith(".json"):
                    yield f"{caminho.name}/{nome}", partial(pacote.read, nome)
    except zipfile.BadZipFile as exc:
        raise PastaRecusadaError(f"O arquivo {caminho} está corrompido: apague-o para baixá-lo de novo.") from exc


def _espelhos(conteudo: bytes) -> list[dict[str, Any]] | None:
    """Os espelhos de um JSON do STJ; ``None`` quando ele não se lê ou não é uma lista de espelhos."""
    try:
        lidos = json.loads(conteudo)
    except ValueError:
        # Um dos meses sem espelhos (Segunda Seção, 02/2024) foi publicado com uma chave a mais, que não é JSON.
        return [] if _MES_SEM_ESPELHOS in conteudo else None
    if not isinstance(lidos, list) or not all(isinstance(um, dict) and um.keys() >= _OBRIGATORIOS for um in lidos):
        return None
    return [espelho for espelho in lidos if espelho["id"]]  # o mês sem espelhos traz um com os campos vazios
