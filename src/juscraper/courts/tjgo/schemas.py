"""Schemas pydantic do ``cjsg`` e do ``baixar_acordaos`` do TJGO."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BeforeValidator, Field, field_validator, model_validator

from ...common.avisos import avisar
from ...schemas import (
    CountOnlyMixin,
    DataPublicacaoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    TamanhoPagina,
)
from ...schemas.cjsg import Instancia, InstanciasMixin, exigir_algum_criterio
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase
from ...schemas.types import _id_como_texto
from .exceptions import AcervoIncompletoWarning

# Os códigos dos seletores vão ao POST como texto; o inteiro também é aceito.
_CODIGO = BeforeValidator(_id_como_texto, json_schema_input_type=int | str)

# Códigos do seletor "Órgão" por instância (``servTipoId``) e área (``areaId``),
# da lista ``tipos`` de ``js/ConsultaJurisprudencia.js`` do Projudi (nov/2026).
# A instância ``16`` (1º grau) saiu do seletor "Instância": seus órgãos só
# aparecem com "Todas as instâncias". Os órgãos das Turmas Recursais têm área
# ``3``, que o seletor "Área" não oferece.
ORGAOS_POR_INSTANCIA_E_AREA: dict[tuple[str, str], frozenset[str]] = {
    ("151", "3"): frozenset({"6", "66"}),
    ("15", "1"): frozenset({"10", "14", "21", "22", "41", "70"}),
    ("15", "2"): frozenset({"10", "20", "22", "46", "71"}),
    ("16", "1"): frozenset({
        "1", "3", "7", "8", "9", "12", "26", "27", "34", "35", "36", "37", "42", "43",
        "45", "49", "58", "64", "68", "69", "72", "81", "82", "83",
    }),
    ("16", "2"): frozenset({"2", "3", "11", "39", "42", "44", "47", "60", "61", "63", "67"}),
}

_CODIGO_DA_INSTANCIA: dict[Instancia, str] = {"segundo_grau": "15", "turma_recursal": "151"}


class InputCJSGTJGO(SearchBase, InstanciasMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJGOScraper.cjsg`."""

    # O formulário filtra só pela data de publicação; ``data_julgamento_*`` cai no
    # ``extra="forbid"`` de SearchBase. As datas vão ao POST em ``DD/MM/AAAA``.

    id_instancia: Annotated[Literal["0", "15", "151"] | None, _CODIGO] = Field(
        default=None,
        exclude=True,
        description="Deprecado, sai na 0.9.0: ``15`` é ``turmas_recursais=False``, ``151``, ``segundo_grau=False``, e "
        "``0``, o padrão.",
    )
    id_area: Annotated[Literal["0", "1", "2"], _CODIGO] = Field(
        default="0",
        description="``0`` todas, ``1`` cível, ``2`` criminal. Com ``segundo_grau=False``, só ``0``, como no "
        "formulário.",
    )
    id_serventia_subtipo: Annotated[str, _CODIGO] = Field(
        default="0",
        description="Código do seletor \"Órgão\" (``14`` Câmaras Cíveis, ``20`` Câmaras Criminais, ``66`` Turmas "
        "Recursais); ``0``, todos. Só os que o formulário oferece para a instância e a área. O ``6`` (Turma "
        "Recursal Cível e Criminal), que o formulário oferece, voltou vazio (23/12/2026).",
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    tamanho_pagina: TamanhoPagina = Field(
        default=50, description="Itens por página (``qtdeItensPagina``), até 50, o máximo do formulário."
    )

    @model_validator(mode="after")
    def _ler_id_instancia(self) -> Self:
        if self.id_instancia is not None:
            desligar = {"0": None, "15": "turmas_recursais", "151": "segundo_grau"}[self.id_instancia]
            self.ler_nome_antigo("id_instancia", self.id_instancia, desligar)
        return self

    @property
    def codigo_da_instancia(self) -> str:
        """O valor do seletor "Instância"; ``"0"``, o das duas, traz também o pouco do 1º grau que o portal tem."""
        return "0" if len(self.instancias) > 1 else _CODIGO_DA_INSTANCIA[self.instancias[0]]

    @field_validator("id_serventia_subtipo")
    @classmethod
    def _orgao_do_seletor(cls, orgao: str) -> str:
        """Recusa, no próprio campo, o código que o seletor "Órgão" não lista em instância nenhuma."""
        todos = frozenset().union(*ORGAOS_POR_INSTANCIA_E_AREA.values())
        if orgao != "0" and orgao not in todos:
            raise ValueError(
                f"o seletor \"Órgão\" do formulário do Projudi não tem o código {orgao!r}. "
                f"Use 0 (todos) ou um de: {', '.join(sorted(todos, key=int))}."
            )
        return orgao

    @model_validator(mode="after")
    def _combinacao_do_formulario(self) -> InputCJSGTJGO:
        """Recusa a busca sem termo nem processo e as combinações que o formulário do Projudi não monta.

        Replica ``inicializarAreas``/``atualizarAreas`` (com instância ``151`` só
        há a área ``0``) e ``filtrarOpcoes`` (o seletor "Órgão" só lista os
        órgãos da instância e da área escolhidas; ``0`` não filtra).
        """
        exigir_algum_criterio(
            "TJGO cjsg",
            'Sem eles, o Projudi responde "É necessário informar algum filtro da pesquisa." (23/12/2026).',
            pesquisa=self.pesquisa,
            numero_processo=self.numero_processo,
        )
        instancia, area, orgao = self.codigo_da_instancia, self.id_area, self.id_serventia_subtipo
        if instancia == "151" and area != "0":
            raise ValueError(
                f"id_area={area} não existe com segundo_grau=False: o formulário do Projudi "
                "só oferece a área 0 (todas) nas Turmas Recursais."
            )
        if orgao == "0":
            return self
        aceitos = {
            codigo
            for (tipo, area_orgao), codigos in ORGAOS_POR_INSTANCIA_E_AREA.items()
            if instancia in ("0", tipo) and area in ("0", area_orgao)
            for codigo in codigos
        }
        if orgao not in aceitos:
            raise ValueError(
                f"id_serventia_subtipo={orgao!r} não é oferecido pelo formulário do Projudi "
                f"com {' e '.join(self.instancias)} e id_area={area}. "
                f"Use 0 (todos) ou um de: {', '.join(sorted(aceitos, key=int))}."
            )
        return self

    @model_validator(mode="after")
    def _avisa_do_acervo_incompleto(self) -> Self:
        avisar(
            "TJGO: a busca do portal só tem uma parte das decisões do tribunal. Em 28/12/2026, não tinha nenhuma das "
            "13 que procuramos pelo número do processo, julgadas em junho de 2024 e em novembro de 2026. A busca vazia "
            "não prova que não há decisão, e a contagem por período não mede quanto o tribunal julgou.",
            AcervoIncompletoWarning,
        )
        return self


class OutputCJSGTJGO(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJGOScraper.cjsg`, com ``data_publicacao`` e sem ``data_julgamento``."""

    # ``orgao_julgador`` é a "serventia" do portal, a câmara ou turma (#12).

    data_hora_publicacao: datetime | None = None
    instancia: Instancia | None = None
    id_arquivo: str | None = None
    # A ementa, com o nome que a coluna já tinha; ``ementa`` traz o mesmo texto.
    texto: str | None = None


class InputBaixarAcordaosTJGO(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJGOScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJGO(OutputBaixarAcordaosBase, OutputCJSGTJGO):
    """Colunas de :meth:`TJGOScraper.baixar_acordaos`: as do :class:`OutputCJSGTJGO`, o PDF e o motivo."""
