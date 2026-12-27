"""A pasta de ``retomada=`` em disco: a trava, o banco SQLite aberto e conferido, e a leitura do que ele guarda.

A pasta guarda dois arquivos:

- ``retomada.sqlite``: banco SQLite com três tabelas:
  - ``meta``: formato, identidade da busca, unidade de progresso, ``fins_abertos``,
    versão do juscraper e ``fim_divisao``;
  - ``partes``: estado de cada parte/janela (ordem de aparição, ``n_pags``,
    ``n_resultados``, ordem customizada das páginas, ``filhas`` e ``concluida``);
  - ``unidades``: cada unidade gravada (página, item ou busca por cursor), com
    chaves canônicas, motivo de falha, cursor da página seguinte e a tabela em
    JSON com gzip (:mod:`._tabelas`).
- ``.lock``: trava exclusiva contra duas execuções simultâneas na mesma pasta.

Quem grava e lê as unidades e as partes é a :class:`~juscraper.utils.pagination.Retomada`, sobre a
:class:`PastaAberta` daqui.
"""
from __future__ import annotations

import contextlib
import functools
import json
import os
import sqlite3
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from typing import Any, TextIO

if sys.platform == "win32":  # pragma: no cover - Windows
    import msvcrt
else:
    import fcntl

from juscraper.common.sob_demanda import pd

from ...common.avisos import avisar, listar_com_resto
from ...common.identidade import atualizar_busca_gravada, diferencas_da_busca, renomear_campos
from ...core.exceptions import PastaRecusadaError
from ...core.failures import descrever_erro
from . import _tabelas

BANCO = "retomada.sqlite"
TRAVA = ".lock"
FORMATO = 1

PastaDeRetomada = str | os.PathLike[str]

UNIDADES: dict[str, tuple[str, str, str]] = {
    "pagina": ("página", "páginas", "as"),
    "item": ("item", "itens", "os"),
    "cursor": ("busca", "buscas", "as"),
}

#: Cria as tabelas e as esvazia: a busca nova pode começar na pasta de outra que não chegou a ter progresso.
_BANCO_VAZIO = """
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
DELETE FROM meta;
DELETE FROM partes;
DELETE FROM unidades;
"""


# ---------------------------------------------------------------------- trava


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


def travar_pasta(pasta: Path, *, descricao: str = "de retomada") -> TravaDaPasta:
    """Trava ``pasta`` contra outra execução; levanta ``PastaRecusadaError`` se já estiver em uso.

    ``descricao`` diz na mensagem que pasta é: a de retomada ou a do cache de arquivos.
    """
    arquivo = (pasta / TRAVA).open("a", encoding="utf-8")
    try:
        return TravaDaPasta(arquivo)
    except OSError as exc:
        arquivo.close()
        raise PastaRecusadaError(f"A pasta {descricao} {pasta} já está em uso por outra execução.") from exc


def arquivos_alheios(pasta: Path) -> list[str]:
    """Arquivos que impedem iniciar uma retomada em ``pasta`` sem banco; vazio na pasta livre."""
    if not pasta.is_dir():
        return []
    sobras = {TRAVA, f"{BANCO}-wal", f"{BANCO}-shm", f"{BANCO}-journal"}
    return sorted(item.name for item in pasta.iterdir() if item.name not in sobras)


# ---------------------------------------------------------------------- metadados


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


def _corrompido(banco: Path, detalhe: str) -> PastaRecusadaError:
    """A recusa do banco que não se lê como banco de retomada."""
    return PastaRecusadaError(f"Banco de retomada corrompido em {banco}: {detalhe}")


def _ler_meta(conn: sqlite3.Connection, chave: str) -> object:
    linha = conn.execute("SELECT valor FROM meta WHERE chave = ?", (chave,)).fetchone()
    return None if linha is None else json.loads(linha[0])


