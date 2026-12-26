"""O formato comum das consultas de processo (``cpopg`` e ``cposg``), em que ``jus.cpopg`` e ``jus.cposg`` juntam.

Cada família declara em ``PADRAO_DA_CONSULTA``, na classe do raspador, a função que leva a saída do
método a este formato: um dicionário de tabelas, todas ligadas por :data:`CHAVE`: ``id_cnj`` (o número
pedido, com a máscara), ``processo`` (o número que o tribunal devolveu; o recurso, no ``cposg`` do TJMG) e
``pagina``.

- ``processos``: uma linha por página que o número pedido trouxe, com :data:`COLUNAS_PROCESSOS` na frente;
- ``partes``: uma linha por parte, com :data:`COLUNAS_PARTES` na frente e os advogados em lista de
  ``{"nome", "oab"}``;
- ``movimentacoes``: uma linha por movimentação, com :data:`COLUNAS_MOVIMENTACOES` na frente: ``movimento``
  é o texto do andamento, e ``observacao``, o complemento;
- as demais listas de cada raspador, uma tabela com o nome dela (``documentos``, ``audiencias``...).

As funções daqui servem às famílias: o PJe da consulta pública (TJPE, TRF5) e o da API (TRF1, TRF3)
escrevem a parte no mesmo texto (:func:`partes_do_pje`).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from typing import Any, TypeAlias

from juscraper.common.cnj import cnj_formatado
from juscraper.common.sob_demanda import pd
from juscraper.core.failures import COLUNA_MOTIVO_FALHA, MOTIVO_NAO_ENCONTRADO
from juscraper.core.pecas import sem_o_processo
from juscraper.core.tabelas import tabela

CHAVE: tuple[str, ...] = ("id_cnj", "processo", "pagina")
"""As colunas que ligam as tabelas da consulta: o número pedido, o devolvido e a página.

``pagina`` conta as páginas que o número pedido trouxe, a partir de 1. Quase sempre é uma; o eSAJ traz uma
por processo e incidente com o mesmo número, e o ``cposg`` do TJMG, uma por recurso. Sem ela, o incidente
e o processo do mesmo número se misturariam nas tabelas.
"""

COLUNAS_PROCESSOS: tuple[str, ...] = (
    *CHAVE, COLUNA_MOTIVO_FALHA, "classe", "assunto", "orgao_julgador", "data_distribuicao",
)
"""As colunas que abrem a tabela ``processos``, presentes mesmo quando o raspador não as traz."""

COLUNAS_PARTES: tuple[str, ...] = (*CHAVE, "polo", "tipo", "nome", "documento", "advogados")
"""As colunas que abrem a tabela ``partes``.

