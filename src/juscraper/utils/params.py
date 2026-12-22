"""Utility functions for normalizing public API parameters across all scrapers."""
import contextlib
import difflib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from numbers import Integral
from typing import Any, TypeVar, cast

import pandas as pd
from pydantic import BaseModel, ValidationError

from ..core.avisos import avisar
from ..core.base import mensagem_de_kwargs_inesperados, rotulo_do_metodo_chamado
from ..core.exceptions import ColetaParcialError, causa_original
from ..core.failures import Destino, descrever_erro, destino_da_falha, falha_propaga, resumir_falhas
from ..core.parse_utils import FORMATO_DATA_BR, juntar_tabelas
from .pagination.retomada import fins_abertos_da_pasta

# As quatro datas canônicas dos métodos de busca. Quem as recebe por ``**kwargs``
# as tira de lá com :func:`pop_datas_canonicas` depois de lê-las.
DATE_CANONICAL: tuple[str, ...] = (
    "data_julgamento_inicio", "data_julgamento_fim",
    "data_publicacao_inicio", "data_publicacao_fim",
)


def pop_datas_canonicas(kwargs: dict) -> None:
    """Tira de ``kwargs`` as quatro datas canônicas que :func:`normalize_datas` já leu.

    :func:`normalize_datas` lê da própria cópia de ``kwargs`` (a que o Python
    monta no ``**``), e o dicionário de quem chama continua com as datas. Quem
    recebe as datas por ``**kwargs`` tira-as aqui para que só os valores
    normalizados sigam adiante, e não os mesmos valores duas vezes.

    Args:
        kwargs: O ``kwargs`` de quem chama, alterado no lugar.
    """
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


def normalize_pesquisa(pesquisa: str | None = None) -> str:
    """Confere que ``pesquisa`` foi informada.

    Returns:
        O termo de busca.

    Raises:
        TypeError: Quando ``pesquisa`` é ``None``.
    """
    if pesquisa is None:
        raise TypeError("É necessário fornecer o parâmetro 'pesquisa'.")
    return pesquisa


def informado(valor: object) -> bool:
    """Diz se um critério de busca foi informado.

    ``None``, lista vazia e texto vazio ou só com espaços contam como
    ausentes: o portal recebe esse texto como campo vazio, e contá-lo como
    critério deixaria passar a busca que ele recusa.
    """
    if isinstance(valor, str):
        return bool(valor.strip())
    return bool(valor)


def exigir_algum_criterio(rotulo: str, exigencia: str, **criterios: object) -> None:
    """Recusa, antes da requisição, a busca sem nenhum dos ``criterios`` que o portal exige.

    Para o portal que recusa a busca sem termo ou sem campo preenchido
    (``tests/test_busca_sem_criterio.py`` confere cada endpoint de busca). Chamada no
    ``model_validator`` do schema, onde o ``ValueError`` sai como
    ``ValidationError``, sua subclasse.

    Args:
        rotulo: Tribunal e endpoint, como ``"TJPI cjsg"``.
        exigencia: O que o portal diz ou faz sem esses critérios, para a
            mensagem.
        **criterios: Os critérios que bastam ao portal, pelo nome do parâmetro
            público, com o valor recebido; conferidos por :func:`informado`.

    Raises:
        ValueError: Nenhum dos ``criterios`` foi informado.
    """
    if any(informado(valor) for valor in criterios.values()):
        return
    nomes = ", ".join(criterios)
    alvo = nomes if len(criterios) == 1 else f"ao menos um de: {nomes}"
    raise ValueError(f"{rotulo}: informe {alvo}. {exigencia}")


def normalize_datas(**kwargs: Any) -> dict[str, Any]:
    """Separa as quatro datas canônicas de ``kwargs``.

    Nomes canônicos: ``data_julgamento_inicio``, ``data_julgamento_fim``,
    ``data_publicacao_inicio`` e ``data_publicacao_fim``. Outro nome de data
    fica em ``kwargs`` e o schema o recusa com ``TypeError``.

    Returns:
        Dicionário com as quatro chaves canônicas (valores podem ser ``None``).
    """
    return {key: kwargs.get(key) for key in DATE_CANONICAL}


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
# Os mesmos formatos para quem lê: ``"%d/%m/%Y"`` -> ``"DD/MM/AAAA"``.
_FORMATOS_ACEITOS = tuple(
    fmt.replace("%d", "DD").replace("%m", "MM").replace("%Y", "AAAA") for fmt in _ACCEPTED_DATE_FORMATS
)
_FORMATOS_ACEITOS_TEXTO = ", ".join(_FORMATOS_ACEITOS)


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


