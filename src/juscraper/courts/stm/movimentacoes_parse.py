"""Leitura das movimentações de um processo físico do STM e das Auditorias (o modal ``movimentacoes``).

O modal devolve um fragmento sem ``<html>``: uma movimentação por trecho,
separada por ``<hr/>``, na forma ``dd/mm/aaaa hh:mm:ss - DESCRIÇÃO``, com o
complemento opcional em ``<span class='tab'>`` e o link opcional do documento
em ``<span class='tab bg-light'><a href='...'>``. O complemento é texto
digitado com ``<br/>`` nas quebras de linha e ``<`` e ``>`` soltos (``-->``,
``<<MPM>>``), e por isso se lê por expressão regular, e não por um parser de
HTML, que tomaria esses sinais por tags.
"""
from __future__ import annotations

import html
import re
from collections.abc import Iterable
from typing import Any, NamedTuple

import pandas as pd

from ...core.exceptions import PaginaInesperadaError
from ...core.failures import COLUNA_MOTIVO_FALHA
from ...core.parse_utils import desfazer_mojibake, ler_data_hora_br

#: Colunas de :meth:`~juscraper.courts.stm.client.STMScraper.movimentacoes`, na ordem.
COLUNAS = [
    "id_processo",
    "ordem",
    "data",
    "descricao",
    "complemento",
    "url_documento",
    "vazio",
    "motivo_falha",
]

_SEPARADOR = re.compile(r"<hr\s*/?>", re.IGNORECASE)
_DOCUMENTO = re.compile(r"<span class='tab bg-light'>\s*<a href='([^']*)'[^>]*>.*?</a>\s*</span>", re.S)
_MOVIMENTACAO = re.compile(
    r"^(?P<data>\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}) - (?P<descricao>.*?)"
    r"(?:<span class='tab'>(?P<complemento>.*)</span>)?$",
    re.S,
)
_QUEBRA = re.compile(r"<br\s*/?>", re.IGNORECASE)


class ConsultaDeMovimentacoes(NamedTuple):
    """O que o download traz de um processo: o fragmento do modal, ou o motivo da falha.

    Attributes:
        id_processo: O id do processo (o ``id_processo`` de ``listar_processos``), como veio na entrada.
        html: O fragmento do modal; ``""`` quando o portal respondeu vazio, ``None`` na falha.
        motivo: O motivo da falha (:data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`), ``None`` sem falha.
            A resposta vazia sai com ``motivo`` :data:`MOTIVO_RESPOSTA_VAZIA` no download, para a
            retomada pedi-la de novo, e com ``vazio`` ``True`` e sem motivo na tabela.
    """

    id_processo: Any
    html: str | None
    motivo: str | None


MOTIVO_RESPOSTA_VAZIA = "resposta_vazia"
"""Motivo interno da resposta vazia, que só vai para o índice da pasta de ``retomada``.

O modal responde HTTP 200 vazio tanto ao processo sem movimentação quanto a
uma falha passageira do portal. Na tabela, a linha sai com ``vazio`` ``True``
e ``motivo_falha`` ``None``; no índice, o motivo faz a retomada pedir o
processo de novo, porque não é definitivo.
"""


def _texto(trecho: str) -> str | None:
    """O trecho sem entidades e com as quebras ``<br/>`` como fim de linha, ou ``None`` se vazio."""
    texto = html.unescape(_QUEBRA.sub("\n", trecho)).strip()
    return texto or None


def ler_movimentacoes(fragmento: str, *, id_processo: object = None) -> list[dict[str, Any]]:
    """As movimentações do fragmento, na ordem do portal (da mais recente para a mais antiga).

    Args:
        fragmento: O corpo do modal; vazio devolve ``[]``.
        id_processo: O processo, para a mensagem de erro.

    Raises:
        PaginaInesperadaError: Algum trecho não tem a forma de uma movimentação,
            como a página de erro ou outra página no lugar do fragmento. O
            processo inteiro é recusado, para não sair com parte das
            movimentações.
    """
    movimentacoes = []
    # O mojibake sai antes do ``strip``, que cortaria o par ``"Ã\xa0"`` (o ``à``) no fim de um trecho.
    for trecho in (pedaco.strip() for pedaco in _SEPARADOR.split(desfazer_mojibake(fragmento))):
        if not trecho:
            continue
        urls = _DOCUMENTO.findall(trecho)
        lido = _MOVIMENTACAO.match(_DOCUMENTO.sub("", trecho).strip())
        if lido is None or len(urls) > 1 or ler_data_hora_br(lido["data"]) is None:
            raise PaginaInesperadaError(
                f"STM movimentações: o trecho {trecho[:120]!r} do processo {id_processo} "
                "não tem a forma 'dd/mm/aaaa hh:mm:ss - descrição', com data possível.",
                tribunal="STM",
                etapa="movimentações",
            )
        movimentacoes.append(
            {
                "data": lido["data"],
                "descricao": _texto(lido["descricao"]),
                "complemento": _texto(lido["complemento"] or ""),
                "url_documento": html.unescape(urls[0]) if urls else None,
            }
        )
    return movimentacoes


def _linhas(consulta: ConsultaDeMovimentacoes) -> list[dict[str, Any]]:
    """As linhas de um processo: uma por movimentação, ou uma só para a resposta vazia e a falha."""
    base = {"id_processo": consulta.id_processo, "vazio": False, COLUNA_MOTIVO_FALHA: None}
    if consulta.html is None:
        return [{**base, COLUNA_MOTIVO_FALHA: consulta.motivo}]
    movimentacoes = ler_movimentacoes(consulta.html, id_processo=consulta.id_processo)
    if not movimentacoes:
        return [{**base, "vazio": True}]
    return [{**base, "ordem": ordem, **mov} for ordem, mov in enumerate(movimentacoes, start=1)]


def movimentacoes_parse_manager(consultas: Iterable[ConsultaDeMovimentacoes | tuple]) -> pd.DataFrame:
    """A tabela das movimentações, uma linha por movimentação (:data:`COLUNAS`).

    O processo sem movimentação, ou cuja resposta continuou vazia depois da
    segunda rodada, sai numa linha com ``vazio`` ``True``; o que falhou, numa
    linha com o ``motivo_falha``. ``data`` sai ``datetime`` (``NaT`` nessas
    linhas) e ``ordem`` conta de 1 a partir da movimentação mais recente.

    Raises:
        PaginaInesperadaError: Um fragmento fora da forma das movimentações
            (:func:`ler_movimentacoes`).
    """
    linhas = [linha for consulta in consultas for linha in _linhas(ConsultaDeMovimentacoes(*consulta))]
    tabela = pd.DataFrame(linhas, columns=COLUNAS)
    tabela["data"] = pd.to_datetime(tabela["data"].map(ler_data_hora_br))
    tabela["ordem"] = tabela["ordem"].astype("Int64")
    tabela["vazio"] = tabela["vazio"].astype(bool)
    for coluna in ("descricao", "complemento", "url_documento", COLUNA_MOTIVO_FALHA):
        tabela[coluna] = tabela[coluna].astype(object).where(tabela[coluna].notna(), None)
    return tabela
