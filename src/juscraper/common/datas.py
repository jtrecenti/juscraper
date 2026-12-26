"""Datas: a do usuário (tolerante), a do portal (estrita) e a partição de intervalos (L0, sem rede nem pandas no topo).

São os únicos leitores aceitos em ``src/`` para a data brasileira do portal
(:func:`ler_data_br`; ver ``tests/core/test_datas_br.py``) e para a data do
usuário (:func:`ler_data_usuario`; ver ``tests/core/test_datas_usuario.py``).
"""
from __future__ import annotations

import contextlib
import functools
import itertools
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import TypeVar, cast
from zoneinfo import ZoneInfo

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


FORMATO_DATA_BR = "%d/%m/%Y"
"""Formato ``strftime`` de ``DD/MM/AAAA``: o que os portais exibem e o que os backends eSAJ esperam."""

_DATA_BR_RE = re.compile(
    r"(?P<dia>\d{2})/(?P<mes>\d{2})/(?P<ano>\d{4})"
    r"(?:\s+(?P<hora>\d{2}):(?P<minuto>\d{2})(?::(?P<segundo>\d{2}))?)?",
    re.ASCII,  # ``\d`` só de 0 a 9: "２４/０９/２０２５" fica de fora
)


def _data_br_sem_hora(texto: str) -> date | None:
    if len(texto) == 10 and texto[2] == "/" and texto[5] == "/" and texto.isascii():
        dia_s, mes_s, ano_s = texto[0:2], texto[3:5], texto[6:10]
        if dia_s.isdigit() and mes_s.isdigit() and ano_s.isdigit():
            try:
                return date(int(ano_s), int(mes_s), int(dia_s))
            except ValueError:
                return None
    return None


def ler_data_br(valor: object, *, com_hora: bool = False) -> date | None:
    """``date`` de ``DD/MM/AAAA`` estrito; ``None`` fora do formato ou em data impossível.

    Dia e mês com dois dígitos e ano com quatro: ``"1/2/2024"``, ``"01/02/24"``
    e ``"31/02/2024"`` saem ``None``. É a regra única para a data que vem de um portal.

    Args:
        valor: Texto da data; o que não for ``str`` sai ``None``.
        com_hora: Aceita também ``DD/MM/AAAA HH:MM`` e ``DD/MM/AAAA HH:MM:SS``,
            com a hora conferida e descartada.

    Returns:
        A data, ou ``None``.

    Examples: Exemplo
        >>> ler_data_br("24/09/2025")
        datetime.date(2025, 9, 24)
        >>> ler_data_br("24/09/2025 15:10:17", com_hora=True)
        datetime.date(2025, 9, 24)
        >>> ler_data_br("1/2/24") is None
        True
    """
    if not isinstance(valor, str):
        return None
    texto = valor.strip()
    if len(texto) == 10:
        return _data_br_sem_hora(texto)
    if not com_hora:
        return None
    return _data_e_hora_br(texto)[0]


def _data_e_hora_br(valor: object) -> tuple[date | None, datetime | None]:
    """``(date, datetime)`` de ``DD/MM/AAAA[ HH:MM[:SS]]`` estrito; ``(None, None)`` fora do formato."""
    if not isinstance(valor, str):
        return None, None
    texto = valor.strip()
    if len(texto) == 10:
        return _data_br_sem_hora(texto), None
    achado = _DATA_BR_RE.fullmatch(texto)
    if achado is None:
        return None, None
    try:
        dia = date(int(achado["ano"]), int(achado["mes"]), int(achado["dia"]))
        if achado["hora"] is None:
            return dia, None
        hora = time(int(achado["hora"]), int(achado["minuto"]), int(achado["segundo"] or 0))
    except ValueError:
        return None, None
    return dia, datetime.combine(dia, hora)


