"""Testes ao vivo do ``cposg`` do TRF1 (API JSON da consulta pública de 2º grau).

Marcados ``integration``; rodam com ``pytest -m integration tests/trf1``, com o
extra ``tls``: o 2º grau fica atrás do Cloudflare, que em 02/12/2026
respondeu 403 com desafio ao ``requests`` e 200 ao TLS de navegador. O marker
``anti_bot`` faz um bloqueio (de IP de datacenter, por exemplo) virar xfail, e
não falha de regressão.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from tests._helpers import requer_tls_navegador

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot, requer_tls_navegador]

# Apelação do processo ``_NORMAL_CNJ`` do cpopg, com 34 movimentações (3 páginas de 15) em 02/12/2026.
_APELACAO_CNJ = "10088283520214013502"
# JEF do ``_PAGINADO_CNJ`` do cpopg: o recurso vai à turma recursal, e o 2º grau não o tem.
_SO_NO_1G_CNJ = "10030632720234013304"


def test_cposg_traz_apelacao_com_todas_as_movimentacoes() -> None:
    """Consulta real: turma, relator e movimentações de todas as páginas."""
    with pytest.warns(UserWarning, match=f"{_SO_NO_1G_CNJ}: nao_encontrado"):
        df = jus.scraper("trf1", sleep_time=0.5).cposg([_APELACAO_CNJ, _SO_NO_1G_CNJ])
    assert list(df["id_cnj"]) == [_APELACAO_CNJ, _SO_NO_1G_CNJ]
    assert list(df["motivo_falha"]) == [None, "nao_encontrado"]
    apelacao, ausente = df.iloc[0], df.iloc[1]
    assert apelacao["processo"] == "1008828-35.2021.4.01.3502"
    assert apelacao["classe"].startswith("APELAÇÃO CÍVEL")
    assert apelacao["orgao_julgador_colegiado"].endswith("Turma")
    assert apelacao["orgao_julgador"].startswith("Gab.")
    assert len({(m["data"], m["descricao"]) for m in apelacao["movimentacoes"]}) > 15
    assert apelacao["polo_ativo"]
    assert pd.isna(ausente["processo"])


def test_cposg_download_pecas_grava_pdfs(tmp_path) -> None:
    """``download_pecas=True`` grava o PDF de cada documento do recurso."""
    df = jus.scraper("trf1", sleep_time=0.5).cposg(_APELACAO_CNJ, download_pecas=True, diretorio=str(tmp_path))
    row = df.iloc[0]
    assert row["pecas_falhas"] == []
    assert len(row["pecas"]) == len(row["documentos"]) > 0
    for caminho in row["pecas"]:
        assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_vinculos_traz_a_apelacao_e_o_principal_dos_embargos() -> None:
    """Os dois graus da API: a apelação com o mesmo número e o "processo referência" dos embargos."""
    embargos, execucao = "1014683-55.2022.4.01.3600", "1007839-60.2020.4.01.3600"
    df = jus.scraper("trf1", sleep_time=3).vinculos([_APELACAO_CNJ, embargos])
    vinculos = set(df[["fonte", "sentido", "processo_vinculado"]].itertuples(index=False, name=None))
    assert {("cposg", "derivado", "1008828-35.2021.4.01.3502"), ("cpopg", "principal", execucao)} <= vinculos
