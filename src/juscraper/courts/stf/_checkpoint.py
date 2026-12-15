"""Pasta antiga da retomada do STF (``version`` 1), lida e retomada até a 0.8.0.

Legado: a coleta nova grava no formato comum (:mod:`._coleta`, pelo motor de
:mod:`juscraper.utils.pagination.retomada`). Este módulo só continua a pasta
gravada antes dele, com ``DeprecationWarning`` (:func:`pasta_legada`), e sai na
0.8.0 junto de :mod:`._collection`. A trava é a do motor.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from ...core.exceptions import PastaRecusadaError
from ...utils.pagination.retomada import MANIFESTO, TravaDaPasta, travar_pasta
from . import download
from ._coleta import document_ids

AVISO_PASTA_LEGADA = (
    "STF: a pasta de retomada {pasta} está no formato antigo do STF, que esta versão ainda lê e retoma, até a "
    "0.8.0, quando o suporte a ele sai. Conclua nela esta coleta; a próxima, em pasta nova ou vazia, usa o "
    "formato comum da retomada."
)


def pasta_legada(pasta: str | os.PathLike[str] | None) -> bool:
    """Se ``pasta`` guarda o checkpoint antigo do STF.

    É o manifesto sem ``formato``, com ``version`` e ``root`` ou
    ``reference_time``. O manifesto ilegível não é do formato antigo: a pasta vai ao motor comum,
    que a recusa como corrompida.
    """
    if pasta is None:
        return False
    try:
        manifesto = json.loads((Path(pasta) / MANIFESTO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(manifesto, dict) or "formato" in manifesto:
        return False
    # O manifesto do Falcão também tem ``version``, mas não ``root`` nem ``reference_time``.
    return "version" in manifesto and ("root" in manifesto or "reference_time" in manifesto)


def utc_now() -> str:
    """Carimba observações em UTC com precisão de milissegundos."""
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Record(BaseModel):
    """Recusa campos desconhecidos e coerções no manifesto."""

    model_config = ConfigDict(extra="forbid", strict=True)


class Page(Record):
    """Identifica a página imutável pelo arquivo e pelo checksum."""

    file: str = Field(pattern=r"^[a-f0-9]{32}\.json$")
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    number: int = Field(ge=1)
    count: int = Field(ge=0)


class Attempt(Record):
    """Separa páginas de tentativas que não podem ser unidas."""

    started_at: str
    total_before: int = Field(ge=0)
    pages: list[Page] = Field(default_factory=list)
    total_after: int | None = Field(default=None, ge=0)
    completed_at: str | None = None


class Window(Record):
    """Registra cobertura e tentativas de um intervalo ou residual sem data.

    Os limites são ``date``; no manifesto, o pydantic os grava e lê como
    ``AAAA-MM-DD`` e recusa outro texto na retomada.
    """

    lower: date | None = None
    upper: date | None = None
    missing: bool = False
    total_before: int | None = Field(default=None, ge=0)
    total_after: int | None = Field(default=None, ge=0)
    observed_at: str | None = None
    completed_at: str | None = None
    children: list[Window] = Field(default_factory=list)
    attempts: list[Attempt] = Field(default_factory=list)


class Manifest(Record):
    """Vincula páginas à consulta e à referência temporal da ordenação."""

    version: Literal[1]
    identity: dict
    reference_time: str
    root: Window


# O Windows não abre pasta com ``os.open`` (``PermissionError``) nem tem ``fsync``
# de pasta; lá a renomeação já fica no diário do NTFS, e não há o que sincronizar.
_PASTA_SINCRONIZA = sys.platform != "win32"


def _sync_directory(path: Path) -> None:
    """Leva ao disco a entrada da pasta (arquivo novo ou renomeado), onde o sistema deixa."""
    if not _PASTA_SINCRONIZA:
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Checkpoint:
    """Persiste páginas antes do manifesto, com uma única escrita por diretório."""

    def __init__(self, directory: str | Path | None, *, identity: dict) -> None:
        self.directory = Path(directory) if directory is not None else None
        self.memory: dict[str, list[dict]] = {}
        self.manifest = Manifest(version=1, identity=identity, reference_time=utc_now(), root=Window())
        self._lock: TravaDaPasta | None = None
        if self.directory is None:
            return
        try:
            self._open(self.directory, identity=identity)
        except BaseException:
            self.close()
            raise

    def _open(self, directory: Path, *, identity: dict) -> None:
        """Retoma a pasta com o manifesto da mesma busca; a vazia ou ausente começa uma coleta nova."""
        path = directory / MANIFESTO
        directory.mkdir(parents=True, exist_ok=True)
        _sync_directory(directory.parent)
        # Antes da trava, para não criar o .lock na pasta alheia.
        if not path.exists() and any(p.name != ".lock" for p in directory.iterdir()):
            raise ValueError(
                "A pasta de retomada tem arquivos que não são de uma coleta do STF; use uma pasta vazia ou nova."
            )
        self._lock = travar_pasta(directory)  # a trava do motor comum: termina também quando o processo morre
        # Com a trava, ninguém mais grava na pasta: o manifesto decide se retoma.
        if path.exists():
            try:
                self._carregar_manifesto(path, identity)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise PastaRecusadaError(
                    f"A pasta de retomada guarda outra busca ou tem o checkpoint corrompido: {exc}"
                ) from exc
        else:
            self.save()

    def _carregar_manifesto(self, path: Path, identity: dict) -> None:
        """Lê o manifesto da retomada e confere identidade, horário de referência e janelas."""
        self.manifest = Manifest.model_validate_json(path.read_text(encoding="utf-8"))
        if self.manifest.identity != identity:
            raise ValueError("Checkpoint incompatível com a consulta ou contrato atual.")
        datetime.fromisoformat(self.manifest.reference_time)
        self._validate(self.manifest.root)
        self.validate_completed_ids(self.manifest.root)

    def _validate(self, window: Window) -> None:
        self._validar_limites(window)
        if window.children:
            self._validate_partition(window)
        for tentativa in window.attempts:
            self._validar_paginas_tentativa(tentativa)
        for filha in window.children:
            self._validate(filha)
        if window.completed_at:
            self._validar_janela_concluida(window)

    @staticmethod
    def _validar_limites(janela: Window) -> None:
        if janela.lower and janela.upper and janela.lower > janela.upper:
            raise ValueError("Intervalo de checkpoint invertido.")
        if janela.missing and (janela.lower or janela.upper or janela.children):
            raise ValueError("Residual de checkpoint com intervalo ou filhos.")

    def _validar_paginas_tentativa(self, tentativa: Attempt) -> None:
        identidades: set[tuple[str, str]] = set()
        numeros = set()
        for pagina in tentativa.pages:
            registros = self.read(pagina)
            ids = document_ids(registros, self.manifest.identity["base"])
            if identidades.intersection(ids) or pagina.number in numeros:
                raise ValueError("Páginas duplicadas no checkpoint.")
            identidades.update(ids)
            numeros.add(pagina.number)
        if tentativa.completed_at:
            self._validate_attempt(tentativa)
            if self.manifest.identity["pages"] is None and len(identidades) != tentativa.total_before:
                raise ValueError("Tentativa concluída com páginas faltantes.")

    @staticmethod
    def _validar_janela_concluida(janela: Window) -> None:
        if janela.total_before is None or janela.total_before != janela.total_after:
            raise ValueError("Janela concluída com contagens diferentes.")
        if janela.children:
            if not all(filha.completed_at for filha in janela.children):
                raise ValueError("Janela concluída com filhos incompletos.")
            if sum(filha.total_after or 0 for filha in janela.children) != janela.total_after:
                raise ValueError("Partição com contagens inconsistentes.")
        elif not janela.attempts or not janela.attempts[-1].completed_at:
            raise ValueError("Janela concluída sem tentativa concluída.")
        elif janela.attempts[-1].total_after != janela.total_after:
            raise ValueError("Janela e tentativa com contagens diferentes.")

    def _completed_rows(self, window: Window) -> Iterator[dict]:
        if window.children:
            for child in window.children:
                yield from self._completed_rows(child)
        elif window.completed_at:
            yield from self.rows(window)

    def validate_completed_ids(self, window: Window) -> None:
        """Impede concluir ou retomar janelas com identidades repetidas."""
        seen: set[tuple[str, str]] = set()
        for row in self._completed_rows(window):
            identity = (row["base"], row["id"])
            if identity in seen:
                raise ValueError("IDs de documentos STF duplicados entre janelas concluídas.")
            seen.add(identity)

    def _validate_partition(self, window: Window) -> None:
        if window.total_before is None or any(attempt.completed_at for attempt in window.attempts):
            raise ValueError("Partição sem contagem ou com tentativa concluída.")
        if len(window.children) != 2:
            raise ValueError("Partição de checkpoint inválida.")
        self._validar_cobertura_particao(window, *window.children)

    @staticmethod
    def _validar_cobertura_particao(janela: Window, esquerda: Window, direita: Window) -> None:
        """Exige cobertura contígua, exceto para o filho residual sem data."""
        if not esquerda.lower or not esquerda.upper:
            raise ValueError("Partição sem limites.")
        if direita.missing:
            return
        if not direita.lower or not direita.upper or esquerda.missing:
            raise ValueError("Partição sem limites.")
        if esquerda.upper + timedelta(days=1) != direita.lower:
            raise ValueError("Partição com lacuna ou sobreposição.")
        if (janela.lower and janela.lower != esquerda.lower) or (janela.upper and janela.upper != direita.upper):
            raise ValueError("Partição não cobre os limites da janela.")

    def _validate_attempt(self, attempt: Attempt) -> None:
        size = self.manifest.identity["page_size"]
        requested = self.manifest.identity["pages"]
        n_pags = (attempt.total_before + size - 1) // size
        numbers = list(range(1, n_pags + 1)) if requested is None else [p for p in requested if p <= n_pags]
        # Checkpoint gravado antes do corte ao total traz também as páginas vazias além dele.
        aceitas = (numbers, requested)
        if attempt.total_after != attempt.total_before or [page.number for page in attempt.pages] not in aceitas:
            raise ValueError("Tentativa concluída com contagens ou páginas inconsistentes.")
        for page in attempt.pages:
            offset = (page.number - 1) * size
            expected = max(0, min(size, download.MAX_REGISTROS - offset, attempt.total_before - offset))
            if page.count != expected:
                raise ValueError("Página de checkpoint incompleta.")

    def _write(self, path: Path, data: bytes) -> None:
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _sync_directory(path.parent)

    def save(self) -> None:
        """Persiste e substitui o manifesto atomicamente."""
        if self.directory is None:
            return
        temporary = self.directory / f"manifest-{uuid4().hex}.tmp"
        self._write(temporary, self.manifest.model_dump_json(indent=2).encode("utf-8"))
        temporary.replace(self.directory / MANIFESTO)
        _sync_directory(self.directory)

    def page(self, rows: list[dict], number: int) -> Page:
        """Persiste uma página imutável antes de incorporá-la ao progresso."""
        name = f"{uuid4().hex}.json"
        data = json.dumps(rows, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if self.directory is None:
            self.memory[name] = rows
        else:
            self._write(self.directory / name, data)
        return Page(file=name, sha256=hashlib.sha256(data).hexdigest(), number=number, count=len(rows))

    def read(self, page: Page) -> list[dict]:
        """Confere o checksum antes de consumir uma página persistida."""
        if self.directory is None:
            return self.memory[page.file]
        path = self.directory / page.file
        if path.is_symlink():
            raise ValueError("Página de checkpoint não pode ser link simbólico.")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != page.sha256:
            raise ValueError("Checksum de página inválido.")
        rows = json.loads(data)
        if not isinstance(rows, list) or len(rows) != page.count or any(not isinstance(row, dict) for row in rows):
            raise ValueError("Conteúdo de página inválido.")
        return rows

    def rows(self, window: Window) -> Iterator[dict]:
        """Lê apenas a tentativa concluída de cada folha."""
        if not window.completed_at:
            raise ValueError("Coleta incompleta.")
        if window.children:
            for child in window.children:
                yield from self.rows(child)
        else:
            for page in window.attempts[-1].pages:
                yield from self.read(page)

    def close(self) -> None:
        """Libera o bloqueio do diretório sem apagar o checkpoint."""
        if self._lock is not None:
            self._lock.close()
            self._lock = None
