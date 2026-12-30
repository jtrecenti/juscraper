"""A lista de ids entra na pasta de ``retomada`` pela impressão, e não inteira.

O campo de lista de um schema com ``retomada`` (:class:`~juscraper.schemas.mixins.RetomadaMixin`)
leva :class:`~juscraper.utils.pagination.ImpressaoNaIdentidade` (a lista de ids,
que vai a dezenas de milhares: ``id_cnj``, ``id_processo``), ``exclude`` ou
entra em :data:`FILTROS_DE_BUSCA`, com poucos valores que identificam a busca.
Cada endpoint do registro com um campo marcado grava no ``manifest.json`` o
sha256 da lista, e não os ids.
"""
from __future__ import annotations

import contextlib
import json
import warnings
from collections import abc
from collections.abc import Callable, Iterator
from types import UnionType
from typing import Annotated, Any, Union, get_args, get_origin

import pytest
from pydantic import BaseModel, Field
from requests.adapters import HTTPAdapter

import juscraper as jus
from juscraper.common.cnj import clean_cnj
from juscraper.core.exceptions import ColetaParcialError, ExtraAusenteError
from juscraper.schemas.mixins import RetomadaMixin
from juscraper.utils.pagination import ImpressaoNaIdentidade, identidade_da_busca, impressao_dos_itens
from juscraper.utils.pagination.pasta import BANCO
from tests._helpers import jwt_de_teste, meta_da_retomada
from tests._tooling import exigir_sem_sobra
from tests.schemas._registro import SchemaMapeado, schemas_definidos, schemas_mapeados

_FILTRO = "filtro de busca com poucos valores, que identificam a busca"

#: Campos de lista que entram inteiros na busca da pasta, por nome, com o motivo.
FILTROS_DE_BUSCA: dict[str, str] = {
    "paginas": "a seleção de páginas, gravada na forma canônica (``identificar_selecao``)",
    **dict.fromkeys(
        (
            "assunto", "caderno", "classe", "fase_processual", "instancia",
            "movimentos_codigo", "orgao_julgador", "orgaos", "prioridade", "relator", "relatores",
            "tipo", "tipo_decisao", "tipo_documento", "tipos", "tipos_movimentacao", "tribunais",
            "assunto_eproc", "classe_eproc", "orgao_julgador_eproc", "relator_eproc", "vara_eproc",
        ),
        _FILTRO,
    ),
    "abas": "as abas da página do processo (STF), de uma lista fechada de cinco",
}

#: Campos de lista de ids com a impressão feita à mão no raspador, por ``Schema.campo``, com o motivo.
IMPRESSAO_A_MAO: dict[str, str] = {
    "InputBaixarModaisSTM.acordaos": (
        "a impressão é dos pares ``[id_documento, modais]`` (``STMScraper.baixar_modais_download``), "
        "e não dos acórdãos validados"
    ),
}


# Os tipos de coleção que um campo de ids pode ter: lista, tupla, conjunto ou as ABCs de ``collections.abc``.
_COLECOES = (list, tuple, set, frozenset, abc.Sequence, abc.Iterable, abc.Collection, abc.Set)


def _tem_lista(anotacao: object) -> bool:
    if anotacao in _COLECOES or get_origin(anotacao) in _COLECOES:
        return True
    return get_origin(anotacao) in (Union, UnionType) and any(_tem_lista(arg) for arg in get_args(anotacao))


def _campos_de_lista(schemas: list[type]) -> list[tuple[type, str]]:
    """``(schema, campo)`` de cada campo de lista sem a marca nem ``exclude``, num schema com retomada."""
    return [
        (schema, nome)
        for schema in schemas
        if issubclass(schema, RetomadaMixin)
        for nome, campo in schema.model_fields.items()
        if _tem_lista(campo.annotation) and not campo.exclude and not ImpressaoNaIdentidade.no_campo(campo)
    ]


def _campos_de_lista_sem_marca(schemas: list[type]) -> list[str]:
    return sorted(
        f"{schema.__module__}.{schema.__name__}.{nome}"
        for schema, nome in _campos_de_lista(schemas)
        if nome not in FILTROS_DE_BUSCA and f"{schema.__name__}.{nome}" not in IMPRESSAO_A_MAO
    )


def test_campo_de_lista_com_retomada_leva_a_marca_da_impressao():
    """O campo de lista novo num schema com ``retomada`` reprova até levar a marca, ``exclude`` ou um motivo aqui."""
    sem_marca = _campos_de_lista_sem_marca(schemas_definidos())
    assert not sem_marca, (
        "Campo de lista de schema com retomada sem ImpressaoNaIdentidade: a lista inteira iria para o "
        f"manifest.json da pasta. Marque o campo (Annotated[..., ImpressaoNaIdentidade()]), use exclude ou, "
        f"se for filtro de busca, ponha o nome em FILTROS_DE_BUSCA: {sem_marca}"
    )


def test_filtros_de_busca_e_impressoes_a_mao_ainda_valem():
    campos = _campos_de_lista(schemas_definidos())
    exigir_sem_sobra("FILTROS_DE_BUSCA", FILTROS_DE_BUSCA, {nome for _, nome in campos})
    exigir_sem_sobra("IMPRESSAO_A_MAO", IMPRESSAO_A_MAO, {f"{schema.__name__}.{nome}" for schema, nome in campos})


