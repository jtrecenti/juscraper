"""Coleta retomável: cada unidade lida vai para a pasta, e a mesma chamada continua de onde parou.

Motor único da retomada (``retomada="pasta"``) para todos os métodos públicos com mais de uma requisição.
:class:`Retomada` grava e lê as unidades e o estado de cada parte da pasta aberta; :func:`abrir_retomada` e
:func:`baixar_com_retomada` abrem a pasta do ``*_download``. O esquema do banco, a trava, a abertura conferida da
pasta e a leitura da pasta fechada ficam em :mod:`.pasta`.
"""
from __future__ import annotations

import copy
import json
import sqlite3
from collections.abc import Callable, Generator, Hashable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

import pandas as pd

from ...common.identidade import identidade_da_busca
from ...core.download import ErroDeGravacaoError
from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro, repetir_resolve
from . import _tabelas
from .chaves import chave_canonica, chave_da_parte, chaves_canonicas
from .pasta import UNIDADES, abrir_pasta, juntar_do_banco

if TYPE_CHECKING:
    from pydantic import BaseModel

    from .conferencia import ItensDaPagina

_Brutos = TypeVar("_Brutos")


class Chamada(NamedTuple):
    """O método público que roda o lote, para o aviso e a pasta da retomada, e o tribunal dele.

    Attributes:
        tribunal: Sigla, para a pasta e as mensagens da retomada.
        metodo: Nome qualificado do método público (``"Raspador.baixar"``),
            ou só o endpoint (``"baixar"``).
    """

    tribunal: str
    metodo: str

    @property
    def endpoint(self) -> str:
        """O nome do método sem a classe: ``"Raspador.baixar"`` vira ``"baixar"``."""
        return self.metodo.rsplit(".", 1)[-1]


SEM_CHAMADA = Chamada("", "")
"""A :class:`Chamada` da coleta sem pasta de retomada, que não precisa dizer tribunal nem método."""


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


class _Parte(NamedTuple):
    """A linha de uma parte na tabela ``partes``; a parte ainda não registrada tem tudo vazio."""

    n_pags: int | None = None
    n_resultados: int | None = None
    filhas: list[str | None] | None = None
    concluida: bool = False


#: O ``COUNT`` e o ``DELETE`` das unidades de cada descarte: só a parte, a parte e as subpartes, a pasta inteira.
#: O prefixo das subpartes se compara literal (``substr``): no ``LIKE``, o ``_`` e o ``%`` do nome casariam qualquer
#: caractere, e a caixa das letras ASCII não contaria, alcançando as subpartes de outra parte.
_DESCARTES = {
    "parte": (
        "SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0 AND parte = ?",
        "DELETE FROM unidades WHERE parte = ?",
    ),
    "subpartes": (
        "SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0 AND (parte = ? OR substr(parte, 1, ?) = ?)",
        "DELETE FROM unidades WHERE parte = ? OR substr(parte, 1, ?) = ?",
    ),
    "pasta": ("SELECT COUNT(*) FROM unidades WHERE ordem_tabela = 0", "DELETE FROM unidades"),
}


def _descartar_na_transacao(conn: sqlite3.Connection, chave: str, *, incluir_subpartes: bool) -> int:
    parametros: tuple[str | int, ...]
    if not incluir_subpartes:
        caso, parametros = "parte", (chave,)
    elif chave:
        caso, parametros = "subpartes", (chave, len(chave) + 1, f"{chave}/")
    else:
        caso, parametros = "pasta", ()
    contar, apagar = _DESCARTES[caso]
    n = int(conn.execute(contar, parametros).fetchone()[0])
    if n:
        conn.execute(apagar, parametros)
    if caso == "subpartes":
        conn.execute("DELETE FROM partes WHERE substr(chave, 1, ?) = ?", parametros[1:])
        conn.execute("UPDATE partes SET filhas = NULL, concluida = 0 WHERE chave = ?", (chave,))
    elif caso == "pasta":
        conn.execute("DELETE FROM partes WHERE chave != ''")
        conn.execute("UPDATE partes SET n_pags = NULL, n_resultados = NULL, filhas = NULL, concluida = 0")
    return n


