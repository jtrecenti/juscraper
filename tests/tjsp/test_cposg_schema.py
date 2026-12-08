"""Regras de entrada do ``cposg`` e do ``cposg_download`` do TJSP, no schema.

``id_cnj`` segue as regras do ``cpopg`` (``test_cpopg_schema.py``), que vêm da mesma base.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts.tjsp.schemas import InputCPOSGTJSP

CNJ = "1000149-71.2024.8.26.0346"


def test_id_cnj_vira_lista_sem_conferir_os_itens():
    assert InputCPOSGTJSP.model_validate({"id_cnj": [CNJ, None]}).id_cnj == [CNJ, None]
    assert InputCPOSGTJSP.model_validate({"id_cnj": CNJ}).id_cnj == [CNJ]


def test_method_api_removido():
    with pytest.raises(ValidationError, match="method='api' foi removido"):
        InputCPOSGTJSP.model_validate({"id_cnj": CNJ, "method": "api"})


def test_recusa_filtro_desconhecido():
    with pytest.raises(ValidationError, match="download_pecas"):
        InputCPOSGTJSP.model_validate({"id_cnj": CNJ, "download_pecas": True})