def ler_data_e_hora_br(valor: object) -> tuple[date | None, datetime | None]:
    """``(date, datetime)`` de ``DD/MM/AAAA[ HH:MM[:SS]]`` estrito, lido uma vez só.

    É o par das colunas ``data*`` e ``data_hora*``: a data sai como em
    :func:`ler_data_br` com ``com_hora=True``, e a data com a hora como em
    :func:`ler_data_hora_br` (``None`` sem a hora).

    Examples: Exemplo
        >>> ler_data_e_hora_br("24/09/2025 15:10:17")
        (datetime.date(2025, 9, 24), datetime.datetime(2025, 9, 24, 15, 10, 17))
        >>> ler_data_e_hora_br("24/09/2025")
        (datetime.date(2025, 9, 24), None)
    """
    return _data_e_hora_br(valor)


def ler_data_hora_br(valor: object) -> datetime | None:
    """``datetime`` de ``DD/MM/AAAA HH:MM`` ou ``DD/MM/AAAA HH:MM:SS`` estrito; ``None`` fora do formato.

    A regra de :func:`ler_data_br`, guardando a hora; a data sem hora sai ``None``.

    Examples: Exemplo
        >>> ler_data_hora_br("24/09/2025 15:10:17")
        datetime.datetime(2025, 9, 24, 15, 10, 17)
        >>> ler_data_hora_br("24/09/2025") is None
        True
    """
    return ler_data_e_hora_br(valor)[1]


_DATA_E_HORA_ISO_RE = re.compile(
    r"(?P<ano>\d{4})-(?P<mes>\d{2})-(?P<dia>\d{2})"
    r"(?:[T ](?P<hora>[01]\d|2[0-3]):(?P<minuto>[0-5]\d)(?::(?P<segundo>[0-5]\d)(?:\.(?P<fracao>\d+))?)?"
    r"(?P<fuso>Z|[+-]\d{2}:?\d{2})?)?",
    re.ASCII,
)


def _data_iso_sem_hora(texto: str) -> date | None:
    if len(texto) != 10 or texto[4] != "-" or texto[7] != "-" or not texto.isascii():
        return None
    ano_s, mes_s, dia_s = texto[0:4], texto[5:7], texto[8:10]
    if not (ano_s.isdigit() and mes_s.isdigit() and dia_s.isdigit()):
        return None
    try:
        return date(int(ano_s), int(mes_s), int(dia_s))
    except ValueError:
        return None


def ler_data_iso(valor: object, *, com_hora: bool = False) -> date | None:
    """``date`` de ``AAAA-MM-DD`` estrito; ``None`` fora do formato ou em data impossível.

    É a regra única para a data ISO que vem de um portal (``date.fromisoformat``
    aceitaria ``20240305``).

    Args:
        valor: Texto da data; o que não for ``str`` sai ``None``.
        com_hora: Aceita também a hora depois do ``T`` ou de um espaço
            (``AAAA-MM-DDTHH:MM[:SS[.fff]]``, com fuso ``Z`` ou ``±HH:MM`` opcional),
            conferida e descartada. Com fuso, a data é a do horário de Brasília
            (:func:`ler_data_e_hora_iso`).

    Returns:
        A data, ou ``None``.

    Examples: Exemplo
        >>> ler_data_iso("2024-03-05")
        datetime.date(2024, 3, 5)
        >>> ler_data_iso("2024-03-05T15:10:17.231", com_hora=True)
        datetime.date(2024, 3, 5)
        >>> ler_data_iso("20240305") is None
        True
    """
    if com_hora:
        return ler_data_e_hora_iso(valor)[0]
    if not isinstance(valor, str):
        return None
    return _data_iso_sem_hora(valor.strip())


# O horário de Brasília, com o horário de verão de cada ano (até 2019): a hora com fuso
# sai nele. No Windows, o ``zoneinfo`` lê o fuso do pacote ``tzdata``, dependência do juscraper.
FUSO_DE_BRASILIA = ZoneInfo("America/Sao_Paulo")


@functools.cache
def _tzinfo_do_fuso(fuso: str) -> timezone | None:
    """O ``timezone`` de ``Z``, ``±HH:MM`` ou ``±HHMM``; ``None`` fora do relógio (``+24:00``, ``+03:75``)."""
    if fuso == "Z":
        return UTC
    sinal = 1 if fuso[0] == "+" else -1
    horas = int(fuso[1:3])
    minutos = int(fuso[-2:])
    if horas > 23 or minutos > 59:
        return None
    return timezone(timedelta(hours=sinal * horas, minutes=sinal * minutos))


