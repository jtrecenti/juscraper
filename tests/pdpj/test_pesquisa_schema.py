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


@pytest.mark.parametrize(
    ("filtro", "digitado", "esperado"),
    [
        ("polo_parte", "ativo", "ATIVO"),
        ("instancia", "primeiro_grau", "PRIMEIRO_GRAU"),
        ("segmento_justica", "Justica_Federal", "JUSTICA_FEDERAL"),
        ("fase", "execucao", "EXECUÇÃO"),
        ("situacao_atual", "TRAMITANDO", "Tramitando"),
        ("tipo_operacao", "insercao de processo", "Inserção de processo"),
        ("campo_ordenacao", "datahoraatualizacao", "dataHoraAtualizacao"),
    ],
)
def test_filtro_de_conjunto_fechado_vai_na_grafia_da_api(filtro, digitado, esperado):
    assert getattr(InputPesquisaPdpj.model_validate({filtro: digitado}), filtro) == esperado
    assert getattr(InputPesquisaPdpj.model_validate({filtro: esperado}), filtro) == esperado
    with pytest.raises(ValidationError, match=f"{filtro} 'XPTO' não está na especificação da API"):
        InputPesquisaPdpj.model_validate({filtro: "XPTO"})


def test_contar_confere_os_mesmos_filtros():
    assert InputContarPdpj(polo_parte="passivo").polo_parte == "PASSIVO"
