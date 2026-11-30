"""Utility functions for normalizing public API parameters across all scrapers."""
import contextlib
import difflib
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from numbers import Integral
from typing import Any, TypeVar, cast

import pandas as pd
from pydantic import BaseModel, ValidationError

from ..core.avisos import avisar
from ..core.base import mensagem_de_kwargs_inesperados, rotulo_do_metodo_chamado
from ..core.exceptions import ColetaParcialError
from ..core.failures import resumir_falhas
from ..core.parse_utils import FORMATO_DATA_BR, juntar_tabelas

# Os três últimos foram para ``deprecacao``; ficam reexportados (ver ``__all__``) para quem importa daqui.
from .deprecacao import avisar_alias_deprecado, pop_deprecated_alias, resolve_deprecated_alias, warn_unsupported

# Deprecated aliases consumed by ``normalize_pesquisa``. Keep in sync with the
# loop inside that function.
SEARCH_ALIASES: tuple[str, ...] = ("query", "termo")

# Canonical date keys produced by ``normalize_datas``. Callers that route dates
# through ``**kwargs`` (instead of naming them explicitly) must pop these too
# so the normalized values materialized via ``normalize_datas`` are the only
# ones propagated downstream.
DATE_CANONICAL: tuple[str, ...] = (
    "data_julgamento_inicio", "data_julgamento_fim",
    "data_publicacao_inicio", "data_publicacao_fim",
)

# Mapping from deprecated date aliases to their canonical names. Single source
# of truth for both ``normalize_datas`` (alias resolution + DeprecationWarning)
# and the noop branch of ``run_auto_chunk`` (discarding aliases after their
# single normalization). Order matters in ``normalize_datas``: ``_de``/
# ``_ate`` precede the generic ``data_inicio``/``data_fim`` so a conflict
# between specific and generic surfaces against the specific name.
DATE_ALIAS_TO_CANONICAL: dict[str, str] = {
    "data_julgamento_de": "data_julgamento_inicio",
    "data_julgamento_ate": "data_julgamento_fim",
    "data_publicacao_de": "data_publicacao_inicio",
    "data_publicacao_ate": "data_publicacao_fim",
    "data_inicio": "data_julgamento_inicio",
    "data_fim": "data_julgamento_fim",
}

# Deprecated date aliases consumed by ``normalize_datas``. Derived from
# :data:`DATE_ALIAS_TO_CANONICAL` to keep both in sync.
DATE_ALIASES: tuple[str, ...] = tuple(DATE_ALIAS_TO_CANONICAL.keys())


def pop_normalize_aliases(kwargs: dict, *, include_canonical: bool = False) -> None:
    """Drop from ``kwargs`` all keys consumed by ``normalize_pesquisa``/``normalize_datas``.

    Background: ``normalize_pesquisa(..., **kwargs)`` and ``normalize_datas(**kwargs)``
    pop from their *own* local ``kwargs`` parameter — a copy built by Python when
    the caller unpacks with ``**``. The caller's dict is not mutated, so the
    deprecated aliases and canonical date keys survive and would be re-propagated
    into downstream ``**kwargs`` calls, clashing with the canonical keyword
    arguments the caller already materialized.

    Args:
        kwargs: The caller's local ``kwargs`` dict (mutated in place).
        include_canonical: When ``True``, also pop the canonical date keys
            (``data_julgamento_inicio``, ...). Use this when the caller receives
            dates through ``**kwargs`` rather than naming them explicitly in the
            function signature (e.g. ``_esaj/base.py``, ``tjsp/client.py`` cjpg).
    """
    for alias in SEARCH_ALIASES + DATE_ALIASES:
        kwargs.pop(alias, None)
    if include_canonical:
        for key in DATE_CANONICAL:
            kwargs.pop(key, None)


def normalize_paginas(paginas: object) -> list | range | None:
    """Normaliza ``paginas`` para ``None``, ``list`` ou ``range``.

    ``None`` (todas as páginas), ``list`` e ``range`` passam direto; um inteiro
    ``n``, inclusive do numpy, vira ``range(1, n + 1)``.

    Raises:
        TypeError: se *paginas* não é de um dos tipos aceitos, inclusive ``bool``, ``tuple``, array e ``Series``.
    """
    if paginas is None or isinstance(paginas, (list, range)):
        return paginas
    if isinstance(paginas, bool) or not isinstance(paginas, Integral):  # ``True`` viraria a página 1
        dica = "; converta com list(paginas)" if isinstance(paginas, tuple) or getattr(paginas, "ndim", 0) == 1 else ""
        nome = type(paginas).__name__
        raise TypeError(f"paginas deve ser int (bool não vale), list, range ou None, não {nome}{dica}")
    return range(1, int(paginas) + 1)


def normalize_pesquisa(pesquisa: str | None = None, **kwargs: Any) -> str:
    """Normalize the search-term parameter.

    Canonical name is ``pesquisa``.  ``query`` and ``termo`` are accepted
    with a ``DeprecationWarning`` and are popped from *kwargs*.

    Returns:
        The search string (never ``None``: missing input raises ``TypeError``).

    Raises:
        ValueError: If both ``pesquisa`` and a deprecated alias are given.
        TypeError: If no search term is provided at all.
    """
    deprecated_value = None
    deprecated_name = ""

    for name in ("query", "termo"):
        if name in kwargs:
            if deprecated_value is not None:
                raise ValueError(
                    f"Não é possível passar '{deprecated_name}' e '{name}' ao mesmo tempo. "
                    "Use apenas 'pesquisa'."
                )
            deprecated_value = kwargs.pop(name)
            deprecated_name = name

    if pesquisa is not None and deprecated_value is not None:
        raise ValueError(
            f"Não é possível passar 'pesquisa' e '{deprecated_name}' ao mesmo tempo. "
            "Use apenas 'pesquisa'."
        )

    if deprecated_value is not None:
        avisar_alias_deprecado(deprecated_name, "pesquisa")
        return str(deprecated_value)

    if pesquisa is not None:
        return pesquisa

    raise TypeError("É necessário fornecer o parâmetro 'pesquisa'.")


