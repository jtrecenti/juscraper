"""Chaves da retomada: forma canônica de itens, janelas e listas."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Hashable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .conferencia import ItensDaPagina

LIMITE_DA_CHAVE = 128
"""Caracteres da chave canônica mantida como texto; acima disso vira ``sha256:<hex>``."""


def chave_canonica(chave: Hashable) -> Hashable:
    """Normaliza a chave de um item para gravar no banco da retomada.

    Inteiros e textos curtos ficam como estão; chaves longas (uma ementa
    inteira, por exemplo) viram ``sha256:<hex>``, estável entre processos.
    """
    if chave is None or isinstance(chave, int):
        return chave
    texto = chave if isinstance(chave, str) else json.dumps(chave, ensure_ascii=False, sort_keys=True, default=str)
    if len(texto) <= LIMITE_DA_CHAVE:
        return texto
    return f"sha256:{hashlib.sha256(texto.encode('utf-8')).hexdigest()}"


def chaves_canonicas(lidos: ItensDaPagina | None) -> tuple[int, list[Hashable]] | None:
    """``(n_itens, chaves)`` com as chaves convertidas por :func:`chave_canonica`."""
    if lidos is None:
        return None
    n_itens, chaves = lidos
    return n_itens, [chave_canonica(chave) for chave in chaves]


def chave_da_janela(inicio: str | None, fim: str | None) -> str:
    """Identificador textual de uma janela de datas: ``AAAA-MM-DD_AAAA-MM-DD``."""
    return f"{inicio or ''}_{fim or ''}"


def chave_da_parte(nome: str) -> str:
    """Normaliza o nome de uma parte para que ``/`` só separe níveis de hierarquia."""
    limpo = nome.replace("/", "_").strip()
    return limpo or "_"


def chaves_das_listas(nomes: list[str]) -> list[str]:
    """Chaves únicas para as listas de um índice, estáveis mesmo se a ordem mudar."""
    simples = [chave_da_parte(nome) for nome in nomes]
    nomes_por_chave: dict[str, set[str]] = {}
    for nome, chave in zip(nomes, simples, strict=True):
        nomes_por_chave.setdefault(chave, set()).add(nome)
    chaves: list[str] = []
    usadas: set[str] = set()
    for posicao, (nome, base) in enumerate(zip(nomes, simples, strict=True)):
        chave = base
        if len(nomes_por_chave[chave]) > 1:
            chave = f"{chave}-{hashlib.sha256(nome.encode('utf-8')).hexdigest()[:8]}"
        if chave in usadas:
            chave = f"{chave}-{posicao + 1}"
        usadas.add(chave)
        chaves.append(chave)
    return chaves


@dataclass
class ChavesDaDivisao:
    """As chaves das janelas e das listas anteriores eliminam itens; as da lista em curso, não."""

    anteriores: set[Hashable] = field(default_factory=set)
    atuais: set[Hashable] = field(default_factory=set)

    def filtrar(self, itens: list, chaves: list[Hashable], manter: list[bool] | None = None) -> None:
        """Retira de ``itens`` os de janela anterior e os que ``manter`` marca como repetidos na janela."""
        self.atuais.update(chaves)
        if not self.anteriores and manter is None:
            return
        manter = manter or [True] * len(chaves)
        itens[:] = [
            item for item, chave, ok in zip(itens, chaves, manter, strict=True) if ok and chave not in self.anteriores
        ]

    def fechar_janela(self) -> None:
        """Passa as chaves da janela em curso para as anteriores, sem as vazias."""
        self.atuais.difference_update((None, ""))
        self.anteriores.update(self.atuais)
        self.atuais.clear()
