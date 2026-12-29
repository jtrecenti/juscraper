"""Schemas pydantic do raspador do CNJ."""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from ...common.celula import texto_da_celula
from ...common.identidade import ImpressaoNaIdentidade
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    EntradaEstrita,
    InteiroPositivo,
    NomeOuLista,
    PaginasMixin,
    RetomadaMixin,
    SaidaAberta,
    SemItemVazio,
)
from ...schemas.lote import IdsDoLote, Recusa


def _ano_vira_lista(valor: object) -> object:
    """O ano solto vira lista, e o ``range`` também, que o pydantic não aceita como lista."""
    if valor is None or isinstance(valor, (list, tuple, set, frozenset)):
        return valor
    return list(valor) if isinstance(valor, range) else [valor]


class InputListarIndicadoresCNJ(EntradaEstrita):
    """Filtros de :meth:`CNJScraper.listar_indicadores`."""

    atualizar: bool = Field(
        default=True, description="``False`` lê a cópia que já está em ``cache_path``, sem nenhum pedido."
    )


class InputListarJusticaEmNumerosCNJ(InputListarIndicadoresCNJ):
    """Filtros de :meth:`CNJScraper.listar_justica_em_numeros`."""

    ano: Annotated[
        list[InteiroPositivo] | None,
        BeforeValidator(_ano_vira_lista, json_schema_input_type=int | list[int] | range | None),
        SemItemVazio,
    ] = Field(default=None, description="Um ano, uma lista ou um ``range``. O que não está na base é erro.")
    ramo: NomeOuLista = Field(
        default=None,
        description=f"Ramo da Justiça, {PELO_NOME_DA_OPCAO}: ``Eleitoral``, ``Estadual``, ``Federal``, "
        "``Militar Estadual``, ``Militar da União``, ``Superior`` ou ``Trabalho``.",
    )
    tribunal: NomeOuLista = Field(
        default=None, description=f'Sigla do tribunal, {PELO_NOME_DA_OPCAO}: ``"TJSP"``, ``"TRT2"``, ``"TRE-SP"``.'
    )
    indicadores: NomeOuLista = Field(
        default=None,
        description=f"Siglas dos indicadores, {PELO_NOME_DA_OPCAO}, como as traz ``listar_indicadores``.",
    )
    totais: bool = Field(
        default=False,
        description="Traz também as linhas em que o CNJ soma o ramo inteiro, com a sigla ``TJ``, ``TRF``, ``TRT``, "
        "``TRE``, ``TJM`` ou ``JMU``. Sem ``totais``, a pedida em ``tribunal`` vem assim mesmo.",
    )


class _OutputDaVersao(SaidaAberta):
    """Colunas que dizem de que versão da base a linha saiu."""

    data_versao: date | None = None  # a do nome do CSV da base
    arquivo_versao: str  # o ZIP, que o CNJ troca também sem mudar a data do CSV


class OutputListarIndicadoresCNJ(_OutputDaVersao):
    """Colunas de :meth:`CNJScraper.listar_indicadores`."""

    indicador: str
    descricao: str


class OutputListarJusticaEmNumerosCNJ(_OutputDaVersao):
    """Colunas de :meth:`CNJScraper.listar_justica_em_numeros`, mais uma por indicador."""

    ano: int
    ramo: str
    tribunal: str | None = None  # vazia na soma sem sigla da Justiça Militar da União
    nome_tribunal: str | None = None


class InputListarAtosCNJ(PaginasMixin, RetomadaMixin):
    """Filtros de :meth:`CNJScraper.listar_atos`."""

    pesquisa: str = Field(
        default="",
        description="Frase exata, na ementa e no texto do ato, sem diferença de caixa e acento; a ordem das palavras "
        "conta.",
    )
    tipo: NomeOuLista = Field(
        default=None,
        description=f"Tipo do ato, {PELO_NOME_DA_OPCAO}: ``Resolução``, ``Recomendação``, ``Portaria``, "
        "``Provimento``...",
    )
    # O "76/2009" no campo do número é ignorado, e vem a base inteira (28/12/2026): por isso o inteiro.
    numero: InteiroPositivo | None = Field(default=None, description="Só o número do ato, sem o ano.")
    ano: InteiroPositivo | None = None
    situacao: Annotated[str | None, SemItemVazio] = Field(
        default=None, description=f"Situação de hoje, {PELO_NOME_DA_OPCAO}: ``Vigente``, ``Alterado``, ``Revogado``..."
    )
    origem: Annotated[str | None, SemItemVazio] = Field(
        default=None, description=f"Quem editou o ato, {PELO_NOME_DA_OPCAO}: ``Presidência``, ``Corregedoria``..."
    )
    tema: Annotated[str | None, SemItemVazio] = Field(
        default=None, description=f"Tema, {PELO_NOME_DA_OPCAO}, como ``Gestão de Pessoas``. Muitos atos não têm tema."
    )


class OutputListarAtosCNJ(SaidaAberta):
    """Colunas de :meth:`CNJScraper.listar_atos`."""

    id_ato: str
    tipo: str
    numero: str | None = None
    data: date | None = None
    origem: str | None = None
    situacao: str | None = None
    ementa: str | None = None
    url: str


class InputDetalharAtosCNJ(RetomadaMixin):
    """Filtros de :meth:`CNJScraper.detalhar_atos`."""

    id_ato: Annotated[
        list[Any],
        IdsDoLote(
            str | int | None,
            recusa=Recusa("id_ato deve ser um id ou uma coleção deles (a coluna id_ato de listar_atos)", "id_ato"),
            item=texto_da_celula,
        ),
        ImpressaoNaIdentidade(),
    ]


class OutputDetalharAtosCNJ(SaidaAberta):
    """Colunas de :meth:`CNJScraper.detalhar_atos`."""

    id_ato: str | None = None
    identificacao: str | None = None
    apelido: str | None = None
    temas: str | None = None
    ementa: str | None = None
    situacao_stf: str | None = None
    situacao: str | None = None
    origem: str | None = None
    fonte: str | None = None
    alteracao: str | None = None
    legislacao_correlata: str | None = None
    observacao: str | None = None
    texto: str | None = None
    texto_com_riscado: str | None = None
    url_original: str | None = None
    url_compilado: str | None = None
    motivo_falha: str | None = None