def data_usuario_iso(value: object) -> str | None:
    """A data do usuário (:func:`ler_data_usuario`) em ``AAAA-MM-DD``; ``None`` fora dos formatos aceitos."""
    data = ler_data_usuario(value)
    return data.isoformat() if data else None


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


@dataclass(frozen=True, kw_only=True)
class OpcoesDoIntervalo:
    """As opções de :func:`validate_intervalo_datas`; sem nenhuma, vale o intervalo de um ano do eSAJ.

    Attributes:
        max_dias: Intervalo máximo em dias; o padrão, 366, admite um ano de calendário mesmo com 29/02. ``None``
            desliga a janela e deixa só a conferência do ``formato`` e de ``data_inicio <= data_fim``: é o
            caso do tribunal cujo backend não documenta limite (auditoria #128) e de :func:`run_chunked_search`,
            que valida formato e ordem sem teto (#130).
        max_anos: Teto em anos de calendário (``fim < inicio + max_anos anos``); substitui ``max_dias``.
        formato: Formato ``strptime`` dos textos de entrada.
        rotulo: Nome do par de datas nas mensagens de erro (``"data_julgamento"``).
        origem: Sujeito da mensagem de intervalo acima do limite (``"O eSAJ"``, ``"O TJRS"``): sai como
            ``"{origem} aceita no máximo N dias..."``.
    """

    max_dias: int | None = 366
    max_anos: int | None = None
    formato: str = "%d/%m/%Y"
    rotulo: str = "data"
    origem: str = "O eSAJ"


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
            passa de ``max_dias``.
    """
    opcoes = opcoes or OpcoesDoIntervalo()
    dt_inicio = _ler_limite(data_inicio, opcoes.formato, f"{opcoes.rotulo}_inicio")
    dt_fim = _ler_limite(data_fim, opcoes.formato, f"{opcoes.rotulo}_fim")
    if dt_inicio is None or dt_fim is None:
        return

    if dt_inicio > dt_fim:
        raise ValueError(
            f"'{opcoes.rotulo}_inicio' ({data_inicio}) é posterior a "
            f"'{opcoes.rotulo}_fim' ({data_fim})."
        )

    if opcoes.max_anos is not None and dt_fim >= _limite_exclusivo_janela(dt_inicio, 0, opcoes.max_anos):
        dica = " ou use cjsg()/cjpg() com auto_chunk=True (default)" if opcoes.rotulo == "data_julgamento" else ""
        raise ValueError(
            f"{opcoes.origem} aceita no máximo {opcoes.max_anos} ano(s) entre '{opcoes.rotulo}_inicio' e "
            f"'{opcoes.rotulo}_fim', com o fim "
            f"antes do aniversário do início (recebido: de {data_inicio} a {data_fim}). Divida a consulta em "
            f"janelas menores{dica}."
        )
    if opcoes.max_dias is None or opcoes.max_anos is not None:
        return

    dias = (dt_fim - dt_inicio).days
    if dias > opcoes.max_dias:
        raise ValueError(
            f"{opcoes.origem} aceita no máximo {opcoes.max_dias} dias entre '{opcoes.rotulo}_inicio' "
            f"e '{opcoes.rotulo}_fim' (recebido: {dias} dias, de {data_inicio} a "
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
    sem_janela = OpcoesDoIntervalo(max_dias=None, formato=formato, rotulo=rotulo)
    validate_intervalo_datas(datas.get(inicio), datas.get(fim), sem_janela)
    return lidas[inicio], lidas[fim]


# Data-zero pragmática para o judiciário brasileiro digital: anterior à
# informatização da maioria dos backends. Usada como ``data_*_inicio`` quando
# o usuário informa apenas ``data_*_fim`` — em vez de amputar a janela, o
# auto-chunk divide o intervalo e baixa tudo. Definida em BR; convertida para
# o formato do backend pelo ``fill_open_ended_dates``. Em ``date``, piso da divisão por data (TJMT, TJPB, TJRO).
OPEN_ENDED_DATE_FLOOR_DATE = date(1990, 1, 1)
OPEN_ENDED_DATE_FLOOR = OPEN_ENDED_DATE_FLOOR_DATE.strftime("%d/%m/%Y")


@dataclass(frozen=True, kw_only=True)
class OpcoesDeDatasAbertas:
    """As opções de :func:`fill_open_ended_dates`.

    Attributes:
        formato: Formato ``strftime`` do backend (``"%d/%m/%Y"`` no eSAJ, ``"%Y-%m-%d"`` nos backends ISO).
        rotulo: ``"data_julgamento"`` ou ``"data_publicacao"``.
        fim_da_retomada: O ``_fim`` que a primeira sessão da pasta de ``retomada`` preencheu, usado no lugar de
            hoje: a retomada em outro dia repete a mesma busca.
        aviso: Com ``False``, preenche sem o ``UserWarning``: o auto-chunk do eSAJ completa o par só para
            decidir as janelas, e o aviso sai de quem o preenche de fato.
        piso: A data mais antiga que o portal aceita, do ``PISO_DA_DATA`` do schema (TJRR: 01/01/2006), no
            lugar de ``OPEN_ENDED_DATE_FLOOR``. O ``_fim`` anterior a ele fica sem ``_inicio``, para o schema o
            recusar pela data mínima, e não pelo início que ninguém passou.
    """

    formato: str = "%d/%m/%Y"
    rotulo: str = "data_julgamento"
    fim_da_retomada: str | None = None
    aviso: bool = True
    piso: date | None = None


def fill_open_ended_dates(datas: dict, opcoes: OpcoesDeDatasAbertas | None = None) -> None:
    """Preenche par ``data_<rotulo>_inicio/fim`` quando exatamente um lado é ``None``.

    Mutação in-place. Idempotente: noop quando ambos preenchidos ou ambos
    ``None``. Refs: bug do TJSP cjpg que enviava ``dadosConsulta.dtFim=``
    vazio ao backend, fazendo o eSAJ retornar "tudo desde X até hoje" e o
    paginador iterar sobre dezenas de milhares de páginas.

    - Só ``_inicio``: ``_fim = data de hoje`` (no formato canônico).
    - Só ``_fim``: ``_inicio = OPEN_ENDED_DATE_FLOOR`` (``"01/01/1990"`` em
      BR, ``"1990-01-01"`` em ISO), ou ``piso``, no formato canônico.

    Em ambos os casos emite :class:`UserWarning` orientando o usuário a
    passar a data explicitamente para restringir a janela.

    Args:
        datas: Dict com as chaves ``data_<rotulo>_inicio`` e
            ``data_<rotulo>_fim``. Mutado in-place.
        opcoes: Formato, rótulo, piso e aviso; ver :class:`OpcoesDeDatasAbertas`.
    """
    opcoes = opcoes or OpcoesDeDatasAbertas()
    key_inicio = f"{opcoes.rotulo}_inicio"
    key_fim = f"{opcoes.rotulo}_fim"
    val_inicio = datas.get(key_inicio)
    val_fim = datas.get(key_fim)

    if val_inicio is None and val_fim is not None:
        piso = opcoes.piso
        if piso is not None and (fim := _ler_limite(val_fim, opcoes.formato, key_fim)) and fim.date() < piso:
            return
        floor = (opcoes.piso or OPEN_ENDED_DATE_FLOOR_DATE).strftime(opcoes.formato)
        datas[key_inicio] = floor
        if opcoes.aviso:
            avisar(
                f"'{key_inicio}' não foi informada -- assumindo {floor!r}. Para "
                f"restringir a busca, passe '{key_inicio}' explicitamente.",
                UserWarning,
            )
    elif val_fim is None and val_inicio is not None:
        if opcoes.fim_da_retomada is not None:
            datas[key_fim] = opcoes.fim_da_retomada
            origem = "a data atual na primeira sessão desta retomada"
        else:
            datas[key_fim] = datetime.now().astimezone().strftime(opcoes.formato)
            origem = "data atual"
        if opcoes.aviso:
            avisar(
                f"'{key_fim}' não foi informada -- assumindo {datas[key_fim]!r} ({origem}). "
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
    """Divide o intervalo inclusivo em janelas disjuntas no mesmo formato das datas de entrada.

    Com um limite aberto ou uma janela só, mantém o par original. Com
    ``max_anos``, cada janela termina na véspera do aniversário do início
    (regra do eSAJ, inclusive em anos bissextos). Com ``max_dias``, o limite
    é a diferença em dias entre as duas datas.

    Raises:
        ValueError: Data inválida, intervalo invertido ou limite inválido.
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
    while cursor <= dt_fim:
        seguinte = _limite_exclusivo_janela(cursor, max_dias, max_anos)
        fim = min(seguinte - timedelta(days=1), dt_fim)
        yield cursor.strftime(formato), fim.strftime(formato)
        cursor = seguinte


