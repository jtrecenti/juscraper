"""Tipos puros leves compartilhados entre ``client``, ``schemas``, ``modais`` e parsers do STM."""
from __future__ import annotations

from typing import Any, Literal, NamedTuple

TipoModal = Literal["referencia_legislativa", "notas", "thesaurus"]
TIPOS_MODAL: tuple[TipoModal, ...] = ("referencia_legislativa", "notas", "thesaurus")
"""Os modais do acórdão, na ordem dos botões do portal: referência legislativa, notas e indexação (tesauro)."""


class ConsultaDeMovimentacoes(NamedTuple):
    """O que o download traz de um processo: o fragmento do modal, ou o motivo da falha.

    Attributes:
        id_processo: O id do processo (o ``id_processo`` de ``listar_processos``), como veio na entrada.
        html: O fragmento do modal; ``""`` quando o portal respondeu vazio, ``None`` na falha.
        motivo: O motivo da falha (:data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`), ``None`` sem falha.
            A resposta vazia sai com ``motivo``
            :data:`~juscraper.courts.stm.lote.MOTIVO_RESPOSTA_VAZIA` no download, para a retomada
            pedi-la de novo, e com ``vazio`` ``True`` e sem motivo na tabela.
    """

    id_processo: Any
    html: str | None
    motivo: str | None


class ConsultaDePauta(NamedTuple):
    """O que o download traz da pauta de uma sessão: as páginas do DataTables, ou o motivo da falha.

    Attributes:
        id_sessao: O id da sessão, como veio na entrada.
        paginas: As respostas JSON da pauta; ``None`` na falha.
        motivo: O motivo da falha (:data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`), ``None`` sem falha.
            A pauta vazia (``paginas`` ``[]``) leva o motivo interno
            :data:`~juscraper.courts.stm.lote.MOTIVO_RESPOSTA_VAZIA`, que só vai para o índice da pasta
            de ``retomada`` e não sai na tabela.
    """

    id_sessao: Any
    paginas: list[Any] | None
    motivo: str | None
