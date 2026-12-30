"""Schemas do ``cjsg``, do ``baixar_acordaos`` e do ``listar_diario`` do TJSC."""
from __future__ import annotations

from datetime import date, datetime
from typing import ClassVar, Self

from pydantic import Field, field_validator, model_validator

from ...common.avisos import avisar
from ...common.datas import ler_data_usuario
from ...common.exceptions import TermoSoNaEmentaWarning
from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...schemas import (
    BuscarEm,
    CountOnlyMixin,
    DataConvertida,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SaidaAberta,
    SearchBase,
)
from ...schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao, instancia_do_orgao, tipo_pelo_comeco
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from ...schemas.types import InteiroPositivo
from .exceptions import PrimeiroGrauDesdeNovembroWarning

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

#: Quando as decisões de varas e juizados entraram em massa na busca: 22 julgadas em outubro de 2026 e 54.642 em
#: novembro (28/12/2026).
_ENTRADA_DO_PRIMEIRO_GRAU = date(2026, 11, 1)

_DO_PRIMEIRO_GRAU = ("Sentenças", "Despachos/Decisões do Primeiro Grau", "Termos de Audiência do Primeiro Grau")


def instancia_do_tipo(tipo: str | None) -> Instancia | None:
    """De quem é o documento, pelo nome do tipo, que diz a instância; ``None`` nos do primeiro grau."""
    return None if tipo in _DO_PRIMEIRO_GRAU else instancia_do_orgao(tipo)


#: O começo do nome do tipo de documento -> ``tipo_decisao``. O portal junta despachos e decisões num tipo só.
_TIPO_DO_COMECO: dict[str, TipoDaDecisao] = {
    "Acórdãos": "acordao",
    "Decisões Monocráticas": "monocratica",
    "Sentenças": "sentenca",
    "Despachos/Decisões da Vice-Presidência": "decisao_presidencia",
    "Despachos/Decisões do Primeiro Grau": "decisao_primeiro_grau",
    "Termos de Audiência": "termo_audiencia",
}


def tipo_da_decisao(tipo: str | None) -> TipoDaDecisao | None:
    """O tipo pelo nome do tipo de documento."""
    return tipo_pelo_comeco(tipo, _TIPO_DO_COMECO)


_OPCOES_DE_TIPO = Opcoes(
    [Opcao(tipo, tipo) for tipo in TIPOS_DOCUMENTO],
    rotulo="TJSC cjsg",
    filtro="tipo_documento",
    onde="no formulário",
)


class InputCJSGTJSC(
    SearchBase, InstanciasMixin, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin
):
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
        description=f"Tipos de documento, {PELO_NOME_DA_OPCAO}: {', '.join(TIPOS_DOCUMENTO)}. Sem valor, todos "
        "os das instâncias pedidas; não combina com ``segundo_grau`` nem ``turmas_recursais``. As "
        "monocráticas, os despachos e os documentos do primeiro grau quase nunca têm ementa, e só aparecem com "
        "``buscar_em=\"inteiro_teor\"``.",
    )

    @field_validator("tipo_documento")
    @classmethod
    def _tipos_do_formulario(cls, valor: list[str] | None) -> list[str] | None:
        # Sem diferença de acento, caixa e espaços; o campo guarda o nome como o portal o escreve.
        return None if valor is None else _OPCOES_DE_TIPO.valores(valor)

    @model_validator(mode="after")
    def _tipo_ou_instancia(self) -> Self:
        if self.tipo_documento:
            self.recusar_junto_das_instancias("tipo_documento", "já diz a instância, no lugar de")
        return self

    @model_validator(mode="before")
    @classmethod
    def _none_nao_escolhe_buscar_em(cls, dados: object) -> object:
        """Tira o ``buscar_em=None``, que vale o padrão, para ele não contar como escolha em ``model_fields_set``."""
        if isinstance(dados, dict) and dados.get("buscar_em", "") is None:
            return {nome: valor for nome, valor in dados.items() if nome != "buscar_em"}
        return dados

    @model_validator(mode="after")
    def _avisa_do_termo_na_ementa(self) -> Self:
        # A medição está em docs/condutas-dos-sistemas.md, "Decisões que a busca na ementa não mostra" (#1332, #1462).
        if self.buscar_em != "ementa" or not self.pesquisa.strip():
            return self
        sem_ementa = [tipo for tipo in self.tipo_documento or () if not tipo.startswith("Acórdãos")]
        if sem_ementa:
            alcance = f"{', '.join(sem_ementa)} quase nunca têm ementa, e a busca traz poucas ou nenhuma"
        elif self.tipo_documento is None and "buscar_em" not in self.model_fields_set:
            alcance = "monocráticas, sentenças e despachos quase nunca têm uma, e a busca traz na prática só acórdãos"
        else:
            return self
        avisar(
            f'TJSC: o termo é procurado na ementa: {alcance}. Para buscar no texto da decisão, use '
            'buscar_em="inteiro_teor".',
            TermoSoNaEmentaWarning,
        )
        return self

    @model_validator(mode="after")
    def _avisa_do_primeiro_grau(self) -> Self:
        if self.tipos or self.processo or (self.buscar_em == "ementa" and self.pesquisa.strip()):
            return self
        fins = (ler_data_usuario(self.data_julgamento_fim), ler_data_usuario(self.data_publicacao_fim))
        if any(fim is not None and fim < _ENTRADA_DO_PRIMEIRO_GRAU for fim in fins):
            return self
        avisar(
            "TJSC: a busca traz também as decisões de varas e juizados, que o portal quase não tinha até outubro de "
            "2026 (22 julgadas naquele mês, contra 54.642 em novembro). Para comparar períodos, escolha os tipos com "
            'tipo_documento, como "Acórdãos do Tribunal de Justiça".',
            PrimeiroGrauDesdeNovembroWarning,
        )
        return self

    @property
    def tipos(self) -> list[str]:
        """Os tipos que a busca pede ao portal; vazio, todos, com os do primeiro grau."""
        if self.tipo_documento:
            return self.tipo_documento
        if len(self.instancias) > 1:
            return []
        return [tipo for tipo in TIPOS_DOCUMENTO if instancia_do_tipo(tipo) in self.instancias]