def test_a_guarda_reprova_o_campo_de_ids_sem_a_marca():
    """Prova de mutação: o mesmo campo sem a marca reprova a guarda; com ela, ou fora da retomada, passa."""

    class InputComMarca(RetomadaMixin):
        id_cnj: Annotated[str | list[str], ImpressaoNaIdentidade()]

    class InputSemMarca(RetomadaMixin):
        id_cnj: str | list[str]

    class InputSemRetomada(BaseModel):
        id_cnj: list[str]

    class InputComSequencia(RetomadaMixin):
        id_cnj: str | abc.Sequence[str]
        id_processo: tuple[str, ...]

    assert _campos_de_lista_sem_marca([InputComMarca, InputSemRetomada]) == []
    assert _campos_de_lista_sem_marca([InputSemMarca]) == [f"{__name__}.InputSemMarca.id_cnj"]
    assert _campos_de_lista_sem_marca([InputComSequencia]) == [
        f"{__name__}.InputComSequencia.id_cnj", f"{__name__}.InputComSequencia.id_processo"
    ]


# --- O manifesto de cada endpoint com campo marcado ------------------------------------------------

_IDS = ["1000000-00.2024.8.26.0100", "2000000-00.2024.8.26.0100"]
_AUTENTICAR: dict[str, Callable[[Any], None]] = {
    "jusbr": lambda raspador: raspador.auth(jwt_de_teste()),
    "pdpj": lambda raspador: raspador.auth(jwt_de_teste()),
}


class _SemRede(Exception):
    """O pedido HTTP do teste: fora das falhas por linha, derruba a coleta depois de a pasta abrir."""


def _endpoints_com_ids() -> Iterator[Any]:
    for mapeado in schemas_mapeados():
        schema = mapeado.schema
        if not issubclass(schema, RetomadaMixin):
            continue
        for nome, campo in schema.model_fields.items():
            if ImpressaoNaIdentidade.no_campo(campo):
                yield pytest.param(mapeado, nome, id=f"{mapeado.id}.{nome}")


@pytest.mark.parametrize(("mapeado", "campo"), list(_endpoints_com_ids()))
def test_manifesto_guarda_a_impressao_dos_ids_e_nao_a_lista(
    mapeado: SchemaMapeado, campo: str, tmp_path, monkeypatch, extra_ausente
):
    """Com uma lista de ids e ``retomada``, o ``manifest.json`` tem o sha256 da lista, e nenhum id.

    Nenhum pedido sai: o ``requests`` levanta :class:`_SemRede`, e o ``curl_cffi``
    (TLS de navegador do TRF1 e do TRF3) fica ausente, também com o extra instalado.
    """

    def sem_rede(*_args: Any, **_kwargs: Any) -> None:
        raise _SemRede

    monkeypatch.setattr(HTTPAdapter, "send", sem_rede)
    extra_ausente("curl_cffi.requests")
    monkeypatch.setattr("time.sleep", lambda _s: None)
    raspador = jus.scraper(mapeado.sigla, sleep_time=0)
    _AUTENTICAR.get(mapeado.sigla, lambda _r: None)(raspador)

    with warnings.catch_warnings(), contextlib.suppress(_SemRede, ColetaParcialError, ExtraAusenteError):
        # Sem rede, cada id falha e o lote avisa ("N consulta(s) falharam"); o aviso do lote tem teste em cada raspador.
        warnings.filterwarnings("ignore", r".*consulta\(s\) (de \w+ )?falharam", UserWarning)
        getattr(raspador, mapeado.endpoint)(**{campo: _IDS, "retomada": tmp_path})

    # O ``vinculos`` que consulta os dois graus tem uma pasta por grau, em subpastas da pedida.
    pastas = [banco.parent for banco in tmp_path.rglob(BANCO)]
    assert pastas
    for pasta in pastas:
        identidade = meta_da_retomada(pasta, "identidade")
        texto = json.dumps(identidade)
        assert not [id_ for id_ in [*_IDS, *map(clean_cnj, _IDS)] if id_ in texto]
        assert identidade["busca"][campo] == impressao_dos_itens(_IDS)


def test_identidade_da_busca_le_a_marca():
    """O id só entra como a lista de um item, ``None`` fica ``None``, e o campo marcado com ``exclude`` não entra."""
    class InputMarcado(RetomadaMixin):
        id_cnj: Annotated[str | list[str] | None, ImpressaoNaIdentidade()] = None
        fora: Annotated[list[str], ImpressaoNaIdentidade()] = Field(default_factory=list, exclude=True)

    def busca(**kwargs: Any) -> dict[str, Any]:
        busca: dict[str, Any] = identidade_da_busca(InputMarcado(**kwargs), tribunal="T", metodo="m")["busca"]
        return busca

    assert busca(id_cnj="1", fora=["x"]) == {"id_cnj": impressao_dos_itens(["1"]), "paginas": None}
    assert busca(id_cnj=["1"]) == busca(id_cnj="1")
    assert busca()["id_cnj"] is None
