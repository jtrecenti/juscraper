"""Schemas da pesquisa de jurisprudência do eproc no TRF2 e no TRF4: o mesmo formulário, com listas próprias."""
from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar, Literal, Self

from pydantic import Field, field_validator, model_validator

from juscraper.common.avisos import avisar
from juscraper.common.exceptions import TermoSoNaEmentaWarning
from juscraper.common.opcoes import PELO_NOME_DA_OPCAO, Opcao, Opcoes
from juscraper.schemas import (
    CountOnlyMixin,
    DataJulgamentoMixin,
    DataPublicacaoMixin,
    NomeOuLista,
    NoneUsaOPadrao,
    OutputCJSGBase,
    OutputDataPublicacaoMixin,
    OutputRelatoriaMixin,
    RetomadaMixin,
    SearchBase,
)
from juscraper.schemas.cjsg import Instancia, InstanciasMixin, TipoDaDecisao
from juscraper.schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

#: ``selOrigem[]`` de cada instância: o tribunal; a Turma Regional de Uniformização e as turmas recursais.
ORIGENS_DA_INSTANCIA: Mapping[Instancia, tuple[str, ...]] = {"segundo_grau": ("1",), "turma_recursal": ("2", "3")}

#: Começo da descrição de ``tipo_documento``, que cada tribunal completa com os nomes dele.
DESCRICAO_DO_TIPO = f"Tipos de documento, {PELO_NOME_DA_OPCAO}"

#: Os tipos que o portal mostra sem ementa (26/12/2026).
_SEM_EMENTA = ("Decisão monocrática", "Despacho/Decisão da Vice-Presidência")

_NA_LISTA = f"{PELO_NOME_DA_OPCAO}, conferido na lista do formulário."
_MESMO_NOME = (
    "O portal repete nomes que só diferem na caixa ou no acento: escrito exatamente como um deles, vai só ele; de "
    "outro jeito, vão todos."
)