class OutputCJSGTJSC(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJSCScraper.cjsg`."""

    classe: str | None = None
    uf: str | None = None
    decisao: str | None = None
    id_jurisprudencia: str | None = None
    tipo_documento: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None


class InputBaixarAcordaosTJSC(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJSCScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJSC(OutputBaixarAcordaosBase, OutputCJSGTJSC):
    """Colunas de :meth:`TJSCScraper.baixar_acordaos`: as do :class:`OutputCJSGTJSC`, o HTML e o motivo."""


#: Os cadernos do diário, com o período de cada um (``rest/diario/tiposCadernos``, 28/12/2026). As contagens deles
#: somam as 2.616.793 páginas com "intimação".
CADERNOS_DO_DIARIO = {
    "Caderno Único": "de 03/07/2006 a 14/08/2016",
    "Caderno Jurisdicional do Tribunal de Justiça": "de 15/08/2016 a 28/01/2022",
    "Caderno Jurisdicional das Turmas de Recursos e de Uniformização": "de 15/08/2016 a 28/01/2022",
    "Caderno Jurisdicional das Comarcas": "de 15/08/2016 a 28/01/2022",
    "Caderno Jurisdicional do Poder Judiciário": "desde 29/01/2022",
    "Caderno Administrativo do Poder Judiciário": "desde 15/08/2016",
}

_OPCOES_DE_CADERNO = Opcoes(
    [Opcao(caderno, caderno) for caderno in CADERNOS_DO_DIARIO],
    rotulo="TJSC listar_diario",
    filtro="caderno",
    onde="no formulário",
)


class InputListarDiarioTJSC(SearchBase, RetomadaMixin):
    """Filtros de :meth:`TJSCScraper.listar_diario`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"
    PISO_DA_DATA: ClassVar[date] = date(2006, 7, 3)  # a edição 1

    pesquisa: NoneUsaOPadrao[str] = ""
    edicao: InteiroPositivo | None = Field(default=None, description="Número da edição.")
    caderno: NomeOuLista = Field(
        default=None,
        description=f"Cadernos do diário, {PELO_NOME_DA_OPCAO}: "
        f"{', '.join(f'{nome} ({periodo})' for nome, periodo in CADERNOS_DO_DIARIO.items())}. Sem valor, todos.",
    )
    data_disponibilizacao_inicio: DataConvertida = None
    data_disponibilizacao_fim: DataConvertida = None

    @field_validator("caderno")
    @classmethod
    def _cadernos_do_formulario(cls, valor: list[str] | None) -> list[str] | None:
        return None if valor is None else _OPCOES_DE_CADERNO.valores(valor)


class OutputListarDiarioTJSC(SaidaAberta):
    """Colunas de :meth:`TJSCScraper.listar_diario`."""

    id_pagina: str
    edicao: int
    data_disponibilizacao: date | None = None
    data_hora_disponibilizacao: datetime | None = None
    caderno: str
    pagina: int
    texto: str | None = None
    url: str
