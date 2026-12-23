"""Coleta retomável sobre SQLite: cada unidade lida vai para a pasta, e a mesma chamada continua de onde parou.

Motor único da retomada (``retomada="pasta"``) para todos os métodos públicos
com mais de uma requisição. A pasta guarda dois arquivos:

- ``retomada.sqlite``: banco SQLite com três tabelas:
  - ``meta``: formato, identidade da busca, unidade de progresso, ``fins_abertos``,
    versão do juscraper e ``fim_divisao``;
  - ``partes``: estado de cada parte/janela (ordem de aparição, ``n_pags``,
    ``n_resultados``, ordem customizada das páginas, ``filhas`` e ``concluida``);
  - ``unidades``: cada unidade gravada (página, item ou busca por cursor), com
    chaves canônicas, motivo de falha, cursor da página seguinte e a tabela em
    JSON com gzip (:mod:`._tabelas`).
- ``.lock``: trava exclusiva contra duas execuções simultâneas na mesma pasta.
"""
from __future__ import annotations

import contextlib
import copy
import functools
import json
import os
import sqlite3
import sys
from collections.abc import Callable, Generator, Hashable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO, TypeVar

import pandas as pd

if sys.platform == "win32":  # pragma: no cover - Windows
    import msvcrt
else:
    import fcntl

from ...common.avisos import avisar, listar_com_resto
from ...common.identidade import diferencas_da_busca, identidade_da_busca, sem_campos_retirados
from ...core.download import ErroDeGravacaoError
from ...core.exceptions import ColetaParcialError, PastaRecusadaError
from ...core.failures import descrever_erro, repetir_resolve
from . import _tabelas
from .chaves import chave_canonica, chave_da_parte, chaves_canonicas

if TYPE_CHECKING:
    from pydantic import BaseModel

    from .conferencia import ItensDaPagina

BANCO = "retomada.sqlite"
TRAVA = ".lock"
FORMATO = 1

PastaDeRetomada = str | os.PathLike[str]
_Brutos = TypeVar("_Brutos")