def recusar_paginas_na_divisao(paginas: object, *, max_dias: int = 366, max_anos: int | None = None) -> None:
    """Levanta ``ValueError`` para ``paginas`` na busca dividida em janelas: por janela ou no total, seria ambíguo.

    Raises:
        ValueError: ``paginas`` não é ``None``.
    """
    if paginas is not None:
        raise ValueError(
            "auto_chunk=True não pode ser combinado com 'paginas' quando o "
            f"intervalo excede o limite do tribunal ({f'{max_anos} ano(s)' if max_anos else f'>{max_dias} dias'}). "
            "Reduza a janela."
        )


def sem_repetidos(tabela: pd.DataFrame, chave: str) -> pd.DataFrame:
    """A tabela das janelas sem a linha repetida pela ``chave`` (fica a primeira); sem a coluna, como veio.

    A regra da divisão em janelas do eSAJ, com e sem ``retomada``
    (:func:`run_chunked_search` e ``_esaj/janelas.py::baixar_janelas``), e
    das passadas do ``cjpg`` do eSAJ. A linha sem a chave (vazia ou ausente)
    fica: sem o identificador, nada diz que ela repete outra, como na
    conferência de páginas (``ConferenciaDePaginas``).
    """
    if chave not in tabela.columns:
        return tabela
    valores = tabela[chave]
    com_chave = valores.notna() & (valores.astype(str).str.strip() != "")
    repetida = com_chave & valores.where(com_chave).duplicated(keep="first")
    return tabela[~repetida].reset_index(drop=True)