class InputEprocTRFBase(
    SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, CountOnlyMixin, RetomadaMixin
):
    """Filtros do formulário que servem a toda busca, do ``cjsg`` e do ``cjpg``."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%d/%m/%Y"

    processo: str | None = Field(default=None, description="Número do processo, com ou sem a máscara.")
    classe: NomeOuLista = Field(default=None, description=f"Classe, ou lista delas, {_NA_LISTA} {_MESMO_NOME}")
    relator: NomeOuLista = Field(
        default=None, description=f"Relator (no primeiro grau, o magistrado), ou lista deles, {_NA_LISTA}"
    )
    orgao_julgador: NomeOuLista = Field(default=None, description=f"Órgão julgador, ou lista deles, {_NA_LISTA}")

    @property
    def filtros_da_busca(self) -> dict[str, str | list[str]]:
        """Os campos do formulário que só esta busca tem."""
        return {}

    @property
    def divide_por_data(self) -> bool:
        """Se a busca grande pode ser dividida por data de julgamento."""
        return True


class InputCJSGEprocTRF(InputEprocTRFBase, InstanciasMixin):  # pylint: disable=too-many-ancestors  # mixins
    """Filtros do ``cjsg``; o tribunal declara ``tipo_documento``, com os nomes de :attr:`TIPOS_DOCUMENTO`."""

    #: Os tipos do formulário e o valor de cada um em ``selTipoDocumento[]``.
    TIPOS_DOCUMENTO: ClassVar[Mapping[str, str]]

    buscar_em: NoneUsaOPadrao[Literal["inteiro_teor", "ementa", "caput"]] = Field(
        default="inteiro_teor",
        description="``inteiro_teor`` inclui a ementa; ``caput`` é só o começo da ementa, com as palavras-chave. "
        "Fora do inteiro teor, faltam os documentos que o portal mostra sem ementa: quase todas as monocráticas e as "
        "decisões da Vice-Presidência e, no TRF4, quase todos os acórdãos das turmas recursais. ``None`` usa o padrão.",
    )
    tipo_documento: NomeOuLista = None
    so_precedentes_relevantes: bool = Field(
        default=False, description="Só os documentos que o tribunal marcou como precedente relevante."
    )
    agrupar_resultados: bool = Field(
        default=False,
        description="Junta os documentos que o portal considera repetidos, e mostra um de cada grupo. No site, a "
        "opção vem marcada, e a contagem do navegador sai menor que a daqui. A busca agrupada não se divide por data.",
    )

    @field_validator("tipo_documento")
    @classmethod
    def _tipos_do_formulario(cls, valor: list[str] | None) -> list[str] | None:
        if valor is None:
            return None
        opcoes = Opcoes(
            [Opcao(tipo, tipo) for tipo in cls.TIPOS_DOCUMENTO],
            rotulo=f"{cls.__name__.removeprefix('InputCJSG')} cjsg",
            filtro="tipo_documento",
            onde="no formulário",
        )
        return opcoes.valores(valor)

    @model_validator(mode="after")
    def _avisa_do_termo_na_ementa(self) -> Self:
        sem_ementa = [tipo for tipo in self.tipo_documento or () if tipo in _SEM_EMENTA]
        if sem_ementa and self.buscar_em != "inteiro_teor" and self.pesquisa.strip():
            avisar(
                f"{type(self).__name__.removeprefix('InputCJSG')}: o termo é procurado na ementa, que "
                f"{', '.join(sem_ementa)} quase nunca têm, e a busca traz poucas ou nenhuma. Para buscar no texto da "
                'decisão, use buscar_em="inteiro_teor".',
                TermoSoNaEmentaWarning,
            )
        return self

    @property
    def filtros_da_busca(self) -> dict[str, str | list[str]]:
        """A origem, o tipo, o lugar do termo e as duas caixas do formulário."""
        campos: dict[str, str | list[str]] = {
            "selOrigem[]": [origem for instancia in self.instancias for origem in ORIGENS_DA_INSTANCIA[instancia]],
            "rdoCampo": "I" if self.buscar_em == "inteiro_teor" else "E",
        }
        if self.tipo_documento:
            campos["selTipoDocumento[]"] = [self.TIPOS_DOCUMENTO[tipo] for tipo in self.tipo_documento]
        caixas = {
            "chkCaput": self.buscar_em == "caput",
            "chkPrecedenteRelevante": self.so_precedentes_relevantes,
            "chkAgruparResultados": self.agrupar_resultados,
        }
        return campos | {caixa: "on" for caixa, marcada in caixas.items() if marcada}

    @property
    def divide_por_data(self) -> bool:
        """Não com ``agrupar_resultados``: o portal agrupa em cada pedido, e o grupo sairia uma vez por período."""
        return not self.agrupar_resultados


class OutputEprocTRF(OutputRelatoriaMixin, OutputDataPublicacaoMixin):
    """Colunas que o ``cjsg`` e o ``cjpg`` têm em comum, além das da base de cada um."""

    uf: str | None = None
    id_jurisprudencia: str | None = None
    tipo_documento: str | None = None
    tipo_decisao: TipoDaDecisao | None = None


class OutputCJSGEprocTRF(OutputEprocTRF, OutputCJSGBase):
    """Colunas do ``cjsg``; as de ``relator_acordao`` em diante só vêm quando algum documento da busca as tem."""

    classe: str | None = None
    decisao: str | None = None
    instancia: Instancia | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    fonte: str | None = None
    outras_fontes: str | None = None
    observacao: str | None = None
    indexacao: str | None = None
    referencia_legislativa: str | None = None
    doutrina: str | None = None
    veja_tambem: str | None = None
    sucessivos: str | None = None


class InputBaixarAcordaosEprocTRF(InputBaixarDoCjsgBase):
    """Filtros de :meth:`EprocTRFMixin.baixar_acordaos`."""


class OutputBaixarAcordaosEprocTRF(OutputBaixarAcordaosBase, OutputCJSGEprocTRF):
    """Colunas de :meth:`EprocTRFMixin.baixar_acordaos`: as do :class:`OutputCJSGEprocTRF`, o HTML e o motivo."""