``polo`` é ``ativo``, ``passivo``, ``outros``, ``mpf`` ou ``perito`` onde a página separa as partes por
polo (PJe e eproc), e ``None`` no eSAJ e no TJMG, que dizem só o ``tipo`` ("Autor", "Apelante").
"""

COLUNAS_MOVIMENTACOES: tuple[str, ...] = (*CHAVE, "data", "data_hora", "movimento", "observacao")
"""As colunas que abrem a tabela ``movimentacoes``."""

COLUNAS_DAS_TABELAS: dict[str, tuple[str, ...]] = {
    "processos": COLUNAS_PROCESSOS,
    "partes": COLUNAS_PARTES,
    "movimentacoes": COLUNAS_MOVIMENTACOES,
}
"""As tabelas que toda consulta tem, mesmo vazias, com as colunas da frente de cada uma."""

Tabelas: TypeAlias = "dict[str, pd.DataFrame]"

Padronizar: TypeAlias = "Callable[[Any], Tabelas]"
"""A função de ``PADRAO_DA_CONSULTA``: a saída do ``cpopg`` ou do ``cposg`` do raspador no formato comum."""


def com_chave(dados: pd.DataFrame) -> pd.DataFrame:
    """A tabela com :data:`CHAVE` na frente: ``id_cnj`` com a máscara e, se faltar, ``pagina``.

    Sem ``id_cnj`` (a coluna ou o valor), vale o ``processo``. A ``pagina`` que falta conta as linhas de
    cada ``id_cnj``, na ordem da tabela.
    """
    dados = dados.copy()
    if "processo" not in dados:
        dados["processo"] = None
    pedido = dados["id_cnj"] if "id_cnj" in dados else pd.Series(None, index=dados.index, dtype=object)
    dados["id_cnj"] = [cnj_formatado(numero) for numero in pedido.where(pedido.notna(), dados["processo"])]
    if "pagina" not in dados:
        dados["pagina"] = dados.groupby("id_cnj", dropna=False, sort=False).cumcount() + 1
    return dados[[*CHAVE, *(coluna for coluna in dados.columns if coluna not in CHAVE)]]


def nao_encontrado_na_linha_so_com_numero(processos: pd.DataFrame) -> pd.DataFrame:
    """``nao_encontrado`` na linha sem motivo e sem nada além do número: a consulta respondeu sem o processo.

    É a linha que a versão 0.7.0 gravou nas pastas de ``retomada`` do PJe e do TRF6 e a do detalhe que veio
    sem dado nenhum; no processo ausente, o motivo já vem da consulta
    (:func:`~juscraper.utils.consulta_em_lote.consultar_processo`).
    """
    processos = processos.copy()
    if COLUNA_MOTIVO_FALHA not in processos:
        processos[COLUNA_MOTIVO_FALHA] = None
    dados = processos.drop(columns="pagina", errors="ignore")
    sem_processo = processos["processo"].isna() & processos[COLUNA_MOTIVO_FALHA].isna()
    lida = pd.Series(
        [not (sem and sem_o_processo(dados.iloc[[i]])) for i, sem in enumerate(sem_processo)],
        index=processos.index, dtype=bool,
    )
    processos[COLUNA_MOTIVO_FALHA] = processos[COLUNA_MOTIVO_FALHA].astype(object).where(lida, MOTIVO_NAO_ENCONTRADO)
    return processos


def linhas_da_lista(
    processos: pd.DataFrame, coluna: str, renomear: Mapping[str, str] | None = None
) -> pd.DataFrame:
    """A tabela da coluna de listas de dicionários: uma linha por item, com a :data:`CHAVE` da linha."""
    renomear = renomear or {}
    linhas = [
        {**chave, **{renomear.get(nome, nome): valor for nome, valor in item.items()}}
        for chave, itens in listas_com_chave(processos, coluna)
        for item in itens
    ]
    return tabela(linhas, CHAVE)


def listas_com_chave(processos: pd.DataFrame, coluna: str) -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    """A :data:`CHAVE` (``{coluna: valor}``) e a lista de cada linha com lista na ``coluna``."""
    if coluna not in processos:
        return []
    chaves = [dict(zip(CHAVE, valores, strict=True)) for valores in zip(*(processos[c] for c in CHAVE), strict=True)]
    return [(chave, itens) for chave, itens in zip(chaves, processos[coluna], strict=True) if isinstance(itens, list)]


def padronizada(processos: pd.DataFrame, **outras: pd.DataFrame) -> Tabelas:
    """O dicionário da consulta: ``processos``, ``partes`` e ``movimentacoes`` primeiro, presentes mesmo vazias."""
    tabelas = {"processos": processos, **outras}
    for nome in COLUNAS_DAS_TABELAS:
        tabelas.setdefault(nome, pd.DataFrame(columns=list(CHAVE)))
    return {nome: tabelas[nome] for nome in dict.fromkeys([*COLUNAS_DAS_TABELAS, *tabelas])}


def advogado(nome: object, oab: object = None) -> dict[str, object]:
    """O advogado na lista ``advogados`` das partes."""
    return {"nome": nome, "oab": oab}


def advogados_da_coluna(partes: pd.DataFrame, ler: Callable[[Any], dict[str, object]]) -> pd.Series:
    """A coluna ``advogados`` com cada item lido por ``ler`` (o advogado em ``{"nome", "oab"}``); a vazia, ``[]``."""
    return pd.Series(
        [[ler(item) for item in itens] if isinstance(itens, list) else [] for itens in partes["advogados"]],
        index=partes.index,
        dtype=object,
    )


# "Nome[ - OAB <oab>][ - CPF: <doc>| - CNPJ: <doc>] (<tipo>)[ <procuradoria>]"; o tipo pode ter um
# parêntese dentro ("EXECUTADO(A)") e o nome, não. A procuradoria não começa por " - ".
_PARTICIPANTE_PJE = re.compile(
    r"^(?P<nome>.+?)"
    r"(?: - OAB (?P<oab>[A-Z]{2}\s?\d+[A-Z]?))?"
    r"(?: - (?:CPF|CNPJ): (?P<documento>[\dX*./-]+))?"
    r" \((?P<tipo>(?:[^()]|\([^()]*\))+)\)"
    r"(?: (?P<procuradoria>[^-\s].*))?$"
)


def participante_do_pje(texto: str) -> dict[str, str | None]:
    """O ``participante`` do PJe em ``nome``, ``oab``, ``documento``, ``tipo`` e ``procuradoria``.

    O texto fora do formato fica inteiro em ``nome``.
    """
    achado = _PARTICIPANTE_PJE.match(texto.strip())
    if achado is None:
        return {"nome": texto.strip() or None, "oab": None, "documento": None, "tipo": None, "procuradoria": None}
    return achado.groupdict()


def partes_do_pje(processos: pd.DataFrame, polos: Mapping[str, str]) -> pd.DataFrame:
    """As partes do PJe (consulta pública e API), das colunas de ``polos`` (coluna -> polo).

    Cada parte é uma linha; o ``ADVOGADO`` que segue a parte no polo entra nos ``advogados`` dela. O
    ``nome`` e o ``tipo`` que a API já separa valem; o documento e a OAB saem do ``participante``.
    """
    linhas: list[dict[str, Any]] = []
    for coluna, polo in polos.items():
        for chave, itens in listas_com_chave(processos, coluna):
            da_parte: list[dict[str, Any]] = []
            for item in itens:
                linha = _parte_do_pje(item)
                if da_parte and str(linha["tipo"] or "").upper().startswith("ADVOGAD"):
                    da_parte[-1]["advogados"].append(advogado(linha["nome"], linha.pop("oab")))
                    continue
                linha.pop("oab")
                da_parte.append({**chave, "polo": polo, **linha})
            linhas.extend(da_parte)
    return tabela(linhas, COLUNAS_PARTES)


def _parte_do_pje(item: Mapping[str, Any]) -> dict[str, Any]:
    """Uma pessoa do polo do PJe: ``tipo``, ``nome``, ``documento``, ``advogados``, ``oab`` e o resto do item."""
    lido = participante_do_pje(str(item.get("participante") or ""))
    extras = {chave: valor for chave, valor in item.items() if chave not in {"participante", "nome", "tipo"}}
    if lido["procuradoria"] and not extras.get("procuradoria"):
        extras["procuradoria"] = lido["procuradoria"]
    return {
        "tipo": item.get("tipo") or lido["tipo"], "nome": item.get("nome") or lido["nome"],
        "documento": lido["documento"], "advogados": [], "oab": lido["oab"], **extras,
    }


_POLOS_DO_PJE = {"polo_ativo": "ativo", "polo_passivo": "passivo", "outros_interessados": "outros"}


def padronizar_pje(saida: pd.DataFrame) -> Tabelas:
    """O ``cpopg`` e o ``cposg`` do PJe (consulta pública do TJPE e do TRF5; API do TRF1 e do TRF3).

    As listas viram ``partes`` (:func:`partes_do_pje`), ``movimentacoes`` (o ``descricao`` do PJe é o
    ``movimento``) e ``documentos``; com ``download_pecas``, também ``pecas`` (o ``arquivo`` de cada peça
    gravada) e ``pecas_falhas``. A linha só com o número sai ``nao_encontrado``.
    """
    processos = nao_encontrado_na_linha_so_com_numero(com_chave(saida))
    pecas = {}
    if "pecas" in processos:
        arquivos = pd.Series(
            [[{"arquivo": arquivo} for arquivo in lista] if isinstance(lista, list) else None
             for lista in processos["pecas"]],
            index=processos.index,
            dtype=object,
        )
        pecas["pecas"] = linhas_da_lista(processos.assign(pecas=arquivos), "pecas")
    if "pecas_falhas" in processos:
        pecas["pecas_falhas"] = linhas_da_lista(processos, "pecas_falhas")
    return padronizada(
        processos.drop(columns=[*_POLOS_DO_PJE, "movimentacoes", "documentos", *pecas], errors="ignore"),
        partes=partes_do_pje(processos, _POLOS_DO_PJE),
        movimentacoes=linhas_da_lista(processos, "movimentacoes", {"descricao": "movimento"}),
        documentos=linhas_da_lista(processos, "documentos"),
        **pecas,
    )