def _collect_date_sources(kwargs: dict) -> dict[str, list[tuple[str, Any]]]:
    """Collect date sources in canonical, specific-alias, generic-alias order."""
    sources: dict[str, list[tuple[str, Any]]] = {
        canonical: [] for canonical in DATE_CANONICAL
    }

    for canonical in DATE_CANONICAL:
        value = kwargs.pop(canonical, None)
        if value is not None:
            sources[canonical].append((canonical, value))

    for name, canonical in DATE_ALIAS_TO_CANONICAL.items():
        value = kwargs.pop(name, None)
        if value is not None:
            sources[canonical].append((name, value))

    return sources


def _raise_on_date_source_conflict(sources: dict[str, list[tuple[str, Any]]]) -> None:
    """Reject multiple names for one canonical date before warning."""
    for canonical, source_values in sources.items():
        if len(source_values) <= 1:
            continue
        names = [name for name, _ in source_values]
        quoted = [f"'{name}'" for name in names]
        joined = ", ".join(quoted[:-1]) + f" e {quoted[-1]}"
        raise ValueError(
            f"Não é possível passar {joined} ao mesmo tempo. "
            f"Use apenas '{canonical}'."
        )


def _materialize_normalized_dates(
    sources: dict[str, list[tuple[str, Any]]],
) -> dict[str, Any]:
    """Build the four-key result and warn for each selected alias."""
    result: dict[str, Any] = dict.fromkeys(DATE_CANONICAL)
    for canonical, source_values in sources.items():
        if not source_values:
            continue
        name, value = source_values[0]
        if name != canonical:
            avisar_alias_deprecado(name, canonical)
        result[canonical] = value
    return result


def normalize_datas(**kwargs: Any) -> dict[str, Any]:
    """Normalize date parameters to canonical names.

    Canonical names:
        ``data_julgamento_inicio``, ``data_julgamento_fim``,
        ``data_publicacao_inicio``, ``data_publicacao_fim``.

    Deprecated aliases (``_de`` / ``_ate``):
        ``data_julgamento_de`` → ``data_julgamento_inicio``
        ``data_julgamento_ate`` → ``data_julgamento_fim``
        ``data_publicacao_de`` → ``data_publicacao_inicio``
        ``data_publicacao_ate`` → ``data_publicacao_fim``

    Generic aliases:
        ``data_inicio`` → ``data_julgamento_inicio``
        ``data_fim`` → ``data_julgamento_fim``

    Returns:
        Dict with the four canonical keys (values may be ``None``).

    Raises:
        ValueError: When more than one source (canonical or alias) fills the
            same canonical field. The message quotes the names the user
            actually passed — not the canonical one (refs #193). No
            ``DeprecationWarning`` is emitted before the raise; the conflict
            is the user's mistake to fix, not a soft deprecation event.
    """
    sources = _collect_date_sources(kwargs)
    _raise_on_date_source_conflict(sources)
    return _materialize_normalized_dates(sources)


_Data = TypeVar("_Data")  # Entrada de ``coerce_brazilian_date``, devolvida intacta quando não é data.


def to_br_date(date_str: str | None) -> str | None:
    """A data do usuário em ``DD/MM/AAAA``, por :func:`coerce_brazilian_date`; ``None`` e o ilegível passam intactos.

    Formulários como os do eSAJ e do PJe ignoram a data ISO sem avisar e buscam
    sem filtro, por isso a conversão fica na fronteira do raspador.
    """
    return coerce_brazilian_date(date_str, FORMATO_DATA_BR)


# Date input formats accepted by ``coerce_brazilian_date``, tried in order: separator
# (``/`` vs ``-``) times component order (DMY vs YMD).
_ACCEPTED_DATE_FORMATS: tuple[str, ...] = (
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%Y-%m-%d",
    "%Y/%m/%d",
)
# Os mesmos formatos para a mensagem de data ilegível: ``"%d/%m/%Y"`` -> ``"DD/MM/AAAA"``.
_FORMATOS_ACEITOS_TEXTO = ", ".join(
    fmt.replace("%d", "DD").replace("%m", "MM").replace("%Y", "AAAA") for fmt in _ACCEPTED_DATE_FORMATS
)


# Início e fim inclusivos de um intervalo de datas; ``None`` é o limite aberto.
IntervaloDeDatas = tuple[date | None, date | None]


def ler_data_usuario(value: object) -> date | None:
    """A data do usuário (os valores de :func:`coerce_brazilian_date`) como ``date``; ``None`` fora deles.

    Lado tolerante; a data lida do portal passa por ``ler_data_br``, que é estrita.
    """
    if value is pd.NaT:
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


_Modelo = TypeVar("_Modelo", bound=BaseModel)  # Schema validado pelo pipeline, devolvido com o tipo concreto.


