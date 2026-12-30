"""Schemas pydantic do TSE: busca de jurisprudência e download em lote do inteiro teor.

As consultas de catálogo (``listar_*``) só recebem o ``tribunal`` e ficam sem
schema.
"""
from __future__ import annotations

import numbers
from typing import Annotated, Any, ClassVar

from pydantic import Field, field_validator, model_validator

from juscraper.common.sob_demanda import np, pd

from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    SaidaAberta,
    SearchBase,
    TamanhoPagina,
)
from ...schemas.cjsg import TipoDaDecisao, exigir_algum_criterio
from ...schemas.lote import IdsDoLote, Recusa, nao_e_colecao
from ...schemas.mixins import CountOnlyMixin, DiretorioMixin, RetomadaMixin

TRIBUNAIS = (
    "tse",
    "tres",
    *(
        f"tre-{uf}"
        for uf in (
            "ac", "al", "am", "ap", "ba", "ce", "df", "es", "go", "ma", "mg", "ms", "mt", "pa",
            "pb", "pe", "pi", "pr", "rj", "rn", "ro", "rr", "rs", "sc", "se", "sp", "to",
        )
    ),
)
"""Valores de ``tribunal`` nos catálogos: o TSE, cada TRE e ``tres``, os 27 TREs juntos."""

TIPOS_DECISAO = ("Acórdão", "Decisão monocrática", "Sentença", "Resolução", "Decisão sem resolução")
"""Os tipos de decisão do formulário da busca avançada, como o portal os escreve."""

TIPOS_DECISAO_DO_PORTAL = ("Acórdão", "Resolução", "Decisão sem resolução")
"""Os tipos que o formulário marca por padrão (22/12/2026)."""

# O maior tamanho de página que o formulário oferece. A API aceitou 5.000 em
# 22/12/2026, mas cada decisão traz ementa e decisão inteiras (uns 20 KB), e a
# página de 5.000 levou 60 s e 69 MB. A de 250, o padrão, veio em 2,5 s, com
# 2,5 MB (25/12/2026), e gasta menos tokens do captcha.
MAX_TAMANHO_PAGINA = 250


def normalizar_tribunal(tribunal: object) -> str:
    """Devolve ``tribunal`` em minúsculas; recusa o que não está em :data:`TRIBUNAIS`.

    Raises:
        ValueError: Tribunal desconhecido, antes de qualquer pedido.
    """
    sigla = tribunal.strip().lower() if isinstance(tribunal, str) else tribunal
    if sigla not in TRIBUNAIS:
        raise ValueError(f"tribunal deve ser 'tse', 'tres' ou 'tre-<uf>' (como 'tre-sp'), recebido {tribunal!r}.")
    return str(sigla)


_TIPOS_DECISAO = Opcoes(
    [Opcao(tipo, tipo) for tipo in TIPOS_DECISAO], rotulo="TSE cjsg", filtro="tipo_decisao", onde="no formulário"
)


