"""Schemas do ``cjsg`` do TJRS."""
from __future__ import annotations

from datetime import datetime
from numbers import Integral
from typing import ClassVar, Literal

from pydantic import Field, ValidationInfo, field_validator

from ...common.cnj import clean_cnj, numero_de_processo_valido
from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...common.texto import chave_de_comparacao, e_codigo
from ...schemas import (
    BuscarEm,
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao

#: Os dígitos do número na base: o CNJ (20), o do Themis (11, ``70068814219``) e o das decisões dos anos 1990 (9,
#: ``196134886``).
_DIGITOS_DO_NUMERO = (9, 11, 20)


class InputCJSGTJRS(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin):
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
    # O portal filtra por código (``cod_classe_cnj:<valor>``). O download leva o nome da classe, do órgão e do relator
    # ao código (``download.conferir_opcoes``); a do assunto o portal só dá por classe, com milhares de opções.
    classe: int | str | None = Field(
        default=None,
        description=(
            f"Código do portal, como na coluna ``cod_classe_cnj``, ou nome, {PELO_NOME_DA_OPCAO}. A lista do portal "
            "não traz todas as classes: ``Recurso Inominado``, por exemplo, só vai pelo código, ``460``. O nome que "
            "vale para mais de uma, como ``Apelação``, levanta erro com os códigos. O código não é conferido: com um "
            "que não existe, a busca volta vazia."
        ),
    )
    assunto: int | str | None = Field(
        default=None,
        description="Código do portal, como na coluna ``cod_assunto_cnj``. Um nome levanta erro; com um código que "
        "não existe, a busca volta vazia.",
    )
    orgao_julgador: int | str | None = Field(
        default=None,
        description=f"Código do portal, como na coluna ``cod_org_julg``, ou nome, {PELO_NOME_DA_OPCAO}. O código não é "
        "conferido: com um que não existe, a busca volta vazia.",
    )
    relator: int | str | None = Field(
        default=None,
        description=f"Código do portal, como na coluna ``cod_relator``, ou nome, {PELO_NOME_DA_OPCAO}; casa com o "
        "relator ou com o redator do acórdão. O código não é conferido: com um que não existe, a busca volta vazia.",
    )
    tipo_processo: str | None = Field(
        default=None,
        description=f"Nome, como na coluna ``tipo_processo``, {PELO_NOME_DA_OPCAO}. O que não está na lista do portal "
        "vai como veio, com aviso, porque ela não traz todos.",
    )
    secao: Literal["civel", "crime"] | None = Field(
        default=None, description="Caixa e acento não importam (``Cível`` vale); sem valor, as duas."
    )

    numero_processo: str | None = Field(
        default=None,
        description="Número como o portal o guarda, com ou sem a máscara: o CNJ nas decisões do eproc e, nas do "
        "sistema anterior, o Themis, o antigo, da coluna ``numero_themis`` (``70068814219``). O CNJ de um processo do "
        "Themis dá zero decisões, com aviso. Vale junto com os outros filtros; só por ele, passe ``pesquisa=\"\"``.",
    )

    @field_validator("numero_processo")
    @classmethod
    def _numero_so_com_digitos(cls, valor: str | None) -> str | None:
        # O campo vazio traria a base inteira, e o número incompleto, zero, os dois sem erro.
        if valor is None:
            return None
        if not numero_de_processo_valido(valor, _DIGITOS_DO_NUMERO):
            raise ValueError(
                f"numero_processo inválido: {valor!r}. Passe o número CNJ, com 20 dígitos, ou o antigo, com 11 ou 9, "
                "como 70068814219."
            )
        return clean_cnj(valor)

    @field_validator("classe", "assunto", "orgao_julgador", "relator", mode="before")
    @classmethod
    def _codigo_ou_nome(cls, valor: object, info: ValidationInfo) -> object:
        # ``""`` é sem filtro; código em ``int`` ou string de dígitos vai como texto, e o nome, ao download.
        if not isinstance(valor, bool) and isinstance(valor, Integral):  # ``numpy.int64`` de uma coluna também
            return str(int(valor))
        if isinstance(valor, str):
            valor = valor.strip()
            if not valor:
                return None
            if info.field_name == "assunto" and not e_codigo(valor):
                raise ValueError(
                    "o TJRS filtra assunto pelo código numérico, não pelo nome "
                    f"(recebido {valor!r}); o código está na coluna 'cod_assunto_cnj' do cjsg"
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
    data_hora_julgamento: datetime | None = None
    classe: str | None = None
    assunto: str | None = None
    nome_tribunal: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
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
