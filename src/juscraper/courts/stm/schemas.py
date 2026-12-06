"""Schemas pydantic do raspador do STM."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from typing import ClassVar, Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, field_validator

from ...schemas import OutputCJSGBase, SearchBase
from ...schemas.mixins import DataJulgamentoMixin, DataPublicacaoMixin, OutputDataPublicacaoMixin, RetomadaMixin
from .modais import TipoModal


class InputCJSGSTM(SearchBase, DataJulgamentoMixin, DataPublicacaoMixin, RetomadaMixin):
    """Filtros aceitos por ``STMScraper.cjsg`` / ``cjsg_download``.

    ``buscar_em`` é o seletor da caixa de busca do portal. Os demais filtros são
    os da coluna "Filtrar por" e casam com o valor exato que o portal exibe,
    em maiúsculas (``"APELAÇÃO"``, ``"CARLOS VUYK DE AQUINO"``).

    O portal filtra datas por intervalo só na pesquisa avançada. Com
    ``data_julgamento_*`` ou ``data_publicacao_*``, a busca vai por ela, que
    procura ``pesquisa`` como expressão exata, sem os operadores da busca
    simples, e aceita ``pesquisa`` vazia.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    buscar_em: Literal["ementa", "inteiro_teor", "numero"] = "ementa"
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None


class OutputCJSGSTM(OutputCJSGBase, OutputDataPublicacaoMixin):
    """Colunas de uma linha do DataFrame de ``STMScraper.cjsg``.

    Reflete ``stm.parse.cjsg_parse_manager``. Só ``processo``, ``classe``,
    ``relator`` e ``data_julgamento`` vêm em todo documento; os demais campos
    ficam vazios quando o portal não os publica.
    """

    id_documento: str | None = None
    classe: str | None = None
    relator: str | None = None
    relator_acordao: str | None = None
    revisor: str | None = None
    assunto: str | None = None
    data_autuacao: date | str | None = None
    url_inteiro_teor: str | None = None
    modais: list[str] | None = None
    """Tipos dos modais que o painel do acórdão oferece, na ordem do portal; ver ``baixar_modais``."""


class AcordaoComModais(BaseModel):
    """Um acórdão da entrada de ``STMScraper.baixar_modais``.

    ``modais`` é a coluna de mesmo nome do ``cjsg``; ``None`` quando a entrada
    não a traz (lista de ids), e então todos os tipos pedidos são baixados.
    """

    id_documento: str
    modais: list[str] | None = None

    model_config = ConfigDict(extra="forbid")


def _modais_da_celula(valor: object) -> list[str] | None:
    """A célula ``modais`` do DataFrame: lista (ou array, da pasta de retomada) vira lista; o resto, ``None``."""
    if isinstance(valor, str) or not isinstance(valor, Iterable):
        return None
    return [str(tipo) for tipo in valor]


def _acordao(item: object) -> object:
    """O item da entrada como :class:`AcordaoComModais`; o que não é texto segue para o pydantic recusar."""
    if isinstance(item, str):
        if not item.strip():
            raise ValueError("id_documento vazio na entrada de baixar_modais.")
        return {"id_documento": item.strip(), "modais": None}
    return item


class InputBaixarModaisSTM(RetomadaMixin):
    """Assinatura pública de ``STMScraper.baixar_modais``.

    ``acordaos`` aceita o DataFrame do ``cjsg`` (colunas ``id_documento`` e,
    se houver, ``modais``), uma lista de ``id_documento`` ou um só, e é
    guardado como lista de :class:`AcordaoComModais`. ``tipos`` ``None`` pede
    os três modais.
    """

    acordaos: list[AcordaoComModais]
    tipos: list[TipoModal] | None = None

    model_config = ConfigDict(extra="forbid")

    @field_validator("acordaos", mode="before")
    @classmethod
    def _normalizar_acordaos(cls, valor: object) -> object:
        if isinstance(valor, pd.DataFrame):
            if valor.shape == (0, 0):
                return []
            if "id_documento" not in valor.columns:
                raise ValueError("O DataFrame de baixar_modais precisa da coluna id_documento (a do cjsg).")
            modais: Iterable[object] = valor["modais"] if "modais" in valor.columns else [None] * len(valor)
            return [
                {**_texto_do_id(id_documento), "modais": _modais_da_celula(celula)}
                for id_documento, celula in zip(valor["id_documento"], modais, strict=True)
            ]
        if isinstance(valor, str):
            return [_acordao(valor)]
        if isinstance(valor, Iterable) and not isinstance(valor, Mapping):
            return [_acordao(item) for item in valor]
        return valor


def _texto_do_id(id_documento: object) -> dict[str, str]:
    """``{"id_documento": ...}`` da célula do DataFrame; a célula vazia levanta ``ValueError``."""
    if not isinstance(id_documento, str) or not id_documento.strip():
        raise ValueError(f"id_documento vazio ou inválido na entrada de baixar_modais: {id_documento!r}.")
    return {"id_documento": id_documento.strip()}


class OutputBaixarModaisSTM(BaseModel):
    """Colunas de ``STMScraper.baixar_modais``, uma linha por acórdão × modal.

    Reflete ``stm.modais.tabela_de_modais``. ``texto`` é o modal sem HTML, um
    item por linha; ``html`` é o fragmento bruto. ``vazio`` é ``True`` no modal
    que o portal serve sem texto, também na segunda tentativa, e ``None`` na
    falha, que tem o motivo em ``motivo_falha``. ``tipo`` é um de
    ``stm.modais.TIPOS_MODAL``.
    """

    id_documento: str
    tipo: str
    texto: str | None = None
    html: str | None = None
    vazio: bool | None = None
    motivo_falha: str | None = None

    model_config = ConfigDict(extra="allow")
