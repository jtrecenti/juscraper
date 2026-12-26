"""Schemas pydantic do agregador DataJud.

Ligados em :mod:`juscraper.aggregators.datajud.client` pelo atributo de
classe ``DatajudScraper.INPUT_LISTAR_PROCESSOS``. O kwarg desconhecido em
:meth:`DatajudScraper.listar_processos` vira ``TypeError``, traduzido por
:func:`juscraper.utils.params.raise_on_extra_kwargs`. A lista de campos bate
byte a byte com a assinatura pública do método.
"""
from __future__ import annotations

from typing import Annotated, Any, ClassVar, Self

from pydantic import BeforeValidator, Field, field_validator, model_validator

from juscraper.common.sob_demanda import np

from ...common.datas import converter_intervalo_usuario
from ...common.identidade import ImpressaoNaIdentidade
from ...common.opcoes import PELO_NOME_DA_OPCAO, SEM_CONFERENCIA, Opcao, Opcoes
from ...schemas import (
    DataConvertida,
    EntradaEstrita,
    NomeOuLista,
    NumeroDeProcessoConferido,
    PaginasMixin,
    RetomadaMixin,
    SaidaAberta,
    SemItemVazio,
    TamanhoPagina,
)
from .mappings import TRIBUNAL_TO_ALIAS, alias_do_cnj
from .movimentos import TIPOS_MOVIMENTACAO

#: As categorias de ``tipos_movimentacao``, pelo nome (``"transito_julgado"`` também como ``"transito julgado"``).
_CATEGORIAS = Opcoes(
    [Opcao(nome, nome, apelidos=(nome.replace("_", " "),)) for nome in TIPOS_MOVIMENTACAO],
    rotulo="DataJud",
    filtro="tipos_movimentacao",
    onde="nas categorias mapeadas",
    dica="Para códigos TPU fora delas, use movimentos_codigo (lista de inteiros).",
)


#: O que cada categoria cobre, para a descrição do filtro; a lista curta sai de ``TIPOS_MOVIMENTACAO``.
_CODIGOS_DA_CATEGORIA = {
    "decisao": "o ramo 3, Decisão, da TPU, sem os despachos",
    "sentenca": "os códigos de ``julgamento`` que registram sentença, sem recursos nem embargos de declaração",
    "julgamento": "o ramo 193, Julgamento: sentenças e acórdãos, com e sem resolução do mérito",
    "tutela": "tutela provisória e liminar, concedidas, negadas, revogadas, ratificadas ou prejudicadas: "
    + ", ".join(map(str, TIPOS_MOVIMENTACAO["tutela"])),
    "transito_julgado": ", ".join(map(str, TIPOS_MOVIMENTACAO["transito_julgado"])),
}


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