UNIDADES: dict[str, tuple[str, str, str]] = {
    "pagina": ("página", "páginas", "as"),
    "item": ("item", "itens", "os"),
    "cursor": ("busca", "buscas", "as"),
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    chave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS partes (
    chave TEXT PRIMARY KEY,
    ordem_aparicao INTEGER NOT NULL,
    n_pags INTEGER,
    n_resultados INTEGER,
    ordem TEXT,
    filhas TEXT,
    concluida INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS unidades (
    parte TEXT NOT NULL,
    numero INTEGER NOT NULL,
    tabela TEXT NOT NULL,
    ordem_tabela INTEGER NOT NULL DEFAULT 0,
    n_itens INTEGER,
    chaves TEXT NOT NULL,
    motivo TEXT,
    cursor TEXT,
    dados BLOB NOT NULL,
    PRIMARY KEY (parte, numero, tabela)
);
"""


@dataclass(frozen=True)
class PaginaGravada:
    """Resumo de uma unidade concluída (sem carregar os bytes da tabela)."""

    n_itens: int | None
    chaves: tuple[Hashable, ...]
    motivo: str | None = None
    cursor: object = None


@dataclass(frozen=True, kw_only=True)
class ExtrasDaUnidade:
    """O que :meth:`Retomada.gravar` aceita além da unidade, da tabela e das chaves lidas.

    Attributes:
        janela: A janela da unidade (a parte da pasta); ``None`` grava na parte da própria ``Retomada``.
        motivo: O motivo da falha, quando a unidade guarda a tabela de uma falha.
        cursor: O cursor da unidade seguinte, para a coleta por cursor.
    """

    janela: str | None = None
    motivo: str | None = None
    cursor: object = None


def _para_pagina_gravada(
    n_itens: int | None, chaves_json: str, motivo: str | None, cursor_json: str | None
) -> PaginaGravada:
    return PaginaGravada(
        n_itens=n_itens,
        chaves=tuple(chave_canonica(c) for c in json.loads(chaves_json)),
        motivo=motivo,
        cursor=None if cursor_json is None else json.loads(cursor_json),
    )


@functools.cache
def _versao() -> str:
    try:
        return metadata.version("juscraper")
    except metadata.PackageNotFoundError:  # pragma: no cover - instalação sem metadados
        return "desconhecida"


def e_pasta_de_retomada(caminho: PastaDeRetomada) -> bool:
    """``True`` se ``caminho`` contém o banco SQLite de uma retomada."""
    return (Path(caminho) / BANCO).is_file()


def _conectar_ro(banco: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{banco.resolve().as_uri()}?mode=ro", uri=True)


def _ler_meta(conn: sqlite3.Connection) -> dict[str, Any]:
    linhas = conn.execute("SELECT chave, valor FROM meta").fetchall()
    return {str(chave): json.loads(valor) for chave, valor in linhas}


def metodo_da_pasta(pasta: PastaDeRetomada) -> str | None:
    """O método que gravou a pasta (o ``metodo`` da identidade da busca); ``None`` sem banco legível."""
    banco = Path(pasta) / BANCO
    if not banco.is_file():
        return None
    try:
        with contextlib.closing(_conectar_ro(banco)) as conn:
            linha = conn.execute("SELECT valor FROM meta WHERE chave = 'identidade'").fetchone()
        identidade = json.loads(linha[0]) if linha else {}
    except (OSError, json.JSONDecodeError, sqlite3.Error):
        return None
    metodo = identidade.get("metodo") if isinstance(identidade, dict) else None
    return metodo if isinstance(metodo, str) else None


def fins_abertos_da_pasta(pasta: PastaDeRetomada | None) -> dict[str, str]:
    """Os ``*_fim`` preenchidos com hoje na primeira sessão da ``pasta``; vazio sem banco legível."""
    if pasta is None:
        return {}
    banco = Path(pasta) / BANCO
    if not banco.is_file():
        return {}
    try:
        with contextlib.closing(_conectar_ro(banco)) as conn:
            linha = conn.execute("SELECT valor FROM meta WHERE chave = 'fins_abertos'").fetchone()
        fins = json.loads(linha[0]) if linha else {}
    except (OSError, json.JSONDecodeError, sqlite3.Error):
        return {}
    return {str(chave): str(valor) for chave, valor in fins.items()} if isinstance(fins, dict) else {}


def arquivos_alheios(pasta: Path) -> list[str]:
    """Arquivos que impedem iniciar uma retomada em ``pasta`` sem banco; vazio na pasta livre."""
    if not pasta.is_dir():
        return []
    sobras = {TRAVA, f"{BANCO}-wal", f"{BANCO}-shm", f"{BANCO}-journal"}
    return sorted(item.name for item in pasta.iterdir() if item.name not in sobras)


class TravaDaPasta:
    """Trava exclusiva do arquivo :data:`TRAVA`, de :func:`travar_pasta` até :meth:`close`."""

    def __init__(self, arquivo: TextIO) -> None:
        """Trava ``arquivo`` sem esperar; o SO libera quando o processo termina."""
        self._arquivo = arquivo
        self._processo = os.getpid()
        self._trancar(travar=True)

    def close(self) -> None:
        """Solta a trava e fecha o arquivo; idempotente."""
        if self._arquivo.closed:
            return
        try:
            if os.getpid() == self._processo:
                self._trancar(travar=False)
        finally:
            self._arquivo.close()

    def _trancar(self, *, travar: bool) -> None:
        if sys.platform == "win32":  # pragma: no cover - Windows
            if travar:
                msvcrt.locking(self._arquivo.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(self._arquivo, fcntl.LOCK_EX | fcntl.LOCK_NB if travar else fcntl.LOCK_UN)


def travar_pasta(pasta: Path) -> TravaDaPasta:
    """Trava ``pasta`` contra outra execução; levanta ``PastaRecusadaError`` se já estiver em uso."""
    arquivo = (pasta / TRAVA).open("a", encoding="utf-8")
    try:
        return TravaDaPasta(arquivo)
    except OSError as exc:
        arquivo.close()
        raise PastaRecusadaError(f"A pasta de retomada {pasta} já está em uso por outra execução.") from exc


@dataclass
class _Estado:
    """Estado compartilhado entre uma :class:`Retomada` aberta e todas as suas :meth:`Retomada.parte`."""

    caminho: Path
    identidade: dict[str, Any]
    unidade: str
    conn: sqlite3.Connection | None
    trava: TravaDaPasta | None

    @property
    def tribunal(self) -> str:
        return str(self.identidade["tribunal"])

    def db(self) -> sqlite3.Connection:
        if self.conn is None:
            raise RuntimeError(f"A pasta de retomada {self.caminho} já foi fechada.")
        return self.conn

    def gravar_meta(self, **itens: Any) -> None:
        conn = self.db()
        pares = [(chave, json.dumps(valor, ensure_ascii=False)) for chave, valor in itens.items()]
        with conn:
            conn.executemany("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)", pares)

    def ler_meta(self, chave: str) -> object:
        linha = self.db().execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
        return None if linha is None else json.loads(linha[0])

    def garantir_parte(self, chave: str) -> None:
        conn = self.db()
        if conn.execute("SELECT 1 FROM partes WHERE chave = ?", (chave,)).fetchone() is not None:
            return
        proximo = conn.execute("SELECT COALESCE(MAX(ordem_aparicao), -1) + 1 FROM partes").fetchone()[0]
        conn.execute("INSERT INTO partes (chave, ordem_aparicao) VALUES (?, ?)", (chave, proximo))

    def n_unidades(self) -> int:
        linha = self.db().execute("SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0").fetchone()
        return int(linha[0]) if linha else 0

    def fechar(self) -> None:
        conn, self.conn = self.conn, None
        trava, self.trava = self.trava, None
        try:
            if conn is not None:
                try:
                    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                    conn.execute("PRAGMA journal_mode = DELETE")
                finally:
                    conn.close()
        finally:
            if trava is not None:
                trava.close()


def _validar_pasta_aberta(pasta: Path, unidade: str) -> None:
    if unidade not in UNIDADES:
        raise ValueError(f"unidade={unidade!r}: use uma de {sorted(UNIDADES)}.")
    if pasta.exists() and not pasta.is_dir():
        raise PastaRecusadaError(f"retomada={str(pasta)!r} é um arquivo, não uma pasta.")
    if not (pasta / BANCO).exists() and (alheios := arquivos_alheios(pasta)):
        raise PastaRecusadaError(
            f"A pasta {pasta} não é de uma retomada: tem {listar_com_resto(alheios[:5], len(alheios))}. "
            "Use uma pasta vazia ou nova."
        )


def _inicializar_banco(estado: _Estado, fins_abertos: dict[str, str]) -> None:
    conn = estado.db()
    with conn:
        conn.executescript(_SCHEMA)
        conn.execute("DELETE FROM meta")
        conn.execute("DELETE FROM partes")
        conn.execute("DELETE FROM unidades")
    estado.gravar_meta(
        formato=FORMATO,
        identidade=estado.identidade,
        unidade=estado.unidade,
        fins_abertos=fins_abertos,
        juscraper=_versao(),
    )


def _conferir_banco_existente(estado: _Estado, fins_abertos: dict[str, str]) -> None:
    conn = estado.db()
    try:
        meta = _ler_meta(conn)
        formato = meta["formato"]
    except (KeyError, TypeError, json.JSONDecodeError, sqlite3.Error) as exc:
        raise PastaRecusadaError(
            f"Banco de retomada corrompido em {estado.caminho / BANCO}: {descrever_erro(exc)}"
        ) from exc
    if formato != FORMATO:
        raise PastaRecusadaError(f"A pasta {estado.caminho} é de outro formato de retomada ({formato}).")
    anterior = meta.get("identidade")
    unidade_gravada = meta.get("unidade")
    if not isinstance(anterior, dict) or unidade_gravada not in UNIDADES:
        raise PastaRecusadaError(f"Banco de retomada corrompido em {estado.caminho / BANCO}: metadados inválidos.")
    diferencas = diferencas_da_busca(sem_campos_retirados(anterior), estado.identidade)
    if diferencas is not None:
        tem_progresso = estado.n_unidades() > 0 or bool(
            conn.execute("SELECT 1 FROM partes WHERE n_resultados IS NOT NULL OR n_pags IS NOT NULL LIMIT 1").fetchone()
        )
        if tem_progresso:
            raise PastaRecusadaError(
                f"A pasta de retomada {estado.caminho} guarda outra busca "
                f"({diferencas}). Repita os mesmos parâmetros, inclusive paginas, ou use outra pasta."
            )
        _inicializar_banco(estado, fins_abertos)
        return
    if unidade_gravada != estado.unidade:
        raise PastaRecusadaError(
            f"A pasta de retomada {estado.caminho} guarda {UNIDADES[unidade_gravada][1]}, e esta "
            f"coleta grava {UNIDADES[estado.unidade][1]}; use outra pasta."
        )
    versao_anterior = meta.get("juscraper")
    if estado.n_unidades() > 0 and versao_anterior != _versao():
        avisar(
            f"{estado.tribunal}: a pasta {estado.caminho} foi gravada pelo juscraper {versao_anterior}, e esta sessão "
            f"usa a versão {_versao()}. As colunas das tabelas de cada versão podem diferir; confira o resultado."
        )
        estado.gravar_meta(juscraper=_versao())


def _abrir_ou_criar_banco(estado: _Estado, *, existia: bool, banco: Path, fins_abertos: dict[str, str]) -> None:
    conn = estado.db()
    if existia and conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
        _conferir_banco_existente(estado, fins_abertos)
    elif existia and banco.stat().st_size > 0:
        raise PastaRecusadaError(f"Banco de retomada corrompido em {banco}: estrutura desconhecida.")
    else:
        _inicializar_banco(estado, fins_abertos)


def _abrir_pasta(pasta: Path, identidade: dict[str, Any], fins_abertos: dict[str, str], unidade: str) -> _Estado:
    _validar_pasta_aberta(pasta, unidade)
    pasta.mkdir(parents=True, exist_ok=True)
    trava = travar_pasta(pasta)
    banco = pasta / BANCO
    existia = banco.exists()
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(banco)
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        estado = _Estado(pasta, identidade, unidade, conn, trava)
        _abrir_ou_criar_banco(estado, existia=existia, banco=banco, fins_abertos=fins_abertos)
    except BaseException as exc:
        if conn is not None:
            conn.close()
        trava.close()
        if isinstance(exc, sqlite3.DatabaseError):
            raise PastaRecusadaError(f"Banco de retomada corrompido em {banco}: {descrever_erro(exc)}") from exc
        raise
    return estado


def _na_ordem(numeros: Iterable[int], ordem: list[int]) -> list[int]:
    """``numeros`` na ``ordem`` pedida; os que ela não lista vêm depois, em ordem crescente."""
    posicao = {numero: indice for indice, numero in enumerate(ordem)}
    return sorted(numeros, key=lambda numero: posicao.get(numero, numero + len(ordem)))


class Retomada:
    """Pasta de uma coleta retomável, aberta e travada, ou uma parte dela (:meth:`parte`)."""

    def __init__(
        self,
        pasta: Path,
        identidade: dict[str, Any],
        fins_abertos: dict[str, str] | None = None,
        *,
        unidade: str = "pagina",
    ) -> None:
        """Abre ou cria o banco SQLite em ``pasta``, trava-a e confere a identidade da busca."""
        self._estado = _abrir_pasta(pasta, identidade, dict(fins_abertos or {}), unidade)
        self.prefixo: tuple[str, ...] = ()

    @property
    def pasta(self) -> Path:
        """A pasta aberta (a mesma em todas as partes)."""
        return self._estado.caminho

    @property
    def tribunal(self) -> str:
        """Sigla da busca, para as mensagens."""
        return self._estado.tribunal

    def fechar(self) -> None:
        """Consolida o banco SQLite e libera a trava; numa :meth:`parte`, não faz nada."""
        if not self.prefixo:
            self._estado.fechar()

    def parte(self, nome: str) -> Retomada:
        """Vista da mesma pasta com prefixo ``nome``, separando unidades e metadados das demais partes."""
        vista = copy.copy(self)
        vista.prefixo = (*self.prefixo, chave_da_parte(nome))
        return vista

    def _chave(self, janela: str | None = None) -> str:
        return "/".join((*self.prefixo, janela) if janela else self.prefixo)

    # ------------------------------------------------------------------ unidades

    def gravadas(self, janela: str | None = None) -> dict[int, PaginaGravada]:
        """Unidades concluídas desta parte (ou ``janela``), sem carregar os bytes das tabelas."""
        linhas = self._estado.db().execute(
            "SELECT numero, n_itens, chaves, motivo, cursor FROM unidades WHERE parte = ? AND ordem_tabela = 0",
            (self._chave(janela),),
        ).fetchall()
        return {int(numero): _para_pagina_gravada(*resto) for numero, *resto in linhas}

    def tem_itens(self) -> bool:
        """``True`` se alguma unidade gravada nesta parte ou nas subpartes dela traz itens."""
        chave = self._chave()
        row = self._estado.db().execute(
            "SELECT 1 FROM unidades WHERE ordem_tabela = 0 AND n_itens > 0 "
            "AND (? = '' OR parte = ? OR parte LIKE ?) LIMIT 1",
            (chave, chave, f"{chave}/%"),
        ).fetchone()
        return row is not None

    def gravar(
        self,
        pagina: int,
        tabela: pd.DataFrame | Mapping[str, pd.DataFrame],
        lidos: ItensDaPagina | None,
        extras: ExtrasDaUnidade | None = None,
    ) -> None:
        """Grava atomicamente a(s) tabela(s) da unidade e seus metadados no banco.

        Os ``extras`` são os de :class:`ExtrasDaUnidade`: a ``janela`` da unidade, o ``motivo`` da falha e o
        ``cursor`` da unidade seguinte.
        """
        extras = extras or ExtrasDaUnidade()
        chave = self._chave(extras.janela)
        n_itens, chaves = chaves_canonicas(lidos) or (None, [])
        chaves_json = json.dumps(list(chaves), ensure_ascii=False)
        cursor_json = None if extras.cursor is None else json.dumps(extras.cursor, ensure_ascii=False)
        pares = list(tabela.items()) if isinstance(tabela, Mapping) else [("", tabela)]
        registros = [
            (chave, pagina, nome, idx, n_itens, chaves_json, extras.motivo, cursor_json, _tabelas.em_bytes(df))
            for idx, (nome, df) in enumerate(pares)
        ]
        conn = self._estado.db()
        try:
            with conn:
                self._estado.garantir_parte(chave)
                conn.execute("DELETE FROM unidades WHERE parte = ? AND numero = ?", (chave, pagina))
                conn.executemany(
                    "INSERT INTO unidades "
                    "(parte, numero, tabela, ordem_tabela, n_itens, chaves, motivo, cursor, dados) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    registros,
                )
        except sqlite3.OperationalError as exc:
            raise ErroDeGravacaoError(f"Erro ao gravar na pasta de retomada {self.pasta}: {exc}") from exc

    def gravar_falha(self, pagina: int, tabela: pd.DataFrame | Mapping[str, pd.DataFrame], motivo: str | None) -> None:
        """Grava a unidade de um item sem chaves lidas, com o ``motivo`` da falha (o laço de itens)."""
        self.gravar(pagina, tabela, None, ExtrasDaUnidade(motivo=motivo))

    def descartar(self, janela: str | None = None, *, incluir_subpartes: bool = False) -> int:
        """Remove as unidades desta parte (ou ``janela``); com ``incluir_subpartes``, limpa também filhas."""
        chave = self._chave(janela)
        conn = self._estado.db()
        with conn:
            return self._descartar_na_transacao(conn, chave, incluir_subpartes=incluir_subpartes)

    @staticmethod
    def _descartar_na_transacao(conn: sqlite3.Connection, chave: str, *, incluir_subpartes: bool) -> int:
        if incluir_subpartes:
            padrao = f"{chave}/%"
            n = conn.execute(
                "SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0 AND (? = '' OR parte = ? OR parte LIKE ?)",
                (chave, chave, padrao),
            ).fetchone()[0]
            if n:
                conn.execute(
                    "DELETE FROM unidades WHERE ? = '' OR parte = ? OR parte LIKE ?",
                    (chave, chave, padrao),
                )
            if not chave:
                conn.execute("DELETE FROM partes WHERE chave != ''")
                conn.execute("UPDATE partes SET n_pags = NULL, n_resultados = NULL, filhas = NULL, concluida = 0")
            else:
                conn.execute("DELETE FROM partes WHERE chave LIKE ?", (padrao,))
                conn.execute("UPDATE partes SET filhas = NULL, concluida = 0 WHERE chave = ?", (chave,))
            return int(n)
        n = conn.execute(
            "SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0 AND parte = ?", (chave,)
        ).fetchone()[0]
        if n:
            conn.execute("DELETE FROM unidades WHERE parte = ?", (chave,))
        return int(n)

    # ------------------------------------------------------------------ estado da parte

    def _ler_parte(
        self, janela: str | None = None
    ) -> tuple[int | None, int | None, str | None, str | None, int] | None:
        linha = self._estado.db().execute(
            "SELECT n_pags, n_resultados, ordem, filhas, concluida FROM partes WHERE chave = ?",
            (self._chave(janela),),
        ).fetchone()
        return None if linha is None else (linha[0], linha[1], linha[2], linha[3], int(linha[4]))

    @property
    def totais(self) -> tuple[int, int | None] | None:
        """``(n_pags, n_resultados)`` da última sessão desta parte; ``None`` se não registrado."""
        linha = self._ler_parte()
        if linha is None or linha[0] is None:
            return None
        return int(linha[0]), linha[1]

    def total(self, janela: str | None = None) -> int | None:
        """Total de resultados gravado para esta parte (ou ``janela``); ``None`` se não visitada."""
        linha = self._ler_parte(janela)
        return None if linha is None else linha[1]

    def registrar_totais(
        self, n_pags: int | None, n_resultados: int | None, *, janela: str | None = None
    ) -> None:
        """Grava ``n_pags`` e ``n_resultados`` desta parte sem descartar unidades."""
        chave = self._chave(janela)
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            conn.execute(
                "UPDATE partes SET n_pags = ?, n_resultados = ? WHERE chave = ?",
                (n_pags, n_resultados, chave),
            )

    def mudanca_de_total(self, n_pags: int, n_resultados: int | None) -> str | None:
        """Mensagem descrevendo mudança nos totais desta parte; ``None`` se iguais ou na primeira sessão."""
        anterior = self.totais
        if anterior is None or anterior == (n_pags, n_resultados):
            return None
        antes = anterior[1] if anterior[1] is not None else f"{anterior[0]} páginas"
        agora = n_resultados if n_resultados is not None else f"{n_pags} páginas"
        return f"{self.tribunal}: o total da busca mudou de {antes} para {agora} desde a sessão anterior."

    def atualizar_total(
        self,
        n_resultados: int | None,
        *,
        n_pags: int | None = None,
        janela: str | None = None,
        limpar_subpartes: bool = False,
    ) -> tuple[int | None, int]:
        """Atualiza o total da parte/janela atomicamente; se mudou, descarta as unidades gravadas dela.

        Returns:
            ``(total_anterior, n_unidades_descartadas)``.
        """
        chave = self._chave(janela)
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            ant_pags, ant_res = conn.execute(
                "SELECT n_pags, n_resultados FROM partes WHERE chave = ?", (chave,)
            ).fetchone()
            mudou = (
                (ant_pags is not None and n_pags is not None and (ant_pags, ant_res) != (n_pags, n_resultados))
                or (ant_res is not None and n_resultados is not None and ant_res != n_resultados)
            )
            descartadas = (
                self._descartar_na_transacao(conn, chave, incluir_subpartes=limpar_subpartes) if mudou else 0
            )
            conn.execute(
                "UPDATE partes SET n_pags = COALESCE(?, n_pags), n_resultados = ? WHERE chave = ?",
                (n_pags, n_resultados, chave),
            )
        return ant_res, descartadas

    def observar(self, n_pags: int, n_resultados: int | None) -> None:
        """Registra os totais do laço comum; se mudaram, descarta unidades gravadas com ``UserWarning``."""
        texto = self.mudanca_de_total(n_pags, n_resultados)
        _, n_unidades = self.atualizar_total(n_resultados, n_pags=n_pags)
        if texto is not None and n_unidades:
            avisar(
                f"{texto} As {n_unidades} página(s) gravadas em {self.pasta} saem do resultado, "
                "e a busca é baixada de novo desde a primeira página pedida."
            )

    def ordenar(self, ordem: list[int]) -> None:
        """Registra a ordem das páginas pedidas quando não é crescente."""
        chave = self._chave()
        valor = None if ordem == sorted(ordem) else json.dumps(ordem)
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            conn.execute("UPDATE partes SET ordem = ? WHERE chave = ?", (valor, chave))

    def filhas(self, janela: str | None = None) -> list[str | None] | None:
        """Listas ou janelas filhas gravadas nesta parte (ou ``janela``); ``None`` se não registradas."""
        linha = self._ler_parte(janela)
        return None if linha is None or linha[3] is None else json.loads(linha[3])

    def anotar(self, valor: object, *, janela: str | None = None) -> None:
        """Grava ``valor`` (JSON) como a anotação desta parte (ou ``janela``), lida por :meth:`anotacao`."""
        self._estado.gravar_meta(**{f"anotacao:{self._chave(janela)}": valor})

    def anotacao(self, janela: str | None = None) -> object:
        """A anotação gravada por :meth:`anotar` nesta parte (ou ``janela``); ``None`` sem ela."""
        return self._estado.ler_meta(f"anotacao:{self._chave(janela)}")

    def registrar_filhas(self, filhas: list[str | None], *, janela: str | None = None) -> None:
        """Registra as listas do índice ou janelas filhas desta parte (ou ``janela``)."""
        chave = self._chave(janela)
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            conn.execute(
                "UPDATE partes SET filhas = ? WHERE chave = ?",
                (json.dumps(filhas, ensure_ascii=False), chave),
            )

    @property
    def concluida(self) -> bool:
        """``True`` se :meth:`concluir` marcou esta parte como terminada."""
        linha = self._ler_parte()
        return bool(linha and linha[4])

    def concluir(self) -> None:
        """Marca esta parte como concluída: a retomada não a pede de novo."""
        chave = self._chave()
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            conn.execute("UPDATE partes SET concluida = 1 WHERE chave = ?", (chave,))

    def ultima(self) -> tuple[int, PaginaGravada] | None:
        """A maior unidade gravada nesta parte e o resumo dela; ``None`` se vazia."""
        linha = self._estado.db().execute(
            "SELECT numero, n_itens, chaves, motivo, cursor FROM unidades "
            "WHERE parte = ? AND ordem_tabela = 0 ORDER BY numero DESC LIMIT 1",
            (self._chave(),),
        ).fetchone()
        if linha is None:
            return None
        numero, *resto = linha
        return int(numero), _para_pagina_gravada(*resto)

    def retomar_cursor(self) -> tuple[int, object] | None:
        """``(unidade_seguinte, cursor)`` de onde a busca por cursor continua; ``None`` se concluída."""
        if self.concluida:
            return None
        ultima = self.ultima()
        if ultima is None:
            return 1, None
        if ultima[1].cursor is None:
            self.concluir()
            return None
        return ultima[0] + 1, ultima[1].cursor

    @property
    def tem_divisao(self) -> bool:
        """``True`` se esta pasta já iniciou uma busca dividida por data."""
        return self._estado.ler_meta("fim_divisao") is not None

    def fixar_fim(self, fim: str) -> str:
        """Retorna o fim fixado das janelas da divisão, gravando ``fim`` na primeira sessão."""
        gravado = self._estado.ler_meta("fim_divisao")
        if gravado is None:
            self._estado.gravar_meta(fim_divisao=fim)
            return fim
        return str(gravado)

    # ------------------------------------------------------------------ coleta parcial

    def coleta_parcial(
        self, exc: Exception, vazia: Callable[[], pd.DataFrame] | None = None, mensagem: str | None = None
    ) -> ColetaParcialError | None:
        """``ColetaParcialError`` com tudo que está gravado (leitura lazy no acesso a ``.resultado``)."""
        n_unidades = self._estado.n_unidades()
        if not n_unidades or not repetir_resolve(exc):
            return None
        singular, plural, artigo = UNIDADES[self._estado.unidade]
        texto = (
            f"{self.tribunal}: a coleta parou ({descrever_erro(exc)}). O que está gravado em {self.pasta} "
            f"({n_unidades} {singular if n_unidades == 1 else plural}) vai para o atributo "
            ".resultado do erro, lido da pasta no primeiro acesso; repita a mesma chamada, com a mesma retomada=, "
            f"para baixar só {artigo} que faltam."
        )
        if mensagem:
            texto = f"{texto} {mensagem}"
        pasta = self.pasta.absolute()
        vazia_fn = vazia or _tabela_vazia

        def ler() -> pd.DataFrame:
            try:
                return _juntar_do_banco(pasta / BANCO, None, vazia_fn)
            except Exception as erro_de_leitura:
                erro_de_leitura.add_note(
                    f"O que está gravado em {pasta} não pôde ser lido; repita a mesma chamada, "
                    "com a mesma retomada=, para baixar só o que falta."
                )
                raise

        return ColetaParcialError(texto, resultado=ler, falhas=[(None, None, exc)])

    def levantar_parcial(
        self, exc: Exception, vazia: Callable[[], pd.DataFrame] | None = None, mensagem: str | None = None
    ) -> None:
        """Levanta :meth:`coleta_parcial` se houver unidades gravadas e ``repetir_resolve(exc)``."""
        erro = self.coleta_parcial(exc, vazia, mensagem)
        if erro is not None:
            raise erro from exc


def _tabela_vazia() -> pd.DataFrame:
    return pd.DataFrame()


@dataclass(frozen=True, kw_only=True)
class OpcoesDaPasta:
    """A ``unidade`` de progresso e a ``identidade`` extra da coleta, de :func:`abrir_retomada`.

    Attributes:
        unidade: O que a pasta conta como unidade de progresso (``"pagina"``, ``"item"``, ``"cursor"``).
        identidade: Campos a mais na identidade da busca, para a pasta recusar a coleta que mudou.
    """

    unidade: str = "pagina"
    identidade: dict[str, Any] | None = None


@contextmanager
def abrir_retomada(
    inp: BaseModel, *, tribunal: str, metodo: str, unidade: str = "pagina", identidade: dict[str, Any] | None = None
) -> Generator[Retomada | None, None, None]:
    """Abre a pasta ``inp.retomada`` para o ``*_download``; devolve ``None`` sem ela."""
    pasta = getattr(inp, "retomada", None)
    if pasta is None:
        yield None
        return
    retomada = Retomada(
        Path(pasta),
        identidade_da_busca(inp, tribunal=tribunal, metodo=metodo, extra=identidade),
        getattr(inp, "fins_abertos", None),
        unidade=unidade,
    )
    try:
        try:
            yield retomada
        except Exception as erro:
            retomada.levantar_parcial(erro)
            _anotar_pasta(erro, retomada)
            raise
        except BaseException as erro:
            _anotar_pasta(erro, retomada)
            raise
    except BaseException as erro:
        _fechar_sem_esconder(retomada, erro)
        raise
    retomada.fechar()


def _fechar_sem_esconder(retomada: Retomada, erro: BaseException) -> None:
    try:
        retomada.fechar()
    except (OSError, sqlite3.Error) as exc:
        erro.add_note(f"O banco de {retomada.pasta} não pôde ser fechado ao encerrar a pasta: {descrever_erro(exc)}.")


def _anotar_pasta(erro: BaseException, retomada: Retomada) -> None:
    if repetir_resolve(erro):
        erro.add_note(
            f"A coleta está em {retomada.pasta}: repita a mesma chamada, com a mesma retomada=, "
            "para baixar só o que falta."
        )


def recusar_diretorio_com_retomada(diretorio: str | Path | None, retomada: str | Path | None) -> None:
    """Levanta ``ValueError`` quando ``diretorio`` vem com ``retomada``, que já define onde gravar.

    Vale nos ``*_download`` em que ``diretorio`` é só a pasta da chamada (os HTMLs ou o JSON bruto): com
    ``retomada``, o resultado vai para a pasta dela, e o ``diretorio`` ficaria sem nada. ``diretorio=""`` conta
    como ausente, como no ``diretorio or download_path`` desses métodos.
    """
    if diretorio and retomada is not None:
        raise ValueError("Use retomada ou diretorio, não os dois: a retomada já define onde gravar.")


def baixar_com_retomada(
    inp: BaseModel,
    *,
    tribunal: str,
    metodo: str,
    baixar: Callable[[Retomada | None], _Brutos],
    opcoes: OpcoesDaPasta | None = None,
) -> _Brutos | str:
    """Executa ``baixar(retomada)``; devolve o retorno de ``baixar`` sem pasta, ou o caminho da pasta com ela.

    As ``opcoes`` são as de :class:`OpcoesDaPasta` (``unidade`` e ``identidade``), repassadas a :func:`abrir_retomada`.
    """
    opcoes = opcoes or OpcoesDaPasta()
    with abrir_retomada(
        inp, tribunal=tribunal, metodo=metodo, unidade=opcoes.unidade, identidade=opcoes.identidade
    ) as retomada:
        brutos = baixar(retomada)
    return brutos if retomada is None else str(retomada.pasta)


def _blocos_do_banco(conn: sqlite3.Connection, tabela: str | None) -> Iterator[bytes]:
    partes = conn.execute("SELECT chave, ordem FROM partes ORDER BY ordem_aparicao ASC").fetchall()
    for chave, ordem_json in partes:
        ordem: list[int] = json.loads(ordem_json) if ordem_json else []
        if tabela is None:
            linhas = conn.execute(
                "SELECT numero, dados FROM unidades WHERE parte = ? AND ordem_tabela = 0", (chave,)
            ).fetchall()
        else:
            linhas = conn.execute(
                "SELECT numero, dados FROM unidades WHERE parte = ? AND tabela = ?", (chave, tabela)
            ).fetchall()
        por_numero = {int(numero): bytes(dados) for numero, dados in linhas}
        for numero in _na_ordem(por_numero, ordem):
            yield por_numero[numero]


def _juntar_do_banco(banco: Path, tabela: str | None, vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    with contextlib.closing(_conectar_ro(banco)) as conn:
        return _tabelas.juntar(_blocos_do_banco(conn, tabela), vazia)


def _banco_para_ler(caminho: PastaDeRetomada, *, tribunal: str, metodo: str) -> Path:
    """Confere o banco de ``caminho`` antes da leitura, sem gravar nem apagar nada."""
    pasta = Path(caminho)
    banco = pasta / BANCO
    if not banco.is_file():
        raise ValueError(f"{pasta} não é uma pasta de retomada: falta o {BANCO}.")
    try:
        with contextlib.closing(_conectar_ro(banco)) as conn:
            meta = _ler_meta(conn)
            formato = meta["formato"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError, sqlite3.Error) as exc:
        raise PastaRecusadaError(f"Banco de retomada corrompido em {banco}: {descrever_erro(exc)}") from exc
    if formato != FORMATO:
        raise PastaRecusadaError(f"A pasta {pasta} é de outro formato de retomada ({formato}).")
    identidade = meta.get("identidade")
    if not isinstance(identidade, dict):
        raise PastaRecusadaError(f"Banco de retomada corrompido em {banco}: identidade ausente ou inválida.")
    gravada = (identidade.get("tribunal"), identidade.get("metodo"))
    if gravada != (tribunal, metodo):
        raise PastaRecusadaError(
            f"A pasta de retomada {pasta} guarda a coleta de {gravada[0]}.{gravada[1]}, e esta leitura é a de "
            f"{tribunal}.{metodo}; leia-a pelo método que a gravou. Nada foi apagado."
        )
    return banco


def tabela_da_retomada(
    brutos: list[Any] | PastaDeRetomada, ler: Callable[[list[Any]], pd.DataFrame], *, tribunal: str, metodo: str
) -> pd.DataFrame:
    """Devolve ``ler(brutos)`` sem retomada, ou junta as tabelas da pasta gravada."""
    if not isinstance(brutos, (str, os.PathLike)):
        return ler(brutos)
    banco = _banco_para_ler(brutos, tribunal=tribunal, metodo=metodo)
    return _juntar_do_banco(banco, None, lambda: ler([]))


def tabelas_da_retomada(
    caminho: PastaDeRetomada, vazias: Mapping[str, Callable[[], pd.DataFrame]], *, tribunal: str, metodo: str
) -> dict[str, pd.DataFrame]:
    """Lê todas as tabelas nomeadas de uma pasta multi-tabela (como ``cpopg`` do TJSP)."""
    banco = _banco_para_ler(caminho, tribunal=tribunal, metodo=metodo)
    with contextlib.closing(_conectar_ro(banco)) as conn:
        return {nome: _tabelas.juntar(_blocos_do_banco(conn, nome), vazia) for nome, vazia in vazias.items()}