def coerce_brazilian_date(value: _Data, backend_format: str) -> _Data | str:
    """Converte a data informada pelo usuário no formato que o backend espera.

    Entradas aceitas:

    * ``None`` / ``""`` → devolvidos intactos. ``None`` é a busca sem limite;
      ``""`` como limite de data é recusado por :func:`converter_intervalo_usuario`.
    * ``datetime.date`` / ``datetime.datetime`` → saem por ``strftime`` em ``backend_format``.
    * ``str`` num dos formatos de :data:`_ACCEPTED_DATE_FORMATS` (``DD/MM/AAAA``,
      ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``), com ou sem espaço nas
      pontas → lida e reescrita em ``backend_format``.
    * Qualquer outra coisa (texto ilegível, tipo inesperado) → devolvida intacta,
      sem erro: :func:`validate_intervalo_datas` levanta uma vez, depois, com
      ``backend_format`` na mensagem.

    Args:
        value: Data como ``str``, :class:`datetime.date`, :class:`datetime.datetime` ou ``None``.
        backend_format: Formato ``strftime`` do backend (``"%d/%m/%Y"`` no eSAJ,
            ``"%Y-%m-%d"`` nos backends ISO).

    Returns:
        ``None``, ``""``, ``str`` em ``backend_format`` ou a entrada intacta.

    See Also:
        :func:`apply_input_pipeline_search`, que aplica esta conversão aos quatro
        campos de data canônicos antes da validação do pydantic.
    """
    lida = ler_data_usuario(value)
    return lida.strftime(backend_format) if lida else value


def _ler_limite(valor: object, formato: str, nome: str) -> datetime | None:
    """O limite ``nome`` lido em ``formato``; ``None`` quando não informado."""
    if valor is None:
        return None
    # TypeError tambem cai aqui: coerce_brazilian_date devolve intacto o tipo
    # nao suportado (ex.: int), e o strptime levanta TypeError.
    try:
        return datetime.strptime(cast(str, valor), formato).replace(tzinfo=UTC)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"'{nome}' inválida: {valor!r}. Formato esperado: {formato}.") from exc


def validate_intervalo_datas(
    data_inicio: object,
    data_fim: object,
    *,
    max_dias: int | None = 366,
    max_anos: int | None = None,
    formato: str = "%d/%m/%Y",
    rotulo: str = "data",
    origem: str = "O eSAJ",
) -> None:
    """Validate a date interval before firing an HTTP request.

    Several tribunal search endpoints reject date ranges wider than a
    platform-specific window. The eSAJ jurisprudence endpoints (cjpg/cjsg),
    for example, cap the range at one year ("A faixa entre data de início e
    data de fim deve ser de no máximo 1 ano."). Checking the interval
    client-side turns a cryptic downstream failure (missing paginator,
    truncated HTML) into an actionable error raised before the request.

    Args:
        data_inicio: Start date as a string (``DD/MM/YYYY`` by default) or
            ``None``. O limite informado sozinho também tem o formato
            conferido; a ordem e a janela só valem com os dois.
        data_fim: End date as a string or ``None``.
        max_dias: Maximum allowed interval in days (default: 366 to admit a
            full calendar year even across a leap day). ``None`` disables the
            window check while still validating ``formato`` and
            ``data_inicio <= data_fim`` — used both by tribunals whose backend
            has no documented limit (audited under #128) and por
            :func:`run_chunked_search` para validar formato/ordem sem aplicar
            cap (#130).
        max_anos: Teto em anos de calendário (``fim < inicio + max_anos anos``); substitui ``max_dias``.
        formato: ``strptime`` format of the input strings.
        rotulo: Human-readable label for the parameter pair in error messages
            (e.g. ``"data_julgamento"``).
        origem: Subject of the over-limit error message (e.g. ``"O eSAJ"``,
            ``"O TJRS"``). Appears as ``"{origem} aceita no máximo N dias..."``.

    Raises:
        ValueError: Se um limite informado, mesmo sozinho, não casa com
            ``formato``, se ``data_inicio > data_fim`` ou se o intervalo
            passa de ``max_dias``.
    """
    dt_inicio = _ler_limite(data_inicio, formato, f"{rotulo}_inicio")
    dt_fim = _ler_limite(data_fim, formato, f"{rotulo}_fim")
    if dt_inicio is None or dt_fim is None:
        return

    if dt_inicio > dt_fim:
        raise ValueError(
            f"'{rotulo}_inicio' ({data_inicio}) é posterior a "
            f"'{rotulo}_fim' ({data_fim})."
        )

    if max_anos is not None and dt_fim >= _limite_exclusivo_janela(dt_inicio, 0, max_anos):
        dica = " ou use cjsg()/cjpg() com auto_chunk=True (default)" if rotulo == "data_julgamento" else ""
        raise ValueError(
            f"{origem} aceita no máximo {max_anos} ano(s) entre '{rotulo}_inicio' e '{rotulo}_fim', com o fim "
            f"antes do aniversário do início (recebido: de {data_inicio} a {data_fim}). Divida a consulta em "
            f"janelas menores{dica}."
        )
    if max_dias is None or max_anos is not None:
        return

    dias = (dt_fim - dt_inicio).days
    if dias > max_dias:
        raise ValueError(
            f"{origem} aceita no máximo {max_dias} dias entre '{rotulo}_inicio' "
            f"e '{rotulo}_fim' (recebido: {dias} dias, de {data_inicio} a "
            f"{data_fim}). Divida a consulta em janelas menores ou mantenha "
            "auto_chunk=True (default) para dividir automaticamente."
        )


