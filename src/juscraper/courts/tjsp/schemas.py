"""Pydantic schemas for TJSP cjsg, cpopg and cposg.

TJSP has a divergent public API from the 5 eSAJ-puros:

- ``cjsg``: uses ``baixar_sg: bool`` instead of ``origem: Literal["T","R"]``;
  drops ``data_publicacao_*``.
- ``cjpg``: schemas comuns com o TJMS, em :mod:`juscraper.courts._esaj.schemas`
  (``InputCJPGEsaj``/``OutputCJPGEsaj``); ``InputCJPGTJSP`` acrescenta o
  limite de ``pesquisa``.
- ``cjsg`` e ``cjpg`` buscam também no eproc (``fonte``): os schemas públicos
  juntam os do eSAJ e os do eproc (:mod:`juscraper.courts.tjsp.eproc.schemas`),
  e o filtro que só o eSAJ entende é recusado quando a busca vai ao eproc.
- ``cpopg`` / ``cposg``: consulta processual com ``method="html"``, o
  unico aceito (o ``"api"`` foi removido). O ``cpopg`` usa os schemas da
  família (:class:`~juscraper.courts._esaj.schemas.InputCPOPGEsaj`), mais
  ``method``. ``id_cnj`` aceita qualquer coleção e não confere os itens: o
  CNJ inválido vira linha ``entrada_invalida``.

``cjsg`` e ``cjpg`` reforcam um limite de 120 caracteres em ``pesquisa``, no
validator de :class:`_PesquisaAte120`, e a recusa sai como ``QueryTooLongError``.
"""
from __future__ import annotations

from typing import Any, ClassVar, Literal, Self

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from ...schemas import OutputCnjConsultaBase
from ...utils.cnj import clean_cnj
from ...utils.params import exigir_algum_criterio
from .._esaj.schemas import (
    ConsultaPorCnjEsaj,
    InputCJPGEsaj,
    InputCJSGEsajBase,
    InputCPOPGDownloadEsaj,
    InputCPOPGEsaj,
    OutputBaixarAcordaosBase,
    OutputBaixarSentencasEsaj,
    OutputCJPGEsaj,
    OutputCJSGEsajBase,
    OutputCPOPGEsaj,
)
from .eproc.schemas import InputCJPGEprocTJSP, InputCJSGEprocTJSP, OutputCJPGEprocTJSP, OutputCJSGEprocTJSP
from .exceptions import QueryTooLongError, validate_pesquisa_length

Fonte = Literal["esaj", "eproc", "ambos"]
"""Onde o ``cjpg`` e o ``cjsg`` do TJSP buscam: no eSAJ (o default), no eproc ou nos dois."""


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


class _FonteDaBusca(BaseModel):
    """``fonte`` da busca e, quando ela vai ao eproc, as recusas antes da rede.

    O filtro que só o eSAJ entende é recusado, e também a busca sem termo, sem
    número e sem data, que traria todas as decisões do eproc desde 2025 (no 1º
    grau, cerca de 200 mil por mês, medido em 17/12/2026). ``fonte`` fica fora
    da identidade da pasta de ``retomada`` (``exclude=True``): a pasta do eSAJ
    gravada antes dele continua a mesma busca.
    """

    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = ()
    NUMERO_NO_EPROC: ClassVar[str]
    """O campo do número do processo, que basta ao eproc como critério."""

    fonte: Fonte = Field(
        default="esaj",
        exclude=True,
        description="Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que "
        'estiver nos dois. Com ``"eproc"`` ou ``"ambos"``, o filtro que só o eSAJ entende (os ids de '
        "``listar_*``; no ``cjsg``, também ``ementa``) levanta ``ValidationError`` antes de qualquer pedido, e "
        "também a busca sem ``pesquisa``, número nem data de julgamento.",
    )

    @model_validator(mode="after")
    def _filtros_da_fonte(self) -> Self:
        if self.fonte == "esaj":
            return self
        usados = [nome for nome in self.FILTROS_SO_DO_ESAJ if getattr(self, nome, None) is not None]
        if usados:
            raise ValueError(
                f"{', '.join(usados)}: filtro(s) que só o eSAJ entende (IDs das árvores do eSAJ), e a busca com "
                f"fonte={self.fonte!r} vai ao eproc. Use fonte='esaj', ou tire o filtro."
            )
        numero = getattr(self, self.NUMERO_NO_EPROC, None)
        exigir_algum_criterio(
            "TJSP eproc",
            "Sem eles, a busca traria todas as decisões do eproc desde 01/01/2025 (no 1º grau, cerca de 200 mil "
            "por mês).",
            pesquisa=getattr(self, "pesquisa", None),
            # O número só com máscara não filtra: sem dígitos, o campo não conta.
            **{self.NUMERO_NO_EPROC: clean_cnj(numero) if numero else None},
            data_julgamento_inicio=getattr(self, "data_julgamento_inicio", None),
            data_julgamento_fim=getattr(self, "data_julgamento_fim", None),
        )
        return self


# pylint: disable-next=too-many-ancestors - filtros por mixins, das duas fontes
class InputCJSGTJSP(InputCJSGEsajBase, InputCJSGEprocTJSP, _PesquisaAte120, _FonteDaBusca):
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
    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = (
        "ementa", "classe", "assunto", "comarca", "orgao_julgador", "relator", "juiz_prolator",
    )
    NUMERO_NO_EPROC: ClassVar[str] = "numero_recurso"

    numero_recurso: str | None = Field(
        default=None,
        description="Número do recurso (a coluna ``processo``), com ou sem máscara. No eproc, vai em "
        "``txtProcesso``, em que o recurso guarda o número do processo de origem.",
    )
    baixar_sg: bool = Field(default=True, description="``True`` busca no segundo grau; ``False``, no colégio recursal.")


