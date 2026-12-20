"""Schemas do PDPJ. O módulo :mod:`.params` traduz os filtros para os nomes da API."""

from __future__ import annotations

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ...schemas import IdCnjDoLote, IdFiltro, PaginasMixin, RetomadaMixin, TamanhoPagina
from .._pdpj_sso.schemas import InputAuthGovbrBase


class InputAuthPdpj(BaseModel):
    """Input aceito por :meth:`PdpjScraper.auth`.

    Recebe o JWT obtido fora da biblioteca (devtools do PDPJ logado, ou
    fluxo OAuth proprio). O client decodifica sem verificar assinatura
    apenas para validar o formato e detectar tokens expirados.
    """

    token: str

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputAuthGovbrPdpj(InputAuthGovbrBase):
    """Input aceito por :meth:`PdpjScraper.auth_govbr`; campos em :class:`InputAuthGovbrBase`."""


class InputCnjPdpj(RetomadaMixin):
    """Input minimo de endpoints que recebem um (ou varios) numero(s) CNJ.

    Usado por :meth:`PdpjScraper.existe`, :meth:`PdpjScraper.cpopg`,
    :meth:`PdpjScraper.documentos`, :meth:`PdpjScraper.movimentos` e
    :meth:`PdpjScraper.partes`. ``id_cnj`` é um número CNJ ou uma coleção
    deles (:data:`~juscraper.schemas.IdCnjDoLote`): o número solto inválido
    levanta ``ValidationError``, e o item inválido da coleção vira a linha
    ``entrada_invalida``, sem pedido. ``retomada`` só vale com a coleção.
    """

    id_cnj: IdCnjDoLote

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


_DATA_HORA = "Formato ``yyyy-MM-dd'T'HH:mm:ss.SSS``."


class _InputFiltrosPdpj(BaseModel):
    """Filtros de processo aceitos tanto na busca quanto na contagem."""

    numero_processo: str | None = None
    numero_processo_sintetico: str | None = None
    id: str | None = Field(default=None, description="Identificador interno do processo no Data Lake.")
    id_fonte_dados_codex: str | None = Field(default=None, description="Campo ``idFonteDadosCodex`` da API.")
    cpf_cnpj_parte: str | None = Field(default=None, description="CPF ou CNPJ da parte, com ou sem formatação.")
    nome_parte: str | None = None
    outro_nome_parte: str | None = None
    polo_parte: str | None = Field(default=None, description="``ATIVO`` ou ``PASSIVO``.")
    situacao_parte: str | None = None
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
    instancia: str | None = Field(default=None, description="Por exemplo, ``PRIMEIRO_GRAU`` ou ``SEGUNDO_GRAU``.")
    segmento_justica: str | None = Field(
        default=None, description="Por exemplo, ``JUSTICA_FEDERAL`` ou ``JUSTICA_ESTADUAL``.",
    )
    tribunal: str | None = Field(default=None, description="Até cinco siglas separadas por vírgula.")
    numero_historico: str | None = Field(
        default=None, description="Número histórico da tramitação no STF, como ``HC-244185``.",
    )
    data_atualizacao_inicio: str | None = Field(default=None, description=_DATA_HORA)
    data_atualizacao_fim: str | None = Field(default=None, description=_DATA_HORA)
    data_primeiro_ajuizamento_inicio: str | None = Field(default=None, description=_DATA_HORA)
    data_primeiro_ajuizamento_fim: str | None = Field(default=None, description=_DATA_HORA)
    # ``apenasFiltroIdOuNumeroProcesso`` (boolean) fica de fora: a especificação
    # pública da API (``processo-api/v2/api-docs``, Swagger v1.7.36, conferida
    # em 27/11/2026) o declara em ``GET /api/v1/processos`` e em
    # ``/processos:contar`` sem descrição, e o efeito não foi testado ao vivo.

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )


class InputPesquisaPdpj(PaginasMixin, RetomadaMixin, _InputFiltrosPdpj):
    """Busca profunda em ``GET /api/v1/processos``, com paginação e ordenação."""

    fase: str | None = Field(
        default=None,
        description="``CONHECIMENTO``, ``EXECUÇÃO``, ``INVÁLIDO``, ``INVESTIGATÓRIA``, ``NÃO INFORMADO``, ``OUTRO`` "
        "ou ``PRÉ-PROCESSUAL``.",
    )
    situacao_atual: str | None = Field(
        default=None, description="Use os acentos e maiúsculas da API. Exemplos incluem ``Tramitando``, ``Baixado "
        "definitivamente``, ``Arquivado provisoriamente`` e ``Suspenso/sobrestado por Recurso "
        "Repetitivo``. Consulte a lista completa na especificação.",
    )
    tipo_operacao: str | None = Field(
        default=None,
        description="``Inserção de processo``, ``Alteração de documentos``, ``Alteração de metadados``, ``Alteração "
        "de movimentos``, ``Alteração de partes``, ``Exclusão de processo`` ou ``Identificação de "
        "petição inicial``.",
    )
    campo_ordenacao: str | None = Field(
        default=None,
        description="Ordem decrescente por ``dataHoraUltimoMovimento`` (padrão da API), ``dataHoraAtualizacao``, "
        "``dataHoraPrimeiroAjuizamento`` ou ``dataHoraUltimoAjuizamento``.",
    )
    itens_por_pagina: TamanhoPagina = Field(
        default=100,
        description="Mínimo 1. A API ignora o valor enviado em ``maxElementsSize``. Use ``paginas`` para limitar "
        "a coleta.",
    )


