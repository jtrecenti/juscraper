"""Schemas pydantic do ``cjsg`` do TJGO."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, model_validator

from ...schemas import DataPublicacaoMixin, OutputCJSGBase, RetomadaMixin, SearchBase, TamanhoPagina
from ...schemas.cjsg import exigir_algum_criterio
from ...schemas.types import _id_como_texto

# Opções do seletor "Instância" do formulário do Projudi (nov/2026): ``15``
# Tribunal, ``151`` Turma de Uniformização / Turmas Recursais, ``0`` todas.
IdInstancia = Literal[0, 15, 151, "0", "15", "151"]

# Códigos do seletor "Órgão" (lista ``tipos`` de ``js/ConsultaJurisprudencia.js``
# do Projudi, nov/2026). ``"0"`` = todos.
IdServentiaSubtipo = Literal[
    "0", "1", "2", "3", "6", "7", "8", "9", "10", "11", "12", "14", "20", "21", "22",
    "26", "27", "34", "35", "36", "37", "39", "41", "42", "43", "44", "45", "46",
    "47", "49", "58", "60", "61", "63", "64", "66", "67", "68", "69", "70", "71",
    "72", "81", "82", "83",
]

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


class InputCJSGTJGO(SearchBase, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`TJGOScraper.cjsg`."""

    # O formulário filtra só pela data de publicação; ``data_julgamento_*`` cai no
    # ``extra="forbid"`` de SearchBase. As datas vão ao POST em ``DD/MM/AAAA``.

    id_instancia: IdInstancia = Field(
        default=0,
        description="Opção do seletor \"Instância\": ``0`` todas, ``15`` Tribunal, ``151`` Turma de "
        "Uniformização e Turmas Recursais. O 1º grau não está no seletor.",
    )
    id_area: Literal[0, 1, 2, "0", "1", "2"] = Field(
        default=0,
        description="``0`` todas, ``1`` cível, ``2`` criminal. Com ``id_instancia=151``, só ``0``, como no formulário.",
    )
    # Inteiros são aceitos e viram texto.
    id_serventia_subtipo: Annotated[IdServentiaSubtipo, BeforeValidator(_id_como_texto)] = Field(
        default="0",
        description="Código do seletor \"Órgão\" (``14`` Câmaras Cíveis, ``20`` Câmaras Criminais); ``0``, todos. "
        "Só os que o formulário oferece para a instância e a área.",
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    tamanho_pagina: TamanhoPagina = Field(default=10, description="Itens por página (``qtdeItensPagina``).")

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
        instancia, area = str(self.id_instancia), str(self.id_area)
        orgao = self.id_serventia_subtipo
        if instancia == "151" and area != "0":
            raise ValueError(
                f"id_area={area} não existe com id_instancia=151: o formulário do Projudi "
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
                f"com id_instancia={instancia} e id_area={area}. "
                f"Use 0 (todos) ou um de: {', '.join(sorted(aceitos, key=int))}."
            )
        return self


class OutputCJSGTJGO(OutputCJSGBase):
    """Colunas de :meth:`TJGOScraper.cjsg`."""

    id_arquivo: str | None = None
    serventia: str | None = None
    relator: str | None = None
    texto: str | None = None
