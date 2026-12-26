"""Schemas pydantic do ``cjsg``, do ``cjpg``, do ``cpopg`` e do ``cposg`` do TJSP.

A API pública do TJSP diverge da dos cinco eSAJ-puros:

- ``cjsg``: não tem ``data_publicacao_*``, e o nome antigo de ``segundo_grau`` e
  ``turmas_recursais`` é ``baixar_sg: bool``, em vez de ``origem: Literal["T","R"]``.
- ``cjpg``: schemas comuns com o TJMS, em :mod:`juscraper.courts._esaj.schemas`
  (``InputCJPGEsaj``/``OutputCJPGEsaj``); ``InputCJPGTJSP`` acrescenta o
  limite de ``pesquisa``.
- ``cjsg`` e ``cjpg`` buscam também no eproc (``fonte``): os schemas públicos
  juntam os do eSAJ e os do eproc (:mod:`juscraper.courts.tjsp.eproc.schemas`),
  e o filtro que só uma das fontes entende é recusado quando a busca vai à outra.
- ``cpopg`` / ``cposg``: consulta processual pelas páginas do eSAJ. O
  ``cpopg`` usa os schemas da família
  (:class:`~juscraper.courts._esaj.schemas.InputCPOPGEsaj`); o ``cposg``, os
  filtros ``id_cnj`` e ``retomada`` dela. ``id_cnj`` aceita qualquer coleção e
  não confere os itens: o CNJ inválido vira linha ``entrada_invalida``.

``cjsg`` e ``cjpg`` reforçam um limite de 120 caracteres em ``pesquisa``, no
validador de :class:`_PesquisaAte120`, e a recusa sai como ``QueryTooLongError``.
"""
from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from ...common.cnj import clean_cnj
from ...schemas import SaidaAberta
from ...schemas.cjsg import exigir_algum_criterio
from ...schemas.lote import OutputBaixarAcordaosBase
from ...schemas.types import REGRA_DA_DATA, DataConvertida
from .._esaj.schemas import (
    ConsultaPorCnjEsaj,
    DataDoCjpg,
    InputCJPGEsaj,
    InputCJSGEsajBase,
    OutputBaixarSentencasEsaj,
    OutputCJPGEsaj,
    OutputCJSGEsajBase,
)
from .eproc.schemas import (
    CAMPOS_DOS_FILTROS,
    InputCJPGEprocTJSP,
    InputCJSGEprocTJSP,
    OutputCJPGEprocTJSP,
    OutputCJSGEprocTJSP,
)
from .exceptions import QueryTooLongError, validate_pesquisa_length

Fonte = Literal["esaj", "eproc", "ambos"]
"""Onde o ``cjpg`` e o ``cjsg`` do TJSP buscam: no eSAJ (o default), no eproc ou nos dois."""


