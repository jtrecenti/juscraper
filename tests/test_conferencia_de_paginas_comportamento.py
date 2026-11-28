"""Gate de comportamento da conferência de páginas: a resposta sem contagem levanta.

Regra (CONTRIBUTING > Contagem de páginas e resultados em HTML > Conferência
de cada resposta): toda resposta é conferida como a página esperada antes de
se ler algo dela; contagem ausente levanta; página pedida dentro do total traz
ao menos um item e não repete outra. O gate de AST
(``test_conferencia_de_paginas_gates.py``) pega as formas escritas mais
comuns de quebrá-la; este pega o comportamento, que o AST não vê
(``max(n, 1)``, ``try/except`` que devolve 1, ``getattr(r, "total", 0)``,
``or default``).

Cada raspador de ``src/juscraper/courts/`` e ``aggregators/`` declara casos em
``tests/<sigla>/_conferencia.py`` (:class:`tests._conferencia.CasoDeConferencia`):
um sample real, uma mutação em memória que tira a contagem ou troca a lista
de itens por página de erro, e a função de contagem ou de download. O sample
como veio passa; a mutação levanta ``PaginaInesperadaError`` (ou o ``erro`` do
caso). Raspador sem casos reprova, salvo em ``EXCECOES``, com o motivo.
"""
from __future__ import annotations

import copy
import importlib
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests._conferencia import CasoDeConferencia

RAIZ_TESTES = Path(__file__).resolve().parent
RAIZ_PACOTE = RAIZ_TESTES.parent / "src" / "juscraper"

_SESSAO_2 = "pendente: sessão 2/3 do #812 (portais HTML, JSF e de laço próprio)"
_SESSAO_3_ESAJ = "pendente: sessão 3/3 do #812 (eSAJ e TJSP show.do)"
_SESSAO_3_PJE = "pendente: sessão 3/3 do #812 (_trf/PJe)"
_SEM_BUSCA_PAGINADA = "sem busca paginada: consulta por processo, listas de códigos ou documento"

# Sigla (pasta em courts/ ou aggregators/) -> motivo de não ter casos.
EXCECOES = {
    "tjap": _SESSAO_2,
    "tjmg": _SESSAO_2,
    "tjpe": _SESSAO_2,
    "tjpr": _SESSAO_2,
    "tjrj": _SESSAO_2,
    "tjto": _SESSAO_2,
    "tjac": _SESSAO_3_ESAJ,
    "tjal": _SESSAO_3_ESAJ,
    "tjam": _SESSAO_3_ESAJ,
    "tjce": _SESSAO_3_ESAJ,
    "tjms": _SESSAO_3_ESAJ,
    "tjsp": _SESSAO_3_ESAJ,
    "trf1": _SESSAO_3_PJE,
    "trf5": _SESSAO_3_PJE,
    "trf6": _SESSAO_3_PJE,
    "pdpj": (
        "cursor searchAfter: confere a página repetida; o total da API não foi medido contra as páginas "
        "(ordem por dataHoraUltimoMovimento), e exigir itens até ele fica para depois da medição com credencial"
    ),
    "datajud": "fora das sessões do #812: contagem própria (contagem_da_resposta) e cursor que só avança",
    "stf": "fora das sessões do #812: laço próprio com checkpoint por janela de data",
    "jusbr": _SEM_BUSCA_PAGINADA,
    "tse": _SEM_BUSCA_PAGINADA,
}


def raspadores() -> list[str]:
    """As pastas de raspador em ``courts/`` e ``aggregators/``; as de família (``_esaj``) entram pelos membros."""
    return sorted(
        pasta.name
        for grupo in ("courts", "aggregators")
        for pasta in (RAIZ_PACOTE / grupo).iterdir()
        if (pasta / "__init__.py").exists() and not pasta.name.startswith("_")
    )


def registro() -> dict[str, tuple[CasoDeConferencia, ...]]:
    """Os ``CASOS`` de cada ``tests/<sigla>/_conferencia.py``, pela sigla."""
    return {
        arquivo.parent.name: importlib.import_module(f"tests.{arquivo.parent.name}._conferencia").CASOS
        for arquivo in sorted(RAIZ_TESTES.glob("*/_conferencia.py"))
    }


def _casos() -> list[object]:
    return [pytest.param(caso, id=f"{sigla}: {caso.nome}") for sigla, casos in registro().items() for caso in casos]


def _cadeia(exc: BaseException | None) -> Iterator[BaseException]:
    """A exceção e as causas dela: a conferência que falha depois da primeira página vem no ``ColetaParcialError``.

    Só ``__cause__`` (``raise ... from``): o ``__context__`` traria a conferência
    que um ``except`` engoliu antes de levantar outra coisa.
    """
    while exc is not None:
        yield exc
        exc = exc.__cause__


def test_todo_raspador_tem_casos_ou_excecao():
    casos, siglas = registro(), set(raspadores())
    sem_casos = siglas - set(casos) - set(EXCECOES)
    assert not sem_casos, (
        f"Raspadores sem tests/<sigla>/_conferencia.py nem entrada em EXCECOES: {sorted(sem_casos)}. "
        "Declare CASOS (tests/_conferencia.py) com a função de contagem ou de download, um sample real e "
        "a mutação que tira a contagem."
    )
    assert not set(casos) & set(EXCECOES), (
        f"Com casos e em EXCECOES ao mesmo tempo: {sorted(set(casos) & set(EXCECOES))}; retire de EXCECOES."
    )
    assert not (set(casos) | set(EXCECOES)) - siglas, (
        f"Casos ou EXCECOES de pasta que não é raspador: {sorted((set(casos) | set(EXCECOES)) - siglas)}"
    )
    assert all(casos.values()), f"_conferencia.py sem casos: {sorted(s for s, c in casos.items() if not c)}"


@pytest.mark.parametrize("caso", _casos())
def test_sample_passa_e_mutacao_levanta(caso: CasoDeConferencia):
    original = caso.carregar()
    mutado = caso.mutar(copy.deepcopy(original))
    assert mutado != original, "a mutação não mudou o sample: o caso não testa nada"

    caso.executar(copy.deepcopy(original))

    with pytest.raises(Exception) as info:  # noqa: PT011 - o tipo é conferido na cadeia de causas, abaixo
        caso.executar(mutado)
    assert any(isinstance(exc, caso.erro) for exc in _cadeia(info.value)), (
        f"A resposta mutada levantou {info.value!r}, e não {caso.erro.__name__}."
    )
