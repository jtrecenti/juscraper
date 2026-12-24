"""Schemas do ``cjsg`` do TJRO."""
from __future__ import annotations

import unicodedata
from typing import Annotated, ClassVar

from pydantic import Field, field_validator

from ...common.cnj import clean_cnj
from ...schemas import (
    AutoChunkMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)

# O ``tipo`` sem valor: a ementa e o acórdão inteiro de cada julgamento, cada um numa linha. Preenchido no schema,
# e não só no corpo do pedido, para a identidade da ``retomada`` mudar com ele: a pasta começada com o padrão antigo,
# só ``EMENTA``, recusa a coleta com o novo, em vez de juntar as duas buscas.
TIPO_PADRAO = ("EMENTA", "ACÓRDÃO")


class InputCJSGTJRO(SearchBase, DataJulgamentoMixin, AutoChunkMixin, RetomadaMixin):
    """Filtros de :meth:`TJROScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    tipo: Annotated[list | None, SemItemVazio] = Field(
        default=None,
        validate_default=True,
        description="Tipos de documento, em maiúsculas e com acento: ``EMENTA``, ``ACÓRDÃO``, ``DECISÃO``, "
        "``SENTENÇA`` e ``VOTO``; sem valor, ``[\"EMENTA\", \"ACÓRDÃO\"]``. ``ACORDAO`` ou ``ementa`` devolvem zero "
        "resultados. Os tipos que não são ``EMENTA`` trazem o documento inteiro, na coluna ``inteiro_teor``; só as "
        "ementas, ``[\"EMENTA\"]``.",
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ, com ou sem a máscara.")
    relator: str | None = Field(
        default=None,
        description="Nome inteiro, como na coluna ``relator``, como ``ROBERTO GIL DE OLIVEIRA``; caixa não "
        "importa. O índice guarda os nomes medidos sem acento, como ``JOSE TORRES FERREIRA``.",
    )
    orgao_julgador: int | str | None = Field(default=None, description="ID do órgão julgador.")
    orgao_julgador_colegiado: int | str | None = Field(default=None, description="ID do órgão colegiado.")
    classe: str | None = Field(
        default=None,
        description="Nome inteiro e com acento, como na coluna ``classe``, como ``APELAÇÃO CÍVEL``; caixa não "
        "importa.",
    )
    instancia: Annotated[list | None, SemItemVazio] = Field(
        default=None,
        description="Como ``[2]`` ou ``[1, 2]``. Com o ``tipo`` padrão, só de 2º grau, ``[1]`` devolve zero "
        "resultados sem ``SENTENÇA``.",
    )
    termo_exato: bool = Field(
        default=False, description="Põe ``pesquisa`` entre aspas; termo que já traz aspas vai como veio."
    )

    @field_validator("tipo")
    @classmethod
    def _tipo_padrao(cls, valor: list | None) -> list:
        return list(TIPO_PADRAO) if valor is None else valor

    @field_validator("numero_processo")
    @classmethod
    def _numero_com_digitos(cls, valor: str | None) -> str | None:
        # O download tira a mascara e manda so os digitos; sem nenhum, o campo
        # iria vazio e a busca traria tudo, sem filtro.
        if valor and not clean_cnj(valor):
            raise ValueError(f"numero_processo precisa do numero CNJ, com ou sem a mascara: {valor!r}.")
        return valor

    @field_validator("classe", "relator")
    @classmethod
    def _texto_como_o_indice(cls, valor: str | None) -> str | None:
        # ``classe`` e ``relator`` vao nos campos exatos (``*.raw``), que nao perdoam
        # minuscula, espaco sobrando nem acento decomposto (NFD); em branco, sem filtro.
        if valor is None:
            return None
        return " ".join(unicodedata.normalize("NFC", valor).split()).upper() or None


class OutputCJSGTJRO(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJROScraper.cjsg`; ``id_documento`` é a chave do documento no índice."""

    tipo: str | None = None
    inteiro_teor: str | None = None
    classe: str | None = None
    orgao_julgador_colegiado: str | None = None
    assunto: str | None = None
    grau_jurisdicao: str | None = None
    sistema_origem: str | None = None
    id_documento: str | None = None
    id_processo: int | None = None
    id_processo_documento: int | None = None
    id_documento_principal: int | None = None
