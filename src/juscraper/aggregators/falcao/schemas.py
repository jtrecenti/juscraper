"""Schemas pydantic do agregador Falcão (Jurisprudência Nacional da Justiça do Trabalho).

O sistema "Jurisprudência Nacional" (hospedado pelo CSJT em
``https://jurisprudencia.jt.jus.br``, backend interno ``falcao``) expõe uma
busca única sobre várias coleções de documentos da Justiça do Trabalho (o TST e
os 24 TRTs). O endpoint público ``/no-auth/pesquisa`` aceita um termo livre
(``texto``), a coleção (``colecao``) e filtros opcionais.

Particularidades do backend refletidas aqui:

- **Coleção obrigatória**: sem ``colecao``, o backend levanta
  ``NullPointerException``. O padrão é ``"acordaos"`` (jurisprudência de 2º
  grau, o caso mais comum).
- **Tamanho de página restrito**: sem autenticação, só se pedem páginas de 5 ou
  10 resultados; outro valor recebe 403 do backend.
- **Datas em ISO** (``AAAA-MM-DD``), pela data de juntada (``dataJuntada``);
  ``DD/MM/AAAA`` e ``date`` são convertidos antes do envio.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, ClassVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...schemas import (
    AutoChunkMixin,
    DataConvertida,
    InteiroSemBool,
    NoneUsaOPadrao,
    OutputCJSGBase,
    RetomadaMixin,
    SaidaAberta,
    SearchBase,
    SemItemVazio,
)

# ``dataFim`` sem ``dataInicio`` devolve HTTP 400 (``For input string: ""``,
# visto em 16/11/2026); ``dataInicio`` sozinho funciona. Quando so o limite
# superior e pedido, este piso vai como ``dataInicio``.
#
# Nao usa ``fill_open_ended_dates`` (``utils/params.py``) de proposito: ele
# tambem preenche o fim com a data de hoje, que mudaria a identidade do
# checkpoint a cada dia, e avisa a cada chamada. 1900-01-01 e o valor
# conferido ao vivo. Mora no schema, que o confere; o download o importa daqui.
DATA_INICIO_PISO_DATE = date(1900, 1, 1)  # Em ``date``, o piso da divisão por data.
DATA_INICIO_PISO = DATA_INICIO_PISO_DATE.isoformat()

# Texto CSV ou lista; o download junta a lista em CSV, que o backend parte na vírgula.
FiltroCsv = Annotated[str | list[str] | None, SemItemVazio]

COLECOES: tuple[str, ...] = (
    "acordaos",
    "sentencas",
    "decisoesmonocraticas",
    "precedentes",
    "recursorevista",
)
"""Colecoes aceitas pelo parametro ``colecao`` da API ``/no-auth/pesquisa``."""

ORDENACOES: tuple[str, ...] = (
    "mais_relevante",
    "mais_recente",
    "menos_recente",
)
"""Valores aceitos pelo parametro ``ordenacao`` (default do backend: relevancia)."""

TAMANHOS_PERMITIDOS: tuple[int, ...] = (5, 10)
"""Tamanhos de pagina que o backend libera para usuario nao autenticado."""

TRIBUNAIS: tuple[str, ...] = ("TST", "CSJT", *(f"TRT{regiao}" for regiao in range(1, 25)), "STF", "STJ")
"""Siglas do filtro ``tribunais``; ``STF`` e ``STJ`` só têm documentos em ``precedentes``.