class _PesquisaAte120(BaseModel):
    """Filtro ``pesquisa`` de no máximo 120 caracteres, o limite do backend do TJSP."""

    ENDPOINT_TJSP: ClassVar[str]

    # O pydantic embrulha em ``ValidationError`` o ``QueryTooLongError`` que o
    # validador levanta; o ``__init__`` o desembrulha, para que quem monta o
    # modelo (os métodos públicos, o auto-chunk antes de dividir a busca) receba
    # a exceção pública. ``model_validate`` não passa pelo ``__init__`` e devolve
    # o ``ValidationError``, com o ``QueryTooLongError`` em ``ctx["error"]``.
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
    """Filtro ``fonte`` da busca e as recusas, antes da rede, do filtro que uma das fontes não entende."""

    # O filtro que só uma fonte entende é recusado quando a busca vai à outra,
    # que traria as decisões sem ele. No eproc, também a busca sem termo, sem
    # número e sem data, que traria todas as decisões dele desde 2025 (no 1º
    # grau, cerca de 200 mil por mês, medido em 17/12/2026). ``fonte`` fica fora
    # da identidade da pasta de ``retomada`` (``exclude=True``): a pasta do eSAJ
    # gravada antes dele continua a mesma busca.

    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = ()
    FILTROS_SO_DO_EPROC: ClassVar[tuple[str, ...]] = ()
    NUMERO_NO_EPROC: ClassVar[str]
    """O campo do número do processo, que basta ao eproc como critério."""

    fonte: Fonte = Field(
        default="esaj",
        exclude=True,
        description="Onde buscar: no eSAJ, no eproc ou nos dois, um depois do outro, sem tirar a decisão que "
        'estiver nos dois. Com ``"eproc"`` ou ``"ambos"``, o filtro que só o eSAJ entende (os ids de '
        "``listar_*`` e ``ementa``) levanta ``ValidationError`` antes de qualquer pedido, e também a busca sem "
        "``pesquisa``, número nem data de julgamento. Os filtros só do eproc (os ``*_eproc``) pedem "
        '``fonte="eproc"``.',
    )

    def _usados(self, nomes: tuple[str, ...]) -> list[str]:
        return [nome for nome in nomes if getattr(self, nome, None) is not None]

    def _conferir_datas(self) -> None:
        """A recusa da data que a fonte não filtra; no ``cjsg``, as duas filtram a do julgamento."""

    @model_validator(mode="after")
    def _filtros_da_fonte(self) -> Self:
        self._conferir_datas()
        do_eproc = self._usados(self.FILTROS_SO_DO_EPROC)
        if do_eproc and self.fonte != "eproc":
            raise ValueError(
                f"{', '.join(do_eproc)}: filtro(s) que só o eproc entende, e a busca com fonte={self.fonte!r} vai ao "
                "eSAJ. Use fonte='eproc', ou tire o filtro; para as duas fontes, faça uma chamada para cada uma, com "
                "os filtros dela."
            )
        if self.fonte == "esaj":
            return self
        if do_esaj := self._usados(self.FILTROS_SO_DO_ESAJ):
            raise ValueError(
                f"{', '.join(do_esaj)}: filtro(s) que só o eSAJ entende (IDs das árvores do eSAJ), e a busca com "
                f"fonte={self.fonte!r} vai ao eproc. Use fonte='esaj', ou tire o filtro. O eproc filtra "
                "pelo nome, com os filtros *_eproc."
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


# pylint: disable-next=too-many-ancestors  # filtros por mixins, das duas fontes
class InputCJSGTJSP(InputCJSGEsajBase, InputCJSGEprocTJSP, _PesquisaAte120, _FonteDaBusca):
    """Filtros de :meth:`TJSPScraper.cjsg`: os do eSAJ e os do eproc, sem ``data_publicacao_*``."""

    ENDPOINT_TJSP: ClassVar[str] = "CJSG"
    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = (
        "ementa", "classe", "assunto", "comarca", "orgao_julgador", "relator", "juiz_prolator",
    )
    FILTROS_SO_DO_EPROC: ClassVar[tuple[str, ...]] = tuple(CAMPOS_DOS_FILTROS["cjsg"])
    NUMERO_NO_EPROC: ClassVar[str] = "numero_recurso"
    NOME_ANTIGO: ClassVar = ("baixar_sg", {True: "turmas_recursais", False: "segundo_grau"})

    numero_recurso: str | None = Field(
        default=None,
        description="Número do recurso (a coluna ``processo``), com ou sem máscara. No eproc, vai em "
        "``txtProcesso``, em que o recurso guarda o número do processo de origem.",
    )
    baixar_sg: bool | None = Field(
        default=None,
        exclude=True,
        description="Deprecado, sai na 0.9.0: ``True`` é ``turmas_recursais=False``, e ``False``, "
        "``segundo_grau=False``.",
    )


class OutputCJSGTJSP(OutputCJSGEsajBase, OutputCJSGEprocTJSP):
    """Colunas de :meth:`TJSPScraper.cjsg`: as do eSAJ e as do eproc, mais ``fonte``."""

    fonte: Literal["esaj", "eproc"] = "esaj"


class OutputBaixarAcordaosTJSP(OutputBaixarAcordaosBase, OutputCJSGTJSP):
    """Colunas de :meth:`TJSPScraper.baixar_acordaos` e :meth:`TJSPScraper.baixar_acordaos_por_processo`."""


DataDoCjpgTJSP = Annotated[
    DataDoCjpg,
    Field(
        description="Só do eSAJ: a data da disponibilização da sentença (a coluna ``data_disponibilizacao``), que "
        f"pode vir dias depois da data em que ela foi dada. {REGRA_DA_DATA}"
    ),
]
JulgamentoNoEproc = Annotated[
    DataConvertida,
    Field(
        description="Só do eproc: a data do julgamento. Com ``fonte=\"esaj\"``, é o nome antigo de "
        f"``data_disponibilizacao_*`` e sai na 0.9.0. {REGRA_DA_DATA}"
    ),
]


# pylint: disable-next=too-many-ancestors  # filtros por mixins, das duas fontes
class InputCJPGTJSP(InputCJPGEsaj, InputCJPGEprocTJSP, _PesquisaAte120, _FonteDaBusca):
    """Filtros de :meth:`TJSPScraper.cjpg`: os do eSAJ e os do eproc."""

    ENDPOINT_TJSP: ClassVar[str] = "CJPG"
    FILTROS_SO_DO_ESAJ: ClassVar[tuple[str, ...]] = ("classe", "assunto", "vara", "relator")
    FILTROS_SO_DO_EPROC: ClassVar[tuple[str, ...]] = (*CAMPOS_DOS_FILTROS["cjpg"], "tipo_decisao")
    NUMERO_NO_EPROC: ClassVar[str] = "id_processo"

    data_disponibilizacao_inicio: DataDoCjpgTJSP = None
    data_disponibilizacao_fim: DataDoCjpgTJSP = None
    data_julgamento_inicio: JulgamentoNoEproc = None
    data_julgamento_fim: JulgamentoNoEproc = None
    id_processo: str | None = Field(
        default=None,
        description="Número CNJ, com ou sem máscara: as decisões de um processo. No eproc, vai em ``txtProcesso``.",
    )

    def _conferir_datas(self) -> None:
        """Cada fonte filtra a sua data: a do julgamento no eproc, a da disponibilização no eSAJ (#1469)."""
        no_esaj = self._usados(("data_disponibilizacao_inicio", "data_disponibilizacao_fim"))
        no_eproc = self._usados(("data_julgamento_inicio", "data_julgamento_fim"))
        if self.fonte == "eproc" and no_esaj:
            raise ValueError("o eproc não filtra pela disponibilização: com fonte='eproc', use data_julgamento_*.")
        if self.fonte == "esaj" and no_eproc:
            raise ValueError("o eSAJ não filtra pelo julgamento: com fonte='esaj', use data_disponibilizacao_*.")
        if self.fonte == "ambos" and bool(no_esaj) != bool(no_eproc):
            raise ValueError(
                "com fonte='ambos', o período vai às duas fontes, cada uma com a sua data: passe "
                "data_disponibilizacao_* (eSAJ) e data_julgamento_* (eproc)."
            )

    def _exigir_criterio(self) -> None:
        """A recusa do portal do eSAJ sem campo; só no eproc, a de :class:`_FonteDaBusca`."""
        if self.fonte != "eproc":
            super()._exigir_criterio()


class OutputCJPGTJSP(OutputCJPGEsaj, OutputCJPGEprocTJSP):
    """Colunas de :meth:`TJSPScraper.cjpg`: as do eSAJ e as do eproc, mais ``fonte``."""

    fonte: Literal["esaj", "eproc"] = "esaj"


class OutputBaixarSentencasTJSP(OutputBaixarSentencasEsaj, OutputCJPGTJSP):
    """Colunas de :meth:`TJSPScraper.baixar_sentencas`."""


class InputCPOSGTJSP(ConsultaPorCnjEsaj):
    """Filtros de :meth:`TJSPScraper.cposg` e :meth:`TJSPScraper.cposg_download`."""


class OutputCPOSGTJSP(SaidaAberta):
    """Colunas de :meth:`TJSPScraper.cposg`: as que identificam o processo; as demais estão no ``Returns`` dele."""

    id_cnj: str | None = None
    cd_processo: str | None = None
    processo: str | None  # None na linha entrada_invalida da célula vazia
