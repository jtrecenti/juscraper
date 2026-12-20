"""Pydantic schemas for TJRJ scraper endpoints."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator, field_validator, model_validator

from ...schemas import OutputCJSGBase, OutputDataPublicacaoMixin, OutputRelatoriaMixin, RetomadaMixin, SearchBase
from ...utils.params import exigir_algum_criterio, validate_intervalo_datas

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
    """Accepted input for TJRJ ``cjsg`` / ``cjsg_download``.

    Endpoint ASPX (ejuris). O TJRJ so expoe filtro por ano
    (``ano_inicio``/``ano_fim``); ``data_julgamento_*`` e
    ``data_publicacao_*`` nao sao aceitos — o backend ASPX nao expoe esses
    filtros, e este schema rejeita via ``extra="forbid"``.

    ``pesquisa`` vazia, ou so com espacos, levanta ``ValidationError`` antes
    da requisicao: o formulario exige "Pesquisa Livre" ou o numero do
    processo, que a biblioteca nao envia.
    """

    ano_inicio: str | int | None = None
    ano_fim: str | int | None = None
    # Opcoes de ``cmbCompetencia`` e ``cmbOrigem`` no formulario do ejuris. A
    # lista de competencias muda com a origem (``"3"`` Fazendaria so aparece na
    # Turma Recursal; o Conselho da Magistratura so tem ``"0"``, "Selecione...").
    # O download confere a combinacao com o form da origem; ``None`` usa a
    # primeira opcao do form, como o navegador.
    competencia: Annotated[
        Competencia | None,
        BeforeValidator(_int_vira_texto, json_schema_input_type=Competencia | CompetenciaInt | None),
    ] = None
    origem: Annotated[
        Origem, BeforeValidator(_int_vira_texto, json_schema_input_type=Origem | OrigemInt)
    ] = "1"
    tipo_acordao: bool = True
    tipo_monocratica: bool = True
    magistrado_codigo: str | None = None
    orgao_codigo: str | None = None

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
    def _anos_em_ordem(self) -> InputCJSGTJRJ:
        # O JS do portal (``ValidarIntervaloData``) nao deixa submeter intervalo
        # invertido; enviado mesmo assim, o portal devolve 0 documentos.
        inicio, fim = str(self.ano_inicio or ""), str(self.ano_fim or "")
        if inicio.isdigit() and fim.isdigit():
            validate_intervalo_datas(inicio, fim, max_dias=None, formato="%Y", rotulo="ano")
        return self


class OutputCJSGTJRJ(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJRJScraper.cjsg`.

    Reflete ``tjrj.parse.cjsg_parse`` — backend ASPX (ejuris) com datas no
    formato ``/Date(millis)/`` ja convertidas.
    """

    cod_documento: str | int | None = None
    numero_antigo: str | None = None
    classe: str | None = None
    tipo_documento: str | None = None