class Retomada:
    """Pasta de uma coleta retomável, aberta e travada, ou uma parte dela (:meth:`parte`).

    As partes dividem a mesma :class:`~juscraper.utils.pagination.pasta.PastaAberta`; cada uma lê e grava só as
    unidades e o estado da própria chave (``janela`` a estende, sem criar outra parte).
    """

    def __init__(
        self,
        pasta: Path,
        identidade: dict[str, Any],
        fins_abertos: dict[str, str] | None = None,
        *,
        unidade: str = "pagina",
    ) -> None:
        """Abre ou cria o banco SQLite em ``pasta``, trava-a e confere a identidade da busca."""
        self._estado = abrir_pasta(pasta, identidade, dict(fins_abertos or {}), unidade)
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
        return {
            int(numero): PaginaGravada(
                n_itens=n_itens,
                chaves=tuple(chave_canonica(c) for c in json.loads(chaves)),
                motivo=motivo,
                cursor=None if cursor is None else json.loads(cursor),
            )
            for numero, n_itens, chaves, motivo, cursor in linhas
        }

    def valores_gravados(self, numero: int, coluna: str, tabela: str | None = None) -> list[Any]:
        """Os valores de ``coluna`` em todas as linhas da tabela ``tabela`` (sem ela, a primeira) da unidade ``numero``.

        Vazio se a unidade não foi gravada, ou se a tabela não existe ou não tem a coluna. Lê só o JSON
        da tabela, sem montar o DataFrame.
        """
        linha = self._estado.db().execute(
            "SELECT dados FROM unidades WHERE parte = ? AND numero = ? "
            "AND (tabela = ? OR (? IS NULL AND ordem_tabela = 0))",
            (self._chave(), numero, tabela, tabela),
        ).fetchone()
        return [] if linha is None else _tabelas.valores_da_coluna(bytes(linha[0]), coluna)

    def tabela_gravada(self, numero: int) -> pd.DataFrame | None:
        """A primeira tabela da unidade ``numero`` desta parte; ``None`` se a unidade não foi gravada."""
        linha = self._estado.db().execute(
            "SELECT dados FROM unidades WHERE parte = ? AND numero = ? AND ordem_tabela = 0",
            (self._chave(), numero),
        ).fetchone()
        return None if linha is None else _tabelas.tabela_de_bytes(bytes(linha[0]))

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
        conn = self._estado.db()
        with conn:
            return _descartar_na_transacao(conn, self._chave(janela), incluir_subpartes=incluir_subpartes)

    def descartar_unidade(self, numero: int) -> None:
        """Remove a unidade ``numero`` desta parte, para que a coleta a peça de novo."""
        conn = self._estado.db()
        with conn:
            conn.execute("DELETE FROM unidades WHERE parte = ? AND numero = ?", (self._chave(), numero))

    def retomar_cursor(self) -> tuple[int, object] | None:
        """``(unidade_seguinte, cursor)`` de onde a busca por cursor continua; ``None`` se concluída."""
        if self.concluida:
            return None
        ultima = self._estado.db().execute(
            "SELECT numero, cursor FROM unidades WHERE parte = ? AND ordem_tabela = 0 ORDER BY numero DESC LIMIT 1",
            (self._chave(),),
        ).fetchone()
        if ultima is None:
            return 1, None
        numero, cursor = ultima
        if cursor is None:
            self.concluir()
            return None
        return int(numero) + 1, json.loads(cursor)

    # ------------------------------------------------------------------ estado da parte

    def _ler_parte(self, janela: str | None = None) -> _Parte:
        linha = self._estado.db().execute(
            "SELECT n_pags, n_resultados, filhas, concluida FROM partes WHERE chave = ?", (self._chave(janela),)
        ).fetchone()
        if linha is None:
            return _Parte()
        n_pags, n_resultados, filhas, concluida = linha
        return _Parte(n_pags, n_resultados, None if filhas is None else json.loads(filhas), bool(concluida))

    def _atualizar_parte(self, janela: str | None, sql: str, *valores: object) -> None:
        """Roda o ``UPDATE partes ... WHERE chave = ?`` desta parte (ou ``janela``), criando a linha se for nova."""
        chave = self._chave(janela)
        conn = self._estado.db()
        with conn:
            self._estado.garantir_parte(chave)
            conn.execute(sql, (*valores, chave))

    @property
    def totais(self) -> tuple[int, int | None] | None:
        """``(n_pags, n_resultados)`` da última sessão desta parte; ``None`` se não registrado."""
        parte = self._ler_parte()
        return None if parte.n_pags is None else (int(parte.n_pags), parte.n_resultados)

    def total(self, janela: str | None = None) -> int | None:
        """Total de resultados gravado para esta parte (ou ``janela``); ``None`` se não visitada."""
        return self._ler_parte(janela).n_resultados

    def registrar_totais(self, n_pags: int | None, n_resultados: int | None, *, janela: str | None = None) -> None:
        """Grava ``n_pags`` e ``n_resultados`` desta parte sem descartar unidades."""
        self._atualizar_parte(
            janela, "UPDATE partes SET n_pags = ?, n_resultados = ? WHERE chave = ?", n_pags, n_resultados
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
            ant_pags, ant_res, *_ = self._ler_parte(janela)
            mudou = (
                (ant_pags is not None and n_pags is not None and (ant_pags, ant_res) != (n_pags, n_resultados))
                or (ant_res is not None and n_resultados is not None and ant_res != n_resultados)
            )
            descartadas = _descartar_na_transacao(conn, chave, incluir_subpartes=limpar_subpartes) if mudou else 0
            conn.execute(
                "UPDATE partes SET n_pags = COALESCE(?, n_pags), n_resultados = ? WHERE chave = ?",
                (n_pags, n_resultados, chave),
            )
        return ant_res, descartadas

    def ordenar(self, ordem: list[int]) -> None:
        """Registra a ordem das páginas pedidas quando não é crescente."""
        valor = None if ordem == sorted(ordem) else json.dumps(ordem)
        self._atualizar_parte(None, "UPDATE partes SET ordem = ? WHERE chave = ?", valor)

    def filhas(self, janela: str | None = None) -> list[str | None] | None:
        """Listas ou janelas filhas gravadas nesta parte (ou ``janela``); ``None`` se não registradas."""
        return self._ler_parte(janela).filhas

    def registrar_filhas(self, filhas: list[str | None], *, janela: str | None = None) -> None:
        """Registra as listas do índice ou janelas filhas desta parte (ou ``janela``)."""
        self._atualizar_parte(
            janela, "UPDATE partes SET filhas = ? WHERE chave = ?", json.dumps(filhas, ensure_ascii=False)
        )

    @property
    def concluida(self) -> bool:
        """``True`` se :meth:`concluir` marcou esta parte como terminada."""
        return self._ler_parte().concluida

    def concluir(self) -> None:
        """Marca esta parte como concluída: a retomada não a pede de novo."""
        self._atualizar_parte(None, "UPDATE partes SET concluida = 1 WHERE chave = ?")

    # ------------------------------------------------------------------ metadados da pasta

    def anotar(self, valor: object, *, janela: str | None = None) -> None:
        """Grava ``valor`` (JSON) como a anotação desta parte (ou ``janela``), lida por :meth:`anotacao`."""
        self._estado.gravar_meta(**{f"anotacao:{self._chave(janela)}": valor})

    def anotacao(self, janela: str | None = None) -> object:
        """A anotação gravada por :meth:`anotar` nesta parte (ou ``janela``); ``None`` sem ela."""
        return self._estado.ler_meta(f"anotacao:{self._chave(janela)}")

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

        def ler() -> pd.DataFrame:
            try:
                return juntar_do_banco(pasta, vazia or pd.DataFrame)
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


# ---------------------------------------------------------------------- fachada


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