def converter_intervalo_usuario(datas: dict, rotulo: str, formato: str) -> IntervaloDeDatas:
    """Converte ``{rotulo}_inicio``/``_fim`` de ``datas`` para ``formato`` e confere cada limite informado.

    O caminho único da data do usuário: lida por :func:`ler_data_usuario` e
    conferida por :func:`validate_intervalo_datas`, sem teto de janela. Muta
    ``datas``; chave ausente continua ausente e o limite aberto não é completado.

    Returns:
        Os limites ``(inicio, fim)`` lidos, como ``date`` (``None`` no limite
            aberto), para o raspador que divide o intervalo sem reler o texto.

    Raises:
        ValueError: Limite ilegível (``""`` também), mesmo sozinho, com os
            formatos aceitos na mensagem, ou início depois do fim.
    """
    inicio, fim = f"{rotulo}_inicio", f"{rotulo}_fim"
    lidas: dict[str, date | None] = {inicio: None, fim: None}
    for chave in lidas:
        valor = datas.get(chave)
        if valor is None:
            continue
        lida = ler_data_usuario(valor)
        if lida is None:
            raise ValueError(
                f"'{chave}' inválida: {valor!r}. Formato esperado: {_FORMATOS_ACEITOS_TEXTO} ou datetime.date."
            )
        lidas[chave] = lida
        datas[chave] = lida.strftime(formato)
    validate_intervalo_datas(datas.get(inicio), datas.get(fim), max_dias=None, formato=formato, rotulo=rotulo)
    return lidas[inicio], lidas[fim]


# Data-zero pragmática para o judiciário brasileiro digital: anterior à
# informatização da maioria dos backends. Usada como ``data_*_inicio`` quando
# o usuário informa apenas ``data_*_fim`` — em vez de amputar a janela, o
# auto-chunk divide o intervalo e baixa tudo. Definida em BR; convertida para
# o formato do backend pelo ``fill_open_ended_dates``. Em ``date``, piso da divisão por data (TJMT, TJPB, TJRO).
OPEN_ENDED_DATE_FLOOR_DATE = date(1990, 1, 1)
OPEN_ENDED_DATE_FLOOR = OPEN_ENDED_DATE_FLOOR_DATE.strftime("%d/%m/%Y")


def fill_open_ended_dates(
    datas: dict,
    *,
    formato: str = "%d/%m/%Y",
    rotulo: str = "data_julgamento",
) -> None:
    """Preenche par ``data_<rotulo>_inicio/fim`` quando exatamente um lado é ``None``.

    Mutação in-place. Idempotente: noop quando ambos preenchidos ou ambos
    ``None``. Refs: bug do TJSP cjpg que enviava ``dadosConsulta.dtFim=``
    vazio ao backend, fazendo o eSAJ retornar "tudo desde X até hoje" e o
    paginador iterar sobre dezenas de milhares de páginas.

    - Só ``_inicio``: ``_fim = data de hoje`` (no formato canônico).
    - Só ``_fim``: ``_inicio = OPEN_ENDED_DATE_FLOOR`` no formato
      canônico (``"01/01/1990"`` em BR, ``"1990-01-01"`` em ISO).

    Em ambos os casos emite :class:`UserWarning` orientando o usuário a
    passar a data explicitamente para restringir a janela.

    Args:
        datas: Dict com as chaves ``data_<rotulo>_inicio`` e
            ``data_<rotulo>_fim``. Mutado in-place.
        formato: ``strftime`` format do backend (``"%d/%m/%Y"`` para eSAJ,
            ``"%Y-%m-%d"`` para backends ISO). Default eSAJ.
        rotulo: ``"data_julgamento"`` (default) ou ``"data_publicacao"``.
    """
    key_inicio = f"{rotulo}_inicio"
    key_fim = f"{rotulo}_fim"
    val_inicio = datas.get(key_inicio)
    val_fim = datas.get(key_fim)

    if val_inicio is None and val_fim is not None:
        # Floor pragmático: 01/01/1990 no formato canônico do backend.
        floor = OPEN_ENDED_DATE_FLOOR_DATE.strftime(formato)
        datas[key_inicio] = floor
        avisar(
            f"'{key_inicio}' não foi informada -- assumindo {floor!r}. Para "
            f"restringir a busca, passe '{key_inicio}' explicitamente.",
            UserWarning,
        )
    elif val_fim is None and val_inicio is not None:
        hoje = datetime.now().astimezone().strftime(formato)
        datas[key_fim] = hoje
        avisar(
            f"'{key_fim}' não foi informada -- assumindo {hoje!r} (data atual). "
            f"Para buscar uma janela diferente, passe '{key_fim}' explicitamente.",
            UserWarning,
        )


def _limite_exclusivo_janela(inicio: datetime, max_dias: int, max_anos: int | None) -> datetime:
    """Primeiro dia que uma janela iniciada em ``inicio`` já não pode alcançar."""
    if max_anos is None:
        return inicio + timedelta(days=max_dias + 1)
    # 29/02 vira 28/02, o mais conservador entre 28/02 e 01/03 quando o ano de chegada não é bissexto.
    dia = 28 if (inicio.month, inicio.day) == (2, 29) else inicio.day
    return inicio.replace(year=inicio.year + max_anos, day=dia)