def _meta_conferida(conn: sqlite3.Connection, pasta: Path) -> dict[str, Any]:
    """Os metadados do banco de ``pasta``, recusando o corrompido e o de outro formato, que pode ter outros campos."""
    try:
        linhas = conn.execute("SELECT chave, valor FROM meta").fetchall()
        meta = {str(chave): json.loads(valor) for chave, valor in linhas}
        formato = meta["formato"]
    except (OSError, KeyError, TypeError, json.JSONDecodeError, sqlite3.Error) as exc:
        raise _corrompido(pasta / BANCO, descrever_erro(exc)) from exc
    if formato != FORMATO:
        raise PastaRecusadaError(f"A pasta {pasta} é de outro formato de retomada ({formato}).")
    if not isinstance(meta.get("identidade"), dict) or meta.get("unidade") not in UNIDADES:
        raise _corrompido(pasta / BANCO, "metadados inválidos.")
    return meta


def _meta_da_pasta(pasta: PastaDeRetomada | None, chave: str) -> object:
    """O metadado ``chave`` da ``pasta`` fechada; ``None`` sem banco legível."""
    if pasta is None or not (banco := Path(pasta) / BANCO).is_file():
        return None
    try:
        with contextlib.closing(_conectar_ro(banco)) as conn:
            return _ler_meta(conn, chave)
    except (OSError, json.JSONDecodeError, sqlite3.Error):
        return None


def metodo_da_pasta(pasta: PastaDeRetomada) -> str | None:
    """O método que gravou a pasta (o ``metodo`` da identidade da busca); ``None`` sem banco legível."""
    identidade = _meta_da_pasta(pasta, "identidade")
    metodo = identidade.get("metodo") if isinstance(identidade, dict) else None
    return metodo if isinstance(metodo, str) else None


def fins_abertos_da_pasta(pasta: PastaDeRetomada | None) -> dict[str, str]:
    """Os ``*_fim`` preenchidos com hoje na primeira sessão da ``pasta``; vazio sem banco legível."""
    fins = _meta_da_pasta(pasta, "fins_abertos")
    if not isinstance(fins, dict) or not fins:
        return {}
    identidade = _meta_da_pasta(pasta, "identidade")
    if not isinstance(identidade, dict):
        return {}
    return {str(chave): str(valor) for chave, valor in renomear_campos(identidade, fins).items()}


def anotacao_da_pasta(pasta: PastaDeRetomada) -> object:
    """A anotação da ``pasta`` fechada (:meth:`~juscraper.utils.pagination.Retomada.anotar`, sem janela).

    ``None`` sem anotação ou sem banco legível.
    """
    return _meta_da_pasta(pasta, "anotacao:")


# ---------------------------------------------------------------------- pasta aberta


