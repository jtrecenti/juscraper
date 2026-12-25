"""Schemas do ``cjsg`` do TJRJ."""
from __future__ import annotations

from typing import Annotated, Any, Literal

import pandas as pd
from pydantic import BeforeValidator, ConfigDict, Field, field_validator, model_validator

from ...common.datas import OpcoesDoIntervalo, validate_intervalo_datas
from ...schemas import (
    DiretorioMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import exigir_algum_criterio

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJRJScraper``.
Competencia = Literal["1", "2", "3"]
Origem = Literal["1", "2", "3", "4", "5"]
# Os mesmos valores em ``int``, que o schema converte em texto.
CompetenciaInt = Literal[1, 2, 3]
OrigemInt = Literal[1, 2, 3, 4, 5]


def _int_vira_texto(value: object) -> object:
    # O backend ASPX espera string no body, mas o usuario tipicamente
    # pensa em valores discretos pequenos (1/2/3) — aceitar ``int`` evita
    # surpresa do tipo `competencia=2 -> ValidationError`. Coerce so para
    # int "puro"; bool nao entra (Python trata bool como subtipo de int).
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


class InputCJSGTJRJ(SearchBase, RetomadaMixin):
    """Filtros de :meth:`TJRJScraper.cjsg`."""

    ano_inicio: str | int | None = Field(
        default=None,
        description=(
            "Ano de julgamento, o único filtro de data do portal. Sem valor, o mais recente que o formulário da "
            "origem oferece (o corrente, ou 1998 nos Tribunais de Alçada, que vão de 1975 a 1998); só com "
            "``ano_fim``, o mais antigo da origem."
        ),
    )
    ano_fim: str | int | None = Field(
        default=None,
        description="Ano de julgamento; sem valor, o mais recente da origem.",
    )
    # Opcoes de ``cmbCompetencia`` e ``cmbOrigem`` no formulario do ejuris. A
    # lista de competencias muda com a origem (``"3"`` Fazendaria so aparece na
    # Turma Recursal; o Conselho da Magistratura so tem ``"0"``, "Selecione...").
    # O download confere a combinacao com o form da origem; ``None`` usa a
    # primeira opcao do form, como o navegador.
    competencia: Annotated[
        Competencia | None,
        BeforeValidator(_int_vira_texto, json_schema_input_type=Competencia | CompetenciaInt | None),
    ] = Field(
        default=None,
        description=(
            "``1`` cível, ``2`` criminal, ``3`` fazendária (só na Turma Recursal). Sem valor, a primeira do "
            "formulário da origem (``2`` no Alçada Criminal); o Conselho da Magistratura não tem competência."
        ),
    )
    origem: Annotated[Origem, BeforeValidator(_int_vira_texto, json_schema_input_type=Origem | OrigemInt)] = Field(
        default="1",
        description=(
            "``1`` 2ª instância, ``2`` Tribunal de Alçada Cível, ``3`` Tribunal de Alçada Criminal, ``4`` Turma "
            "Recursal, ``5`` Conselho da Magistratura."
        ),
    )
    tipo_acordao: bool = Field(
        default=True,
        description="Inclui os acórdãos. ``False`` com ``tipo_monocratica=False`` levanta ``ValidationError``.",
    )
    tipo_monocratica: bool = Field(
        default=True,
        description="Inclui as decisões monocráticas. ``False`` com ``tipo_acordao=False`` levanta "
        "``ValidationError``.",
    )
    magistrado_codigo: str | None = Field(
        default=None,
        description=(
            "IDs internos do magistrado no formulário, separados por ``;``; com vírgula, levanta "
            "``ValidationError``."
        ),
    )
    orgao_codigo: str | None = Field(
        default=None, description="IDs internos do órgão julgador, separados por ``;``, como ``magistrado_codigo``."
    )

    @field_validator("magistrado_codigo", "orgao_codigo")
    @classmethod
    def _codigos_separados_por_ponto_e_virgula(cls, value: str | None) -> str | None:
        # O JS do formulario junta os codigos escolhidos com ";" (``join(";")``)
        # e o servidor os separa do mesmo jeito; com virgula, responde HTTP 500
        # em toda tentativa (17/12/2026).
        if value is not None and "," in value:
            raise ValueError(f'separe os codigos com ";", como o formulario do portal, e nao com virgula: {value!r}')
        return value

    @model_validator(mode="after")
    def _exige_termo(self) -> InputCJSGTJRJ:
        # O JS do formulario (``ValidarPreenchimento``) nao deixa submeter sem
        # "Pesquisa Livre" nem numero; enviado mesmo assim, o servidor devolve
        # o formulario sem registrar a busca e sem mensagem (sondagem de
        # 30/11/2026, com e sem filtro de ano).
        exigir_algum_criterio(
            "TJRJ cjsg",
            'O formulário do portal exige "Pesquisa Livre", "Num. Única" ou "Num. Antiga" (o número '
            "não é enviado pela biblioteca); sem eles, o servidor devolve o formulário sem registrar a busca.",
            pesquisa=self.pesquisa,
        )
        return self

    @model_validator(mode="after")
    def _algum_tipo_de_decisao(self) -> InputCJSGTJRJ:
        # Com as duas caixas desmarcadas, o portal ignora ambas: "enfiteuse laudêmio" julgada em 2023 e 2024 trouxe os
        # mesmos 60 documentos que com as duas marcadas (25/12/2026).
        if not self.tipo_acordao and not self.tipo_monocratica:
            raise ValueError(
                "tipo_acordao e tipo_monocratica nao podem ser False ao mesmo tempo: o portal ignoraria os dois e "
                "devolveria acordaos e monocraticas."
            )
        return self

    @model_validator(mode="after")
    def _anos_em_ordem(self) -> InputCJSGTJRJ:
        # O JS do portal (``ValidarIntervaloData``) nao deixa submeter intervalo
        # invertido; enviado mesmo assim, o portal devolve 0 documentos.
        inicio, fim = str(self.ano_inicio or ""), str(self.ano_fim or "")
        if inicio.isdigit() and fim.isdigit():
            validate_intervalo_datas(inicio, fim, OpcoesDoIntervalo(formato="%Y", rotulo="ano"))
        return self


class OutputCJSGTJRJ(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRJScraper.cjsg`."""

    cod_documento: str | int | None = None
    numero_antigo: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    arq_ged: str | None = None
    segredo_justica: bool | None = None
    # Cada decisão traz ``cod_documento``, ``tipo_documento``, ``data_julgamento``, ``data_publicacao``, ``ementa``
    # e ``arq_ged``.
    decisoes: list[dict[str, Any]] | None = None


class InputBaixarAcordaosTJRJ(DiretorioMixin, RetomadaMixin):
    """Filtros de :meth:`TJRJScraper.baixar_acordaos`."""

    cjsg: pd.DataFrame

    model_config = ConfigDict(extra="forbid", arbitrary_types_allowed=True)


class OutputBaixarAcordaosTJRJ(OutputCJSGTJRJ):
    """Colunas de :meth:`TJRJScraper.baixar_acordaos`: as do :class:`OutputCJSGTJRJ`, o PDF e o motivo."""

    caminho_acordao: str | None = None
    motivo_falha: str | None = None
