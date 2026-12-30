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
from typing import TYPE_CHECKING

from ...common.avisos import avisar, listar_com_resto
from ...common.celula import celula_vazia, texto_da_celula
from ...common.texto import chave_de_comparacao
from .escolha_da_decisao import SINAL_NAO_ENCONTRADO
from .exceptions import ProcessoEmOutroSistemaWarning

if TYPE_CHECKING:
    from collections.abc import Iterable

    import pandas as pd

_CONDUTAS = "https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html"
_NUMEROS_NO_AVISO = 5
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


def avisar_copias_paradas(
    movimentacoes: Iterable[tuple[str, object, date | None]], outro: OutroSistema | None, tribunal: str,
) -> None:
    """Um :class:`ProcessoEmOutroSistemaWarning` com os processos que têm a movimentação da mudança de sistema.

    A frase é procurada em todas as movimentações, e não só na última: no TJSP, a publicação da remessa no diário vem
    depois dela.

    Args:
        movimentacoes: Os autos, como saem no aviso (:func:`_autos`), o título e a data de cada movimentação.
        outro: O do tribunal; ``None``, ou sem ``movimentacao``, não avisa.
        tribunal: Sigla que abre a mensagem.
    """
    if outro is None or not outro.movimentacao:
        return
    marca = chave_de_comparacao(outro.movimentacao)
    levados: dict[str, date | None] = {}
    for autos, titulo, data in movimentacoes:
        if isinstance(titulo, str) and chave_de_comparacao(titulo).startswith(marca):
            levados.setdefault(autos, data)
    if not levados:
        return
    exemplos = [
        f"{autos} em {data:%d/%m/%Y}" if isinstance(data, date) and not celula_vazia(data) else autos
        for autos, data in list(levados.items())[:_NUMEROS_NO_AVISO]
    ]
    avisar(
        f"{tribunal}: {len(levados)} processo(s) da consulta foram levados do eSAJ para outro sistema ({outro.nome}): "
        f"{listar_com_resto(exemplos, len(levados))}. O que veio é a cópia que ficou no eSAJ: a história para na "
        "mudança, e a situação dela (como \"Arquivado\") não quer dizer que o processo acabou. "
        f"Ver {_CONDUTAS}.",
        ProcessoEmOutroSistemaWarning,
    )


def movimentacoes_do_cpopg(tabelas: dict[str, pd.DataFrame]) -> Iterable[tuple[str, object, date | None]]:
    """As movimentações das tabelas do ``cpopg``, para :func:`avisar_copias_paradas`.

    O arquivo fora da pasta do download não tem ``id_cnj``: o número é o da página, em ``basicos``, ou o caminho dele.
    """
    basicos = tabelas["basicos"].reindex(columns=["file_path", "processo"])
    da_pagina = dict(basicos.itertuples(index=False, name=None))
    colunas = tabelas["movimentacoes"].reindex(columns=["file_path", "id_cnj", "cd_processo", "movimento", "data"])
    for arquivo, id_cnj, codigo, movimento, data in colunas.itertuples(index=False, name=None):
        yield _autos(codigo, id_cnj, da_pagina.get(arquivo), arquivo), movimento, data


def movimentacoes_do_cposg(tabela: pd.DataFrame) -> Iterable[tuple[str, object, date | None]]:
    """As movimentações da tabela do ``cposg``, para :func:`avisar_copias_paradas`."""
    colunas = tabela.reindex(columns=["cd_processo", "id_cnj", "processo", "movimentacoes"])
    for linha, (codigo, id_cnj, processo, lista) in enumerate(colunas.itertuples(index=False, name=None)):
        # A linha de falha não tem a lista.
        for movimentacao in lista if isinstance(lista, list) else ():
            autos = _autos(codigo, id_cnj, processo, f"linha {linha} da tabela")
            yield autos, movimentacao["movimento"], movimentacao["data"]


def _autos(codigo: object, *numeros: object) -> str:
    """O primeiro número preenchido, com o ``cd_processo``: um número pode ter vários autos, e só um deles mudar."""
    numero = next(texto for celula in numeros if (texto := texto_da_celula(celula)))
    codigo = texto_da_celula(codigo)
    return f"{numero} (cd_processo {codigo})" if codigo else numero