class InputCJSGTSE(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TSEScraper.cjsg`; viram cláusulas da consulta Elasticsearch que o portal envia."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    tribunal: str = Field(
        default="tse",
        description='``"tse"``, ``"tres"`` (os 27 TREs juntos) ou um TRE (``"tre-sp"``).',
    )
    tipo_decisao: NomeOuLista = Field(
        default=None,
        description=f"Tipos de decisão, {PELO_NOME_DA_OPCAO}: {', '.join(TIPOS_DECISAO)}. Sem valor, os "
        f"que o portal marca por padrão ({', '.join(TIPOS_DECISAO_DO_PORTAL)}), que deixam de fora as "
        "decisões monocráticas e as sentenças.",
    )
    # O download leva cada valor às siglas da classe (``download.conferir_classe``).
    classe: NomeOuLista = Field(
        default=None,
        description=f"Nomes ou siglas das classes, {PELO_NOME_DA_OPCAO} de :meth:`TSEScraper.listar_classes`. O portal "
        "guarda a mesma classe com mais de uma sigla: ``Consulta``, ``CTA`` ou ``CtaEl`` trazem as três da consulta "
        "(``CTA``, ``CTA_`` e ``CtaEl``). Com ``tribunal=\"tres\"``, uma sigla pode ser outra classe em algum TRE "
        "(``REC``, por exemplo): confira a coluna ``classe``.",
    )
    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa",
        description="``inteiro_teor`` soma o texto completo da decisão aos campos da busca padrão, como a "
        "caixa \"Incluir inteiro teor\" do portal; ``None`` usa o padrão.",
    )
    tamanho_pagina: NoneUsaOPadrao[TamanhoPagina] = Field(
        default=MAX_TAMANHO_PAGINA,
        le=MAX_TAMANHO_PAGINA,
        description="Cada página pede um token do captcha; ``None`` usa o padrão.",
    )

    @field_validator("tribunal")
    @classmethod
    def _tribunal_conhecido(cls, tribunal: str) -> str:
        return normalizar_tribunal(tribunal)

    @model_validator(mode="after")
    def _exige_criterio(self) -> InputCJSGTSE:
        # Só com ``tribunal`` ou ``tipo_decisao``, a busca seria o acervo, muito além do teto da API.
        exigir_algum_criterio(
            "TSE cjsg",
            "Sem critério, a busca seria o acervo inteiro, e a API só entrega os primeiros 10.000 resultados.",
            pesquisa=self.pesquisa,
            classe=self.classe,
            data_julgamento_inicio=self.data_julgamento_inicio,
            data_julgamento_fim=self.data_julgamento_fim,
            data_publicacao_inicio=self.data_publicacao_inicio,
            data_publicacao_fim=self.data_publicacao_fim,
        )
        return self

    @field_validator("tipo_decisao")
    @classmethod
    def _tipos_do_formulario(cls, valor: list[str] | None) -> list[str] | None:
        # Sem diferença de acento, caixa e espaços; o campo guarda o nome como o portal o escreve.
        return None if valor is None else _TIPOS_DECISAO.valores(valor)


class OutputCJSGTSE(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TSEScraper.cjsg`; as chaves da API sem nome canônico saem como vêm (``extra="allow"``)."""

    classe: str | None = None
    assunto: str | None = None
    tipo_decisao: TipoDaDecisao | None = None
    tipo_decisao_portal: str | None = None
    decisao: str | None = None
    """O texto inteiro, nas monocráticas e nas sentenças; nos acórdãos e nas resoluções, só o resultado."""
    inteiro_teor: str | None = None
    """O mesmo texto de ``decisao``, só nas decisões monocráticas e nas sentenças."""
    codigo_decisao: int | str | None = None


def _dica_do_codigo_solto(valor: object) -> str:
    """A dica do código solto (texto, bytes ou número), que tem método próprio."""
    # A tabela e o dicionário têm a dica da coluna.
    solto = isinstance(valor, (str, numbers.Real)) or nao_e_colecao(valor)
    return "; para um código só, use baixar_inteiro_teor()" if solto else ""


def _codigos_da_tabela(tabela: pd.DataFrame) -> list[Any]:
    """Os códigos do DataFrame do ``cjsg``, a coluna ``codigo_decisao``."""
    if tabela.shape == (0, 0):
        return []
    if "codigo_decisao" not in tabela.columns:
        raise ValueError("O DataFrame de baixar_inteiros_teores precisa da coluna codigo_decisao (a do cjsg).")
    return list(tabela["codigo_decisao"])


class InputBaixarInteirosTeoresTSE(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TSEScraper.baixar_inteiros_teores`."""

    # Fora da busca da pasta de retomada: os códigos entram nela pela impressão das linhas da tabela.
    codigos_decisao: Annotated[
        list[Any],
        # O float de valor inteiro é o código lido de CSV com célula vazia.
        IdsDoLote(
            lambda: int | np.integer | float | str,  # sob demanda: o numpy só carrega na leitura da assinatura
            recusa=Recusa(
                "codigos_decisao deve ser o DataFrame do cjsg ou uma coleção de códigos",
                coluna="codigo_decisao",
                dica=_dica_do_codigo_solto,
            ),
            id_solto=False,
            tabela=_codigos_da_tabela,
        ),
    ] = Field(exclude=True)


class OutputBaixarInteirosTeoresTSE(SaidaAberta):
    """Colunas de :meth:`TSEScraper.baixar_inteiros_teores`; com o DataFrame do ``cjsg``, também as dele."""

    codigo_decisao: Any
    caminho_inteiro_teor: str | None = None
    motivo_falha: str | None = None
