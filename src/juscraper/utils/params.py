"""O pipeline de entrada dos métodos de busca: nomes, datas, páginas e o schema que valida tudo.

A data em si (leitura, conversão, conferência do intervalo e partição em
janelas) fica em :mod:`juscraper.common.datas`; a junção das janelas baixadas,
em :mod:`juscraper.utils.janelas`. Daqui saem também, para quem os importava
pelo nome documentado em ``docs/api-conventions.md``, ``coerce_brazilian_date``,
``ler_data_usuario``, ``iter_date_windows``, ``juntar_janelas`` e ``OPEN_ENDED_DATE_FLOOR_DATE``.
"""
import difflib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from numbers import Integral
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from ..common.avisos import avisar
from ..common.datas import (
    DATAS_DE_BUSCA,
    DATE_CANONICAL,
    FORMATO_DATA_BR,
    OPEN_ENDED_DATE_FLOOR_DATE,
    IntervaloDeDatas,
    OpcoesDoIntervalo,
    coerce_brazilian_date,
    converter_intervalo_usuario,
    iter_date_windows,
    ler_data_usuario,
    ler_limite,
    validate_intervalo_datas,
)
from ..common.identidade import CAMPOS_RENOMEADOS, CORES_SEM_RENOMEAR
from ..core.base import mensagem_de_kwargs_inesperados, rotulo_do_metodo_chamado
from .janelas import juntar_janelas
from .pagination import fins_abertos_da_pasta


