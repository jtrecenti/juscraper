"""Linhas inteiras de ``listar_sessoes_parse`` e ``pautas_parse`` do STM, com os valores dos samples reais.

As variações que nenhum sample traz (sessão com ata, sessão sem quórum,
página fora do DataTables) saem de uma cópia do registro real com a chave
mudada.
"""
from __future__ import annotations

import copy
import datetime
import json
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.stm.pautas_parse import ConsultaDePauta
from tests._helpers import load_sample

_SESSAO = "721758561837668016358601900343"
_EPROC = "https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php"


def _json(sample: str) -> Any:
    return json.loads(load_sample("stm", sample))


def _sessoes(pagina: dict[str, Any]) -> list[Any]:
    return jus.scraper("stm").listar_sessoes_parse([pagina]).to_dict("records")


def _pautas(*consultas: ConsultaDePauta) -> pd.DataFrame:
    return jus.scraper("stm").pautas_parse(list(consultas))


_PARTICIPANTES = [
    "Min. PÉRICLES AURÉLIO LIMA DE QUEIROZ",
    "Min. LOURIVAL CARVALHO SILVA",
    "Min. CLÁUDIO PORTUGAL DE VIVEIROS",
    "Min. CARLOS AUGUSTO AMARAL OLIVEIRA",
    "Min. JOSÉ BARROSO FILHO",
    "Min. CELSO LUIZ NAZARETH",
    "Min. LEONARDO PUNTEL",
    "Min. ARTUR VIDIGAL DE OLIVEIRA",
    "Min. CARLOS VUYK DE AQUINO",
    "Min. MARCO ANTÔNIO DE FARIAS",
    "Min. MARIA ELIZABETH GUIMARÃES TEIXEIRA ROCHA",
    "Min. ODILSON SAMPAIO BENZI",
    "Min. JOSÉ COÊLHO FERREIRA",
    "Min. LÚCIO MÁRIO DE BARROS GÓES",
]
_URL_PAUTA = (
    f"{_EPROC}?acao=pauta_sessao_julgamento&ano=&numsessao=&sigorgao=PLENARIO&desorgao=Tribunal%20Pleno"
    "&data=01/02/2024&dat_inicio_sessao_virtual=01/02/2024%2013:30:00&dat_prevista=01/02/2024%2013:30:00"
    "&idsessao=721701701302627142916357521426&sinVirtual=N"
)
# A primeira sessão de ``primeiro_trimestre_2024.json``.
_PRIMEIRA_SESSAO = {
    "id_sessao": "721701701302627142916357521426",
    "data_sessao": datetime.date(2024, 2, 1),
    "hora_prevista": pd.Timestamp("2024-02-01 13:30:00"),
    "hora_inicio": pd.Timestamp("2024-02-01 13:30:00"),
    "orgao": "Tribunal Pleno",
    "sigla_orgao": "PLENARIO",
    "tipo": "Ordinária",
    "virtual": False,
    "cod_status": "8",
    "sala": "Plenário - STM",
    "local": "Plenário - STM - Segundo andar - Brasília/DF",
    "presidente": "Min. FRANCISCO JOSELI PARENTE CAMELO",
    "participantes": _PARTICIPANTES,
    "url_pauta": _URL_PAUTA,
    "url_ata": None,
    "id_orgao_julgador": "270001100",
    "outros_campos": {},
}


def test_sessao_sai_com_a_linha_inteira():
    assert _sessoes(_json("sessoes/primeiro_trimestre_2024.json"))[0] == _PRIMEIRA_SESSAO


def test_sessao_com_ata_e_sem_quorum():
    """O link da ata sai absoluto como o da pauta; a sessão sem a lista do quórum sai com a lista vazia."""
    pagina = _json("sessoes/primeiro_trimestre_2024.json")
    registro = pagina["data"][0]
    registro["LinkRelatorioAta"] = registro["LinkRelatorioPauta"].replace("pauta_sessao_julgamento", "ata_sessao")
    del registro["NomesParticipantesQuorum"]

    linha = _sessoes(pagina)[0]

    assert linha == _PRIMEIRA_SESSAO | {
        "participantes": [],
        "url_ata": _URL_PAUTA.replace("pauta_sessao_julgamento", "ata_sessao"),
    }


# O primeiro e o último processo de ``pauta_38_processos.json``.
_PRIMEIRO_DA_PAUTA = {
    "id_sessao": _SESSAO,
    "ordem": 1,
    "processo": "7000521-56.2025.7.00.0000",
    "assunto": "Art. 302, CPM - Ingresso clandestino",
    "sigilo": 0,
    "sigla_orgao": "PLENARIO",
    "cod_status": "8",
    "url_processo": f"{_EPROC}?acao=processo_seleciona_publica&acao_origem=processo_consulta_publica"
    "&acao_retorno=processo_consulta_publica&num_processo=70005215620257000000",
    "url_acompanhar": None,
    "id_item": "721758561837668016358631200957",
    "id_processo_eproc": "721754323600607886554205863197",
    "outros_campos": {},
    "motivo_falha": None,
}


def test_pauta_sai_com_as_linhas_inteiras_e_os_inteiros_como_int64():
    df = _pautas(ConsultaDePauta(_SESSAO, [_json("pautas/pauta_38_processos.json")], None))

    assert len(df) == 38
    assert [str(df["ordem"].dtype), str(df["sigilo"].dtype)] == ["Int64", "Int64"]
    assert df.iloc[0].to_dict() == _PRIMEIRO_DA_PAUTA
    assert df.iloc[-1].to_dict() == _PRIMEIRO_DA_PAUTA | {
        "ordem": 38,
        "processo": "7000009-09.2022.7.12.0012",
        "assunto": "Art. 251, CPM - Estelionato",
        "url_processo": f"{_EPROC}?acao=processo_seleciona_publica&acao_origem=processo_consulta_publica"
        "&acao_retorno=processo_consulta_publica&num_processo=70000090920227120012",
        "id_item": "721759930462640202384178454963",
        "id_processo_eproc": "721750865644792182171569539555",
    }
    assert df["ordem"].tolist() == list(range(1, 39))
    assert set(df["sigilo"]) == {0}


@pytest.mark.parametrize(
    ("ler", "etapa"),
    [
        (lambda pagina: jus.scraper("stm").listar_sessoes_parse([pagina]), "sessões"),
        (lambda pagina: _pautas(ConsultaDePauta(_SESSAO, [pagina], None)), "pauta"),
    ],
    ids=["sessoes", "pauta"],
)
@pytest.mark.parametrize("total", ["38 registros", None], ids=["total-em-texto", "sem-total"])
def test_pagina_fora_do_datatables_levanta_com_a_etapa(ler, etapa, total):
    """``recordsTotal`` que não é número não vira página lida: o erro diz o tribunal e a etapa."""
    pagina = copy.deepcopy(_json("pautas/pauta_38_processos.json"))
    pagina["recordsTotal"] = total

    with pytest.raises(PaginaInesperadaError, match=f"STM {etapa}: a resposta do eproc") as erro:
        ler(pagina)

    assert (erro.value.tribunal, erro.value.etapa) == ("STM", etapa)
    assert repr(str(pagina)[:200]) in str(erro.value)
