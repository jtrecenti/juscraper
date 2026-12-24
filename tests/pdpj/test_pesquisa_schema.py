"""Regras dos schemas ``InputPesquisaPdpj`` e ``InputContarPdpj`` que valem só para o PDPJ."""
from __future__ import annotations

import numpy as np
import pytest
from pydantic import ValidationError

from juscraper.aggregators.pdpj.schemas import InputContarPdpj, InputPesquisaPdpj

SCHEMAS = [InputPesquisaPdpj, InputContarPdpj]


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize("valor", [["", "123"], ["123", " "], ["123", None], ",123", "123,,456"])
def test_id_orgao_julgador_recusa_id_vazio(schema, valor):
    """Antes, ``["", "123"]`` ia à API como ``idOrgaoJulgador=,123``."""
    with pytest.raises(ValidationError, match="id vazio ou só de espaços"):
        schema(id_orgao_julgador=valor)


@pytest.mark.parametrize("schema", SCHEMAS)
@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (123, "123"),
        (np.int64(123), "123"),
        ([123, "456"], "123,456"),
        ("123,456", "123,456"),
        ("", None),
        (" ", None),
        ([], None),
    ],
)
def test_id_orgao_julgador_aceita_ids_e_texto_em_branco_e_sem_filtro(schema, valor, esperado):
    """O campo usa ``IdFiltro``, como os ids do eSAJ: aceita inteiro e lista mista, e vira CSV."""
    assert schema(id_orgao_julgador=valor).id_orgao_julgador == esperado