def _pedir_janela(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    win_i: str | None,
    win_f: str | None,
    frames: list[pd.DataFrame],
) -> Exception | None:
    """Pede uma janela e põe em ``frames`` o que ela leu; devolve a falha dela, ``None`` sem falha.

    Raises:
        Exception: A falha que a matriz de falhas manda propagar, como veio.
    """
    try:
        frames.append(fetch_window(win_i, win_f))
    except ColetaParcialError as parcial:
        frames.append(parcial.resultado)  # janela que já falhou em parte não perde o que leu
        return parcial
    except Exception as exc:
        if falha_propaga(exc):
            raise
        return exc
    return None


@dataclass(frozen=True, kw_only=True)
class OpcoesDaDivisao:
    """As opções de :func:`run_chunked_search`; as de janela e de rótulo são as de :func:`iter_date_windows`.

    Attributes:
        max_dias: Tamanho máximo de cada janela, em dias.
        max_anos: Teto em anos de calendário de cada janela; substitui ``max_dias``.
        paginas: O ``paginas`` do usuário, recusado quando a busca tem mais de uma janela.
        rotulo: Nome do par de datas nas mensagens de erro.
        origem: Sujeito das mensagens de erro de intervalo.
        formato: Formato ``strptime`` das datas.
    """

    max_dias: int = 366
    max_anos: int | None = None
    paginas: object = None
    rotulo: str = "data_julgamento"
    origem: str = "O servidor"
    formato: str = "%d/%m/%Y"


def run_chunked_search(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    *,
    data_inicio: str | None,
    data_fim: str | None,
    dedup_key: str,
    opcoes: OpcoesDaDivisao | None = None,
) -> pd.DataFrame:
    """Divide a busca em janelas e remove repetidos pela coluna ``dedup_key``.

    Uma janela só devolve a tabela como veio, inclusive com repetidos.
    Os parâmetros de data são os de :func:`iter_date_windows` e os rótulos
    de erro são os de :func:`validate_intervalo_datas`; as ``opcoes`` são as de
    :class:`OpcoesDaDivisao`.

    Raises:
        ValueError: Datas inválidas ou ``paginas`` em busca com várias janelas.
        ColetaParcialError: Falha em uma ou mais janelas, com as linhas já lidas.
    """
    opcoes = opcoes or OpcoesDaDivisao()
    validate_intervalo_datas(
        data_inicio, data_fim,
        OpcoesDoIntervalo(max_dias=None, rotulo=opcoes.rotulo, origem=opcoes.origem, formato=opcoes.formato),
    )
    windows = list(
        iter_date_windows(
            data_inicio, data_fim, max_dias=opcoes.max_dias, max_anos=opcoes.max_anos, formato=opcoes.formato
        )
    )
    if len(windows) == 1:
        return fetch_window(*windows[0])
    recusar_paginas_na_divisao(opcoes.paginas, max_dias=opcoes.max_dias, max_anos=opcoes.max_anos)
    return juntar_janelas(fetch_window, windows, dedup_key)


