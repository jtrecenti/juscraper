"""Campos compartilhados pelos schemas da consulta pública do PJe (API ``/v1``).

TRF1 e TRF3 montam seus modelos ``Input*``/``Output*`` com estes mixins, porque
recebem as mesmas opções e entregam as mesmas colunas.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel

from ...schemas import CnjInputBase, DownloadPecasMixin, RetomadaMixin


class CnjInputPJe(CnjInputBase, DownloadPecasMixin, RetomadaMixin):
    """Filtros do ``cpopg`` e do ``cposg`` do PJe: ``id_cnj``, as opções das peças e ``retomada``."""


class CamposProcessoPJe(BaseModel):
    """Colunas de :func:`juscraper.courts._pje_api.parse.parse_processo`."""

    # ``polo_ativo``, ``polo_passivo`` e ``outros_interessados`` são listas de
    # ``{participante, nome, tipo, situacao, principal, procuradoria,
    # segredo_justica}``; ``movimentacoes``, de ``{data, data_hora, descricao,
    # documento}``; ``documentos``, de ``{id, data, data_hora, descricao,
    # binario}``, com ``data`` em ``date`` e ``data_hora`` em ``datetime``. ``pecas`` e
    # ``pecas_falhas`` só existem com ``download_pecas=True``: os caminhos dos
    # PDFs gravados e ``[{"id", "motivo_falha"}]`` das peças que faltam. Recurso
    # que a API não entregou (erro HTTP depois das tentativas) sai ``None``.
    # ``motivo_falha`` é ``None`` no processo lido, salvo o bloqueado durante as
    # peças (``bloqueio_anti_bot``); a linha de CNJ que falhou ou que a consulta
    # não devolveu fica fora deste contrato.

    processo: str
    classe: str | None = None
    assunto: str | None = None
    data_distribuicao: date | None = None
    data_hora_distribuicao: datetime | None = None
    orgao_julgador: str | None = None
    orgao_julgador_colegiado: str | None = None
    jurisdicao: str | None = None
    endereco_orgao: str | None = None
    polo_ativo: list[dict] | None = None
    polo_passivo: list[dict] | None = None
    outros_interessados: list[dict] | None = None
    movimentacoes: list[dict] | None = None
    documentos: list[dict] | None = None
    pecas: list[str] | None = None
    pecas_falhas: list[dict] | None = None
    motivo_falha: str | None = None
