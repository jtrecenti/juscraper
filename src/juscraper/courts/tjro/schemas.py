"""Schemas do ``cjsg`` do TJRO."""
from __future__ import annotations

import unicodedata
from typing import Annotated, ClassVar

from pydantic import Field, field_serializer, field_validator

from ...common.cnj import clean_cnj
from ...common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    NomeOuLista,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
    SemItemVazio,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao

# Preenchido no schema, e não no pedido, para entrar na identidade da ``retomada`` (``test_cjsg_schema.py``).
TIPO_PADRAO = ("EMENTA", "ACÓRDÃO")
#: Os tipos do seletor do JURIS; em 26/12/2026, o índice não tinha documento dos dois últimos.
TIPOS = ("EMENTA", "ACÓRDÃO", "DECISÃO", "SENTENÇA", "VOTO", "RELATÓRIO", "VOTO VENCEDOR")
_OPCOES_DE_TIPO = Opcoes(
    [Opcao(tipo, tipo) for tipo in TIPOS], rotulo="TJRO cjsg", filtro="tipo", onde="entre os tipos do portal"
)


class InputCJSGTJRO(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJROScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    tipo: NomeOuLista = Field(
        default_factory=lambda: list(TIPO_PADRAO),
        description=f"Tipos de documento, {PELO_NOME_DA_OPCAO}: ``EMENTA``, ``ACÓRDÃO``, ``DECISÃO``, "
        "``SENTENÇA`` e ``VOTO``; sem valor, ``[\"EMENTA\", \"ACÓRDÃO\"]``. Os "
        "tipos que não são ``EMENTA`` trazem o documento inteiro, na coluna ``inteiro_teor``; só as "
        "ementas, ``[\"EMENTA\"]``.",
    )
    numero_processo: str | None = Field(default=None, description="Número CNJ, com ou sem a máscara.")
    relator: str | None = Field(
        default=None,
        description=f"Nome inteiro, como na coluna ``relator`` (``ROBERTO GIL DE OLIVEIRA``), {PELO_NOME_DA_OPCAO}.",
    )
    orgao_julgador: int | str | None = Field(
        default=None,
        description="Nome, como na coluna ``orgao_julgador`` (``1ª Turma Recursal - Gabinete 02``), "
        f"{PELO_NOME_DA_OPCAO}, ou ID do órgão julgador, também conferido.",
    )
    orgao_julgador_colegiado: int | str | None = Field(
        default=None,
        description="Nome, como na coluna ``orgao_julgador_colegiado`` (``1ª Câmara Cível``), "
        f"{PELO_NOME_DA_OPCAO}, ou ID do órgão colegiado. O portal não publica a lista dos IDs: o que não existe "
        "devolve zero resultados, sem erro.",
    )
    classe: str | None = Field(
        default=None,
        description=f"Nome inteiro, como na coluna ``classe``, como ``APELAÇÃO CÍVEL``, {PELO_NOME_DA_OPCAO}. A lista "
        "do portal traz as 300 classes de mais documentos: a que está fora dela vai como veio, com aviso se a busca "
        "não trouxer nada.",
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
    def _tipo_padrao(cls, valor: list[str] | None) -> list[str]:
        return list(TIPO_PADRAO) if valor is None else _OPCOES_DE_TIPO.valores(valor)

    @field_validator("instancia")
    @classmethod
    def _instancia_que_existe(cls, valor: list | None) -> list | None:
        # Confere sem converter: o ``"2"`` da pasta de uma ``retomada`` antiga continua sendo a mesma busca.
        if fora := [item for item in valor or [] if str(item) not in {"1", "2"}]:
            raise ValueError(f"instancia é 1 ou 2, e veio {', '.join(map(repr, fora))}.")
        return valor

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
        # espaco sobrando nem acento decomposto (NFD); em branco, sem filtro.
        if valor is None:
            return None
        return " ".join(unicodedata.normalize("NFC", valor).split()) or None

    @field_serializer("classe", "relator")
    def _em_maiusculas(self, valor: str | None) -> str | None:
        # A identidade da ``retomada`` guarda o nome em maiusculas, como sempre. O campo fica como foi digitado:
        # em maiusculas, passaria por grafia exata da lista e esconderia a outra (``JOSE`` e ``JOSÉ``).
        return valor.upper() if valor else valor


class OutputCJSGTJRO(OutputCJSGBase, OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas de :meth:`TJROScraper.cjsg`; ``id_documento`` é a chave do documento no índice."""

    tipo: str | None = None
    inteiro_teor: str | None = None
    classe: str | None = None
    orgao_julgador_colegiado: str | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    assunto: str | None = None
    grau_jurisdicao: str | None = None
    sistema_origem: str | None = None
    id_documento: str | None = None
    id_processo: int | None = None
    id_processo_documento: int | None = None
    id_documento_principal: int | None = None
