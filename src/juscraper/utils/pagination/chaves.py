"""Chaves da retomada: forma canônica de itens, janelas e listas."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field

from .conferencia import SEM_IDENTIFICADOR, ItensDaPagina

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


@dataclass(frozen=True)
class PaginaGravada:
    """Resumo de uma unidade concluída (sem carregar os bytes da tabela)."""

    n_itens: int | None
    chaves: tuple[Hashable, ...]
    motivo: str | None = None
    cursor: object = None


@dataclass
class ChavesDaDivisao:
    """As chaves já vistas numa coleta: as das janelas e listas anteriores e as da lista em curso, por passada.

    As anteriores eliminam o item que reaparece; as da lista em curso, só com repasse (``repassa``). ``None`` e
    ``""`` (item sem identificador) nunca contam como vistos nem como repetidos.

    A chave que vem mais vezes numa página do que em qualquer anterior é a cópia que o portal guarda e conta no
    total: não é nova, mas conta nas ``explicadas``. As ``lidas`` contam toda chave, também a repetida.
    """

    anteriores: set[Hashable] = field(default_factory=set)
    # O máximo de vezes que cada chave veio numa página só: tantos resultados do total são dela, com certeza.
    atuais: dict[Hashable, int] = field(default_factory=dict)
    novas: Counter[int] = field(default_factory=Counter)
    explicadas: Counter[int] = field(default_factory=Counter)
    lidas: Counter[int] = field(default_factory=Counter)

    def registrar(self, passada: int, chaves: Iterable[Hashable]) -> list[bool]:
        """Conta as chaves de uma página que a ``passada`` (0 é a primeira) viu antes das outras.

        ``False`` marca a repetida, também a cópia na mesma página.
        """
        manter = []
        na_pagina: Counter[Hashable] = Counter()
        for chave in chaves:
            if chave in SEM_IDENTIFICADOR:
                manter.append(True)
                continue
            na_pagina[chave] += 1
            self.lidas[passada] += 1
            nova = chave not in self.atuais
            if na_pagina[chave] > self.atuais.get(chave, 0):
                self.atuais[chave] = na_pagina[chave]
                self.explicadas[passada] += 1
                self.novas[passada] += nova
            manter.append(nova)
        return manter

    def semear(self, gravadas: Mapping[int, PaginaGravada], n_pags: int) -> None:
        """Conta as chaves das páginas gravadas, em ordem de página, cada uma na passada que o número dela indica."""
        for numero in sorted(gravadas):
            self.registrar((numero - 1) // max(n_pags, 1), gravadas[numero].chaves)

    def filtrar(self, itens: list, chaves: Iterable[Hashable], passada: int = 0, *, repassa: bool = False) -> None:
        """Retira de ``itens`` os de janela anterior e, com ``repassa``, os que a lista em curso já trouxe."""
        chaves = list(chaves)
        manter = self.registrar(passada, chaves)
        if self.anteriores or repassa:
            itens[:] = [
                item for item, chave, nova in zip(itens, chaves, manter, strict=True)
                if (nova or not repassa) and chave not in self.anteriores
            ]

    def fechar_janela(self) -> None:
        """Passa as chaves da lista em curso para as anteriores."""
        self.anteriores.update(self.atuais)
        self.atuais.clear()
        self.novas.clear()
        self.explicadas.clear()
        self.lidas.clear()

    def distintas_ate(self, passada: int) -> int:
        """Quantas chaves distintas as passadas de 0 a ``passada`` viram."""
        return sum(self.novas[k] for k in range(passada + 1))

    def explicadas_ate(self, passada: int) -> int:
        """Quantos resultados do total as passadas de 0 a ``passada`` explicam: as chaves distintas e as cópias."""
        return sum(self.explicadas[k] for k in range(passada + 1))

    def encerra(self, passada: int, total: int) -> bool:
        """Se a ``passada`` extra não precisa vir: o ``total`` está explicado, ou as duas últimas não somaram nada.

        Uma só passada extra sem item novo pode ser acaso, quando falta pouco: cada uma pede as páginas de uma ordem
        sorteada. Depois de duas seguidas, o portal não serve o que falta.
        """
        sem_ganho = passada > 2 and not self.novas[passada - 1] and not self.novas[passada - 2]
        return sem_ganho or self.explicadas_ate(passada - 1) >= total
