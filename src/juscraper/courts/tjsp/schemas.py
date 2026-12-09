"""Pydantic schemas for TJSP cjsg, cpopg and cposg.

TJSP has a divergent public API from the 5 eSAJ-puros:

- ``cjsg``: uses ``baixar_sg: bool`` instead of ``origem: Literal["T","R"]``;
  drops ``data_publicacao_*``.
- ``cjpg``: schemas comuns com o TJMS, em :mod:`juscraper.courts._esaj.schemas`
  (``InputCJPGEsaj``/``OutputCJPGEsaj``); ``InputCJPGTJSP`` acrescenta o
  limite de ``pesquisa``, e ``OutputCJPGTJSP`` continua aqui como alias.
- ``cpopg`` / ``cposg``: consulta processual com ``method="html"``, o
  unico aceito (o ``"api"`` foi removido). ``id_cnj`` aceita qualquer coleção
  e não confere os itens: o CNJ inválido vira linha ``entrada_invalida``.

``cjsg`` e ``cjpg`` reforcam um limite de 120 caracteres em ``pesquisa``, no
validator de :class:`_PesquisaAte120`, e a recusa sai como ``QueryTooLongError``.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Annotated, Any, ClassVar, Literal, Self

import pandas as pd
from pydantic import BaseModel, ValidationError, ValidationInfo, field_validator, model_validator

from ...schemas import CnjInputBase, DownloadPecasMixin, OutputCnjConsultaBase, RetomadaMixin
from ...utils.pagination import ImpressaoNaIdentidade
from .._esaj.schemas import (
    InputCJPGEsaj,
    InputCJSGEsajBase,
    OutputBaixarAcordaosBase,
    OutputCJPGEsaj,
    OutputCJSGEsajBase,
)
from .exceptions import QueryTooLongError, validate_pesquisa_length


class _PesquisaAte120(BaseModel):
    """``pesquisa`` de no maximo 120 caracteres, o limite do backend do TJSP.

    O pydantic embrulha em ``ValidationError`` o ``QueryTooLongError`` que o
    validator levanta; o ``__init__`` o desembrulha, para que quem monta o modelo
    (os metodos publicos, o auto-chunk antes de dividir a busca) receba a
    excecao publica. ``model_validate`` nao passa pelo ``__init__`` e devolve o
    ``ValidationError``, com o ``QueryTooLongError`` em ``ctx["error"]``.
    """

    ENDPOINT_TJSP: ClassVar[str]

    def __init__(self, **data: Any) -> None:
        try:
            super().__init__(**data)
        except ValidationError as exc:
            for erro in exc.errors():
                causa = erro.get("ctx", {}).get("error")
                if isinstance(causa, QueryTooLongError):
                    raise causa from exc
            raise

    @field_validator("pesquisa", check_fields=False)
    @classmethod
    def _pesquisa_ate_120(cls, pesquisa: str) -> str:
        validate_pesquisa_length(pesquisa, endpoint=cls.ENDPOINT_TJSP)
        return pesquisa


class InputCJSGTJSP(InputCJSGEsajBase, _PesquisaAte120):  # pylint: disable=too-many-ancestors - filtros por mixins
    """Accepted input for TJSP ``cjsg``. Unknown kwargs raise via ``extra='forbid'``.

    Herda filtro de data de julgamento via :class:`InputCJSGEsajBase`.
    TJSP **nao** suporta ``data_publicacao_*``.

    ``numero_recurso`` vai em ``dados.nuProcOrigem``, como no resto da
    familia eSAJ, e filtra pelo numero do recurso (a coluna ``processo``),
    nao pelo de 1o grau (conferido ao vivo em 27/11/2026).

    ``classe``/``assunto``/``comarca``/``orgao_julgador`` e os demais
    filtros do formulario vem de :class:`InputCJSGEsajBase`.
    """

    ENDPOINT_TJSP: ClassVar[str] = "CJSG"

    baixar_sg: bool = True


class OutputCJSGTJSP(OutputCJSGEsajBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cjsg`.

    Sao as colunas do parser eSAJ compartilhado, herdadas de
    :class:`OutputCJSGEsajBase`. As paginas do TJSP trazem
    ``"Classe/Assunto:"`` num rotulo so, entao nao ha coluna ``classe``.
    """


class OutputBaixarAcordaosTJSP(OutputBaixarAcordaosBase, OutputCJSGTJSP):
    """Colunas de :meth:`TJSPScraper.baixar_acordaos` e :meth:`TJSPScraper.baixar_acordaos_por_processo`.

    As do :class:`OutputCJSGTJSP`, mais as da base.
    """


class InputCJPGTJSP(InputCJPGEsaj, _PesquisaAte120):  # pylint: disable=too-many-ancestors - filtros por mixins
    """Accepted input for TJSP ``cjpg``: o :class:`InputCJPGEsaj`, com ``pesquisa`` de ate 120 caracteres."""

    ENDPOINT_TJSP: ClassVar[str] = "CJPG"


