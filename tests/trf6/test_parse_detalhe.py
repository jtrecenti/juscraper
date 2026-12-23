"""Campos do detalhe do TRF6 ``cpopg`` (capa, assuntos e movimentações) lidos dos samples reais."""

from __future__ import annotations

from datetime import date, datetime

import pytest

from juscraper.courts.trf6.parse import parse_detail
from tests.trf6._mock import detalhe, sem

DESCRICAO_ASSUNTO = "Pessoa com deficiência, Benefício Assistencial (Art. 203,V CF/88), DIREITO ASSISTENCIAL"


@pytest.mark.parametrize(
    ("sample", "classe"),
    [
        ("detail_normal.html", "Procedimento Comum (Vara Cível)"),
        ("detail_cumprimento_sentenca.html", "Cumprimento de Sentença contra a Fazenda Pública (Vara Cível)"),
    ],
)
def test_capa_do_processo(sample: str, classe: str) -> None:
    record = parse_detail(detalhe(sample))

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
    html = sem(r'<dt id="lblOrgaoJulgador".*?</dd>', detalhe("detail_normal.html"))

    record = parse_detail(html)

    assert record["orgao_julgador"] is None
    assert record["processo"] == "1005229-55.2023.4.06.3801"
    assert record["relator"] == "RENATO GRIZOTTI JUNIOR"


@pytest.mark.parametrize("sample", ["detail_normal.html", "detail_cumprimento_sentenca.html"])
def test_assuntos_da_tabela_de_assuntos(sample: str) -> None:
    """A tabela ``Código | Descrição | Principal``, e não a de eventos, que tem o mesmo ``summary``."""
    record = parse_detail(detalhe(sample))

    assert record["assuntos"] == [{"codigo": "140201", "descricao": DESCRICAO_ASSUNTO, "principal": "Sim"}]


def test_movimentacoes_na_ordem_da_pagina() -> None:
    movs = parse_detail(detalhe("detail_normal.html"))["movimentacoes"]

    assert [m["evento"] for m in movs] == ["99", "98", "97", "96", "95", "94", "93", "92", "91", "90"]
    assert movs[0] == {
        "evento": "99",
        "data": date(2026, 4, 14),
        "data_hora": datetime.fromisoformat("2026-04-14T01:29:31"),
        "descricao": "Decorrido prazo - Refer. ao Evento: 96",
        "usuario": "SECFP",
        "documentos": "Evento não gerou documento(s)",
    }
    # Descrição com ``<br>`` entre as partes: as linhas se juntam com espaço.
    assert movs[3] == {
        "evento": "96",
        "data": date(2026, 3, 26),
        "data_hora": datetime.fromisoformat("2026-03-26T09:58:02"),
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
        "data": date(2026, 3, 23),
        "data_hora": datetime.fromisoformat("2026-03-23T14:52:54"),
        "descricao": "Julgado procedente o pedido - tipo A",
        "usuario": "ju299",
        "documentos": "SENT1",
    }
