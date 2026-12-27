"""Gate de comportamento da conferência de páginas: a resposta sem contagem levanta.

Regra: toda resposta é conferida como a página esperada antes de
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
from tests._tooling import exigir_sem_sobra

RAIZ_TESTES = Path(__file__).resolve().parent
RAIZ_PACOTE = RAIZ_TESTES.parent / "src" / "juscraper"

_SEM_BUSCA_PAGINADA = "sem busca paginada: consulta por processo, listas de códigos ou documento"

# Sigla (pasta em courts/ ou aggregators/) -> motivo de não ter casos.
EXCECOES = {
    "pdpj": (
        "cursor searchAfter: confere a página repetida; o total da API não foi medido contra as páginas "
        "(ordem por dataHoraUltimoMovimento), e exigir itens até ele fica para depois da medição com credencial"
    ),
    "datajud": "fora das sessões do #812: contagem própria (contagem_da_resposta) e cursor que só avança",
    "stf": "fora das sessões do #812: laço próprio com checkpoint por janela de data",
    "stj": "sem páginas: baixa os arquivos dos dados abertos, conferidos pelo tamanho, e busca no índice local",
    "jusbr": _SEM_BUSCA_PAGINADA,
    "trf6": f"{_SEM_BUSCA_PAGINADA} (eproc, que já reconhece detalhe e formulário)",
    "tse": _SEM_BUSCA_PAGINADA,
}


#: O trecho da mensagem de ``exigir_pagina_cheia``.
_PAGINA_CHEIA = "o portal mudou o tamanho da página"

_SEM_DIVISAO = "não divide a contagem por um tamanho de página"

# Sigla -> motivo de não ter caso ``pagina_cheia``.
EXCECOES_PAGINA_CHEIA = {
    **EXCECOES,
    "tjgo": (
        "o Projudi entrega páginas com menos itens que o tamanho pedido (\"divórcio\", 697 resultados: 8, 10 e 7 "
        "nas primeiras, 23/12/2026); o total de páginas é o da divisão, mas a página 1 não vem cheia"
    ),
    "stf": "laço próprio que confere cada página pelo número exato de itens (min(size, total - from)), mais forte",
    "tjrj": (
        "a página 1 pode trazer menos de 10 processos, se as 20 decisões da janela dela são de poucos; em toda "
        "página, menos de 10 linhas com decisão da janela sem linha levanta, no lugar da regra da página cheia"
    ),
    "tjrr": f"{_SEM_DIVISAO}: o paginador de cada tabela publica o total de páginas, \"(1 of N)\"",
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


def test_todo_raspador_que_divide_a_contagem_confere_a_pagina_cheia():
    """Página cheia: quem divide a contagem por um tamanho de página confere que a página 1 traz esse número de itens.

    Com outro tamanho, a conta pede páginas vazias ou perde resultados, sem erro (o TJAM serve 10 acórdãos por
    página e o TJMS 100, e o eSAJ dividia os dois por 20).
    """
    com_caso = {sigla for sigla, casos in registro().items() if any(caso.pagina_cheia for caso in casos)}
    sem_caso_proprio = set(raspadores()) - com_caso
    sem_caso = sem_caso_proprio - set(EXCECOES_PAGINA_CHEIA)
    assert not sem_caso, (
        f"Raspadores sem caso pagina_cheia nem entrada em EXCECOES_PAGINA_CHEIA: {sorted(sem_caso)}. Declare em "
        "tests/<sigla>/_conferencia.py o caso da página 1 real de uma busca de várias páginas com um item a menos "
        "(um_item_a_menos, trocar_o_ultimo), com pagina_cheia=True."
    )
    # A exceção de quem já tem o caso, ou de pasta que não é raspador, sai da lista.
    exigir_sem_sobra("EXCECOES_PAGINA_CHEIA", EXCECOES_PAGINA_CHEIA, sem_caso_proprio)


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
    if caso.pagina_cheia:  # a página 1 com um item a menos levanta pela regra da página cheia, e não por outra
        assert any(_PAGINA_CHEIA in str(exc) for exc in _cadeia(info.value)), (
            f"A página 1 com um item a menos levantou {info.value!r}, e não pela regra da página cheia."
        )
