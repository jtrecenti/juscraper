"""Schemas do ``cjsg`` e do ``baixar_acordaos`` do TJPB."""
from __future__ import annotations

from datetime import date
from numbers import Integral
from typing import ClassVar, Literal

from pydantic import Field, ValidationInfo, field_validator

from ...common.opcoes import PELO_NOME_DA_OPCAO
from ...common.texto import e_codigo
from ...schemas import (
    AutoChunkMixin,
    CountOnlyMixin,
    DataJulgamentoMixin,
    OutputCJSGBase,
    RetomadaMixin,
    SearchBase,
)
from ...schemas.cjsg import Instancia, TipoDaDecisao
from ...schemas.lote import InputBaixarDoCjsgBase, OutputBaixarAcordaosBase

# Dominios dos filtros de ``cjsg``, usados tambem nas assinaturas de ``TJPBScraper``.
IdOrigem = Literal["8", "2", "8,2"]

BASE_URL = "https://pje-jurisprudencia.tjpb.jus.br"
#: A lista que o portal publica para cada filtro por id: o endereço e o campo com o id.
LISTAS_DE_IDS = {
    "id_classe": (f"{BASE_URL}/api/pje/classes/list", "id_classe_judicial"),
    "id_orgao_julgador": (f"{BASE_URL}/api/pje/orgaosJulgadores/list", "id_orgao_julgador_colegiado"),
    "id_relator": (f"{BASE_URL}/api/pje/relatores/list", "id_relator"),
}


def _onde_esta_o_id(filtro: str) -> str:
    url, campo = LISTAS_DE_IDS[filtro]
    return f"o campo ``{campo}`` de {url}"


class InputCJSGTJPB(SearchBase, DataJulgamentoMixin, AutoChunkMixin, CountOnlyMixin, RetomadaMixin):
    """Filtros de :meth:`TJPBScraper.cjsg`."""

    BACKEND_DATE_FORMAT: ClassVar[str] = "%Y-%m-%d"

    numero_processo: str | None = Field(default=None, description="Número CNJ do processo.")
    id_classe: str | None = Field(
        default=None,
        description=f"Id interno da classe no PJe, {_onde_esta_o_id('id_classe')}. Não é o código do CNJ, "
        "que a lista traz entre parênteses: a Apelação Cível (198) é ``50``. O nome "
        "levanta erro, e o id fora da lista, aviso.",
    )
    id_orgao_julgador: str | None = Field(
        default=None,
        description=f"Nome do órgão julgador, {PELO_NOME_DA_OPCAO}, ou o id interno dele no PJe, "
        f"{_onde_esta_o_id('id_orgao_julgador')}. A lista não traz todos os órgãos: os que faltam (em 26/12/2026, os "
        "de id ``3``, ``4``, ``11`` e ``12``) só vão pelo id. O nome fora dela levanta erro, e o id, aviso.",
    )
    id_relator: str | None = Field(
        default=None,
        description=f"Nome do relator, {PELO_NOME_DA_OPCAO}, ou o id interno dele no PJe, "
        f"{_onde_esta_o_id('id_relator')}. O nome vale com ou sem o gabinete e o título que a lista põe antes dele. O "
        "que tem mais de um id, como ``João Batista Barbosa``, levanta erro com eles. O nome fora da lista também "
        "levanta erro, e o id, aviso.",
    )
    # Valores de ``ids_jurisdicoes`` em ``/api/pje/origens/list``. A lista separada
    # por vírgula é o formato do próprio backend, não uma lista do usuário.
    id_origem: IdOrigem = Field(
        default="8,2",
        description="``8`` turmas recursais, ``2`` Tribunal Pleno e câmaras, ``8,2`` as duas. O índice "
        "quase não marca a origem das turmas (13 decisões com ``8`` em 17/12/2026): para elas, use "
        "``id_orgao_julgador``.",
    )
    decisoes: bool | Literal["todas"] = Field(
        default=False,
        description="``True`` traz só as decisões monocráticas, sem os acórdãos (o seletor ``Decisões Monocráticas`` "
        "do portal); ``\"todas\"``, os dois tipos, uma busca para cada, primeiro a dos acórdãos, e ``paginas`` vale "
        "para cada uma.",
    )

    @field_validator(*LISTAS_DE_IDS, mode="before", json_schema_input_type=int | str | None)
    @classmethod
    def _id_ou_nome(cls, valor: object, info: ValidationInfo) -> object:
        # Com o nome, ou com espaço em volta do id, a API responde HTTP 500 (26/12/2026): o download leva o nome do
        # órgão e do relator ao id (``download.conferir_opcoes``). ``""`` é sem filtro, e fica como veio, para a pasta
        # de ``retomada`` continuar a mesma.
        if not isinstance(valor, bool) and isinstance(valor, Integral):  # ``numpy.int64`` de uma coluna também
            return str(int(valor))
        if not isinstance(valor, str):
            return valor
        valor = valor.strip()
        if info.field_name == "id_classe" and valor and not e_codigo(valor):
            raise ValueError(
                f"o TJPB filtra a classe pelo id interno do PJe, e não pelo nome (recebido {valor!r}); o id é "
                f"{_onde_esta_o_id('id_classe')}"
            )
        return valor


class OutputCJSGTJPB(OutputCJSGBase):
    """Colunas de :meth:`TJPBScraper.cjsg`, tudo o que a busca do portal entrega."""

    data_documento: date | None = None
    instancia: Instancia | None = None
    tipo_decisao: TipoDaDecisao | None = None
    id_documento: str | None = None


class InputBaixarAcordaosTJPB(InputBaixarDoCjsgBase):
    """Filtros de :meth:`TJPBScraper.baixar_acordaos`."""


class OutputBaixarAcordaosTJPB(OutputBaixarAcordaosBase, OutputCJSGTJPB):
    """Colunas de :meth:`TJPBScraper.baixar_acordaos`: as do :class:`OutputCJSGTJPB`, o HTML e o motivo."""
