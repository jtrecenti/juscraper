"""Pydantic schemas for the DataJud aggregator.

Wired em :mod:`juscraper.aggregators.datajud.client` via o atributo de
classe ``DatajudScraper.INPUT_LISTAR_PROCESSOS``. Kwargs desconhecidos
em :meth:`DatajudScraper.listar_processos` viram ``TypeError`` traduzido
por :func:`juscraper.utils.params.raise_on_extra_kwargs`. A lista de
campos bate byte-a-byte com a assinatura publica do metodo.
"""
from __future__ import annotations

from typing import Annotated, Any, ClassVar, Self

import numpy as np
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from ...schemas import (
    DataConvertida,
    NomeOuLista,
    NumeroDeProcessoConferido,
    PaginasMixin,
    RetomadaMixin,
    SemItemVazio,
    TamanhoPagina,
)
from ...utils.opcoes import Opcao, Opcoes
from ...utils.pagination import ImpressaoNaIdentidade
from ...utils.params import converter_intervalo_usuario
from .mappings import TIPOS_MOVIMENTACAO, TRIBUNAL_TO_ALIAS, alias_do_cnj

#: As categorias de ``tipos_movimentacao``, pelo nome (``"transito_julgado"`` também como ``"transito julgado"``).
_CATEGORIAS = Opcoes(
    [Opcao(nome, nome, apelidos=(nome.replace("_", " "),)) for nome in TIPOS_MOVIMENTACAO],
    rotulo="DataJud",
    filtro="tipos_movimentacao",
    onde="nas categorias mapeadas",
    dica="Para códigos TPU fora delas, use movimentos_codigo (lista de inteiros).",
)


def _coerce_to_str_list(v: object) -> object:
    # Codigos CNJ de assunto sao inteiros por natureza (TPU); o backend
    # Elasticsearch coage int -> str em campos keyword transparentemente.
    # Rodamos em ``mode="before"`` para que o tipo final do campo continue
    # sendo ``list[str]`` (pydantic valida o tipo apos a coercao).
    if v is None or not isinstance(v, list):
        return v
    return [str(x) if isinstance(x, int) and not isinstance(x, bool) else x for x in v]


def _coerce_to_int_list(v: object) -> object:
    # Simetrico a _coerce_to_str_list para ``movimentos_codigo``: aceitamos
    # str (ex.: vinda de planilha/CSV) antes da validacao de tipo. Strings
    # nao-numericas e ``bool`` (que ``int(x)`` aceitaria como 0 e 1) viram
    # ValueError com mensagem nomeando o campo, como no ``list[int]`` estrito.
    if v is None or not isinstance(v, list):
        return v
    out: list[int] = []
    for x in v:
        if isinstance(x, (bool, np.bool_)):
            # O pydantic só converte ValueError em ValidationError.
            raise ValueError(  # noqa: TRY004 - ver acima
                f"'movimentos_codigo' deve ser uma lista de codigos TPU (inteiros), nao bool: {x!r}"
            )
        if isinstance(x, int):
            out.append(x)
            continue
        try:
            out.append(int(x))
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"'movimentos_codigo' deve ser uma lista de codigos TPU "
                f"(inteiros). Item nao-conversivel: {exc}"
            ) from exc
    return out


