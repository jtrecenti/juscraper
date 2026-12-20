"""Pydantic schemas for TJRO scraper endpoints."""
from __future__ import annotations

import unicodedata
from typing import Annotated, ClassVar

from pydantic import field_validator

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
from ...utils.cnj import clean_cnj


class InputCJSGTJRO(SearchBase, DataJulgamentoMixin, AutoChunkMixin, RetomadaMixin):
    """Accepted input for TJRO ``cjsg`` / ``cjsg_download``.

    Wired em :meth:`juscraper.courts.tjro.client.TJROScraper.cjsg_download`
    desde o #183 — kwargs desconhecidos viram :class:`TypeError` em ambos
    ``cjsg`` e ``cjsg_download``. ``cjsg`` e wrapper trivial
    (``download → parse``).

    Endpoint Elasticsearch do JURIS (juris-back.tjro.jus.br) com paginacao
    por offset. Os kwargs que sobram caem aqui e sao rejeitados por
    ``extra="forbid"`` herdado de
    :class:`SearchBase`. Filtro de data de julgamento herdado de
    :class:`DataJulgamentoMixin`. Backend espera ``YYYY-MM-DD``.
    """

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    tipo: Annotated[list | None, SemItemVazio] = None
    numero_processo: str | None = None
    relator: str | None = None
    orgao_julgador: int | str | None = None
    orgao_julgador_colegiado: int | str | None = None
    classe: str | None = None
    instancia: Annotated[list | None, SemItemVazio] = None
    termo_exato: bool = False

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
    """Colunas observaveis em uma linha do DataFrame de :meth:`TJROScraper.cjsg`.

    Reflete ``tjro.parse.cjsg_parse_manager`` apos renomeacao canonica
    (``classe_judicial`` -> ``classe``).
    """

    tipo: str | None = None
    classe: str | None = None
    orgao_julgador_colegiado: str | None = None
    assunto: str | None = None
    grau_jurisdicao: str | None = None
    sistema_origem: str | None = None
    id_documento: str | None = None