class _InputFiltrosDataJud(EntradaEstrita):
    """Filtros comuns a :meth:`DatajudScraper.listar_processos` e :meth:`DatajudScraper.contar_processos`."""

    # Formato em que ``data_ajuizamento_*`` saem do schema e vão ao ``range`` de ``dataAjuizamento``.
    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # Conferido solto e em cada item da lista: o resultado não tem uma linha por número.
    numero_processo: Annotated[
        str | list[str] | None, NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()
    ] = Field(
        default=None,
        description="Um número CNJ ou uma lista deles; sem ``tribunal``, o índice vem dos dígitos de justiça e "
        "tribunal do número (``4.01.38xx``, da Justiça Federal de Minas, vai ao TRF1 e ao TRF6).",
    )
    tribunal: str | None = Field(
        default=None,
        description='Sigla que escolhe o índice, como ``"TJSP"``, ``"TRT2"`` ou ``"TRE-SP"``.',
    )
    ano_ajuizamento: int | None = Field(
        default=None, description="Não combina com ``data_ajuizamento_inicio`` nem ``data_ajuizamento_fim``."
    )
    classe: str | None = Field(
        default=None,
        description='Código da classe processual na TPU do CNJ, como ``"436"``. Só casa o código exato: o de uma '
        "classe que tem outras abaixo dela não traz os processos dessas.",
    )
    assunto: Annotated[
        list[str] | None,
        BeforeValidator(_coerce_to_str_list, json_schema_input_type=list[str | int] | None),
        SemItemVazio,
    ] = Field(default=None, description="Códigos de assunto na TPU do CNJ, cada um exato, como em ``classe``.")
    # O nome diz a data: o DataJud filtra por ``dataAjuizamento``, e não por julgamento.
    data_ajuizamento_inicio: DataConvertida = None
    data_ajuizamento_fim: DataConvertida = None
    tipos_movimentacao: NomeOuLista = Field(
        default=None,
        description=f"Categorias de movimentação, {PELO_NOME_DA_OPCAO}: "
        + "; ".join(f"``{nome}`` ({_CODIGOS_DA_CATEGORIA[nome]})" for nome in TIPOS_MOVIMENTACAO)
        + ". O processo entra se tiver ao menos um dos códigos, somados aos de ``movimentos_codigo``, que aceita "
        "qualquer outro, como o despacho (11009) e o mero expediente (11010). Os tribunais usam os códigos de "
        "sentença também nas ações originárias, como o habeas corpus; a coluna ``grau`` de ``listar_processos`` as "
        "separa. A lista inteira, com o nome de cada "
        "código na TPU do CNJ, está em ``juscraper.aggregators.datajud.movimentos``.",
    )
    movimentos_codigo: Annotated[
        list[int] | None,
        BeforeValidator(_coerce_to_int_list, json_schema_input_type=list[int | str] | None),
        SemItemVazio,
    ] = Field(
        default=None,
        description="Códigos TPU de movimentos.",
    )
    orgao_julgador: str | None = Field(
        default=None,
        description='Nome do órgão julgador, como ``"Vara Civel de Brasilia"``, buscado como expressão: as palavras '
        f"na ordem dada, sem distinguir maiúsculas, {SEM_CONFERENCIA}.",
    )
    query: dict[str, Any] | None = Field(
        default=None,
        description="Query Elasticsearch que vai literalmente na chave ``query`` do payload, no formato de "
        "https://datajud-wiki.cnj.jus.br/api-publica/: dá o que a requisição direta a ``/<alias>/_search`` dá "
        "(``must_not``, ``should`` com ``minimum_should_match``, ``range`` em qualquer campo, ``wildcard``, "
        "``nested``...). Não combina com os demais filtros e exige ``tribunal``; a paginação (``size``, ``sort``, "
        "``_source``, ``search_after``) continua com a biblioteca.",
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
    """Filtros de :meth:`DatajudScraper.listar_processos`."""

    mostrar_movs: bool = Field(
        default=False,
        description="Inclui ``movimentos`` e ``movimentacoes`` em cada processo; sem eles, a paginação é mais leve. "
        "``tipos_movimentacao`` e ``movimentos_codigo`` escolhem os processos, mas não mostram as movimentações: para "
        "ver a que casou com o filtro, e a data dela, use ``mostrar_movs=True``.",
    )
    # Limites do parametro ``size`` da API publica do DataJud
    # (datajud-wiki.cnj.jus.br/api-publica/exemplos/exemplo3/): a doc
    # oficial documenta 10 a 10000 hits por requisicao. Default 5000 —
    # testes empiricos mostraram que 10000 estoura ``HTTP 504`` no
    # gateway intermitentemente; 5000 e ~2.5x mais rapido que 1000 com
    # margem confortavel sob o timeout.
    tamanho_pagina: TamanhoPagina = Field(
        default=5000,
        ge=10,
        le=10000,
        description="Processos por requisição (``size``). No ``HTTP 504`` ou no timeout, o cliente repete o pedido "
        "com ``size // 4``, com ``UserWarning``, e passa a buscar cada página em pedaços desse tamanho; ``paginas`` "
        "continua contando páginas de ``tamanho_pagina``. Valores perto do teto da API são instáveis.",
    )


class InputContarProcessosDataJud(_InputFiltrosDataJud):
    """Filtros de :meth:`DatajudScraper.contar_processos`, sem a paginação, que não se aplica à contagem."""


class OutputContarProcessosDataJud(SaidaAberta):
    """Colunas de :meth:`DatajudScraper.contar_processos`, uma linha por tribunal."""

    tribunal: str
    alias: str
    count: int | None = None
    relation: str | None = None
    error: str | None = None


class OutputListarProcessosDataJud(SaidaAberta):
    """Colunas de :meth:`DatajudScraper.listar_processos`."""

    processo: str  # o ``numeroProcesso`` da API, no formato CNJ
    # Os dicionários ``classe`` e ``orgaoJulgador`` da API, abertos: o ``nome`` em texto e cada outra chave
    # ao lado, em snake_case (também ``orgao_julgador_codigo_municipio_ibge``).
    classe: str | None = None
    classe_codigo: int | None = None
    orgao_julgador: str | None = None
    orgao_julgador_codigo: int | None = None

    # O resto do ``_source`` passa como veio, em camelCase.