@dataclass
class PastaAberta:
    """A pasta aberta e travada: a conexão com o banco, a identidade da busca e a unidade de progresso.

    Uma só por :class:`~juscraper.utils.pagination.Retomada` aberta, dividida com todas as partes dela.
    """

    caminho: Path
    identidade: dict[str, Any]
    unidade: str
    conn: sqlite3.Connection | None
    trava: TravaDaPasta

    @property
    def tribunal(self) -> str:
        """Sigla da busca, para as mensagens."""
        return str(self.identidade["tribunal"])

    def db(self) -> sqlite3.Connection:
        """A conexão aberta; levanta ``RuntimeError`` depois de :meth:`fechar`."""
        if self.conn is None:
            raise RuntimeError(f"A pasta de retomada {self.caminho} já foi fechada.")
        return self.conn

    def gravar_meta(self, **itens: Any) -> None:
        """Grava cada item (em JSON) na tabela ``meta``."""
        conn = self.db()
        pares = [(chave, json.dumps(valor, ensure_ascii=False)) for chave, valor in itens.items()]
        with conn:
            conn.executemany("INSERT OR REPLACE INTO meta (chave, valor) VALUES (?, ?)", pares)

    def ler_meta(self, chave: str) -> object:
        """O metadado ``chave``; ``None`` sem ele."""
        return _ler_meta(self.db(), chave)

    def garantir_parte(self, chave: str) -> None:
        """Cria a linha da parte ``chave`` em ``partes``, depois das que já apareceram; a que existe fica igual."""
        self.db().execute(
            # O máximo em subconsulta: no ``FROM``, ele percorreria todas as partes a cada página gravada.
            "INSERT INTO partes (chave, ordem_aparicao) "
            "SELECT :chave, (SELECT COALESCE(MAX(ordem_aparicao), -1) + 1 FROM partes) "
            "WHERE NOT EXISTS (SELECT 1 FROM partes WHERE chave = :chave)",
            {"chave": chave},
        )

    def n_unidades(self) -> int:
        """Quantas unidades a pasta guarda, em todas as partes."""
        return int(self.db().execute("SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0").fetchone()[0])

    def fechar(self) -> None:
        """Consolida o banco (sem os arquivos do WAL) e solta a trava; idempotente."""
        conn, self.conn = self.conn, None
        if conn is None:
            return
        with contextlib.closing(self.trava), contextlib.closing(conn):
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.execute("PRAGMA journal_mode = DELETE")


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


def _inicializar_banco(estado: PastaAberta, fins_abertos: dict[str, str]) -> None:
    estado.db().executescript(_BANCO_VAZIO)
    estado.gravar_meta(
        formato=FORMATO,
        identidade=estado.identidade,
        unidade=estado.unidade,
        fins_abertos=fins_abertos,
        juscraper=_versao(),
    )


def _conferir_banco_existente(estado: PastaAberta, fins_abertos: dict[str, str]) -> None:
    conn = estado.db()
    meta = _meta_conferida(conn, estado.caminho)
    unidade_gravada = meta["unidade"]
    diferencas = diferencas_da_busca(atualizar_busca_gravada(meta["identidade"]), estado.identidade)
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


def _abrir_ou_criar_banco(estado: PastaAberta, *, existia: bool, fins_abertos: dict[str, str]) -> None:
    conn, banco = estado.db(), estado.caminho / BANCO
    if existia and conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'").fetchone():
        _conferir_banco_existente(estado, fins_abertos)
    elif existia and banco.stat().st_size > 0:
        raise _corrompido(banco, "estrutura desconhecida.")
    else:
        _inicializar_banco(estado, fins_abertos)


def abrir_pasta(pasta: Path, identidade: dict[str, Any], fins_abertos: dict[str, str], unidade: str) -> PastaAberta:
    """Trava ``pasta`` e abre ou cria o banco dela, conferindo o formato, a identidade e a unidade da busca.

    Recusa com ``PastaRecusadaError`` a pasta que é arquivo, tem arquivos alheios, está em uso, tem banco
    corrompido ou de outro formato, ou guarda outra busca ou outra unidade.
    """
    _validar_pasta_aberta(pasta, unidade)
    pasta.mkdir(parents=True, exist_ok=True)
    banco = pasta / BANCO
    try:
        with contextlib.ExitStack() as ao_falhar:
            trava = ao_falhar.enter_context(contextlib.closing(travar_pasta(pasta)))
            existia = banco.exists()
            conn = ao_falhar.enter_context(contextlib.closing(sqlite3.connect(banco)))
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            estado = PastaAberta(pasta, identidade, unidade, conn, trava)
            _abrir_ou_criar_banco(estado, existia=existia, fins_abertos=fins_abertos)
            ao_falhar.pop_all()  # aberta: quem fecha a conexão e a trava é PastaAberta.fechar
    except sqlite3.DatabaseError as exc:
        raise _corrompido(banco, descrever_erro(exc)) from exc
    return estado


# ---------------------------------------------------------------------- leitura


