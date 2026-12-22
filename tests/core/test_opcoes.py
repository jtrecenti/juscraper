"""Opções de helper em dataclass: o nome desconhecido ou a opção obrigatória ausente vira ``TypeError``."""
import pandas as pd
import pytest

from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.params import OpcoesDoIntervalo, validate_intervalo_datas


def test_opcao_desconhecida_levanta_type_error():
    with pytest.raises(TypeError, match="max_dia"):
        OpcoesDoIntervalo(max_dia=10)  # type: ignore[call-arg]  # nome errado de propósito


def test_opcao_obrigatoria_ausente_levanta_type_error():
    with pytest.raises(TypeError, match="sleep_time"):
        OpcoesDoLaco(tribunal="TJXX", ler_parcial=pd.DataFrame)  # type: ignore[call-arg]  # sem a obrigatória, de propósito


def test_opcoes_sao_imutaveis():
    with pytest.raises(AttributeError):
        OpcoesDoIntervalo().max_dias = 1  # type: ignore[misc]  # frozen


def test_helper_aceita_o_padrao_sem_opcoes():
    validate_intervalo_datas("01/01/2024", "02/01/2024")