class _InputFiltrosDataJud(BaseModel):
    """Filtros e validacoes comuns a ``listar_processos`` e ``contar_processos``.

    A API do DataJud e baseada em Elasticsearch. A escolha do alias-indice
    acontece automaticamente a partir de ``tribunal`` (sigla) ou dos
    digitos identificadores do ``numero_processo`` (CNJ). O schema recusa
    a sigla sem alias mapeado e a busca sem nenhum dos dois, que
    consultaria tudo. ``numero_processo`` e conferido no schema, solto e em
    cada item da lista, porque o resultado nao tem uma linha por numero: o
    numero sem 20 digitos, com letras ou em branco levanta, e, sem
    ``tribunal``, tambem o numero cujo segmento e tribunal nao tem alias.

    **Filtros de data**: o DataJud filtra por ``dataAjuizamento``, nao por
    julgamento. Por isso o nome canonico aqui e ``data_ajuizamento_inicio``/
    ``_fim``, e nao um nome generico como ``data_inicio``/``_fim``.
    ``extra='forbid'`` faz quem usar um nome generico receber um erro
    explicito.

    **Override Elasticsearch**: ``query`` recebe um ``dict`` literal que
    vira a chave ``query`` do payload. Mutuamente exclusivo com todos os
    filtros amigaveis (refs #49). Em troca, oferece paridade com requisicao
    direta para ``/<alias>/_search``: o usuario consegue ``must_not``,
    ``should``, ``range`` em campos arbitrarios, ``wildcard``, ``nested``,
    etc., usando o shape oficial documentado em
    https://datajud-wiki.cnj.jus.br/api-publica/.

    Os validators de coercao ``mode="before"`` aceitam ``int`` em
    ``assunto`` e ``str`` em ``movimentos_codigo`` (vindos de planilha/CSV)
    antes da validacao de tipo (refs #217).
    """

    # Formato em que ``data_ajuizamento_*`` saem do schema e vão ao ``range`` de ``dataAjuizamento``.
    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_processo: Annotated[
        str | list[str] | None, NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()
    ] = None
    tribunal: str | None = None
    ano_ajuizamento: int | None = None
    classe: str | None = None
    assunto: Annotated[
        list[str] | None,
        BeforeValidator(_coerce_to_str_list, json_schema_input_type=list[str | int] | None),
        SemItemVazio,
    ] = None
    data_ajuizamento_inicio: DataConvertida = None
    data_ajuizamento_fim: DataConvertida = None
    tipos_movimentacao: NomeOuLista = None
    movimentos_codigo: Annotated[
        list[int] | None,
        BeforeValidator(_coerce_to_int_list, json_schema_input_type=list[int | str] | None),
        SemItemVazio,
    ] = None
    orgao_julgador: str | None = None
    query: dict[str, Any] | None = None

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )

    @model_validator(mode="before")
    @classmethod
    def _converter_datas(cls, dados: object) -> object:
        """Lê ``data_ajuizamento_*`` nos formatos de toda a biblioteca e as reescreve em ISO.

        O caminho único da data do usuário (:func:`converter_intervalo_usuario`):
        ``DD/MM/AAAA``, ``AAAA-MM-DD``, ``date`` etc.; limite ilegível, mesmo
        sozinho, ou início depois do fim levantam ``ValueError``.
        """
        # Com campo desconhecido, a conversão espera: o ``extra_forbidden`` sai antes, como ``TypeError``.
        if not isinstance(dados, dict) or not dados.keys() <= cls.model_fields.keys():
            return dados
        dados = dict(dados)
        converter_intervalo_usuario(dados, "data_ajuizamento", cls.BACKEND_DATE_FORMAT)
        return dados

    @model_validator(mode="after")
    def _validar_datas_e_ano_excluem(self) -> Self:
        if self.ano_ajuizamento is not None and (
            self.data_ajuizamento_inicio is not None
            or self.data_ajuizamento_fim is not None
        ):
            raise ValueError(
                "'ano_ajuizamento' e 'data_ajuizamento_inicio'/'data_ajuizamento_fim' "
                "sao mutuamente exclusivos. Use apenas um dos dois."
            )
        return self

    @field_validator("tipos_movimentacao")
    @classmethod
    def _categorias_mapeadas(cls, valor: list[str] | None) -> list[str] | None:
        # Sem diferença de acento, caixa e espaços; o campo guarda o nome de ``TIPOS_MOVIMENTACAO``.
        return None if valor is None else _CATEGORIAS.valores(valor)

    @field_validator("tribunal")
    @classmethod
    def _tribunal_mapeado(cls, tribunal: str | None) -> str | None:
        if tribunal and tribunal.upper() not in TRIBUNAL_TO_ALIAS:
            raise ValueError(
                f"Tribunal {tribunal!r} não encontrado nos mappings do DataJud. "
                "Verifique a sigla (ex: TJSP, TRT2, TRE-SP)."
            )
        return tribunal

    @model_validator(mode="after")
    def _validar_query_exclusiva(self) -> Self:
        if self.query is None:
            return self
        coexistentes = [
            campo for campo in _FILTROS_AMIGAVEIS if getattr(self, campo) is not None
        ]
        if coexistentes:
            raise ValueError(
                f"'query' (override total da query Elasticsearch) e mutuamente exclusivo "
                f"com os filtros amigaveis. Recebidos junto com 'query': {coexistentes}. "
                f"Use 'query' OU os filtros amigaveis."
            )
        return self

    @model_validator(mode="after")
    def _validar_query_exige_tribunal(self) -> Self:
        if self.query is not None and self.tribunal is None:
            raise ValueError(
                "'query' (override) exige 'tribunal' explicito — nao ha "
                "'numero_processo' para inferir o alias-indice."
            )
        return self

    @model_validator(mode="after")
    def _validar_query_dict_nao_vazio(self) -> Self:
        if self.query is not None and not self.query:
            raise ValueError(
                "'query' deve ser um dict nao-vazio com a query Elasticsearch (ex.: "
                "{'bool': {'must_not': [...]}}). Para 'sem filtro', omita o parametro."
            )
        return self

    @model_validator(mode="after")
    def _numero_com_alias(self) -> Self:
        """Sem ``tribunal``, o alias sai do número: o número cujo segmento e tribunal não têm alias levanta."""
        if self.tribunal:
            return self
        numeros = [self.numero_processo] if isinstance(self.numero_processo, str) else self.numero_processo or []
        sem_alias = [numero for numero in numeros if alias_do_cnj(numero) is None]
        if sem_alias:
            raise ValueError(
                f"numero_processo sem tribunal mapeado no DataJud (segmento e tribunal do CNJ): {sem_alias!r}. "
                "Confira o número, ou passe 'tribunal' (sigla) para escolher o índice."
            )
        return self

    @model_validator(mode="after")
    def _exige_tribunal_ou_numero(self) -> Self:
        """Depois das regras de ``query``, que dizem o que falta com ``query`` informado."""
        if not self.tribunal and not self.numero_processo:
            raise ValueError("É necessário especificar 'tribunal' (sigla) ou 'numero_processo' (CNJ).")
        return self


