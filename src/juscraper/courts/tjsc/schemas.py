"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJSC."""
from __future__ import annotations

from typing import ClassVar

from pydantic import ConfigDict, Field, field_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    DiretorioMixin,
    NomeOuLista,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TabelaDeEntrada,
)

#: Os tipos de documento do formulário e o valor de cada um em ``selTipoDocumento[]``, nas cinco origens
#: (``selOrigem``) do portal, que o servidor não exige junto (24/12/2026).
#: A lista ao lado dos resultados traz mais dois, "Despachos/Decisões das Turmas Recursais" (4) e "Decisões
#: Monocráticas" (8), sem nenhum documento: os 11 somavam todos os 3.966.142 de "direito" no inteiro teor.
TIPOS_DOCUMENTO = {
    "Acórdãos do Tribunal de Justiça": "1",
    "Decisões Monocráticas do Tribunal de Justiça": "2",
    "Despachos/Decisões da Vice-Presidência": "3",
    "Acórdãos das Turmas Recursais": "7",
    "Decisões Monocráticas das Turmas Recursais": "10",
    "Acórdãos das Turmas de Uniformização": "9",
    "Decisões Monocráticas das Turmas de Uniformização": "5",
    "Acórdãos do Conselho da Magistratura": "6",
    "Sentenças": "11",
    "Despachos/Decisões do Primeiro Grau": "12",
    "Termos de Audiência do Primeiro Grau": "13",
}

_OPCOES_DE_TIPO = Opcoes(
    [Opcao(tipo, tipo) for tipo in TIPOS_DOCUMENTO],
    rotulo="TJSC cjsg",
    filtro="tipo_documento",
    onde="no formulário",
)


class InputCJSGTJSC(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`TJSCScraper.cjsg`."""

    # Em ``AAAA-MM-DD``, a busca volta vazia (#495).
    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    # O portal recebe "E" (ementa) ou "I" (inteiro teor) em ``rdoCampo``.
    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa", description="``inteiro_teor`` inclui a ementa; ``None`` usa o padrão."
    )
    processo: str | None = None
    tipo_documento: NomeOuLista = Field(
        default=None,
        description=f"Tipos de documento, {PELO_NOME_DA_OPCAO}: {', '.join(TIPOS_DOCUMENTO)}. Sem valor, todos. As "
        "monocráticas, os despachos e os documentos do primeiro grau quase nunca têm ementa, e só aparecem com "
        "``buscar_em=\"inteiro_teor\"``.",
    )

    @field_validator("tipo_documento")
    @classmethod
    def _tipos_do_formulario(cls, valor: list[str] | None) -> list[str] | None:
        # Sem diferença de acento, caixa e espaços; o campo guarda o nome como o portal o escreve.
        return None if valor is None else _OPCOES_DE_TIPO.valores(valor)


class OutputCJSGTJSC(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJSCScraper.cjsg`."""

    classe: str | None = None
    uf: str | None = None
    decisao: str | None = None
    id_jurisprudencia: str | None = None
    tipo_documento: str | None = None


class InputBaixarAcordaosTJSC(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJSCScraper.baixar_acordaos`."""

    cjsg: TabelaDeEntrada

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosTJSC(OutputCJSGTJSC):
    """Colunas de :meth:`TJSCScraper.baixar_acordaos`: as do :class:`OutputCJSGTJSC`, o HTML e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