class OutputCJSGTJSP(OutputCJSGEsajBase, OutputCJSGEprocTJSP):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cjsg`.

    As do eSAJ (:class:`OutputCJSGEsajBase`, em que as paginas do TJSP trazem
    ``"Classe/Assunto:"`` num rotulo so) e as do eproc
    (:class:`~juscraper.courts.tjsp.eproc.schemas.OutputCJSGEprocTJSP`), mais
    ``fonte``, que diz de qual das duas a linha veio. A coluna que uma fonte
    nao tem fica vazia nas linhas dela.
    """

    fonte: Literal["esaj", "eproc"] = "esaj"


class OutputBaixarAcordaosTJSP(OutputBaixarAcordaosBase, OutputCJSGTJSP):
    """Colunas de :meth:`TJSPScraper.baixar_acordaos` e :meth:`TJSPScraper.baixar_acordaos_por_processo`.

    As do :class:`OutputCJSGTJSP`, mais as da base. O acórdão sai pelo ``cd_acordao`` do
    eSAJ; a linha do eproc, que não o tem, volta com ``motivo_falha``.
    """


# pylint: disable-next=too-many-ancestors - filtros por mixins, das duas fontes
class InputCJPGTJSP(InputCJPGEsaj, InputCJPGEprocTJSP, _PesquisaAte120, _FonteDaBusca):
    """Accepted input for TJSP ``cjpg``: o :class:`InputCJPGEsaj`, com ``pesquisa`` até 120 caracteres e ``fonte``."""

    ENDPOINT_TJSP: ClassVar[str] = "CJPG"
    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = ("classe", "assunto", "vara", "relator")

    NUMERO_NO_EPROC: ClassVar[str] = "id_processo"

    def _exigir_criterio(self) -> None:
        """A recusa do portal do eSAJ sem campo; só no eproc, a de :class:`_FonteDaBusca`."""
        if self.fonte != "eproc":
            super()._exigir_criterio()


class OutputCJPGTJSP(OutputCJPGEsaj, OutputCJPGEprocTJSP):
    """Colunas de uma linha do DataFrame de :meth:`TJSPScraper.cjpg`.

    As do eSAJ (:class:`OutputCJPGEsaj`) e as do eproc
    (:class:`~juscraper.courts.tjsp.eproc.schemas.OutputCJPGEprocTJSP`), mais
    ``fonte``, que diz de qual das duas a linha veio. A coluna que uma fonte
    nao tem fica vazia nas linhas dela.
    """

    fonte: Literal["esaj", "eproc"] = "esaj"


class OutputBaixarSentencasTJSP(OutputBaixarSentencasEsaj, OutputCJPGTJSP):
    """Colunas de :meth:`TJSPScraper.baixar_sentencas`: as do :class:`OutputCJPGTJSP`, mais as da base.

    A sentença sai pelo ``cd_processo`` e pelo ``cd_documento`` do eSAJ; a linha do
    eproc, que não os tem, volta com ``motivo_falha``.
    """


#: Mensagem de ``method="api"``, recusado pelos schemas do ``cpopg``/``cposg`` e por :meth:`TJSPScraper.set_method`.
METHOD_API_REMOVIDO = (
    "method='api' foi removido: a API do TJSP (api.tjsp.jus.br) deixou de devolver "
    "processos, inclusive os que existem. Use method='html', o default."
)


class _MethodHtml(BaseModel):
    """``method`` do ``cpopg``, do ``cposg`` e dos ``_download`` deles no TJSP: só ``"html"``, o default."""

    method: Literal["html"] = "html"

    @field_validator("method", mode="before")
    @classmethod
    def _method_api_removido(cls, valor: object) -> object:
        if valor == "api":
            raise ValueError(METHOD_API_REMOVIDO)
        return valor


class InputCPOPGDownloadTJSP(InputCPOPGDownloadEsaj, _MethodHtml):
    """Accepted input for :meth:`TJSPScraper.cpopg_download`: o :class:`InputCPOPGDownloadEsaj`, mais ``method``."""


class InputCPOPGTJSP(InputCPOPGEsaj, InputCPOPGDownloadTJSP):  # pylint: disable=too-many-ancestors - regras por mixins
    """Accepted input for :meth:`TJSPScraper.cpopg`: o :class:`InputCPOPGEsaj`, mais ``method``."""


class OutputCPOPGTJSP(OutputCPOPGEsaj):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cpopg`, as do :class:`OutputCPOPGEsaj`."""


class InputCPOSGTJSP(ConsultaPorCnjEsaj, _MethodHtml):
    """Accepted input for :meth:`TJSPScraper.cposg` e :meth:`TJSPScraper.cposg_download`.

    ``id_cnj`` e ``method`` como em :class:`InputCPOPGTJSP`.
    """


class OutputCPOSGTJSP(OutputCnjConsultaBase):
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJSPScraper.cposg`.

    Como em :class:`OutputCPOPGTJSP`, retorna uma composicao de 4 frames;
    a coluna pivot ``id_cnj`` e herdada e os demais campos fluem via
    ``extra='allow'``.
    """