# Filtros amigaveis constroem partes da query Elasticsearch. Quando ``query``
# (override total) e fornecido, nenhum deles pode coexistir — o validator gera
# ``ValidationError`` listando quais foram passados junto. ``tribunal`` fica
# de fora porque nao entra na query, e sim no path do alias-indice. Derivado
# dos campos da base para que um filtro novo entre na regra sem outra edicao.
# O list() e para o pylint, que nao infere ``model_fields`` como iteravel.
_FILTROS_AMIGAVEIS = tuple(
    campo for campo in list(_InputFiltrosDataJud.model_fields) if campo not in {"tribunal", "query"}
)


class InputListarProcessosDataJud(_InputFiltrosDataJud, PaginasMixin, RetomadaMixin):
    """Accepted input for :meth:`DatajudScraper.listar_processos`.

    Filtros de :class:`_InputFiltrosDataJud` mais a paginacao. ``paginas`` herda o contrato de :class:`PaginasMixin`
    (``int | list[int] | range | None``). O cursor ``search_after`` da API
    e forwards-only, entao o metodo publico converte ``list`` esparsa em
    ``range(min, max+1)`` antes da iteracao — ``paginas=[3, 5]`` baixa as
    paginas 3, 4 e 5 e o usuario recebe o DataFrame agregado.
    """

    mostrar_movs: bool = False
    # Limites do parametro ``size`` da API publica do DataJud
    # (datajud-wiki.cnj.jus.br/api-publica/exemplos/exemplo3/): a doc
    # oficial documenta 10 a 10000 hits por requisicao. Default 5000 —
    # testes empiricos mostraram que 10000 estoura ``HTTP 504`` no
    # gateway intermitentemente; 5000 e ~2.5x mais rapido que 1000 com
    # margem confortavel sob o timeout. Em caso de ``HTTP 504``/
    # ``Timeout``, ``call_datajud_api`` faz fallback automatico para
    # ``size // 4`` (minimo ``FALLBACK_MIN_SIZE``).
    tamanho_pagina: TamanhoPagina = Field(default=5000, ge=10, le=10000)


class InputContarProcessosDataJud(_InputFiltrosDataJud):
    """Accepted input for :meth:`DatajudScraper.contar_processos`.

    Conta processos sem baixar nenhum documento — usado em analise de
    viabilidade. Aceita os filtros de :class:`_InputFiltrosDataJud`, sem a
    paginacao (``paginas``, ``tamanho_pagina``, ``mostrar_movs``), que nao
    se aplica a uma contagem (``size=0`` no Elasticsearch, sem cursor).
    """


class OutputContarProcessosDataJud(BaseModel):
    """Uma linha do DataFrame de :meth:`DatajudScraper.contar_processos`, por tribunal.

    Na consulta que falha, ``count`` e ``relation`` saem ``None`` e ``error`` traz
    o motivo.
    """

    tribunal: str
    alias: str
    count: int | None = None
    relation: str | None = None
    error: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputListarProcessosDataJud(BaseModel):
    """Colunas observáveis em uma linha do DataFrame de :meth:`DatajudScraper.listar_processos`.

    O DataJud devolve documentos do Elasticsearch com muitos campos
    aninhados (``classe``, ``assuntos``, ``movimentos``, ...); a coluna
    minima garantida e ``numeroProcesso``. ``extra='allow'`` mantem o
    resto do payload sem precisar enumerar campo a campo — as chaves
    do Elasticsearch do CNJ sao camelCase e estaveis, entao o proprio
    ``_source`` vira o DataFrame.
    """

    numeroProcesso: str

    model_config = ConfigDict(extra="allow")
