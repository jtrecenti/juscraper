"""Schemas do ``cjsg`` do TJRJ."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, Literal, Self

from pydantic import BeforeValidator, Field, field_serializer, field_validator, model_validator

from ...common.avisos import avisar
from ...common.datas import OpcoesDoIntervalo, validate_intervalo_datas
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...schemas import (
    CountOnlyMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao, exigir_algum_criterio, exigir_alguma_ligada
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

FORM_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
#: O combo do formulário com as opções de cada filtro por código.
COMBO_DO_CODIGO: Mapping[str, str] = {"magistrado_codigo": "cmbMagistrado", "orgao_codigo": "cmbOrgaoJulgador"}

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJRJScraper``.
Competencia = Literal["1", "2", "3"]
Origem = Literal["1", "2", "3", "4", "5"]
# Os mesmos valores em ``int``, que o schema converte em texto.
CompetenciaInt = Literal[1, 2, 3]
OrigemInt = Literal[1, 2, 3, 4, 5]

#: O ``cmbOrigem`` de cada instância. Os Tribunais de Alçada e o Conselho da Magistratura só saem com ``origem``.
ORIGEM_DA_INSTANCIA: Mapping[Instancia, Origem] = {"segundo_grau": "1", "turma_recursal": "4"}
#: A competência que só o formulário da Turma Recursal oferece.
_FAZENDARIA = "3"


def codigos_de(filtro: str | None) -> list[str]:
    """Os códigos e os nomes de um filtro que os separa com ``;``."""
    return [codigo for parte in (filtro or "").split(";") if (codigo := parte.strip())]


def _int_vira_texto(value: object) -> object:
    # O backend ASPX espera string no body, mas o usuario tipicamente
    # pensa em valores discretos pequenos (1/2/3) — aceitar ``int`` evita
    # surpresa do tipo `competencia=2 -> ValidationError`. Coerce so para
    # int "puro"; bool nao entra (Python trata bool como subtipo de int).
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


class InputCJSGTJRJ(SearchBase, InstanciasMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJRJScraper.cjsg`."""

    ano_inicio: str | int | None = Field(
        default=None,
        description=(
            "Primeiro ano de julgamento, o único filtro de data do portal. Sem valor, o mais antigo que o formulário "
            "da origem oferece (1975): sem ``ano_inicio`` nem ``ano_fim``, a busca é em todos os anos."
        ),
    )
    ano_fim: str | int | None = Field(
        default=None,
        description=(
            "Último ano de julgamento. Sem valor, o mais recente da origem (o corrente, ou 1998 nos Tribunais de "
            "Alçada)."
        ),
    )
    # Opcoes de ``cmbCompetencia`` e ``cmbOrigem`` no formulario do ejuris. A
    # lista de competencias muda com a origem (``"3"`` Fazendaria so aparece na
    # Turma Recursal; o Conselho da Magistratura so tem ``"0"``, "Selecione...").
    # O download confere a combinacao com o form da origem; ``None`` busca
    # cada uma das opcoes dele.
    competencia: Annotated[
        Competencia | None,
        BeforeValidator(_int_vira_texto, json_schema_input_type=Competencia | CompetenciaInt | None),
    ] = Field(
        default=None,
        description=(
            "``1`` cível, ``2`` criminal, ``3`` fazendária (só na Turma Recursal, e a busca deixa a 2ª instância de "
            "fora, com aviso). Sem valor, todas as da origem, uma busca para cada; o Conselho da Magistratura não tem "
            "competência."
        ),
    )
    origem: Annotated[
        Origem | None, BeforeValidator(_int_vira_texto, json_schema_input_type=Origem | OrigemInt | None)
    ] = Field(
        default=None,
        description=(
            "Uma origem só do formulário, no lugar de ``segundo_grau`` e ``turmas_recursais``: ``1`` 2ª instância, "
            "``2`` Tribunal de Alçada Cível, ``3`` Tribunal de Alçada Criminal, ``4`` Turma Recursal, ``5`` Conselho "
            "da Magistratura."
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
            f"Nome do magistrado, {PELO_NOME_DA_OPCAO}, com ou sem o título (``Des(a).``, ``Juiz(a)``, ``JDS. DES.``), "
            "ou o código dele: o ``value`` da opção no combo ``cmbMagistrado`` do "
            f"[formulário]({FORM_URL}). Para mais de um, separe com ``;``; a vírgula levanta ``ValidationError``. O "
            "código que não existe dá zero decisões, com aviso quando a busca inteira vem vazia."
        ),
    )
    orgao_codigo: str | None = Field(
        default=None,
        description=(
            f"Nome do órgão julgador, {PELO_NOME_DA_OPCAO}, ou o código, separados por ``;`` como em "
            "``magistrado_codigo``: o ``value`` da opção no combo ``cmbOrgaoJulgador``. O nome é procurado nas "
            "competências e nas instâncias da busca. O das câmaras criminais e das turmas recursais criminais e "
            "fazendárias, que o formulário só mostra com a competência escolhida, custa de um a três pedidos a mais, "
            "uma vez por raspador; o código, nenhum."
        ),
    )

    @field_serializer("ano_inicio", "competencia", when_used="json")
    def _vazio_diz_o_que_busca(self, valor: str | int | None) -> str | int:
        # O JSON e a identidade da pasta de ``retomada``. O vazio ja quis dizer o ano corrente e a primeira
        # competencia do formulario (``CAMPOS_RETIRADOS`` de ``common/identidade.py``): por extenso, a pasta
        # daquele padrao nao passa por uma deste.
        return "sem filtro" if valor in (None, "") else valor

    @field_validator("magistrado_codigo", "orgao_codigo")
    @classmethod
    def _separados_por_ponto_e_virgula(cls, value: str | None) -> str | None:
        # O nome vai ao download, que o leva ao codigo da opcao no formulario (``ColetaDoCjsg``): no lugar do codigo,
        # ele da HTTP 500 em toda tentativa; o espaco em volta do codigo nao atrapalha (26/12/2026).
        # O JS do formulario junta os codigos escolhidos com ";" (``join(";")``)
        # e o servidor os separa do mesmo jeito; com virgula, responde HTTP 500
        # em toda tentativa (17/12/2026).
        if value is not None and "," in value:
            raise ValueError(
                f'separe os codigos ou os nomes com ";", como o formulario do portal, e nao com virgula: {value!r}'
            )
        return value

    @model_validator(mode="after")
    def _ler_origem(self) -> Self:
        if self.origem is None:
            if self.competencia == _FAZENDARIA and len(self.instancias) > 1:
                avisar(
                    "TJRJ: a competência 3 (fazendária) só existe na Turma Recursal, e a busca deixa a 2ª instância de "
                    "fora. Para buscar sem este aviso, passe segundo_grau=False."
                )
                self.segundo_grau = False
            return self
        self.recusar_junto_das_instancias("origem", "escolhe uma origem só, no lugar de")
        # A origem de uma instância é a mesma busca com o nome dela, e assim a pasta de ``retomada`` também é.
        self.segundo_grau = self.origem == ORIGEM_DA_INSTANCIA["segundo_grau"]
        self.turmas_recursais = self.origem == ORIGEM_DA_INSTANCIA["turma_recursal"]
        if self.instancias:
            self.origem = None
        return self

    @property
    def origens(self) -> dict[str, Origem]:
        """O nome de cada busca que a pesquisa pede, com o ``cmbOrigem`` dela."""
        if self.origem is not None:
            return {f"origem {self.origem}": self.origem}
        return {instancia: ORIGEM_DA_INSTANCIA[instancia] for instancia in self.instancias}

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
        exigir_alguma_ligada(
            "acórdãos e monocráticas", tipo_acordao=self.tipo_acordao, tipo_monocratica=self.tipo_monocratica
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
    competencia: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
    arq_ged: str | None = None
    segredo_justica: bool | None = None
    # Pela origem do documento no portal; vazia nos Tribunais de Alçada e no Conselho da Magistratura.
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    # Cada decisão traz ``cod_documento``, ``tipo_documento``, ``data_julgamento``, ``data_publicacao``, ``ementa``
    # e ``arq_ged``.
    decisoes: list[dict[str, Any]] | None = None


class InputBaixarAcordaosTJRJ(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJRJScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJRJ(OutputBaixarAcordaosBase, OutputCJSGTJRJ):
    """Colunas de :meth:`TJRJScraper.baixar_acordaos`: as do :class:`OutputCJSGTJRJ`, o PDF e o motivo."""