class InputContarPdpj(_InputFiltrosPdpj):
    """Contagem em ``/processos:contar``, sem paginação nem ordenação."""

    # ``fase``, ``situacao_atual`` e ``tipo_operacao`` ficam de fora: a
    # especificacao publica da API (``processo-api/v2/api-docs``, Swagger
    # v1.7.36, conferida em 27/11/2026) os declara em ``GET /api/v1/processos``
    # e nao em ``/processos:contar``. Aceita-los arriscaria um total sem filtro.


class InputDownloadDocumentsPdpj(RetomadaMixin):
    """Input aceito por :meth:`PdpjScraper.download_documents`.

    ``base_df`` aceita somente :class:`pandas.DataFrame`, com a coluna
    ``id_documento`` ou ``detalhes`` (ou vazio). ``with_text`` e
    ``with_binary`` são coeridos para ``bool``, e ao menos um precisa ser
    ``True``. ``max_docs_per_process`` aceita ``None`` ou inteiro não
    negativo; valor negativo levanta ``ValidationError``.

    O significado do limite (o que ocupa vaga, o que o zero faz) e o
    tratamento das falhas de download estão em
    :meth:`PdpjScraper.download_documents`.
    """

    base_df: pd.DataFrame
    max_docs_per_process: int | None = Field(default=None, ge=0)
    with_text: bool = True
    with_binary: bool = False

    model_config = ConfigDict(
        extra="forbid",
        arbitrary_types_allowed=True,
    )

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


class OutputCpopgPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.cpopg`.

    Cada CNJ pode gerar mais de uma linha quando a API retorna lista
    com varias tramitacoes (raro mas suportado). ``detalhes`` guarda a
    resposta completa da tramitacao.
    """

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    id: str | None = None
    sigla_tribunal: str | None = None
    segmento_justica: str | None = None
    nivel_sigilo: int | None = None
    data_atualizacao: str | None = None
    detalhes: dict | None = None

    model_config = ConfigDict(extra="allow")


class OutputExistePdpj(BaseModel):
    """Uma linha do DataFrame de :meth:`PdpjScraper.existe` com lista de CNJs.

    ``existe`` sai ``None`` no processo cuja consulta falhou, com o motivo em
    ``motivo_falha``. Com um CNJ so (``str``), o metodo devolve ``bool``.
    """

    processo: str | None  # None na linha entrada_invalida da célula vazia
    existe: bool | None = None

    model_config = ConfigDict(extra="allow")


class OutputDocumentosPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.documentos`.

    ``_raw`` guarda o item completo da resposta.
    """

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    id_documento: str | None = None
    id_codex: int | None = None
    id_origem: str | None = None
    sequencia: int | None = None
    data_juntada: str | None = None
    nome: str | None = None
    nivel_sigilo: str | None = None
    tipo_codigo: int | None = None
    tipo_nome: str | None = None
    arquivo_id: str | None = None
    arquivo_tipo: str | None = None
    arquivo_tamanho: int | None = None
    arquivo_tamanho_texto: int | None = None
    arquivo_paginas: int | None = None

    model_config = ConfigDict(extra="allow")


class OutputMovimentosPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.movimentos`.

    ``_raw`` guarda o item completo da resposta.
    """

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    sequencia: int | None = None
    data_hora: str | None = None
    id_codex: int | None = None
    id_origem: str | None = None
    descricao: str | None = None
    tipo_id: int | None = None
    tipo_nome: str | None = None
    tipo_hierarquia: str | None = None
    classe_codigo: int | None = None
    classe_descricao: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputPartesPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.partes`.

    ``_raw`` guarda o item completo da resposta.
    """

    processo: str | None  # None na linha entrada_invalida da célula vazia
    numero_processo: str | None = None
    polo: str | None = None
    tipo_parte: str | None = None
    situacao: str | None = None
    nome: str | None = None
    tipo_pessoa: str | None = None
    documento_numero: str | None = None
    documento_tipo: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputPesquisaPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.pesquisa`.

    ``_raw`` guarda o item completo da resposta.
    """

    numero_processo: str | None = None
    id: str | None = None
    sigla_tribunal: str | None = None
    segmento_justica: str | None = None
    data_atualizacao: str | None = None
    data_ultimo_movimento: str | None = None
    data_primeiro_ajuizamento: str | None = None

    model_config = ConfigDict(extra="allow")


class OutputDownloadDocumentsPdpj(BaseModel):
    """Colunas garantidas em :meth:`PdpjScraper.download_documents`.

    Cada linha representa um documento. ``processo`` liga de volta ao
    DataFrame original; ``texto`` e ``binario`` carregam o conteudo
    quando solicitado.
    """

    processo: str
    id_documento: str | None = None

    model_config = ConfigDict(extra="allow")
