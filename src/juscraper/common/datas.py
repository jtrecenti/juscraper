"""Formatos e leitura das datas informadas pelo usuário (L0, sem rede nem pandas no topo)."""
from __future__ import annotations

import contextlib
import sys
from datetime import UTC, date, datetime
from typing import TypeVar

# As quatro datas canônicas dos métodos de busca. Quem as recebe por ``**kwargs``
# as tira de lá com ``pop_datas_canonicas`` depois de lê-las.
DATE_CANONICAL: tuple[str, ...] = (
    "data_julgamento_inicio",
    "data_julgamento_fim",
    "data_publicacao_inicio",
    "data_publicacao_fim",
)

# Date input formats accepted by ``coerce_brazilian_date``, tried in order: separator
# (``/`` vs ``-``) times component order (DMY vs YMD).
_ACCEPTED_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
)
# Os mesmos formatos para quem lê: ``"%d/%m/%Y"`` -> ``"DD/MM/AAAA"``.
_FORMATOS_ACEITOS = tuple(
    fmt.replace("%d", "DD").replace("%m", "MM").replace("%Y", "AAAA") for fmt in _ACCEPTED_DATE_FORMATS
)
_FORMATOS_ACEITOS_TEXTO = ", ".join(_FORMATOS_ACEITOS)

# Início e fim inclusivos de um intervalo de datas; ``None`` é o limite aberto.
IntervaloDeDatas = tuple[date | None, date | None]

_Data = TypeVar("_Data")  # Entrada de ``coerce_brazilian_date``, devolvida intacta quando não é data.


def _e_nat(value: object) -> bool:
    """Diz se ``value`` é ``pandas.NaT`` sem importar ``pandas`` no módulo."""
    pandas = sys.modules.get("pandas")
    return pandas is not None and value is getattr(pandas, "NaT", None)


def ler_data_usuario(value: object) -> date | None:
    """A data do usuário (os valores de :func:`coerce_brazilian_date`) como ``date``; ``None`` fora deles.

    Lado tolerante; a data lida do portal passa por ``ler_data_br``, que é estrita.
    """
    if _e_nat(value):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        texto = value.strip()
        for fmt in _ACCEPTED_DATE_FORMATS:
            with contextlib.suppress(ValueError):
                return datetime.strptime(texto, fmt).replace(tzinfo=UTC).date()
    return None


def data_usuario_iso(value: object) -> str | None:
    """A data do usuário (:func:`ler_data_usuario`) em ``AAAA-MM-DD``; ``None`` fora dos formatos aceitos."""
    data = ler_data_usuario(value)
    return data.isoformat() if data else None


def coerce_brazilian_date(value: _Data, backend_format: str) -> _Data | str:
    """Converte a data informada pelo usuário no formato que o backend espera.

    Entradas aceitas:

    * ``None`` / ``""`` → devolvidos intactos. ``None`` é a busca sem limite;
      ``""`` como limite de data é recusado por ``converter_intervalo_usuario``.
    * ``datetime.date`` / ``datetime.datetime`` → saem por ``strftime`` em ``backend_format``.
    * ``str`` num dos formatos de :data:`_ACCEPTED_DATE_FORMATS` (``DD/MM/AAAA``,
      ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``), com ou sem espaço nas
      pontas → lida e reescrita em ``backend_format``.
    * Qualquer outra coisa (texto ilegível, tipo inesperado) → devolvida intacta,
      sem erro: ``validate_intervalo_datas`` levanta uma vez, depois, com
      ``backend_format`` na mensagem.

    Args:
        value: Data como ``str``, :class:`datetime.date`, :class:`datetime.datetime` ou ``None``.
        backend_format: Formato ``strftime`` do backend (``"%d/%m/%Y"`` no eSAJ,
            ``"%Y-%m-%d"`` nos backends ISO).

    Returns:
        ``None``, ``""``, ``str`` em ``backend_format`` ou a entrada intacta.
    """
    lida = ler_data_usuario(value)
    return lida.strftime(backend_format) if lida else value