OutputCJPGTJSP = OutputCJPGEsaj


#: Mensagem de ``method="api"``, recusado pelos schemas do ``cpopg``/``cposg`` e por :meth:`TJSPScraper.set_method`.
METHOD_API_REMOVIDO = (
    "method='api' foi removido: a API do TJSP (api.tjsp.jus.br) deixou de devolver "
    "processos, inclusive os que existem. Use method='html', o default."
)


class _ConsultaPorCnjTJSP(CnjInputBase, RetomadaMixin):
    """``id_cnj``, ``method`` e ``retomada`` do ``cpopg``, do ``cposg`` e dos ``_download`` deles.

    ``id_cnj`` é um número CNJ ou qualquer coleção deles (lista, tupla, a coluna
    de um DataFrame), guardada como lista. Os itens não são conferidos aqui: o
    número sem 20 dígitos, ou que não é texto (a célula vazia), vira a linha
    ``entrada_invalida`` do lote, sem pedido, e os demais seguem. A tabela
    inteira, um dicionário ou ``bytes`` (que se percorreriam pelos nomes das
    colunas, pelas chaves ou pelos bytes) e o valor que não é número nem
    coleção levantam ``TypeError``.
    """

    id_cnj: Annotated[list[Any], ImpressaoNaIdentidade()]
    method: Literal["html"] = "html"

    @field_validator("id_cnj", mode="before")
    @classmethod
    def _lista(cls, valor: object) -> list[Any]:
        if isinstance(valor, str):
            return [valor]
        tabela = isinstance(valor, (pd.DataFrame, Mapping))
        if isinstance(valor, Iterable) and not tabela and not isinstance(valor, (bytes, bytearray)):
            return list(valor)
        dica = '; para a tabela, passe a coluna dos números, como df["id_cnj"]' if tabela else ""
        raise TypeError(f"id_cnj deve ser um número CNJ ou uma coleção deles, não {type(valor).__name__}{dica}.")

    @field_validator("method", mode="before")
    @classmethod
    def _method_api_removido(cls, valor: object) -> object:
        if valor == "api":
            raise ValueError(METHOD_API_REMOVIDO)
        return valor


class InputCPOPGDownloadTJSP(_ConsultaPorCnjTJSP):
    """Accepted input for :meth:`TJSPScraper.cpopg_download`.

    ``download_pecas`` exige ``baixar_movimentacoes``: os documentos vêm das
    movimentações. ``diretorio`` não entra aqui: no ``_download`` ele só
    troca a pasta do download.
    """

    baixar_movimentacoes: bool = True
    download_pecas: bool = False

    @model_validator(mode="after")
    def _pecas_vem_das_movimentacoes(self) -> Self:
        if self.download_pecas and not self.baixar_movimentacoes:
            raise ValueError(
                "download_pecas=True exige baixar_movimentacoes=True: os documentos vêm das movimentações."
            )
        return self


class InputCPOPGTJSP(InputCPOPGDownloadTJSP, DownloadPecasMixin):
    """Accepted input for :meth:`TJSPScraper.cpopg`.

    Além das regras de :class:`InputCPOPGDownloadTJSP`, ``download_pecas`` e
    ``diretorio`` andam juntos: o ``cpopg`` apaga ao terminar a pasta em que
    baixou, e os PDFs só ficam no ``diretorio``. O validador sobrescreve o de
    :class:`~juscraper.schemas.DownloadPecasMixin`, que só avisaria do
    ``diretorio`` sem ``download_pecas``.
    """

    @model_validator(mode="after")
    def _diretorio_com_download_pecas(self, info: ValidationInfo) -> Self:  # noqa: ARG002 - assinatura do validador sobrescrito
        if self.download_pecas != (self.diretorio is not None):
            raise ValueError(
                "download_pecas=True exige diretorio, e diretorio so vale com download_pecas=True: "
                "cpopg apaga ao terminar a pasta em que baixou."
            )
        return self


class OutputCPOPGTJSP(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cpopg`.

    ``cpopg`` retorna uma tupla de 4 DataFrames (movimentacoes, partes,
    peticoes diversas, dados basicos) — este schema captura a coluna
    minima compartilhada (``id_cnj``, herdada). Campos especificos de
    cada frame fluem via ``extra='allow'``.
    """


class InputCPOSGTJSP(_ConsultaPorCnjTJSP):
    """Accepted input for :meth:`TJSPScraper.cposg` e :meth:`TJSPScraper.cposg_download`.

    ``id_cnj`` e ``method`` como em :class:`InputCPOPGTJSP`.
    """


class OutputCPOSGTJSP(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cposg`.

    Como em :class:`OutputCPOPGTJSP`, retorna uma composicao de 4 frames;
    a coluna pivot ``id_cnj`` e herdada e os demais campos fluem via
    ``extra='allow'``.
    """
