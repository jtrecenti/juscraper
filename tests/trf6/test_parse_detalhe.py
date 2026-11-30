"""Campos do detalhe do TRF6 ``cpopg`` (capa, assuntos, movimentações e polos) lidos dos samples reais."""

from __future__ import annotations

import re

import pytest

from juscraper.courts.trf6.parse import parse_detail
from tests._helpers import load_sample_bytes

DESCRICAO_ASSUNTO = "Pessoa com deficiência, Benefício Assistencial (Art. 203,V CF/88), DIREITO ASSISTENCIAL"


def _detalhe(sample: str) -> str:
    """O HTML do sample, decodificado como o portal o serve (latin-1)."""
    return load_sample_bytes("trf6", f"cpopg/{sample}").decode("latin-1")


def _sem(padrao: str, html: str) -> str:
    """``html`` sem o trecho de ``padrao``, que tem de existir uma vez."""
    novo, n = re.subn(padrao, "", html, flags=re.DOTALL)
    assert n == 1, padrao
    return novo


@pytest.mark.parametrize(
    ("sample", "classe"),
    [
        ("detail_normal.html", "Procedimento Comum (Vara Cível)"),
        ("detail_cumprimento_sentenca.html", "Cumprimento de Sentença contra a Fazenda Pública (Vara Cível)"),
    ],
)
def test_capa_do_processo(sample: str, classe: str) -> None:
    record = parse_detail(_detalhe(sample))

    capa = {k: record[k] for k in ("processo", "data_autuacao", "situacao", "relator", "classe", "orgao_julgador")}
    assert capa == {
        "processo": "1005229-55.2023.4.06.3801",
        "data_autuacao": "12/04/2023 15:07:33",
        "situacao": "MOVIMENTO",
        "relator": "RENATO GRIZOTTI JUNIOR",
        "classe": classe,
        "orgao_julgador": "Juízo Titular da 03ª Vara Cível e JEF Adjunto de Juiz de Fora",
    }


def test_capa_sem_orgao_julgador_sai_none() -> None:
    """Sem a linha do órgão julgador, o campo sai ``None`` e os demais da capa continuam lidos."""
    html = _sem(r'<dt id="lblOrgaoJulgador".*?</dd>', _detalhe("detail_normal.html"))

    record = parse_detail(html)

    assert record["orgao_julgador"] is None
    assert record["processo"] == "1005229-55.2023.4.06.3801"
    assert record["relator"] == "RENATO GRIZOTTI JUNIOR"


@pytest.mark.parametrize("sample", ["detail_normal.html", "detail_cumprimento_sentenca.html"])
def test_assuntos_da_tabela_de_assuntos(sample: str) -> None:
    """A tabela ``Código | Descrição | Principal``, e não a de eventos, que tem o mesmo ``summary``."""
    record = parse_detail(_detalhe(sample))

    assert record["assuntos"] == [{"codigo": "140201", "descricao": DESCRICAO_ASSUNTO, "principal": "Sim"}]


def test_movimentacoes_na_ordem_da_pagina() -> None:
    movs = parse_detail(_detalhe("detail_normal.html"))["movimentacoes"]

    assert [m["evento"] for m in movs] == ["99", "98", "97", "96", "95", "94", "93", "92", "91", "90"]
    assert movs[0] == {
        "evento": "99",
        "data_hora": "14/04/2026 01:29:31",
        "descricao": "Decorrido prazo - Refer. ao Evento: 96",
        "usuario": "SECFP",
        "documentos": "Evento não gerou documento(s)",
    }
    # Descrição com ``<br>`` entre as partes: as linhas se juntam com espaço.
    assert movs[3] == {
        "evento": "96",
        "data_hora": "26/03/2026 09:58:02",
        "descricao": (
            "Expedida/certificada a intimação eletrônica - Contrarrazões Refer. ao Evento 95 "
            "(RÉU - INSTITUTO NACIONAL DO SEGURO SOCIAL) Prazo: 5 dias Status:FECHADO "
            "Data inicial da contagem do prazo: 07/04/2026 00:00:00 Data final: 13/04/2026 23:59:59 "
            "Domicílio Judicial Eletrônico: Enviado em 26/03/2026 10:06:12"
        ),
        "usuario": "SECAUTOLOC",
        "documentos": "Evento não gerou documento(s)",
    }
    assert movs[-1] == {
        "evento": "90",
        "data_hora": "23/03/2026 14:52:54",
        "descricao": "Julgado procedente o pedido - tipo A",
        "usuario": "ju299",
        "documentos": "SENT1",
    }


def test_sem_mpf_nem_perito_saem_listas_vazias() -> None:
    """Sem as faixas de MPF e de perito, as colunas saem ``[]``, e não ``None``."""
    html = _detalhe("detail_normal.html")
    html = _sem(r'<tr><th class="infraTh" colspan=2>MPF</th></tr>.*?</tr>', html)
    html = _sem(r'<tr><th class="infraTh" colspan=2>PERITO</th></tr>.*?</tr>', html)

    record = parse_detail(html)

    assert record["mpf"] == []
    assert record["perito"] == []
    assert record["polo_ativo"]


def test_sem_tabela_de_partes_todos_os_polos_vazios() -> None:
    tabela = r'<table class="infraTable " summary="Partes e Representantes">.*?</table>'
    html = _sem(tabela, _detalhe("detail_normal.html"))

    record = parse_detail(html)

    assert [record[k] for k in ("polo_ativo", "polo_passivo", "mpf", "perito")] == [[], [], [], []]
    assert record["processo"] == "1005229-55.2023.4.06.3801"


def test_sem_faixa_dupla_vale_o_rotulo_reu() -> None:
    """Sem a faixa de dois rótulos, a faixa ``RÉU`` dá o polo passivo."""
    html = _detalhe("detail_normal.html").replace(
        '<th class="infraTh" width="50%">AUTOR</th><th class="infraTh" width="50%">RÉU</th>',
        '<th class="infraTh" colspan="2">RÉU</th>',
    )

    record = parse_detail(html)

    assert record["polo_ativo"] == []
    assert [p["descricao"].split(" (")[0] for p in record["polo_passivo"]] == ["- SANDRA MARCIA TOSTES"]
