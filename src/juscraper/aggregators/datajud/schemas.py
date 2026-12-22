"""Schemas pydantic do DataJud: os filtros de ``listar_processos`` e ``contar_processos`` e as linhas devolvidas."""
from __future__ import annotations

from typing import Annotated, Any, ClassVar, Self

import numpy as np
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, field_validator, model_validator

from ...schemas import NumeroDeProcessoConferido, PaginasMixin, RetomadaMixin, SemItemVazio, TamanhoPagina
from ...utils.pagination import ImpressaoNaIdentidade
from ...utils.params import converter_intervalo_usuario
from .mappings import TIPOS_MOVIMENTACAO, TRIBUNAL_TO_ALIAS, alias_do_cnj

_DATA = "``DD/MM/AAAA``, ``AAAA-MM-DD`` ou ``date``. O DataJud filtra pela data de ajuizamento."


def _coerce_to_str_list(v: object) -> object:
    # Códigos TPU são inteiros; o campo ``keyword`` do Elasticsearch os compara como texto.
    if v is None or not isinstance(v, list):
        return v
    return [str(x) if isinstance(x, int) and not isinstance(x, bool) else x for x in v]


def _coerce_to_int_list(v: object) -> object:
    # Aceita o código em texto (de planilha, por exemplo). ``bool``, que ``int(x)``
    # aceitaria como 0 e 1, e texto não numérico levantam, como no ``list[int]`` estrito.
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
    """Filtros comuns a ``listar_processos`` e ``contar_processos``.

    O índice Elasticsearch sai de ``tribunal`` ou dos dígitos de cada
    ``numero_processo``; o schema recusa a busca sem nenhum dos dois, que
    consultaria tudo. O número é conferido aqui, solto e na lista, porque o
    resultado não tem uma linha por número.
    """

    # Formato em que ``data_ajuizamento_*`` saem do schema e vão ao ``range`` de ``dataAjuizamento``.
    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_processo: Annotated[
        str | list[str] | None, NumeroDeProcessoConferido(na_lista=True), ImpressaoNaIdentidade()
    ] = Field(
        default=None,
        description="CNJ ou lista de CNJs. Sem ``tribunal``, o índice sai do segmento e do tribunal de cada número.",
    )
    tribunal: str | None = Field(default=None, description="Sigla, como ``TJSP``, ``TRT2`` ou ``TRE-SP``.")
    ano_ajuizamento: int | None = Field(default=None, description="Não combina com ``data_ajuizamento_*``.")
    classe: str | None = Field(default=None, description="Código da classe na TPU do CNJ.")
    assunto: Annotated[
        list[str] | None,
        BeforeValidator(_coerce_to_str_list, json_schema_input_type=list[str | int] | None),
        SemItemVazio,
    ] = Field(default=None, description="Códigos de assunto na TPU do CNJ.")
    data_ajuizamento_inicio: str | None = Field(default=None, description=_DATA)
    data_ajuizamento_fim: str | None = Field(default=None, description=_DATA)
    tipos_movimentacao: Annotated[list[str] | None, SemItemVazio] = Field(
        default=None,
        description=f"Categorias de movimento: {', '.join(f'``{nome}``' for nome in TIPOS_MOVIMENTACAO)}. "
        "Os códigos delas somam-se aos de ``movimentos_codigo``.",
    )
    movimentos_codigo: Annotated[
        list[int] | None,
        BeforeValidator(_coerce_to_int_list, json_schema_input_type=list[int | str] | None),
        SemItemVazio,
    ] = Field(default=None, description="Códigos de movimento na TPU do CNJ.")
    orgao_julgador: str | None = Field(
        default=None, description="Nome buscado como expressão: as palavras na ordem dada, sem distinguir maiúsculas.",
    )
    query: dict[str, Any] | None = Field(
        default=None,
        description="Query Elasticsearch que vai como a chave ``query`` do pedido, para o que os filtros não "
        "expressam (``must_not``, ``wildcard``, ``range`` em outro campo). Não combina com os demais filtros e "
        "exige ``tribunal``; ``size``, ``sort``, ``_source`` e ``search_after`` seguem com a biblioteca. "
        "Formato em https://datajud-wiki.cnj.jus.br/api-publica/.",
    )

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

    @model_validator(mode="after")
    def _validar_tipos_movimentacao_conhecidos(self) -> Self:
        desconhecidos = [t for t in self.tipos_movimentacao or () if t not in TIPOS_MOVIMENTACAO]
        if desconhecidos:
            validos = sorted(TIPOS_MOVIMENTACAO.keys())
            raise ValueError(
                f"'tipos_movimentacao' contem nomes nao mapeados: {desconhecidos}. "
                f"Validos: {validos}. Para codigos TPU fora do mapping, use "
                f"'movimentos_codigo' (lista de inteiros) diretamente."
            )
        return self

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


# Os filtros que não combinam com ``query``. ``tribunal`` escolhe o índice e fica de
# fora. O list() é para o pylint, que não infere ``model_fields`` como iterável.
_FILTROS_AMIGAVEIS = tuple(
    campo for campo in list(_InputFiltrosDataJud.model_fields) if campo not in {"tribunal", "query"}
)


class InputListarProcessosDataJud(_InputFiltrosDataJud, PaginasMixin, RetomadaMixin):
    """Entrada de :meth:`DatajudScraper.listar_processos`: os filtros comuns, a paginação e a retomada."""

    mostrar_movs: bool = Field(default=False, description="Inclui os movimentos de cada processo.")
    # A wiki do DataJud (api-publica/exemplos/exemplo3/) aceita 10 a 10000. Com
    # 10000 o gateway devolveu 504 de vez em quando; 5000 é ~2,5x mais rápido que 1000.
    tamanho_pagina: TamanhoPagina = Field(
        default=5000,
        ge=10,
        le=10000,
        description="Processos por pedido, de 10 a 10000. Em 504 ou timeout, o pedido é refeito uma vez com "
        "um quarto do tamanho, com ``UserWarning``; ``paginas`` segue contando páginas deste tamanho.",
    )


class InputContarProcessosDataJud(_InputFiltrosDataJud):
    """Entrada de :meth:`DatajudScraper.contar_processos`: os filtros comuns, sem paginação."""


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
    """Uma linha de :meth:`DatajudScraper.listar_processos`: o ``_source`` do Elasticsearch, em camelCase."""

    numeroProcesso: str

    model_config = ConfigDict(extra="allow")