def _instante_iso(achado: re.Match[str]) -> tuple[date | None, datetime | None]:
    """O dia e o instante (em Brasília se houver fuso) dos grupos casados pela regex ISO."""
    ano, mes, dia_s, hora, minuto, segundo, fracao_s, fuso = achado.groups()
    tz = None if fuso is None else _tzinfo_do_fuso(fuso)
    try:
        ano_n, mes_n, dia_n = int(ano), int(mes), int(dia_s)
        fracao = int(fracao_s[:6].ljust(6, "0")) if fracao_s else 0
        if fuso is not None and tz is None:
            return date(ano_n, mes_n, dia_n), None
        instante = datetime(ano_n, mes_n, dia_n, int(hora), int(minuto), int(segundo or 0), fracao, tzinfo=tz)
    except ValueError:
        return None, None
    if tz is None:
        return instante.date(), instante
    try:  # o instante em Brasília pode cair fora de 0001 a 9999
        local = instante.astimezone(FUSO_DE_BRASILIA)
    except (ValueError, OverflowError):
        return instante.date(), None
    return local.date(), local.replace(tzinfo=None)


def ler_data_e_hora_iso(valor: object) -> tuple[date | None, datetime | None]:
    """``(date, datetime)`` de ``AAAA-MM-DD[THH:MM[:SS[.fff]][fuso]]`` estrito, lido uma vez só.

    O par das colunas ``data*`` e ``data_hora*``: a data como em
    :func:`ler_data_iso` com ``com_hora=True`` e a data com a hora, sem fuso,
    ``None`` sem a hora. Sem fuso, a hora fica como o portal a grava; com fuso
    (``Z``, ``-03:00``), a data e a hora saem no horário de Brasília
    (:data:`FUSO_DE_BRASILIA`, com o horário de verão). A fração de segundo vai
    até o microssegundo.

    Examples: Exemplo
        >>> ler_data_e_hora_iso("2024-03-05T15:10:17")
        (datetime.date(2024, 3, 5), datetime.datetime(2024, 3, 5, 15, 10, 17))
        >>> ler_data_e_hora_iso("2026-11-20T01:30:40Z")
        (datetime.date(2026, 11, 19), datetime.datetime(2026, 11, 19, 22, 30, 40))
    """
    if not isinstance(valor, str):
        return None, None
    texto = valor.strip()
    if len(texto) == 10:
        return _data_iso_sem_hora(texto), None
    achado = _DATA_E_HORA_ISO_RE.fullmatch(texto)
    if achado is None:
        return None, None
    if achado.group(4) is None:
        return _data_iso_sem_hora(texto[:10]), None
    return _instante_iso(achado)


def e_data_ausente(valor: object, marcador: date) -> bool:
    """``valor`` é o ``marcador``: a data com que o backend grava a que falta.

    Reconhece a data (``date``, ``datetime``, ``pd.Timestamp``) e o texto que
    começa por ela em ISO ou em ``DD/MM/AAAA``.

    Examples: Exemplo
        >>> e_data_ausente("30/12/1899", date(1899, 12, 30))
        True
    """
    if isinstance(valor, datetime):  # também pd.Timestamp; o NaT não é igual a data nenhuma
        return valor.date() == marcador
    if isinstance(valor, date):
        return valor == marcador
    if isinstance(valor, str):
        return valor.strip().startswith(_prefixos(marcador))
    return False


@functools.cache
def _prefixos(marcador: date) -> tuple[str, str]:
    """O ``marcador`` em ISO e em ``DD/MM/AAAA`` (f-string: o ``strftime("%Y")`` da glibc não completa o ano 1)."""
    return marcador.isoformat(), f"{marcador.day:02d}/{marcador.month:02d}/{marcador.year:04d}"