def juntar_janelas(
    fetch_window: Callable[[str | None, str | None], pd.DataFrame],
    windows: list[tuple[str | None, str | None]],
    dedup_key: str,
) -> pd.DataFrame:
    """Baixa janelas já calculadas e deduplica também o resultado de uma coleta parcial.

    A falha de uma janela entra no resumo final. Se o portal bloquear a
    coleta, as janelas seguintes entram na lista de falhas sem novo pedido.

    Raises:
        ColetaParcialError: Uma ou mais janelas falharam.
    """
    frames: list[pd.DataFrame] = []
    falhas: list[tuple[str | None, str | None, Exception]] = []
    for posicao, (win_i, win_f) in enumerate(windows):
        erro = _pedir_janela(fetch_window, win_i, win_f, frames)
        if erro is None:
            continue
        falhas.append((win_i, win_f, erro))
        # O bloqueio dentro da janela que falhou em parte (a falha original, em qualquer etapa da cadeia)
        # encerra as seguintes como o da janela inteira.
        if destino_da_falha(causa_original(erro)) is Destino.ENCERRA:
            falhas.extend((i, f, erro) for i, f in windows[posicao + 1:])
            break
    df = sem_repetidos(juntar_tabelas(frames, frames[0] if frames else pd.DataFrame(columns=[dedup_key])), dedup_key)
    if falhas:
        resumo = resumir_falhas(
            [f"{i} a {f}: {descrever_erro(exc)}" for i, f, exc in falhas],
            f"de {len(windows)} janela(s)",
        )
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
            elif name == "diretorio" and "retomada" in valid_fields:
                # Quem aprendeu ``diretorio=`` no eSAJ tenta o mesmo nos outros tribunais (#134).
                parts.append(f"'{name}' (para gravar a coleta numa pasta, use 'retomada')")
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


def fins_da_retomada_ou_da_pasta(fins: Mapping[str, str] | None, kwargs: dict) -> Mapping[str, str]:
    """Com retomada, o fim aberto é o que a primeira sessão da pasta preencheu, e não hoje.

    ``fins`` quando dado (o TJSP com ``fonte="eproc"`` ou ``"ambos"``, que lê o fim uma vez das subpastas),
    senão o da pasta de ``retomada`` de ``kwargs``.
    """
    return fins if fins is not None else fins_abertos_da_pasta(kwargs.get("retomada"))