def iter_date_windows(
    data_inicio: str | None,
    data_fim: str | None,
    *,
    max_dias: int = 366,
    max_anos: int | None = None,
    formato: str = "%d/%m/%Y",
) -> Iterator[tuple[str | None, str | None]]:
    """Split a date range into non-overlapping windows of at most ``max_dias`` days.

    Used by :func:`run_chunked_search` to honour platform-specific window caps. Each emitted pair
    carries the same string format as the input. The next window starts the day after the previous one ends.

    ``max_anos`` troca ``max_dias`` por uma regra de calendário: cada janela termina na véspera da mesma
    data ``max_anos`` anos depois. O eSAJ aceita ``fim < inicio + 1 ano``, 364 ou 365 dias conforme o 29/02,
    então qualquer número fixo de dias desliza ou gera janelas que o servidor recusa.

    Edge cases:
        * Either side ``None`` → emits the original pair once (open-ended
          search, the server decides).
        * Interval within the limit → emits the original pair once (noop).

    Raises:
        ValueError: If a date is malformed or ``data_inicio > data_fim``.
            Defense in depth — callers usually run
            :func:`validate_intervalo_datas` first with ``max_dias=None``.
    """
    if data_inicio is None or data_fim is None:
        yield (data_inicio, data_fim)
        return

    dt_inicio = cast(datetime, _ler_limite(data_inicio, formato, "data_inicio"))
    dt_fim = cast(datetime, _ler_limite(data_fim, formato, "data_fim"))
    if dt_inicio > dt_fim:
        raise ValueError(
            f"data_inicio ({data_inicio}) é posterior a data_fim ({data_fim})."
        )

    if (max_anos is not None and max_anos < 1) or max_dias < 0:
        raise ValueError(f"max_anos deve ser >= 1 e max_dias >= 0 (recebido: {max_anos=}, {max_dias=}).")
    if dt_fim < _limite_exclusivo_janela(dt_inicio, max_dias, max_anos):
        yield (data_inicio, data_fim)
        return

    cursor = dt_inicio
    one_day = timedelta(days=1)
    while cursor <= dt_fim:
        win_end = min(_limite_exclusivo_janela(cursor, max_dias, max_anos) - one_day, dt_fim)
        yield (cursor.strftime(formato), win_end.strftime(formato))
        cursor = win_end + one_day


def run_chunked_search(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    *,
    data_inicio: str | None,
    data_fim: str | None,
    dedup_key: str,
    max_dias: int = 366,
    max_anos: int | None = None,
    paginas: object = None,
    rotulo: str = "data_julgamento",
    origem: str = "O servidor",
    formato: str = "%d/%m/%Y",
) -> pd.DataFrame:
    """Drive a search method across date windows and return a deduped DataFrame.

    Single-window case (interval ≤ ``max_dias`` or open-ended): forwards to ``fetch_window`` once and
    returns its result unchanged. No dedup, no warning — auto-chunking is invisible when not needed.

    Multi-window case:
        * Rejects ``paginas != None`` (semantic ambiguity — see issue #130).
        * Calls ``fetch_window(win_inicio, win_fim)`` for each window.
        * Captura :class:`Exception` por janela (KeyboardInterrupt/SystemExit propagam) e segue.
        * Junta as janelas com linhas (``juntar_tabelas``) e deduplica por ``dedup_key``, se houver a coluna.
        * Se alguma janela falhou, levanta :class:`ColetaParcialError` com esse resultado parcial;
          a janela que já levantou ``ColetaParcialError`` entra nele com o seu ``.resultado``.

    Args:
        fetch_window: Callable accepting ``(data_inicio, data_fim)`` strings
            (same format as the inputs) and returning a ``pd.DataFrame``.
        data_inicio: Start of the interval in ``DD/MM/YYYY`` (or ``formato``).
            Either bound ``None`` forwards the search with no chunking.
        data_fim: End of the interval, in the same format.
        dedup_key: Column used to deduplicate concatenated results.
        max_dias: Window cap, in days.
        max_anos: Teto da janela em anos de calendário; substitui ``max_dias`` (ver :func:`iter_date_windows`).
        paginas: The caller's ``paginas`` value. Forbidden in the multi-window
            path; allowed (passthrough is the caller's responsibility) in the
            single-window path.
        rotulo: Forwarded to :func:`validate_intervalo_datas` for error
            messages (e.g. ``"data_julgamento"``).
        origem: Forwarded to :func:`validate_intervalo_datas`. Default
            ``"O servidor"`` is intentionally generic — eSAJ-specific callers
            override with ``"O eSAJ"`` to keep the legacy error message.
        formato: Date format used by ``iter_date_windows``.

    Returns:
        DataFrame com todas as janelas, deduplicado por ``dedup_key`` quando há mais de uma.

    Raises:
        ValueError: For invalid date input or ``paginas != None`` in the
            multi-window path.
        ColetaParcialError: Quando uma janela falha; ``.resultado`` traz as que passaram.
    """
    validate_intervalo_datas(
        data_inicio,
        data_fim,
        rotulo=rotulo,
        max_dias=None,
        origem=origem,
        formato=formato,
    )

    windows = list(iter_date_windows(data_inicio, data_fim, max_dias=max_dias, max_anos=max_anos, formato=formato))

    if len(windows) <= 1:
        win_i, win_f = windows[0] if windows else (data_inicio, data_fim)
        return fetch_window(win_i, win_f)

    # Multi-window from here. Reject paginas before iterating — multi-window
    # semantics for paginas are ambiguous (per-window? aggregated budget?).
    if paginas is not None:
        raise ValueError(
            "auto_chunk=True não pode ser combinado com 'paginas' quando o "
            f"intervalo excede o limite do tribunal ({f'{max_anos} ano(s)' if max_anos else f'>{max_dias} dias'}). "
            "Reduza a janela."
        )

    # Todas as janelas rodam antes de levantar: o erro carrega o que já foi
    # baixado, e a lista de falhas diz quais janelas repetir.
    frames = []
    falhas: list[tuple[str | None, str | None, Exception]] = []
    for win_i, win_f in windows:
        try:
            frames.append(fetch_window(win_i, win_f))
        except Exception as exc:  # noqa: BLE001 - vai para ColetaParcialError
            falhas.append((win_i, win_f, exc))
            # Janela que já falhou em parte não perde o que leu.
            if isinstance(exc, ColetaParcialError):
                frames.append(exc.resultado)

    df = juntar_tabelas(frames, frames[0] if frames else pd.DataFrame(columns=[dedup_key]))
    if dedup_key in df.columns:
        df = df.drop_duplicates(subset=[dedup_key], keep="first").reset_index(drop=True)
    if falhas:
        resumo = resumir_falhas([f"{i} a {f}: {exc!r}" for i, f, exc in falhas], f"de {len(windows)} janela(s)")
        raise ColetaParcialError(
            f"auto_chunk: {resumo} As {len(windows) - len(falhas)} janela(s) que passaram, e o que as "
            "janelas com falha parcial leram, estão no atributo .resultado do erro; .falhas lista todas "
            "as que falharam.",
            resultado=df,
            falhas=falhas,
        ) from falhas[0][2]
    return df