def _na_ordem(numeros: Iterable[int], ordem: list[int]) -> list[int]:
    """``numeros`` na ``ordem`` pedida; os que ela não lista vêm depois, em ordem crescente."""
    posicao = {numero: indice for indice, numero in enumerate(ordem)}
    return sorted(numeros, key=lambda numero: posicao.get(numero, numero + len(ordem)))


def _blocos_do_banco(conn: sqlite3.Connection, tabela: str | None) -> Iterator[bytes]:
    partes = conn.execute("SELECT chave, ordem FROM partes ORDER BY ordem_aparicao ASC").fetchall()
    for chave, ordem_json in partes:
        ordem: list[int] = json.loads(ordem_json) if ordem_json else []
        linhas = conn.execute(
            "SELECT numero, dados FROM unidades WHERE parte = ? AND (tabela = ? OR (? IS NULL AND ordem_tabela = 0))",
            (chave, tabela, tabela),
        ).fetchall()
        por_numero = {int(numero): bytes(dados) for numero, dados in linhas}
        for numero in _na_ordem(por_numero, ordem):
            yield por_numero[numero]


def juntar_do_banco(pasta: Path, vazia: Callable[[], pd.DataFrame]) -> pd.DataFrame:
    """Junta a primeira tabela de cada unidade de ``pasta``, na ordem das partes e das páginas pedidas."""
    with contextlib.closing(_conectar_ro(pasta / BANCO)) as conn:
        return _tabelas.juntar(_blocos_do_banco(conn, None), vazia)


@contextlib.contextmanager
def _pasta_para_ler(caminho: PastaDeRetomada, *, tribunal: str, metodo: str) -> Iterator[sqlite3.Connection]:
    """Abre o banco de ``caminho`` só para leitura e confere o formato e a identidade, sem gravar nem apagar nada."""
    pasta = Path(caminho)
    banco = pasta / BANCO
    if not banco.is_file():
        raise ValueError(f"{pasta} não é uma pasta de retomada: falta o {BANCO}.")
    with contextlib.ExitStack() as pilha:
        try:
            conn = pilha.enter_context(contextlib.closing(_conectar_ro(banco)))
            meta = _meta_conferida(conn, pasta)
        except (OSError, sqlite3.Error) as exc:
            raise _corrompido(banco, descrever_erro(exc)) from exc
        gravada = (meta["identidade"].get("tribunal"), meta["identidade"].get("metodo"))
        if gravada != (tribunal, metodo):
            raise PastaRecusadaError(
                f"A pasta de retomada {pasta} guarda a coleta de {gravada[0]}.{gravada[1]}, e esta leitura é a de "
                f"{tribunal}.{metodo}; leia-a pelo método que a gravou. Nada foi apagado."
            )
        yield conn


def tabela_da_retomada(
    brutos: list[Any] | PastaDeRetomada, ler: Callable[[list[Any]], pd.DataFrame], *, tribunal: str, metodo: str
) -> pd.DataFrame:
    """Devolve ``ler(brutos)`` sem retomada, ou junta as tabelas da pasta gravada."""
    if not isinstance(brutos, (str, os.PathLike)):
        return ler(brutos)
    with _pasta_para_ler(brutos, tribunal=tribunal, metodo=metodo) as conn:
        return _tabelas.juntar(_blocos_do_banco(conn, None), lambda: ler([]))


def tabelas_da_retomada(
    caminho: PastaDeRetomada, vazias: Mapping[str, Callable[[], pd.DataFrame]], *, tribunal: str, metodo: str
) -> dict[str, pd.DataFrame]:
    """Lê todas as tabelas nomeadas de uma pasta multi-tabela (como ``cpopg`` do TJSP)."""
    with _pasta_para_ler(caminho, tribunal=tribunal, metodo=metodo) as conn:
        return {nome: _tabelas.juntar(_blocos_do_banco(conn, nome), vazia) for nome, vazia in vazias.items()}