def apply_input_pipeline_search(  # noqa: PLR0913 - monta o inp: datas nominais da API e opções do tribunal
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
    conferir_pesquisa: bool = False,
    nullable_pesquisa: bool = False,
    fins_da_retomada: Mapping[str, str] | None = None,
    **canonical_filters: Any,
) -> _Modelo:
    """Run the canonical input-validation pipeline for search endpoints (cjsg/cjpg).

    Order:

    1. **Optionally check ``pesquisa``.** With ``conferir_pesquisa=True``,
       :func:`normalize_pesquisa` raises :class:`TypeError` when ``pesquisa``
       is missing (unless ``nullable_pesquisa``). Default is ``False`` for the
       clients that check it in their own bodies.
    2. **Re-inject nominal date arguments into ``kwargs``** (refs #174). Clients
       that keep dates as named arguments in the public signature pass them
       here directly; non-``None`` values are merged into ``kwargs`` *before*
       :func:`normalize_datas`, so both paths reach the schema the same way.
    3. :func:`normalize_paginas` — int → ``range(1, n+1)``; list/range/None passthrough.
    4. :func:`normalize_datas` — read the four canonical date keys. Any other
       date name stays in ``kwargs`` and the schema rejects it.
    5. :func:`pop_datas_canonicas` — strip the canonical date keys from
       ``kwargs``, so the same value isn't propagated twice into the schema.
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
    of being passed redundantly by every caller. Do mesmo jeito, o
    ``PISO_DA_DATA`` do schema, se houver, vai a :func:`fill_open_ended_dates`.

    Args:
        schema_cls: Pydantic model class to instantiate (e.g. :class:`InputCJSGTJRN`).
        method_name: Human-readable identifier used in the ``TypeError`` message
            when ``extra_forbidden`` triggers (e.g. ``"TJRNScraper.cjsg()"``).
        pesquisa: Search term. ``None`` is allowed when ``nullable_pesquisa``
            is ``True`` (TJSP cjpg).
        paginas: Pages parameter as accepted by the public method (``int``,
            ``list``, ``range``, or ``None``).
        kwargs: The caller's local ``kwargs`` dict. Mutated in place: nominal
            dates are merged in, canonical dates are popped, and what remains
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
        conferir_pesquisa: When ``True``, the helper raises
            :class:`TypeError` for a missing ``pesquisa`` (see
            ``nullable_pesquisa``). Default is ``False``, for clients that
            check it themselves.
        nullable_pesquisa: When ``True``, a missing ``pesquisa`` becomes
            ``""`` (open search) instead of :class:`TypeError`. Used by TJSP
            cjpg, whose default is ``pesquisa=""``.
        fins_da_retomada: O ``*_fim`` aberto que a primeira sessão da
            retomada preencheu, por campo. ``None`` (default) o lê da pasta
            de ``retomada`` de ``kwargs``; o TJSP com ``fonte="eproc"`` ou
            ``"ambos"`` passa o das subpastas, um só para as duas fontes.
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
    if conferir_pesquisa:
        pesquisa = (pesquisa or "") if nullable_pesquisa else normalize_pesquisa(pesquisa)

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
    pop_datas_canonicas(kwargs)

    origem_resolvida = origem_mensagem if origem_mensagem is not None else "O backend"
    date_format = getattr(schema_cls, "BACKEND_DATE_FORMAT", "%d/%m/%Y")
    piso = getattr(schema_cls, "PISO_DA_DATA", None)
    # Só os pares que o schema declara: os demais saem como ``extra_forbidden`` adiante, e
    # conferir ou avisar antes desse erro seria ruído. Por par: converte e confere cada limite
    # (o ilegível não ganha o outro lado nem o aviso de "assumindo"), completa o limite aberto
    # e confere a janela.
    schema_field_names = set(schema_cls.model_fields.keys())
    fins_da_retomada = fins_da_retomada_ou_da_pasta(fins_da_retomada, kwargs)
    fins_abertos: dict[str, str] = {}
    for rotulo in ("data_julgamento", "data_publicacao"):
        if not {f"{rotulo}_inicio", f"{rotulo}_fim"}.issubset(schema_field_names):
            continue
        converter_intervalo_usuario(datas, rotulo, date_format)
        aberto = datas.get(f"{rotulo}_fim") is None and datas.get(f"{rotulo}_inicio") is not None
        fill_open_ended_dates(
            datas,
            OpcoesDeDatasAbertas(
                formato=date_format,
                rotulo=rotulo,
                fim_da_retomada=fins_da_retomada.get(f"{rotulo}_fim"),
                piso=piso,
            ),
        )
        if aberto:
            fins_abertos[f"{rotulo}_fim"] = datas[f"{rotulo}_fim"]
        validate_intervalo_datas(
            datas[f"{rotulo}_inicio"],
            datas[f"{rotulo}_fim"],
            OpcoesDoIntervalo(
                rotulo=rotulo,
                max_dias=max_dias,
                max_anos=max_anos,
                origem=origem_resolvida,
                formato=date_format,
            ),
        )

    schema_sources = (
        {"pesquisa": pesquisa, "paginas": paginas_norm},
        {key: value for key, value in datas.items() if value is not None},
        canonical_filters,
        kwargs,
    )
    modelo = _validate_pipeline_schema(schema_cls, method_name, schema_sources)
    if fins_abertos and callable(registrar := getattr(modelo, "registrar_fins_abertos", None)):
        registrar(fins_abertos)  # o RetomadaMixin leva os fins preenchidos ao manifesto da pasta
    return modelo


__all__ = [
    "DATE_CANONICAL",
    "OPEN_ENDED_DATE_FLOOR",
    "OPEN_ENDED_DATE_FLOOR_DATE",
    "IntervaloDeDatas",
    "OpcoesDaDivisao",
    "OpcoesDeDatasAbertas",
    "OpcoesDoIntervalo",
    "apply_input_pipeline_search",
    "coerce_brazilian_date",
    "converter_intervalo_usuario",
    "data_usuario_iso",
    "exigir_algum_criterio",
    "fill_open_ended_dates",
    "fins_da_retomada_ou_da_pasta",
    "informado",
    "iter_date_windows",
    "juntar_janelas",
    "ler_data_usuario",
    "normalize_datas",
    "normalize_paginas",
    "normalize_pesquisa",
    "pop_datas_canonicas",
    "raise_on_extra_kwargs",
    "recusar_paginas_na_divisao",
    "run_chunked_search",
    "sem_repetidos",
    "to_br_date",
    "validate_intervalo_datas",
]