def partir_em(inicio: date, fim: date, partes: int) -> list[tuple[date, date]]:
    """``inicio`` a ``fim`` (inclusivos) em ``partes`` janelas contíguas, sem dia em comum; a mais antiga primeiro.

    As janelas têm o mesmo número de dias, ou um a mais, e nunca ficam
    vazias: com menos dias que ``partes``, sai uma janela por dia. A sobra
    vai para as mais antigas: com duas partes, é :func:`partir_ao_meio`.

    Raises:
        ValueError: Se ``inicio`` não vem antes de ``fim``, ou com menos de duas ``partes``.
    """
    if inicio >= fim or partes < 2:
        raise ValueError(f"Janela de {inicio} a {fim} não pode ser cortada em {partes} partes.")
    dias = (fim - inicio).days + 1
    partes = min(partes, dias)
    limites = [inicio + timedelta(days=-(-dias * parte // partes)) for parte in range(partes + 1)]
    return [(comeco, seguinte - timedelta(days=1)) for comeco, seguinte in itertools.pairwise(limites)]


def partir_ao_meio(inicio: date, fim: date) -> tuple[tuple[date, date], tuple[date, date]]:
    """As duas metades de ``inicio`` a ``fim`` (inclusivos), contíguas e sem dia em comum; a mais antiga primeiro.

    A coleta integral do STF parte a janela por esta regra.

    Raises:
        ValueError: Se ``inicio`` não vem antes de ``fim``: o dia único não se parte, e quem chama
            decide antes o que fazer com ele.
    """
    if inicio >= fim:
        raise ValueError(f"Janela de {inicio} a {fim} não pode ser partida ao meio.")
    antiga, recente = partir_em(inicio, fim, 2)
    return antiga, recente


# Data-zero pragmática para o judiciário brasileiro digital: anterior à
# informatização da maioria dos backends. Usada como ``data_*_inicio`` quando
# o usuário informa apenas ``data_*_fim`` — em vez de amputar a janela, o
# auto-chunk divide o intervalo e baixa tudo. O ``fill_open_ended_dates`` a
# escreve no formato do backend. Também é o piso da divisão por data (TJMT, TJPB, TJRO).
OPEN_ENDED_DATE_FLOOR_DATE = date(1990, 1, 1)


def to_br_date(date_str: str | None) -> str | None:
    """A data do usuário em ``DD/MM/AAAA``, por :func:`coerce_brazilian_date`; ``None`` e o ilegível passam intactos.

    Formulários como os do eSAJ e do PJe ignoram a data ISO sem avisar e buscam
    sem filtro, por isso a conversão fica na fronteira do raspador.
    """
    return coerce_brazilian_date(date_str, FORMATO_DATA_BR)


def ler_limite(valor: object, formato: str, nome: str) -> datetime | None:
    """O limite ``nome`` lido em ``formato``; ``None`` quando não informado."""
    if valor is None:
        return None
    # TypeError tambem cai aqui: coerce_brazilian_date devolve intacto o tipo
    # nao suportado (ex.: int), e o strptime levanta TypeError.
    try:
        return datetime.strptime(cast(str, valor), formato).replace(tzinfo=UTC)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"'{nome}' inválida: {valor!r}. Formato esperado: {formato}.") from exc


@dataclass(frozen=True, kw_only=True)
class OpcoesDoIntervalo:
    """As opções de :func:`validate_intervalo_datas`; sem nenhuma, só o formato ``DD/MM/AAAA`` e a ordem.

    Attributes:
        max_anos: Teto em anos de calendário (``fim < inicio + max_anos anos``, o do eSAJ). ``None`` deixa só a
            conferência do ``formato`` e de ``data_inicio <= data_fim``: é o caso do tribunal cujo backend não
            documenta limite (auditoria #128).
        formato: Formato ``strptime`` dos textos de entrada.
        rotulo: Nome do par de datas nas mensagens de erro (``"data_julgamento"``).
        origem: Sujeito da mensagem de intervalo acima do limite (``"O eSAJ"``, ``"O TJRS"``): sai como
            ``"{origem} aceita no máximo N ano(s)..."``.
    """

    max_anos: int | None = None
    formato: str = FORMATO_DATA_BR
    rotulo: str = "data"
    origem: str = "O backend"


def validate_intervalo_datas(
    data_inicio: object,
    data_fim: object,
    opcoes: OpcoesDoIntervalo | None = None,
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
        opcoes: Formato, janela e rótulos; ver :class:`OpcoesDoIntervalo`.

    Raises:
        ValueError: Se um limite informado, mesmo sozinho, não casa com
            ``formato``, se ``data_inicio > data_fim`` ou se o intervalo
            passa de ``max_anos``.
    """
    opcoes = opcoes or OpcoesDoIntervalo()
    dt_inicio = ler_limite(data_inicio, opcoes.formato, f"{opcoes.rotulo}_inicio")
    dt_fim = ler_limite(data_fim, opcoes.formato, f"{opcoes.rotulo}_fim")
    if dt_inicio is None or dt_fim is None:
        return

    if dt_inicio > dt_fim:
        raise ValueError(
            f"'{opcoes.rotulo}_inicio' ({data_inicio}) é posterior a "
            f"'{opcoes.rotulo}_fim' ({data_fim})."
        )

    if opcoes.max_anos is not None and dt_fim >= _limite_exclusivo_janela(dt_inicio, opcoes.max_anos):
        dica = " ou use cjsg()/cjpg() com auto_chunk=True (default)" if opcoes.rotulo == "data_julgamento" else ""
        raise ValueError(
            f"{opcoes.origem} aceita no máximo {opcoes.max_anos} ano(s) entre '{opcoes.rotulo}_inicio' e "
            f"'{opcoes.rotulo}_fim', com o fim "
            f"antes do aniversário do início (recebido: de {data_inicio} a {data_fim}). Divida a consulta em "
            f"janelas menores{dica}."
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
    validate_intervalo_datas(datas.get(inicio), datas.get(fim), OpcoesDoIntervalo(formato=formato, rotulo=rotulo))
    return lidas[inicio], lidas[fim]


def _limite_exclusivo_janela(inicio: datetime, max_anos: int) -> datetime:
    """Primeiro dia que uma janela iniciada em ``inicio`` já não pode alcançar."""
    # 29/02 vira 28/02, o mais conservador entre 28/02 e 01/03 quando o ano de chegada não é bissexto.
    dia = 28 if (inicio.month, inicio.day) == (2, 29) else inicio.day
    return inicio.replace(year=inicio.year + max_anos, day=dia)


def iter_date_windows(
    data_inicio: str | None,
    data_fim: str | None,
    *,
    max_anos: int,
    formato: str = FORMATO_DATA_BR,
) -> Iterator[tuple[str | None, str | None]]:
    """Divide o intervalo inclusivo em janelas disjuntas de até ``max_anos`` anos, no formato das datas de entrada.

    Com um limite aberto ou uma janela só, mantém o par original. Cada janela
    termina na véspera do aniversário do início (regra do eSAJ, inclusive em
    anos bissextos).

    Raises:
        ValueError: Data inválida, intervalo invertido ou limite inválido.
    """
    if data_inicio is None or data_fim is None:
        yield (data_inicio, data_fim)
        return

    dt_inicio = cast(datetime, ler_limite(data_inicio, formato, "data_inicio"))
    dt_fim = cast(datetime, ler_limite(data_fim, formato, "data_fim"))
    if dt_inicio > dt_fim:
        raise ValueError(
            f"data_inicio ({data_inicio}) é posterior a data_fim ({data_fim})."
        )

    if max_anos < 1:
        raise ValueError(f"max_anos deve ser >= 1 (recebido: {max_anos}).")
    if dt_fim < _limite_exclusivo_janela(dt_inicio, max_anos):
        yield (data_inicio, data_fim)
        return

    cursor = dt_inicio
    while cursor <= dt_fim:
        seguinte = _limite_exclusivo_janela(cursor, max_anos)
        fim = min(seguinte - timedelta(days=1), dt_fim)
        yield cursor.strftime(formato), fim.strftime(formato)
        cursor = seguinte
