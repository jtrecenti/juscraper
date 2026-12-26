"""Schemas do ``cjsg`` do TJRS."""
from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import Field, ValidationInfo, field_validator

from ...common.texto import chave_de_comparacao
from ...schemas import (
    BuscarEm,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia

#: Coluna do ``cjsg`` com o código que cada filtro espera.
_COLUNA_DO_CODIGO = {
    "classe": "cod_classe_cnj",
    "assunto": "cod_assunto_cnj",
    "orgao_julgador": "cod_org_julg",
    "relator": "cod_relator",
}


class InputCJSGTJRS(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros de :meth:`TJRSScraper.cjsg`."""

    #: Explícito: o portal valida as datas com ``parseDate("d/m/yy")`` e as
    #: envia sem conversão; em ISO, a busca volta vazia (#496).
    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    buscar_em: NoneUsaOPadrao[BuscarEm] = Field(
        default="ementa",
        description=(
            "``inteiro_teor`` procura no texto completo, que inclui a ementa, mas o portal não acha assim as decisões "
            "do eproc: de 2020 em diante, faltam cada vez mais, e quase todas as de 2024 para cá (ver "
            "[Condutas dos sistemas](condutas-dos-sistemas.md)); ``None`` usa o padrão."
        ),
    )
    #: Códigos do portal, não nomes: o backend monta ``cod_classe_cnj:<valor>``,
    #: ``cod_assunto_cnj``, ``cod_org_julg`` e ``cod_relator``/``cod_redator``.
    #: Com um nome, o Solr recusa a consulta e a busca volta vazia, sem erro.
    classe: int | str | None = Field(
        default=None,
        description=(
            "Código do portal, como na coluna ``cod_classe_cnj``; ``460`` é Recurso Inominado. Um nome levanta erro."
        ),
    )
    assunto: int | str | None = Field(default=None, description="Código do portal, como na coluna ``cod_assunto_cnj``.")
    orgao_julgador: int | str | None = Field(
        default=None, description="Código do portal, como na coluna ``cod_org_julg``."
    )
    relator: int | str | None = Field(
        default=None,
        description="Código do portal, como na coluna ``cod_relator``; casa com o relator ou com o redator do acórdão.",
    )
    tipo_processo: str | None = None
    secao: Literal["civel", "crime"] | None = Field(
        default=None, description="Caixa e acento não importam (``Cível`` vale); sem valor, as duas."
    )

    @field_validator("classe", "assunto", "orgao_julgador", "relator", mode="before")
    @classmethod
    def _exigir_codigo(cls, valor: object, info: ValidationInfo) -> object:
        # ``""`` é sem filtro; código em ``int`` ou string de dígitos vai como texto.
        if isinstance(valor, int) and not isinstance(valor, bool):
            return str(valor)
        if isinstance(valor, str):
            valor = valor.strip()
            if not valor:
                return None
            if not (valor.isascii() and valor.isdigit()):
                coluna = _COLUNA_DO_CODIGO[info.field_name or ""]
                raise ValueError(
                    f"o TJRS filtra {info.field_name} pelo código numérico, não pelo nome "
                    f"(recebido {valor!r}); o código está na coluna {coluna!r} do cjsg"
                )
        return valor

    @field_validator("secao", mode="before", json_schema_input_type=str | None)
    @classmethod
    def _normalizar_secao(cls, valor: object) -> object:
        # Caixa, acento ("cível") e espaços não mudam a seção; ``""`` é sem filtro.
        if not isinstance(valor, str):
            return valor
        if not valor.strip():
            return None
        # Só símbolos sem equivalente ASCII: segue como veio, e o ``Literal`` recusa.
        return chave_de_comparacao(valor) or valor


class OutputCJSGTJRS(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJRSScraper.cjsg`; os ``cod_*`` são os códigos que os filtros recebem."""

    # O número do Themis, o sistema anterior ao eproc (``70068814219``); ``processo`` traz o CNJ do
    # cabeçalho do texto, ou o mesmo número quando o texto não o traz (#12).
    numero_themis: str | None = None
    classe: str | None = None
    assunto: str | None = None
    nome_tribunal: str | None = None
    instancia: Instancia | None = None
    tipo_processo: str | None = None
    url: str | None = None
    inteiro_teor: str | None = None
    documento_text: str | None = None
    documento_tiff: str | None = None
    ementa_text: str | None = None
    mes_ano_publicacao: str | None = None
    origem: str | None = None
    secao: str | None = None
    ano_julgamento: str | int | None = None
    nome_relator: str | None = None
    nome_redator: str | None = None
    ind_segredo_justica: str | bool | None = None
    ementa_referencia: str | None = None
    tipo_documento: str | None = None
    dthr_criacao: str | None = None
