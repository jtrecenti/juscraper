"""Leitura da pauta de uma sessão de julgamento do STM (``listar_itens_datatables`` do eproc de 2º grau)."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, NamedTuple

import pandas as pd

from ...core.failures import COLUNA_MOTIVO_FALHA, linha_com_colunas
from ...utils.cnj import format_cnj
from .listar_sessoes_parse import registros_da_pagina

#: Colunas de :meth:`~juscraper.courts.stm.client.STMScraper.pautas`, na ordem.
COLUNAS = [
    "id_sessao",
    "ordem",
    "processo",
    "assunto",
    "sigilo",
    "sigla_orgao",
    "cod_status",
    "url_processo",
    "url_acompanhar",
    "id_item",
    "id_processo_eproc",
    "outros_campos",
    "motivo_falha",
]

_COLUNA_DA_CHAVE = {
    "IdSessaoJulgamento": "id_sessao",
    "SeqItem": "ordem",
    "NumProcesso": "processo",
    "DesAssuntoPrincipalProcesso": "assunto",
    "IdSigiloProcesso": "sigilo",
    "CodOrgaoJuizo": "sigla_orgao",
    "CodStatusSessaoJulgamento": "cod_status",
    "LinkProcesso": "url_processo",
    "LinkExternoAcompanharSessao": "url_acompanhar",
    "IdSessaoJulgamentoItem": "id_item",
    "IdProcesso": "id_processo_eproc",
}
_IGNORADAS = frozenset({"DT_RowId", "col_acoes", "col_checkbox", "col_detalhes", "IdOrgaoJulgador"})


class ConsultaDePauta(NamedTuple):
    """O que o download traz da pauta de uma sessão: as páginas do DataTables, ou o motivo da falha.

    Attributes:
        id_sessao: O id da sessão, como veio na entrada.
        paginas: As respostas JSON da pauta; ``None`` na falha.
        motivo: O motivo da falha (:data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`), ``None`` sem falha.
    """

    id_sessao: Any
    paginas: list[Any] | None
    motivo: str | None


def _inteiro(valor: object) -> int | None:
    return int(valor) if isinstance(valor, (int, str)) and str(valor).isdigit() else None


def _linha(registro: Mapping[str, Any]) -> dict[str, Any]:
    linha: dict[str, Any] = dict.fromkeys(COLUNAS)
    outros = {}
    for chave, valor in registro.items():
        coluna = _COLUNA_DA_CHAVE.get(chave)
        if coluna is not None:
            linha[coluna] = valor.strip() or None if isinstance(valor, str) else valor
        elif chave not in _IGNORADAS:
            outros[chave] = valor
    linha["ordem"] = _inteiro(linha["ordem"])
    linha["sigilo"] = _inteiro(linha["sigilo"])
    linha["processo"] = format_cnj(linha["processo"], strict=False)
    linha["outros_campos"] = outros
    return linha


def _linhas(consulta: ConsultaDePauta) -> list[dict[str, Any]]:
    if consulta.paginas is None:
        return [linha_com_colunas({"id_sessao": consulta.id_sessao, COLUNA_MOTIVO_FALHA: consulta.motivo}, COLUNAS)]
    return [
        {**_linha(registro), "id_sessao": consulta.id_sessao}
        for pagina in consulta.paginas
        for registro in registros_da_pagina(pagina, etapa="pauta")[1]
    ]


def pautas_parse_manager(consultas: Iterable[ConsultaDePauta | tuple]) -> pd.DataFrame:
    """A tabela das pautas (:data:`COLUNAS`), uma linha por processo pautado, na ordem da pauta.

    ``processo`` sai no formato CNJ com máscara; ``ordem`` e ``sigilo``
    (o nível de sigilo do processo no eproc, ``0`` sem sigilo) saem inteiros.
    A sessão cuja consulta falhou sai numa linha com ``motivo_falha``; a
    sessão sem processo pautado (ou o id que o eproc não conhece, que ele
    responde do mesmo jeito) não sai.

    Raises:
        PaginaInesperadaError: Uma página não é a lista do DataTables.
    """
    linhas = [linha for consulta in consultas for linha in _linhas(ConsultaDePauta(*consulta))]
    tabela = pd.DataFrame(linhas, columns=COLUNAS)
    for coluna in ("ordem", "sigilo"):
        tabela[coluna] = tabela[coluna].astype("Int64")
    return tabela