def raise_on_extra_kwargs(
    exc: ValidationError,
    method: str,
    *,
    schema_cls: type[BaseModel] | None = None,
) -> None:
    """Convert pydantic ``extra_forbidden`` errors into a friendly ``TypeError``.

    Regular users expect ``TypeError: got unexpected keyword argument`` when
    they mistype a param name. Raising pydantic's ``ValidationError`` for that
    case is accurate but unfriendly. Other validation errors (bad date format,
    wrong literal, etc.) surface as-is so the caller can see them.

    When ``schema_cls`` is provided, each unknown kwarg is matched against the
    schema's declared fields via :func:`difflib.get_close_matches`; if a close
    match is found, it is included in the error message as ``(você quis dizer
    'X'?)``. This catches typos like ``data_juglamento_inicio`` ->
    ``data_julgamento_inicio``.

    Args:
        exc: The :class:`pydantic.ValidationError` raised by ``Schema(...)``.
        method: Human-readable method identifier for the error message
            (e.g. ``"TJRNScraper.cjsg()"``).
        schema_cls: Optional pydantic model whose fields are used to suggest
            close matches for unknown kwargs. When ``None``, no suggestion is
            emitted.

    Raises:
        TypeError: When *all* errors in ``exc`` are ``extra_forbidden``. The
            offending field names (and suggestions, when available) are included
            in the message. When the error mix is not pure ``extra_forbidden``
            the function returns ``None`` and the caller is expected to
            ``raise`` the original exception.
    """
    extras = [err for err in exc.errors() if err["type"] == "extra_forbidden"]
    if extras and len(extras) == len(exc.errors()):
        valid_fields = list(schema_cls.model_fields) if schema_cls is not None else []
        parts = []
        for err in extras:
            name = str(err["loc"][-1])
            close = difflib.get_close_matches(name, valid_fields, n=1, cutoff=0.7)
            if close:
                parts.append(f"'{name}' (você quis dizer '{close[0]}'?)")
            else:
                parts.append(repr(name))
        raise TypeError(mensagem_de_kwargs_inesperados(method, parts)) from exc


def _reinject_nominal_dates(
    kwargs: dict,
    nominal_dates: dict[str, Any],
) -> None:
    """Merge named date arguments sequentially into the caller's ``kwargs``."""
    for date_key, date_value in nominal_dates.items():
        if date_value is None:
            continue
        if date_key in kwargs and kwargs[date_key] is not None:
            raise ValueError(
                f"'{date_key}' foi passado como argumento nominal e via "
                f"kwargs ao mesmo tempo. Use apenas uma das formas."
            )
        kwargs[date_key] = date_value


def _validate_pipeline_schema(
    schema_cls: type[_Modelo],
    method_name: str,
    sources: tuple[dict[str, Any], ...],
) -> _Modelo:
    """Merge unique pipeline sources, instantiate, and translate unknown fields."""
    values: dict[str, Any] = {}
    for source in sources:
        duplicate = next((name for name in source if name in values), None)
        if duplicate is not None:
            # Reproduz o texto que o Python emite em ``schema_cls(**a, **b)``,
            # para que a mensagem seja a mesma de antes do merge explícito.
            raise TypeError(
                f"{schema_cls.__module__}.{schema_cls.__qualname__}() "
                f"got multiple values for keyword argument '{duplicate}'"
            )
        values.update(source)

    try:
        modelo: _Modelo = schema_cls(**values)
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, rotulo_do_metodo_chamado(method_name), schema_cls=schema_cls)
        raise
    return modelo


