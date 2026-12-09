"""``download_pecas`` e ``diretorio`` vêm de :class:`DownloadPecasMixin`, que tem a regra entre os dois.

``diretorio`` sem ``download_pecas=True`` não baixa nada: o schema avisa com
``UserWarning``, que cita o método público passado em ``context`` pelo
``_validar`` de cada família (PJe e ``_trf``). O ``cpopg`` do TJSP sobrescreve
o validador com a regra estrita (``ValidationError``), porque apaga a pasta em
que baixou. Que o client não repete o aviso, confere o contrato de cada
família (um aviso só por chamada, em ``test_cpopg_avisa_diretorio_sem_download_pecas``).
"""
from __future__ import annotations

import warnings

import pytest
from pydantic import BaseModel, ValidationError

from juscraper.schemas import DownloadPecasMixin
from tests.schemas._registro import payload_minimo, schemas_definidos

SCHEMAS_COM_PECAS = [
    schema for schema in schemas_definidos() if {"download_pecas", "diretorio"} <= set(schema.model_fields)
]

#: Schemas que recusam ``diretorio`` sem ``download_pecas``, em vez de só avisar.
ESTRITOS = {"InputCPOPGTJSP"}

SCHEMAS_QUE_AVISAM = [schema for schema in SCHEMAS_COM_PECAS if schema.__qualname__ not in ESTRITOS]

_AVISO = (
    r"diretorio=.* só tem efeito com download_pecas=True, e as peças não foram baixadas\. "
    r"Para baixá-las, passe download_pecas=True\.$"
)


def _ids(schema: type[BaseModel]) -> str:
    return schema.__qualname__


def test_ha_schemas_com_pecas():
    """Sem casos, os testes abaixo passariam vazios; o TJSP é o caso estrito."""
    assert len(SCHEMAS_QUE_AVISAM) >= 6
    assert {schema.__qualname__ for schema in SCHEMAS_COM_PECAS} >= ESTRITOS


@pytest.mark.parametrize("schema", SCHEMAS_COM_PECAS, ids=_ids)
def test_campos_vem_do_mixin(schema):
    assert issubclass(schema, DownloadPecasMixin), f"{schema.__qualname__}: herdar DownloadPecasMixin"


@pytest.mark.parametrize("schema", SCHEMAS_QUE_AVISAM, ids=_ids)
def test_diretorio_sem_download_pecas_avisa_pelo_schema(schema, tmp_path):
    payload = {**payload_minimo(schema), "diretorio": tmp_path}
    with pytest.warns(UserWarning, match=rf"^XScraper\.cpopg: {_AVISO}") as avisos:
        inp = schema.model_validate(payload, context={"metodo": "XScraper.cpopg"})
    assert len(avisos) == 1
    assert avisos[0].filename == __file__
    assert inp.diretorio == tmp_path
    assert not inp.download_pecas


@pytest.mark.parametrize("schema", SCHEMAS_QUE_AVISAM, ids=_ids)
def test_sem_contexto_o_aviso_sai_sem_o_metodo(schema):
    with pytest.warns(UserWarning, match=rf"^{_AVISO}") as avisos:
        schema(**payload_minimo(schema), diretorio="pecas")
    assert avisos[0].filename == __file__


@pytest.mark.parametrize("schema", SCHEMAS_QUE_AVISAM, ids=_ids)
@pytest.mark.parametrize("extra", [{}, {"download_pecas": True}, {"download_pecas": True, "diretorio": "pecas"}])
def test_combinacoes_validas_nao_avisam(schema, extra):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        schema.model_validate({**payload_minimo(schema), **extra}, context={"metodo": "XScraper.cpopg"})


@pytest.mark.parametrize("schema", [s for s in SCHEMAS_COM_PECAS if s.__qualname__ in ESTRITOS], ids=_ids)
def test_estrito_recusa_sem_avisar(schema):
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ValidationError, match="exige diretorio"):
            schema(**payload_minimo(schema), diretorio="pecas")