def pop_datas_canonicas(kwargs: dict) -> None:
    """Tira de ``kwargs`` as datas canônicas que :func:`normalize_datas` já leu.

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


def normalize_datas(**kwargs: Any) -> dict[str, Any]:
    """Separa as datas canônicas de ``kwargs``.

    Nomes canônicos: ``data_julgamento_*``, ``data_publicacao_*``,
    ``data_disponibilizacao_*`` e ``data_juntada_*``, com ``inicio`` e ``fim``. Outro
    nome de data fica em ``kwargs`` e o schema o recusa com ``TypeError``.

    Returns:
        Dicionário com as chaves canônicas (valores podem ser ``None``).
    """
    return {key: kwargs.get(key) for key in DATE_CANONICAL}


def trocar_datas_renomeadas(kwargs: dict[str, Any], tribunal: str, metodo: str, motivo: str) -> None:
    """Passa a data de nome antigo (:data:`~juscraper.common.identidade.CAMPOS_RENOMEADOS`) ao nome novo, com aviso.

    Para o filtro que nunca foi o da data do nome antigo. O nome antigo sai na 0.9.0, e fica como veio nos ``core`` em
    que é o certo (:data:`~juscraper.common.identidade.CORES_SEM_RENOMEAR`).

    Args:
        kwargs: Os filtros da chamada, alterados no lugar.
        tribunal: Sigla em maiúsculas, a da identidade da pasta de ``retomada``.
        metodo: ``"cjsg"`` ou ``"cjpg"``.
        motivo: Que data o portal filtra, no fim do ``DeprecationWarning``.

    Raises:
        ValueError: Os dois nomes na mesma chamada.
    """
    if kwargs.get("core") in CORES_SEM_RENOMEAR.get((tribunal, metodo), ()):
        return
    nomes = CAMPOS_RENOMEADOS[tribunal, metodo]
    antigas = [nome for nome in nomes if kwargs.get(nome) is not None]
    if not antigas:
        return
    antigo, novo = (f"{nome.removesuffix('_inicio')}_*" for nome in next(iter(nomes.items())))
    if any(kwargs.get(nome) is not None for nome in nomes.values()):
        raise ValueError(
            f"{tribunal}: {antigo} é o nome antigo de {novo} e não combina com ele: use só {novo}."
        )
    for nome in antigas:
        kwargs[nomes[nome]] = kwargs.pop(nome)
    avisar(
        f"{tribunal}: {antigo} está deprecado no {metodo} e sai na 0.9.0: use {novo}, que faz a mesma busca. {motivo}",
        DeprecationWarning,
    )


_Modelo = TypeVar("_Modelo", bound=BaseModel)  # Schema validado pelo pipeline, devolvido com o tipo concreto.


@dataclass(frozen=True, kw_only=True)
class OpcoesDeDatasAbertas:
    """As opções de :func:`fill_open_ended_dates`.

    Attributes:
        formato: Formato ``strftime`` do backend (``"%d/%m/%Y"`` no eSAJ, ``"%Y-%m-%d"`` nos backends ISO).
        rotulo: Uma das datas de :data:`~juscraper.common.datas.DATAS_DE_BUSCA`, como ``"data_julgamento"``.
        fim_da_retomada: O ``_fim`` que a primeira sessão da pasta de ``retomada`` preencheu, usado no lugar de
            hoje: a retomada em outro dia repete a mesma busca.
        piso: A data mais antiga que o portal aceita, do ``PISO_DA_DATA`` do schema (TJRR: 01/01/2006), no
            lugar de ``OPEN_ENDED_DATE_FLOOR_DATE``. O ``_fim`` anterior a ele fica sem ``_inicio``, para o schema o
            recusar pela data mínima, e não pelo início que ninguém passou.
    """

    formato: str = FORMATO_DATA_BR
    rotulo: str = "data_julgamento"
    fim_da_retomada: str | None = None
    piso: date | None = None


def fill_open_ended_dates(datas: dict, opcoes: OpcoesDeDatasAbertas | None = None) -> None:
    """Preenche par ``data_<rotulo>_inicio/fim`` quando exatamente um lado é ``None``.

    Mutação in-place. Idempotente: noop quando ambos preenchidos ou ambos
    ``None``. Refs: bug do TJSP cjpg que enviava ``dadosConsulta.dtFim=``
    vazio ao backend, fazendo o eSAJ retornar "tudo desde X até hoje" e o
    paginador iterar sobre dezenas de milhares de páginas.

    - Só ``_inicio``: ``_fim = data de hoje`` (no formato canônico).
    - Só ``_fim``: ``_inicio = OPEN_ENDED_DATE_FLOOR_DATE`` (``"01/01/1990"`` em
      BR, ``"1990-01-01"`` em ISO), ou ``piso``, no formato canônico.

    Em ambos os casos emite :class:`UserWarning` orientando o usuário a
    passar a data explicitamente para restringir a janela.

    Args:
        datas: Dict com as chaves ``data_<rotulo>_inicio`` e
            ``data_<rotulo>_fim``. Mutado in-place.
        opcoes: Formato, rótulo, piso e fim da retomada; ver :class:`OpcoesDeDatasAbertas`.
    """
    opcoes = opcoes or OpcoesDeDatasAbertas()
    key_inicio = f"{opcoes.rotulo}_inicio"
    key_fim = f"{opcoes.rotulo}_fim"
    val_inicio = datas.get(key_inicio)
    val_fim = datas.get(key_fim)

    if val_inicio is None and val_fim is not None:
        piso = opcoes.piso
        if piso is not None and (fim := ler_limite(val_fim, opcoes.formato, key_fim)) and fim.date() < piso:
            return
        floor = (piso or OPEN_ENDED_DATE_FLOOR_DATE).strftime(opcoes.formato)
        datas[key_inicio] = floor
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
        avisar(
            f"'{key_fim}' não foi informada -- assumindo {datas[key_fim]!r} ({origem}). "
            f"Para buscar uma janela diferente, passe '{key_fim}' explicitamente.",
            UserWarning,
        )


def validar_entrada(schema: type[_Modelo], metodo: str, dados: Mapping[str, Any]) -> _Modelo:
    """``schema`` validado com ``dados``; o kwarg desconhecido sai ``TypeError``, com a sugestão do nome certo.

    ``metodo`` é o rótulo da mensagem, como ``"STMScraper.pautas_download()"``;
    quando o usuário chamou o composto (``pautas``), a mensagem cita o composto.
    """
    try:
        # Pelo construtor: o ``__init__`` de um schema pode trocar a exceção (o ``QueryTooLongError`` do TJSP).
        return schema(**dados)
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, rotulo_do_metodo_chamado(metodo), schema_cls=schema)
        raise


def validar_busca_de_datas_abertas(
    schema: type[_Modelo], metodo: str, pesquisa: str | None, kwargs: dict[str, Any]
) -> tuple[_Modelo, dict[str, IntervaloDeDatas]]:
    """:func:`validar_entrada` da busca que aceita o intervalo sem início ou sem fim (STF e STJ), sem completá-lo.

    Devolve também os limites lidos, em ``date``, por eixo (``julgamento`` e
    ``publicacao``): quem os usa não relê o texto já convertido para o
    ``BACKEND_DATE_FORMAT`` do schema.
    """
    datas = normalize_datas(**kwargs)
    pop_datas_canonicas(kwargs)
    formato = getattr(schema, "BACKEND_DATE_FORMAT", FORMATO_DATA_BR)
    limites = {
        eixo: converter_intervalo_usuario(datas, f"data_{eixo}", formato)
        for eixo in ("julgamento", "publicacao")
    }
    informadas = {nome: valor for nome, valor in datas.items() if valor is not None}
    return validar_entrada(schema, metodo, {"pesquisa": pesquisa, **informadas, **kwargs}), limites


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
    erros = exc.errors()
    if any(err["type"] != "extra_forbidden" for err in erros):
        return
    valid_fields = list(schema_cls.model_fields) if schema_cls is not None else []
    parts = []
    for err in erros:
        name = str(err["loc"][-1])
        # Uma data de busca não é erro de digitação de outra: quem pede a publicação não quer a juntada.
        close = [] if name in DATE_CANONICAL else difflib.get_close_matches(name, valid_fields, n=1, cutoff=0.7)
        if close:
            parts.append(f"'{name}' (você quis dizer '{close[0]}'?)")
        elif name == "diretorio" and "retomada" in valid_fields:
            parts.append(f"'{name}' (para gravar a coleta numa pasta, use 'retomada')")
        else:
            parts.append(repr(name))
    raise TypeError(mensagem_de_kwargs_inesperados(method, parts)) from exc


def _juntar_datas(kwargs: dict, **nominais: Any) -> dict[str, Any]:
    """As datas canônicas, tiradas de ``kwargs``, com as ``nominais`` informadas; levanta a que vem das duas formas."""
    datas = normalize_datas(**kwargs)
    pop_datas_canonicas(kwargs)
    for nome, valor in nominais.items():
        if valor is None:
            continue
        if datas[nome] is not None:
            raise ValueError(
                f"'{nome}' foi passado como argumento nominal e via kwargs ao mesmo tempo. Use apenas uma das formas."
            )
        datas[nome] = valor
    return datas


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
    max_anos: int | None = None,
    origem_mensagem: str = "O backend",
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
    2. :func:`normalize_datas` — read the canonical date keys from ``kwargs``.
       Any other date name stays there and the schema rejects it.
    3. :func:`pop_datas_canonicas` — strip the canonical date keys from
       ``kwargs``, so the same value isn't propagated twice into the schema.
    4. **Merge the nominal date arguments** (refs #174). Clients that keep dates
       as named arguments in the public signature pass them here directly;
       non-``None`` values join the dates read from ``kwargs``, so both paths
       reach the schema the same way.
    5. :func:`normalize_paginas` — int → ``range(1, n+1)``; list/range/None passthrough.
    6. **Conversão das datas** por :func:`converter_intervalo_usuario` (refs #173),
       em cada par que o schema declara: vão para o ``BACKEND_DATE_FORMAT`` e
       cada limite informado é conferido antes de completar o limite aberto.
       Aceita ``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``,
       :class:`datetime.date` e :class:`datetime.datetime`.
    7. :func:`validate_intervalo_datas` de julgamento e de publicação, quando o
       schema declara o par: formato e ``inicio <= fim`` sempre; o teto só com
       ``max_anos``.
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
        kwargs: The caller's local ``kwargs`` dict. Mutated in place: canonical
            dates are popped, and what remains is forwarded to the schema.
        data_julgamento_inicio: Nominal date argument from the public method
            signature. Accepts ``str`` in any of the four supported formats
            (``DD/MM/AAAA``, ``DD-MM-AAAA``, ``AAAA-MM-DD``, ``AAAA/MM/DD``),
            :class:`datetime.date`, :class:`datetime.datetime`, or ``None``.
            A non-``None`` value joins the dates read from ``kwargs``; a key
            present in both raises :class:`ValueError` (collision).
        data_julgamento_fim: Como ``data_julgamento_inicio``.
        data_publicacao_inicio: Como ``data_julgamento_inicio``.
        data_publicacao_fim: Como ``data_julgamento_inicio``.
        max_anos: Teto em anos de calendário, repassado a :func:`validate_intervalo_datas` (eSAJ: ``1``).
            ``None`` (default) desliga o teto, como no tribunal cujo backend não documenta limite (refs #128).
        origem_mensagem: Subject of the over-limit error message (only emitted
            when ``max_anos`` is set). Examples: ``"O eSAJ"``, ``"O TJRS"``.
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

    datas = _juntar_datas(
        kwargs,
        data_julgamento_inicio=data_julgamento_inicio,
        data_julgamento_fim=data_julgamento_fim,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
    )
    paginas_norm = normalize_paginas(paginas)
    date_format = getattr(schema_cls, "BACKEND_DATE_FORMAT", FORMATO_DATA_BR)
    piso = getattr(schema_cls, "PISO_DA_DATA", None)
    # Só os pares que o schema declara: os demais saem como ``extra_forbidden`` adiante, e
    # conferir ou avisar antes desse erro seria ruído. Por par: converte e confere cada limite
    # (o ilegível não ganha o outro lado nem o aviso de "assumindo"), completa o limite aberto
    # e confere a janela.
    schema_field_names = set(schema_cls.model_fields.keys())
    fins_da_retomada = fins_da_retomada_ou_da_pasta(fins_da_retomada, kwargs)
    fins_abertos: dict[str, str] = {}
    for rotulo in DATAS_DE_BUSCA:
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
                max_anos=max_anos,
                origem=origem_mensagem,
                formato=date_format,
            ),
        )

    informadas = {nome: valor for nome, valor in datas.items() if valor is not None}
    try:
        modelo = schema_cls(pesquisa=pesquisa, paginas=paginas_norm, **informadas, **canonical_filters, **kwargs)
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, rotulo_do_metodo_chamado(method_name), schema_cls=schema_cls)
        raise
    if fins_abertos and callable(registrar := getattr(modelo, "registrar_fins_abertos", None)):
        registrar(fins_abertos)  # o RetomadaMixin leva os fins preenchidos ao manifesto da pasta
    return modelo


__all__ = [
    "OPEN_ENDED_DATE_FLOOR_DATE",
    "OpcoesDeDatasAbertas",
    "apply_input_pipeline_search",
    "coerce_brazilian_date",
    "fill_open_ended_dates",
    "fins_da_retomada_ou_da_pasta",
    "iter_date_windows",
    "juntar_janelas",
    "ler_data_usuario",
    "normalize_datas",
    "normalize_paginas",
    "normalize_pesquisa",
    "pop_datas_canonicas",
    "raise_on_extra_kwargs",
    "trocar_datas_renomeadas",
    "validar_busca_de_datas_abertas",
    "validar_entrada",
]
