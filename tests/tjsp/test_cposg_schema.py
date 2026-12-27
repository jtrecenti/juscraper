"""Regras de entrada do ``cposg`` e do ``cposg_download`` do TJSP, no schema.

``id_cnj`` vem da base comum com o ``cpopg``, testado com os três schemas em
``test_cpopg_schema.py``.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from juscraper.courts._esaj.schemas import InputCPOSGEsaj


def test_recusa_opcao_que_so_o_cpopg_tem():
    with pytest.raises(ValidationError, match="download_pecas"):
        InputCPOSGEsaj.model_validate({"id_cnj": "1000149-71.2024.8.26.0346", "download_pecas": True})
