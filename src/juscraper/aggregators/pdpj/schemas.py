"""Schemas do PDPJ. O módulo :mod:`.download` traduz os filtros para os nomes da API."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field, ValidationInfo, field_validator, model_validator

from juscraper.common.sob_demanda import pd

from ...common.opcoes import PELO_NOME_DA_OPCAO, SEM_CONFERENCIA, Opcao, Opcoes
from ...schemas import (
    EntradaEstrita,
    IdCnjDoLote,
    IdFiltro,
    PaginasMixin,
    RetomadaMixin,
    SaidaAberta,
    TabelaDeEntrada,
    TamanhoPagina,
)
from .._pdpj_sso.schemas import InputAuthGovbrBase


class InputAuthPdpj(EntradaEstrita):
    """Filtros de :meth:`PdpjScraper.auth`."""

    token: str


class InputAuthGovbrPdpj(InputAuthGovbrBase):
    """Filtros de :meth:`PdpjScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCnjPdpj(RetomadaMixin):
    """Filtros de :meth:`PdpjScraper.existe`, :meth:`cpopg`, :meth:`documentos`, :meth:`movimentos` e :meth:`partes`."""

    id_cnj: IdCnjDoLote


# Os conjuntos fechados da especificação pública da API (``processo-api/v2/api-docs``, v2.0.2, lida em 26/12/2026):
# o ``enum`` de cada parâmetro ou, em ``polo_parte``, ``instancia`` e ``campo_ordenacao``, os valores que a descrição
# enumera. ``situacao_atual`` traz os nomes como estão lá ("Supenso/Sobrestado por SIRDR").
POLOS: tuple[str, ...] = (
    "ASSISTENTE_DESINTERESSADO_AMICUS_CURAE",
    "ATIVO",
    "FISCAL_LEI",
    "NAO_VINCULADOS",
    "OUTROS_PARTICIPANTES",
    "PASSIVO",
    "TERCEIRO",
    "TESTEMUNHA_JUIZO",
    "VITIMA",
)
INSTANCIAS: tuple[str, ...] = (
    "PRIMEIRO_GRAU",
    "SEGUNDO_GRAU",
    "TERCEIRO_GRAU",
    "QUARTO_GRAU",
)
SEGMENTOS: tuple[str, ...] = (
    "JUSTICA_MILITAR_UNIAO",
    "JUSTICA_MILITAR_ESTADUAL",
    "JUSTICA_TRABALHO",
    "JUSTICA_ELEITORAL",
    "JUSTICA_FEDERAL",
    "JUSTICA_ESTADUAL",
    "SUPERIOR_TRIBUNAL_JUSTICA",
    "SUPREMO_TRIBUNAL_FEDERAL",
    "CONSELHO_NACIONAL_JUSTICA",
)
FASES: tuple[str, ...] = (
    "CONHECIMENTO",
    "EXECUÇÃO",
    "INVÁLIDO",
    "INVESTIGATÓRIA",
    "NÃO INFORMADO",
    "OUTRO",
    "PRÉ-PROCESSUAL",
)
SITUACOES: tuple[str, ...] = (
    "Arquivado definitivamente",
    "Arquivado provisoriamente",
    "Audiência conciliatória designada",
    "Audiência não conciliatória designada",
    "Baixado definitivamente",
    "Concluso",
    "Distribuição cancelada",
    "Tramitando",
    "Recurso interno iniciado",
    "Remetido",
    "Sessão do juri designada",
    "Suspenso/sobrestado por despacho judicial",
    "Suspenso/sobrestado por decisão judicial",
    "Suspenso/Sobrestado por IRDR",
    "Suspenso/sobrestado por Recurso Repetitivo",
    "Suspenso/sobrestado por Repercussão Geral",
    "Perícia agendada",
    "Perícia designada",
    "Perícia reagendada",
    "Concluso para despacho",
    "Concluso para decisão",
    "Concluso para julgamento",
    "Concluso para admissibilidade recursal",
    "Audiência conciliatória redesignada",
    "Audiência não conciliatória redesignada",
    "Sessão do juri redesignada",
    "Pendente",
    "Suspenso/sobrestado por Ação de Controle Concentrado de Constitucionalidade",
    "Suspenso/sobrestado por Controvérsia",
    "Suspenso/sobrestado por Grupo de Representativos",
    "Suspenso/sobrestado por IAC",
    "Suspenso/sobrestado por Recurso de Revista Repetitiva",
    "Supenso/Sobrestado por SIRDR",
    "Remetido para outra instância",
    "Suspenso/sobrestado por prejudicialidade de RE",
    "Sessão Restaurativa designada",
    "Sessão Restaurativa redesignada",
    "Redistribuído para outro Tribunal",
    "Denúncia/queixa recebida",
    "Distribuído",
    "Execução não criminal iniciada",
    "Recebido pelo Tribunal",
    "Fase processual iniciada",
    "Classe evoluída para ação penal",
    "Liquidação iniciada",
    "Ato infracional iniciado",
    "Classe evoluída para ato infracional",
    "Execução não criminal",
    "Remetido em grau de recurso",
)
OPERACOES: tuple[str, ...] = (
    "Alteração de documentos",
    "Alteração de metadados",
    "Alteração de movimentos",
    "Alteração de partes",
    "Exclusão de processo",
    "Identificação de petição inicial",
    "Inserção de processo",
)
ORDENACOES: tuple[str, ...] = (
    "dataHoraUltimoMovimento",
    "dataHoraAtualizacao",
    "dataHoraPrimeiroAjuizamento",
    "dataHoraUltimoAjuizamento",
)

_CONJUNTOS: dict[str, Opcoes[str]] = {
    filtro: Opcoes(
        [Opcao(valor, valor) for valor in valores], rotulo="PDPJ", filtro=filtro, onde="na especificação da API"
    )
    for filtro, valores in {
        "polo_parte": POLOS,
        "instancia": INSTANCIAS,
        "segmento_justica": SEGMENTOS,
        "fase": FASES,
        "situacao_atual": SITUACOES,
        "tipo_operacao": OPERACOES,
        "campo_ordenacao": ORDENACOES,
    }.items()
}


def _na_grafia_da_api(valor: str | None, info: ValidationInfo) -> str | None:
    """Leva o nome digitado ao valor da especificação; o texto em branco segue como veio."""
    if not valor or not valor.strip() or info.field_name is None:
        return valor
    return _CONJUNTOS[info.field_name].valor(valor)


def _um_de(valores: tuple[str, ...]) -> str:
    """Os valores do filtro, para a descrição do campo."""
    return "Um de " + ", ".join(f"``{valor}``" for valor in valores) + f", {PELO_NOME_DA_OPCAO}."


_DATA_HORA = "Formato ``yyyy-MM-dd'T'HH:mm:ss.SSS``."


class _InputFiltrosPdpj(EntradaEstrita):
    """Filtros comuns a :meth:`PdpjScraper.pesquisa` e :meth:`PdpjScraper.contar`."""

    numero_processo: str | None = None
    numero_processo_sintetico: str | None = None
    id: str | None = Field(default=None, description="Identificador interno do processo no Data Lake.")
    id_fonte_dados_codex: str | None = Field(default=None, description="Campo ``idFonteDadosCodex`` da API.")
    cpf_cnpj_parte: str | None = Field(default=None, description="CPF ou CNPJ da parte, com ou sem formatação.")
    nome_parte: str | None = None
    outro_nome_parte: str | None = None
    polo_parte: str | None = Field(default=None, description=_um_de(POLOS))
    situacao_parte: str | None = Field(
        default=None, description=f"Situação da parte, como ``ATIVO`` ou ``BAIXADO``, {SEM_CONFERENCIA}."
    )
    nome_representante: str | None = None
    oab_representante: str | None = Field(
        default=None, description="OABs separadas por vírgula, como ``GO64656,SP12345``.",
    )
    cpf_representante: str | None = Field(default=None, description="CPF do representante, com ou sem formatação.")
    href: str | None = Field(
        default=None, description="Caminho da pessoa, como ``/pessoas/1fe353ba-98a2-5ba7-889b-324e2e901d09``.",
    )
    id_assunto_judicial: str | None = Field(
        default=None, description="Códigos numéricos de assunto separados por vírgula.",
    )
    id_classe: str | None = Field(default=None, description="Códigos numéricos de classe separados por vírgula.")
    id_orgao_julgador: IdFiltro = Field(
        default=None,
        description="O cliente junta a lista por vírgula. Id vazio é recusado; texto em branco não filtra.",
    )
    instancia: str | None = Field(default=None, description=_um_de(INSTANCIAS))
    segmento_justica: str | None = Field(default=None, description=_um_de(SEGMENTOS))
    tribunal: str | None = Field(
        default=None, description=f"Até cinco siglas separadas por vírgula, {SEM_CONFERENCIA}.",
    )
    numero_historico: str | None = Field(
        default=None, description="Número histórico da tramitação no STF, como ``HC-244185``.",
    )
    data_atualizacao_inicio: str | None = Field(default=None, description=_DATA_HORA)
    data_atualizacao_fim: str | None = Field(default=None, description=_DATA_HORA)
    data_primeiro_ajuizamento_inicio: str | None = Field(default=None, description=_DATA_HORA)
    data_primeiro_ajuizamento_fim: str | None = Field(default=None, description=_DATA_HORA)
    _conferir = field_validator("polo_parte", "instancia", "segmento_justica")(_na_grafia_da_api)

    # ``apenasFiltroIdOuNumeroProcesso`` (boolean) fica de fora: a especificação
    # pública da API (``processo-api/v2/api-docs``, Swagger v1.7.36, conferida
    # em 27/11/2026) o declara em ``GET /api/v1/processos`` e em
    # ``/processos:contar`` sem descrição, e o efeito não foi testado ao vivo.


class InputPesquisaPdpj(PaginasMixin, RetomadaMixin, _InputFiltrosPdpj):
    """Filtros de :meth:`PdpjScraper.pesquisa`, em ``GET /api/v1/processos``, com paginação e ordenação."""

    fase: str | None = Field(default=None, description=_um_de(FASES))
    situacao_atual: str | None = Field(default=None, description=_um_de(SITUACOES))
    tipo_operacao: str | None = Field(default=None, description=_um_de(OPERACOES))
    campo_ordenacao: str | None = Field(
        default=None,
        description=f"A data da ordem decrescente; sem ele, ``dataHoraUltimoMovimento``. {_um_de(ORDENACOES)}",
    )
    itens_por_pagina: TamanhoPagina = Field(
        default=100,
        description="A API ignora o valor enviado em ``maxElementsSize``. Use ``paginas`` para limitar a coleta.",
    )

    _conferir_da_pesquisa = field_validator("fase", "situacao_atual", "tipo_operacao", "campo_ordenacao")(
        _na_grafia_da_api
    )


class InputContarPdpj(_InputFiltrosPdpj):
    """Filtros de :meth:`PdpjScraper.contar`, em ``/processos:contar``, sem paginação nem ordenação."""

    # ``fase``, ``situacao_atual`` e ``tipo_operacao`` ficam de fora: a
    # especificacao publica da API (``processo-api/v2/api-docs``, Swagger
    # v1.7.36, conferida em 27/11/2026) os declara em ``GET /api/v1/processos``
    # e nao em ``/processos:contar``. Aceita-los arriscaria um total sem filtro.


class InputDownloadDocumentsPdpj(RetomadaMixin):
    """Filtros de :meth:`PdpjScraper.download_documents`."""

    base_df: TabelaDeEntrada
    max_docs_per_process: int | None = Field(default=None, ge=0)
    with_text: bool = True
    with_binary: bool = False

    @field_validator("base_df")
    @classmethod
    def _base_df_de_documentos_ou_cpopg(cls, base_df: pd.DataFrame) -> pd.DataFrame:
        """Recusa a tabela que não veio de :meth:`PdpjScraper.documentos` nem de :meth:`PdpjScraper.cpopg`.

        A tabela vazia passa: não há o que baixar.
        """
        if base_df.empty or {"id_documento", "detalhes"} & set(base_df.columns):
            return base_df
        raise ValueError(
            "base_df precisa ter coluna 'id_documento' (de PdpjScraper.documentos) "
            "ou 'detalhes' (de PdpjScraper.cpopg)."
        )

    @model_validator(mode="after")
    def _algum_conteudo(self) -> InputDownloadDocumentsPdpj:
        if not self.with_text and not self.with_binary:
            raise ValueError("Pelo menos um de 'with_text' ou 'with_binary' deve ser True.")
        return self


class OutputCpopgPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.cpopg`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    id: str | None = None
    sigla_tribunal: str | None = None
    segmento_justica: str | None = None
    nivel_sigilo: int | None = None
    data_atualizacao: date | None = None
    data_hora_atualizacao: datetime | None = None
    detalhes: dict | None = None


class OutputExistePdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.existe` com lista de CNJs."""

    processo: str | None  # None na linha entrada_invalida da célula vazia
    existe: bool | None = None


class OutputDocumentosPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.documentos`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    id_documento: str | None = None
    id_codex: int | None = None
    id_origem: str | None = None
    sequencia: int | None = None
    data_juntada: date | None = None
    data_hora_juntada: datetime | None = None
    nome: str | None = None
    nivel_sigilo: str | None = None
    tipo_codigo: int | None = None
    tipo_nome: str | None = None
    arquivo_id: str | None = None
    arquivo_tipo: str | None = None
    arquivo_tamanho: int | None = None
    arquivo_tamanho_texto: int | None = None
    arquivo_paginas: int | None = None


class OutputMovimentosPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.movimentos`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    sequencia: int | None = None
    data: date | None = None
    data_hora: datetime | None = None
    id_codex: int | None = None
    id_origem: str | None = None
    descricao: str | None = None
    tipo_id: int | None = None
    tipo_nome: str | None = None
    tipo_hierarquia: str | None = None
    classe_codigo: int | None = None
    classe_descricao: str | None = None


class OutputPartesPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.partes`."""

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    polo: str | None = None
    tipo_parte: str | None = None
    situacao: str | None = None
    nome: str | None = None
    tipo_pessoa: str | None = None
    documento_numero: str | None = None
    documento_tipo: str | None = None


class OutputPesquisaPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.pesquisa`."""

    processo: str  # o ``numeroProcesso`` da API, no formato CNJ
    id: str | None = None
    sigla_tribunal: str | None = None
    segmento_justica: str | None = None
    data_atualizacao: date | None = None
    data_hora_atualizacao: datetime | None = None
    data_ultimo_movimento: date | None = None
    data_hora_ultimo_movimento: datetime | None = None
    data_primeiro_ajuizamento: date | None = None
    data_hora_primeiro_ajuizamento: datetime | None = None


class OutputDownloadDocumentsPdpj(SaidaAberta):
    """Colunas de :meth:`PdpjScraper.download_documents`."""

    processo: str
    id_documento: str | None = None
