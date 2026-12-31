"""O tribunal que leva os processos do eSAJ para outro sistema, na consulta de processos.

A consulta pública do eSAJ continua no ar e não diz que o tribunal mudou. O processo que nasceu no sistema novo não
aparece, com a mesma resposta do número que não existe. O que foi levado para lá pode continuar no eSAJ, parado no dia
da mudança e com uma situação que parece o fim dele ("Arquivado", "Cancelado"). As medições de 27/12/2026 estão em
``docs/condutas-dos-sistemas.md``.

O tribunal declara o seu :class:`OutroSistema` em ``OUTRO_SISTEMA``
(:class:`~juscraper.courts._esaj.base.EsajSearchScraper`).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, TypeVar

from ...common.avisos import avisar, listar_com_resto
from ...common.celula import celula_vazia, texto_da_celula
from ...common.sob_demanda import pd
from ...common.texto import chave_de_comparacao
from .escolha_da_decisao import SINAL_NAO_ENCONTRADO
from .exceptions import ProcessoEmOutroSistemaWarning

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

_Autos = TypeVar("_Autos")
_Data = TypeVar("_Data", date, "date | None")
_CONDUTAS = "https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html"
_NUMEROS_NO_AVISO = 5
COLUNA_OUTRO_SISTEMA = "outro_sistema"
CONFERIR_A_TROCA = "compare com o ComunicaCNJ ou o DataJud, porque o que sobra no eSAJ pode não representar o tribunal"
"""O que fazer na lacuna da troca (``LacunaDaBusca.conferir``): contar por mês pode não mostrar a falta."""


@dataclass(frozen=True)
class OutroSistema:
    """Para onde o tribunal leva os processos do eSAJ.

    Attributes:
        nome: O sistema novo, como o tribunal o chama.
        movimentacao: O começo do título da movimentação que registra a mudança na cópia que fica no eSAJ. Vazio onde
            nenhuma cópia foi vista: sem a frase do tribunal, a mudança não se distingue de outra remessa.
    """

    nome: str
    movimentacao: str = ""


def sinal_nao_encontrado(outro: OutroSistema | None) -> str:
    """O que ``nao_encontrado`` quer dizer no tribunal, para o aviso das falhas."""
    if outro is None:
        return SINAL_NAO_ENCONTRADO
    return (
        "a consulta pública do eSAJ não mostra o número, que pode não existir, estar em segredo de justiça ou correr "
        f"no {outro.nome}, outro sistema do tribunal, que o juscraper não consulta pelo número"
    )


def mudancas(
    movimentacoes: Iterable[tuple[_Autos, object, _Data]], outro: OutroSistema | None,
) -> Iterator[tuple[_Autos, _Data]]:
    """Os autos e a data de cada uma das ``movimentacoes`` (autos, título e data) que registra a mudança de sistema.

    O título é reconhecido pelo começo, que é a frase do tribunal. A frase é procurada em todas as movimentações, e não
    só na última: no TJSP, a publicação da remessa no diário vem depois dela. Com ``outro`` ``None``, ou sem
    ``movimentacao``, nada sai.
    """
    if outro is None or not outro.movimentacao:
        return
    marca = chave_de_comparacao(outro.movimentacao)
    for autos, titulo, data in movimentacoes:
        if isinstance(titulo, str) and chave_de_comparacao(titulo).startswith(marca):
            yield autos, data


def marcar_copias(
    tabela: pd.DataFrame, movimentacoes: Iterable[tuple[int, object, date | None]], outro: OutroSistema | None,
) -> dict[int, date | None]:
    """Preenche ``outro_sistema`` na ``tabela``: o nome do sistema novo na cópia parada, ``None`` nas demais linhas.

    Args:
        tabela: ``basicos`` do ``cpopg`` ou a tabela do ``cposg``, com uma linha por autos; muda no lugar.
        movimentacoes: A posição da linha dos autos na ``tabela``, o título e a data de cada movimentação.
        outro: O do tribunal; ver :func:`mudancas`.

    Returns:
        A posição de cada linha marcada e a data da mudança.
    """
    levados: dict[int, date | None] = {}
    marcas: list[str | None] = [None] * len(tabela)
    if outro is not None:
        for linha, data in mudancas(movimentacoes, outro):
            levados.setdefault(linha, data)
            marcas[linha] = outro.nome
    tabela[COLUNA_OUTRO_SISTEMA] = pd.Series(marcas, index=tabela.index, dtype=object)
    return levados


def avisar_copias_paradas(
    tabela: pd.DataFrame, levados: dict[int, date | None], outro: OutroSistema | None, tribunal: str,
) -> None:
    """Um :class:`ProcessoEmOutroSistemaWarning` com os ``levados`` da ``tabela`` (:func:`marcar_copias`)."""
    if outro is None or not levados:
        return
    colunas = tabela.reindex(columns=["cd_processo", "id_cnj", "processo", "file_path"])
    exemplos = []
    for linha, data in list(levados.items())[:_NUMEROS_NO_AVISO]:
        autos = _autos(*colunas.iloc[linha], f"linha {linha} da tabela")
        exemplos.append(f"{autos} em {data:%d/%m/%Y}" if isinstance(data, date) and not celula_vazia(data) else autos)
    avisar(
        f"{tribunal}: {len(levados)} processo(s) da consulta foram levados do eSAJ para outro sistema ({outro.nome}): "
        f"{listar_com_resto(exemplos, len(levados))}. O que veio é a cópia que ficou no eSAJ: a história para na "
        "mudança, e a situação dela (como \"Arquivado\") não quer dizer que o processo acabou. "
        f"A coluna {COLUNA_OUTRO_SISTEMA} marca essas linhas. Ver {_CONDUTAS}.",
        ProcessoEmOutroSistemaWarning,
    )


def avisar_decisoes_fora_do_esaj(
    levados: dict[str, dict[str, date]], outro: OutroSistema | None, metodo: str,
) -> None:
    """Um :class:`ProcessoEmOutroSistemaWarning` com os processos ``sem_acordao`` cuja página registra a mudança.

    Args:
        levados: De cada número, o ``cd_processo`` dos autos que mudaram e a data da mudança.
        outro: O do tribunal.
        metodo: O tribunal e o método, para o começo da mensagem.
    """
    if outro is None or not levados:
        return
    exemplos = [
        f"{cnj} ({', '.join(f'cd_processo {codigo} em {data:%d/%m/%Y}' for codigo, data in autos.items())})"
        for cnj, autos in list(levados.items())[:_NUMEROS_NO_AVISO]
    ]
    avisar(
        f"{metodo}: {len(levados)} processo(s) com linha sem_acordao foram levados do eSAJ para outro sistema "
        f"({outro.nome}): {listar_com_resto(exemplos, len(levados))}. A decisão dada depois da mudança pode estar lá, "
        "onde este método não procura: o que ficou no eSAJ é uma cópia, parada naquele dia. "
        f"Ver {_CONDUTAS}.",
        ProcessoEmOutroSistemaWarning,
    )


def movimentacoes_do_cpopg(tabelas: dict[str, pd.DataFrame]) -> Iterator[tuple[int, object, date | None]]:
    """As movimentações das tabelas do ``cpopg``, com a linha de ``basicos`` de cada uma, para :func:`marcar_copias`."""
    linha_da_pagina = {arquivo: linha for linha, arquivo in enumerate(tabelas["basicos"]["file_path"])}
    colunas = tabelas["movimentacoes"].reindex(columns=["file_path", "movimento", "data"])
    for arquivo, movimento, data in colunas.itertuples(index=False, name=None):
        yield linha_da_pagina[arquivo], movimento, data


def movimentacoes_do_cposg(tabela: pd.DataFrame) -> Iterator[tuple[int, object, date | None]]:
    """As movimentações da tabela do ``cposg``, com a linha de cada uma, para :func:`marcar_copias`."""
    for linha, lista in enumerate(tabela["movimentacoes"]):
        # A linha de falha não tem a lista.
        for movimentacao in lista if isinstance(lista, list) else ():
            yield linha, movimentacao["movimento"], movimentacao["data"]


def _autos(codigo: object, *numeros: object) -> str:
    """O primeiro número preenchido, com o ``cd_processo``: um número pode ter vários autos, e só um deles mudar."""
    numero = next(texto for celula in numeros if (texto := texto_da_celula(celula)))
    codigo = texto_da_celula(codigo)
    return f"{numero} (cd_processo {codigo})" if codigo else numero
