"""Pydantic schemas for TJSP cjsg, cpopg and cposg.

TJSP has a divergent public API from the 5 eSAJ-puros:

- ``cjsg``: uses ``baixar_sg: bool`` instead of ``origem: Literal["T","R"]``;
  drops ``data_publicacao_*``.
- ``cjpg``: schemas comuns com o TJMS, em :mod:`juscraper.courts._esaj.schemas`
  (``InputCJPGEsaj``/``OutputCJPGEsaj``); ``InputCJPGTJSP`` acrescenta o
  limite de ``pesquisa``, e ``OutputCJPGTJSP`` continua aqui como alias.
- ``cpopg`` / ``cposg``: consulta processual com ``method="html"``, o
  unico aceito (o ``"api"`` foi removido).

``cjsg`` e ``cjpg`` reforcam um limite de 120 caracteres em ``pesquisa``, no
validator de :class:`_PesquisaAte120`, e a recusa sai como ``QueryTooLongError``.
"""
from __future__ import annotations

from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ValidationError, field_validator

from ...schemas import CnjInputBase, OutputCnjConsultaBase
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


class InputCPOPGTJSP(CnjInputBase):
    """Accepted input for :meth:`TJSPScraper.cpopg`.

    ``method`` aceita so ``'html'`` (eSAJ); o ``'api'`` foi removido. O
    schema documenta a assinatura publica — ele ainda nao esta wired no
    client.
    """

    method: Literal["html"] = "html"
    baixar_movimentacoes: bool = True
    download_pecas: bool = False


class OutputCPOPGTJSP(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cpopg`.

    ``cpopg`` retorna uma tupla de 4 DataFrames (movimentacoes, partes,
    peticoes diversas, dados basicos) — este schema captura a coluna
    minima compartilhada (``id_cnj``, herdada). Campos especificos de
    cada frame fluem via ``extra='allow'``.
    """


class InputCPOSGTJSP(CnjInputBase):
    """Accepted input for :meth:`TJSPScraper.cposg`.

    Como em ``cpopg``, ``method`` aceita so ``'html'``.
    """

    method: Literal["html"] = "html"


class OutputCPOSGTJSP(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cposg`.

    Como em :class:`OutputCPOPGTJSP`, retorna uma composicao de 4 frames;
    a coluna pivot ``id_cnj`` e herdada e os demais campos fluem via
    ``extra='allow'``.
    """