def apply_input_pipeline_search(
    schema_cls: type[_Modelo],
    method_name: str,
    *,
    pesquisa: str | None,
    paginas: object,
    kwargs: dict,
    data_julgamento_inicio: object = None,
    data_julgamento_fim: object = None,
    data_publicacao_inicio: object = None,
    data_publicacao_fim: object = None,
    max_dias: int | None = None,
    max_anos: int | None = None,
    origem_mensagem: str | None = None,
    consume_pesquisa_aliases: bool = False,
    nullable_pesquisa: bool = False,
    **canonical_filters: Any,
) -> _Modelo:
    """Run the canonical input-validation pipeline for search endpoints (cjsg/cjpg).

    Order:

    1. **Optionally consume ``pesquisa`` aliases** (refs #174 follow-up). Set
       ``consume_pesquisa_aliases=True`` to delegate :func:`normalize_pesquisa`
       to the helper — ``query``/``termo`` aliases in ``kwargs`` are popped
       and the canonical value is used. Default is ``False`` because the
       legacy clients already in ``main`` call :func:`normalize_pesquisa` in
       their own bodies; flipping the default would double-process and raise.
       New migrations (TJDFT/TJES/TJSP cjpg, etc.) opt-in to ``True``. Runs
       *before* the date re-injection so :func:`normalize_pesquisa` only sees
       the search-related kwargs the user passed.
    2. **Re-inject nominal date arguments into ``kwargs``** (refs #174). Clients
       that keep dates as named arguments in the public signature pass them
       here directly; non-``None`` values are merged into ``kwargs`` *before*
       :func:`normalize_datas` so alias resolution and conflict detection live
       in a single pass.
    3. :func:`normalize_paginas` — int → ``range(1, n+1)``; list/range/None passthrough.
    4. :func:`normalize_datas` — pop date aliases (``_de``/``_ate``,
       ``data_inicio``/``data_fim``) emitting :class:`DeprecationWarning` and
       returning canonical names.
    5. :func:`pop_normalize_aliases` — strip from ``kwargs`` everything already
       consumed (search aliases, date aliases, canonical date keys), so the
       same value isn't propagated twice into the schema.
    6. **Conversão das datas** por :func:`converter_intervalo_usuario` (refs #173),
       em cada par que o schema declara: vão para o ``BACKEND_DATE_FORMAT`` e
       cada limite informado é conferido antes de completar o limite aberto.
       Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``,
       :class:`datetime.date` e :class:`datetime.datetime`.
    7. :func:`validate_intervalo_datas` de julgamento e de publicação, quando o
       schema declara o par: formato e ``inicio <= fim`` sempre; o teto só com
       ``max_dias``/``max_anos``.
    8. ``schema_cls(pesquisa, paginas, **datas, **canonical_filters, **kwargs)``
       — pydantic validation with ``extra="forbid"``.
    9. :func:`raise_on_extra_kwargs` translates ``extra_forbidden`` errors into
       a :class:`TypeError`. Other validation errors propagate as-is.

    The caller is still responsible for:

    - Popping tribunal-specific deprecated aliases (``per_page``,
      ``items_per_page``) **before** invoking this helper, otherwise pydantic
      rejects them as ``extra_forbidden``.
    - Running tribunal-specific validators before pydantic (e.g. ``validate_pesquisa_length`` in TJSP).
    - Passing the window cap and ``origem_mensagem`` when the backend has a documented limit
      (eSAJ: ``max_anos=1, origem_mensagem="O eSAJ"``). The defaults disable it (audited under #128).

    The parameter is named ``origem_mensagem`` (not ``origem``) on purpose:
    several tribunal scrapers use ``origem`` as a backend filter (e.g. TJPA's
    list of jurisdictional origins). Naming the helper parameter ``origem``
    would silently capture the caller's filter via Python's keyword binding
    rules, instead of forwarding it to the schema via ``**canonical_filters``.

    The date format used by :func:`validate_intervalo_datas` (and by
    :func:`converter_intervalo_usuario`) is read from the schema's
    ``BACKEND_DATE_FORMAT`` :class:`ClassVar`, defaulting to ``"%d/%m/%Y"``
    (eSAJ). Tribunals whose backend speaks ISO declare
    ``BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"`` in their schema. This
    keeps the format coupled to the schema (where it logically belongs) instead
    of being passed redundantly by every caller.

    Args:
        schema_cls: Pydantic model class to instantiate (e.g. :class:`InputCJSGTJRN`).
        method_name: Human-readable identifier used in the ``TypeError`` message
            when ``extra_forbidden`` triggers (e.g. ``"TJRNScraper.cjsg()"``).
        pesquisa: Search term. ``None`` is allowed when ``nullable_pesquisa``
            is ``True`` (TJSP cjpg). When ``consume_pesquisa_aliases`` is
            ``True``, the value is normalized internally — pass the
            raw value from the public method.
        paginas: Pages parameter as accepted by the public method (``int``,
            ``list``, ``range``, or ``None``).
        kwargs: The caller's local ``kwargs`` dict. Mutated in place: nominal
            dates are merged in, consumed aliases are popped, and what remains
            is forwarded to the schema.
        data_julgamento_inicio: Nominal date argument from the public method
            signature. Accepts ``str`` in any of the four supported formats
            (``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``),
            :class:`datetime.date`, :class:`datetime.datetime`, or ``None``.
            A non-``None`` value is merged into ``kwargs`` before
            normalization; a key present both here and in ``kwargs`` raises
            :class:`ValueError` (collision).
        data_julgamento_fim: Como ``data_julgamento_inicio``.
        data_publicacao_inicio: Como ``data_julgamento_inicio``.
        data_publicacao_fim: Como ``data_julgamento_inicio``.
        max_dias: Window cap for date intervals, in days. ``None`` (default) disables the cap —
            used by tribunals whose backend has no documented limit (refs #128).
        max_anos: Teto em anos de calendário, repassado a :func:`validate_intervalo_datas` (eSAJ: ``1``).
        origem_mensagem: Subject of the over-limit error message (only emitted
            when ``max_dias`` is set). Examples: ``"O eSAJ"``, ``"O TJRS"``.
            ``None`` (default) falls back to ``"O backend"`` so non-eSAJ
            tribunals invoking the helper without an explicit subject don't
            leak ``"eSAJ"`` into their error messages.
        consume_pesquisa_aliases: When ``True``, the helper calls
            :func:`normalize_pesquisa` internally to consume ``query``/``termo``
            aliases from ``kwargs``. Default is ``False`` (legacy compat with
            clients that still call :func:`normalize_pesquisa` themselves).
            New migrations should set ``True`` and skip the manual call.
        nullable_pesquisa: When ``True``, the helper passes ``pesquisa or None``
            to :func:`normalize_pesquisa` — i.e. an empty string is treated as
            "not provided", letting the alias machinery decide. Used by TJSP
            cjpg, whose default is ``pesquisa=""`` (open search). When
            ``False`` (default), an empty/``None`` ``pesquisa`` without an
            alias raises :class:`TypeError`.
        **canonical_filters: Tribunal-specific filters already extracted from
            the public method signature (e.g. ``numero_processo=...``,
            ``relator=...``). They are forwarded to the schema as-is. **A key
            present in both ``canonical_filters`` and ``kwargs`` raises
            :class:`TypeError` (Python's ``schema_cls(**a, **b)`` semantics) —
            the caller is expected to pop conflicting kwargs beforehand.**

    Returns:
        Instantiated pydantic model with all fields validated.

    Raises:
        TypeError: When ``kwargs`` contains keys not declared in the schema,
            or when ``pesquisa`` is missing without ``nullable_pesquisa``.
        ValidationError: For other validation failures (bad type, format,
            literal mismatch).
        ValueError: When :func:`validate_intervalo_datas` rejects an interval,
            or when the same date key is given both nominally and via
            ``kwargs``.
    """
    if consume_pesquisa_aliases:
        pesquisa_input = (pesquisa or None) if nullable_pesquisa else pesquisa
        if nullable_pesquisa and pesquisa_input is None and not any(
            alias in kwargs for alias in SEARCH_ALIASES
        ):
            pesquisa = pesquisa or ""
        else:
            pesquisa = normalize_pesquisa(pesquisa_input, **kwargs)

    _reinject_nominal_dates(
        kwargs,
        {
            "data_julgamento_inicio": data_julgamento_inicio,
            "data_julgamento_fim": data_julgamento_fim,
            "data_publicacao_inicio": data_publicacao_inicio,
            "data_publicacao_fim": data_publicacao_fim,
        },
    )

    paginas_norm = normalize_paginas(paginas)
    datas = normalize_datas(**kwargs)
    pop_normalize_aliases(kwargs, include_canonical=True)

    origem_resolvida = origem_mensagem if origem_mensagem is not None else "O backend"
    date_format = getattr(schema_cls, "BACKEND_DATE_FORMAT", "%d/%m/%Y")
    # Só os pares que o schema declara: os demais saem como ``extra_forbidden`` adiante, e
    # conferir ou avisar antes desse erro seria ruído. Por par: converte e confere cada limite
    # (o ilegível não ganha o outro lado nem o aviso de "assumindo"), completa o limite aberto
    # e confere a janela. O preenchimento é idempotente: na família eSAJ e no cjpg do TJSP,
    # ``run_auto_chunk`` já completou o par de julgamento antes.
    schema_field_names = set(schema_cls.model_fields.keys())
    for rotulo in ("data_julgamento", "data_publicacao"):
        if not {f"{rotulo}_inicio", f"{rotulo}_fim"}.issubset(schema_field_names):
            continue
        converter_intervalo_usuario(datas, rotulo, date_format)
        fill_open_ended_dates(datas, formato=date_format, rotulo=rotulo)
        validate_intervalo_datas(
            datas[f"{rotulo}_inicio"],
            datas[f"{rotulo}_fim"],
            rotulo=rotulo,
            max_dias=max_dias,
            max_anos=max_anos,
            origem=origem_resolvida,
            formato=date_format,
        )

    schema_sources = (
        {"pesquisa": pesquisa, "paginas": paginas_norm},
        {key: value for key, value in datas.items() if value is not None},
        canonical_filters,
        kwargs,
    )
    return _validate_pipeline_schema(schema_cls, method_name, schema_sources)


__all__ = [
    "DATE_ALIASES",
    "DATE_ALIAS_TO_CANONICAL",
    "DATE_CANONICAL",
    "OPEN_ENDED_DATE_FLOOR",
    "OPEN_ENDED_DATE_FLOOR_DATE",
    "SEARCH_ALIASES",
    "IntervaloDeDatas",
    "apply_input_pipeline_search",
    "coerce_brazilian_date",
    "converter_intervalo_usuario",
    "fill_open_ended_dates",
    "iter_date_windows",
    "ler_data_usuario",
    "normalize_datas",
    "normalize_paginas",
    "normalize_pesquisa",
    "pop_deprecated_alias",
    "pop_normalize_aliases",
    "raise_on_extra_kwargs",
    "resolve_deprecated_alias",
    "run_chunked_search",
    "to_br_date",
    "validate_intervalo_datas",
    "warn_unsupported",
]