Medido em 26/12/2026: em ``acordaos``, ``sentencas``, ``recursorevista`` e ``precedentes``, a soma dos documentos
de cada sigla é o total da coleção.
"""

FASES: dict[str, str] = {
    "CO": "Conhecimento",
    "EX": "Execução",
    "LIQ": "Liquidação",
    "ARQ": "Arquivado",
    "FASE PROCESSUAL - SEM INFORMAÇÃO": "Sem informação",
}
"""Fases do filtro ``fase_processual``, com o nome que o site mostra: somam as 30.038.295 sentenças (26/12/2026)."""

# Os dois conjuntos são fechados: o backend compara a sigla exata e responde zero, sem erro, a "trt1", "co" ou
# "Conhecimento" (26/12/2026). ``STF`` em ``acordaos`` também dá zero, e esse zero é verdadeiro.
_CONJUNTOS: dict[str, Opcoes[str]] = {
    "tribunais": Opcoes(
        [Opcao(sigla, sigla) for sigla in TRIBUNAIS],
        rotulo="Falcao", filtro="tribunais", onde="entre as siglas do site",
    ),
    "fase_processual": Opcoes(
        [Opcao(nome, sigla, apelidos=(sigla,)) for sigla, nome in FASES.items()],
        rotulo="Falcao", filtro="fase_processual", onde="entre as fases do site", com_valor=True,
    ),
}

_DECISOES = tuple(colecao for colecao in COLECOES if colecao != "precedentes")
# As coleções em que o backend aplica cada filtro. Nas outras ele o ignora e devolve a busca inteira, sem erro
# (26/12/2026: "dano moral" em 04/03/2024 trazia as mesmas 852 monocráticas com e sem a fase, e com e sem ementa).
_SO_NAS_COLECOES: dict[str, tuple[str, ...]] = {
    "classe": _DECISOES,
    "prioridade": _DECISOES,
    "fase_processual": ("sentencas",),
    "tem_ementa": ("acordaos",),
    "somente_ementa": ("acordaos",),
}

_LISTA_OU_CSV = "Um valor, uma lista ou valores separados por vírgula."
_NOMES = f"O nome como no site, {PELO_NOME_DA_OPCAO}. {_LISTA_OU_CSV}"


def em_csv(valor: str | list[str]) -> str:
    """Serializa um filtro (str ou list[str]) para o CSV que o backend espera."""
    if isinstance(valor, (list, tuple)):
        return ",".join(str(v) for v in valor)
    return str(valor)


def valores_do_filtro(valor: str | list[str] | None) -> list[str]:
    """Os valores de um filtro (texto, CSV ou lista), sem o espaço em volta, que o backend também tira."""
    return [] if valor is None else [parte.strip() for parte in em_csv(valor).split(",")]


def _colecao_do_site(colecao: str) -> str:
    if colecao not in COLECOES:
        raise ValueError(f"colecao invalida: {colecao!r}. Aceitas: {', '.join(COLECOES)}.")
    return colecao


Colecao = Annotated[str, AfterValidator(_colecao_do_site)]


def _recusar_fim_antes_do_piso(inicio: str | None, fim: str | None) -> None:
    """Só com o fim, a busca envia o piso como ``dataInicio``, e o intervalo sairia invertido.

    As duas datas chegam em ISO (o client as converte antes do schema), que ordena como texto.
    """
    if inicio is None and fim is not None and fim < DATA_INICIO_PISO:
        raise ValueError(
            f"'data_juntada_fim' ({fim}) é anterior a {DATA_INICIO_PISO}, "
            "o início que a busca envia quando só o limite superior é informado."
        )


class InputListarDecisoesFalcao(SearchBase, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`FalcaoScraper.listar_decisoes`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    colecao: Colecao = Field(
        default="acordaos",
        description="Uma de "
        + ", ".join(f"``{colecao}``" for colecao in COLECOES)
        + "; ``precedentes`` traz enunciados (súmulas, OJs), e não decisões, e ``recursorevista``, a decisão do TRT "
        "que admite ou não o recurso de revista, e não o julgamento dele no TST, que está em ``acordaos``.",
    )
    # Sem o piso de ``TamanhoPagina``: ``0`` cairia no "> 0" generico antes
    # de ``_validar_tamanho``, que lista os valores aceitos.
    tamanho_pagina: InteiroSemBool = Field(
        default=10,
        description="Só "
        + " ou ".join(f"``{tamanho}``" for tamanho in TAMANHOS_PERMITIDOS)
        + ", os tamanhos que o backend libera sem login.",
    )
    tribunais: FiltroCsv = Field(
        default=None,
        description=f"Siglas, como ``TST`` ou ``TRT3``, {PELO_NOME_DA_OPCAO}; ``STF`` e ``STJ`` só têm documentos em "
        f"``precedentes``. {_LISTA_OU_CSV}",
    )
    relator: FiltroCsv = Field(default=None, description=_NOMES)
    orgao_julgador: FiltroCsv = Field(
        default=None,
        description=f"{_NOMES} ``5ª Turma`` leva também a ``05ª Turma`` do TRT3, se a lista do site a traz; para a "
        "de um tribunal só, some ``tribunais``. O tribunal que a escreve por extenso (``Quinta Turma``) fica de fora.",
    )
    classe: FiltroCsv = Field(
        default=None,
        description="Siglas da classe, como ``ROT`` ou ``ATOrd``, as da coluna ``classe_sigla`` "
        f"({PELO_NOME_DA_OPCAO}), e não o nome por extenso; não vale em ``precedentes``. {_LISTA_OU_CSV}",
    )
    fase_processual: FiltroCsv = Field(
        default=None,
        description="Só com ``colecao=\"sentencas\"``: "
        + ", ".join(f"``{sigla}`` ({nome})" for sigla, nome in FASES.items())
        + f", pela sigla ou {PELO_NOME_DA_OPCAO}. {_LISTA_OU_CSV}",
    )
    prioridade: FiltroCsv = Field(default=None, description=f"{_NOMES} Não vale em ``precedentes``.")
    tem_ementa: bool | None = Field(
        default=None,
        description="``True``, só os documentos com ementa, e só com ``colecao=\"acordaos\"``; ``False``, só os sem "
        "ementa.",
    )
    somente_ementa: bool | None = Field(
        default=None,
        description="Busca o termo só nas ementas, e então só nos documentos com ementa; só com "
        "``colecao=\"acordaos\"``, e não combina com ``tem_ementa=False``.",
    )
    ordenacao: str | None = Field(
        default=None,
        description="Uma de "
        + ", ".join(f"``{ordem}``" for ordem in ORDENACOES)
        + ". Sem ela, ``menos_recente`` na coleta de todas as páginas e com ``retomada``, salvo em "
        "``precedentes``; nos demais casos, a relevância do backend.",
    )
    # O nome diz a data: o backend filtra pela juntada do documento, e não pelo julgamento nem pela publicação.
    data_juntada_inicio: DataConvertida = None
    data_juntada_fim: DataConvertida = Field(
        default=None,
        description=f"Sem o início, a busca envia ``dataInicio={DATA_INICIO_PISO}``, porque o backend recusa "
        "``dataFim`` sozinho; fim anterior a essa data é recusado.",
    )

    @field_validator("tribunais", "relator", "orgao_julgador", "classe", "fase_processual", "prioridade")
    @classmethod
    def _sem_valor_vazio_no_csv(cls, valor: str | list[str] | None, info: ValidationInfo) -> str | list[str] | None:
        # O backend parte o filtro na vírgula: ``"TRT1,,TRT2"``, ``",TRT1"`` e o item
        # ``"TRT1,"`` da lista mandariam um valor vazio, que filtra por outra coisa.
        if not all(valores_do_filtro(valor)):
            raise ValueError(
                f"{info.field_name} não aceita valor vazio entre vírgulas (recebeu {valor!r}); "
                "o backend parte o filtro na vírgula. Para buscar sem o filtro, passe None."
            )
        return valor

    @field_validator(*_CONJUNTOS)
    @classmethod
    def _na_grafia_do_site(cls, valor: str | list[str] | None, info: ValidationInfo) -> str | list[str] | None:
        """Leva a sigla ou o nome à sigla do site; o que já está nela não muda, nem na pasta de ``retomada``."""
        if valor is None or info.field_name is None:
            return valor
        digitados = valores_do_filtro(valor)
        siglas = _CONJUNTOS[info.field_name].valores(digitados)
        if set(digitados) == set(siglas):
            return valor
        return ",".join(siglas) if isinstance(valor, str) else siglas

    @field_validator("tamanho_pagina")
    @classmethod
    def _validar_tamanho(cls, v: int) -> int:
        if v not in TAMANHOS_PERMITIDOS:
            raise ValueError(
                "tamanho_pagina para usuario nao autenticado so aceita "
                f"{TAMANHOS_PERMITIDOS}; recebido {v!r}."
            )
        return v

    @field_validator("ordenacao")
    @classmethod
    def _validar_ordenacao(cls, v: str | None) -> str | None:
        if v is not None and v not in ORDENACOES:
            raise ValueError(
                f"ordenacao invalida: {v!r}. Aceitas: {', '.join(ORDENACOES)}."
            )
        return v

    @model_validator(mode="after")
    def _fim_depois_do_piso(self) -> InputListarDecisoesFalcao:
        _recusar_fim_antes_do_piso(self.data_juntada_inicio, self.data_juntada_fim)
        return self

    @model_validator(mode="after")
    def _filtro_que_a_colecao_tem(self) -> InputListarDecisoesFalcao:
        # ``tem_ementa=False`` passa: onde não há ementa, a busca inteira é a resposta certa.
        for filtro, colecoes in _SO_NAS_COLECOES.items():
            if getattr(self, filtro) and self.colecao not in colecoes:
                raise ValueError(
                    f"{filtro} não vale em colecao={self.colecao!r}: o backend ignora o filtro e devolve a busca "
                    f"inteira, sem erro. Ele só filtra em {', '.join(colecoes)}."
                )
        return self

    @model_validator(mode="after")
    def _so_ementas_com_ementa(self) -> InputListarDecisoesFalcao:
        # A busca só nas ementas vai com ``temEmenta=S``, como no site; pedir
        # também os documentos sem ementa não teria resultado.
        if self.somente_ementa and self.tem_ementa is False:
            raise ValueError(
                "somente_ementa=True busca só nas ementas e já restringe aos documentos com ementa; "
                "não combina com tem_ementa=False."
            )
        return self


class InputContarPorTribunalFalcao(BaseModel):
    """Filtros de :meth:`FalcaoScraper.contar_por_tribunal`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    # Sem termo, o site conta a coleção inteira.
    pesquisa: NoneUsaOPadrao[str] = ""
    colecao: Colecao = Field(
        default="acordaos", description="Uma de " + ", ".join(f"``{colecao}``" for colecao in COLECOES) + "."
    )
    data_juntada_inicio: DataConvertida = None
    data_juntada_fim: DataConvertida = Field(
        default=None, description="As duas datas não valem em ``precedentes``, que não tem data de juntada."
    )

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def _periodo_que_filtra(self) -> InputContarPorTribunalFalcao:
        if self.colecao == "precedentes" and (self.data_juntada_inicio or self.data_juntada_fim):
            raise ValueError("data_juntada_* não vale em colecao='precedentes': os enunciados não têm data de juntada.")
        _recusar_fim_antes_do_piso(self.data_juntada_inicio, self.data_juntada_fim)
        return self


class OutputContarPorTribunalFalcao(SaidaAberta):
    """Colunas de :meth:`FalcaoScraper.contar_por_tribunal`."""

    tribunal: str
    n: int


class OutputListarDecisoesFalcao(OutputCJSGBase):
    """Colunas de :meth:`FalcaoScraper.listar_decisoes`."""

    colecao: str
    tribunal: str | None = None
    relator: str | None = None
    classe: str | None = None
    classe_sigla: str | None = None
    # O nome do órgão: ``orgaoJulgadorPorExtenso``, ``turma`` ou ``orgaoJulgador``, a primeira presente (#12).
    orgao_julgador: str | None = None
    data_juntada: date | None = None
    inteiro_teor: str | None = None

    # Os demais campos brutos da coleção, salvo os ``highlight*``.
