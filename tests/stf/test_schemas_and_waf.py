"""Schema domain checks and WAF token helper for STF."""
import json

import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.courts.stf.schemas import CLASSES, InputContarDecisoesSTF, InputListarDecisoesSTF
from tests._helpers import load_sample


def test_tamanho_pagina_acima_de_250_e_rejeitado():
    with pytest.raises(ValidationError):
        InputListarDecisoesSTF(pesquisa="*", tamanho_pagina=251)


def test_base_fora_do_dominio_e_rejeitada():
    with pytest.raises(ValidationError):
        InputContarDecisoesSTF.model_validate({"pesquisa": "*", "base": "informativos"})


def test_defaults():
    inp = InputListarDecisoesSTF(pesquisa="*")
    assert (inp.base, inp.classe, inp.buscar_em, inp.tamanho_pagina) == ("acordaos", None, "ementa", 250)


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
def test_pesquisa_none_ou_ausente_vira_tudo(schema):
    """O schema aceita o ``None`` da assinatura do método e o troca por ``"*"``; o texto vazio passa como está."""
    assert schema(pesquisa=None).pesquisa == schema().pesquisa == "*"
    assert schema(pesquisa="").pesquisa == ""


def test_contar_nao_aceita_tamanho_pagina():
    with pytest.raises(ValidationError):
        InputContarDecisoesSTF.model_validate({"pesquisa": "*", "tamanho_pagina": 10})


@pytest.mark.parametrize("antigo", ["checkpoint_dir", "resume"])
def test_nomes_antigos_nao_sao_campos_do_schema(antigo):
    """Os nomes antigos não são aceitos no schema."""
    with pytest.raises(ValidationError, match=antigo):
        InputListarDecisoesSTF.model_validate({"pesquisa": "*", antigo: True})


def test_sem_playwright_orienta_a_instalar_o_extra(extra_ausente):
    stf = jus.scraper("stf")
    extra_ausente("playwright.sync_api")
    with pytest.raises(ExtraAusenteError, match=r"^STF: .*juscraper\[navegador\].*waf_token="):
        stf._renovar_token()  # noqa: SLF001 - a renovacao do cookie, sem a busca que a dispara


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
@pytest.mark.parametrize("valor", ["", " ", []])
def test_classe_em_branco_e_sem_filtro(schema, valor):
    assert schema(pesquisa="x", classe=valor).classe is None


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("RCL", ["Rcl"]), ("rcl", ["Rcl"]), (["PET", "adi", "Rcl", "RCL"], ["Pet", "ADI", "Rcl"]), ("RE", ["RE", "re"])],
)
def test_classe_em_qualquer_caixa_vira_a_sigla_do_portal(schema, valor, esperado):
    """O portal compara a sigla exata: em 25/12/2026, ``RCL`` dava 0 e ``Rcl``, 3.438 em "pejotização"."""
    assert schema(classe=valor).classe == esperado


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
@pytest.mark.parametrize("valor", ["RCLL", ["ADI", "RCLL"]])
def test_classe_inexistente_e_recusada_com_as_parecidas(schema, valor):
    with pytest.raises(ValidationError, match=r"STF: classe 'RCLL' não está entre as siglas .* parecidos: \['Rcl'"):
        schema(classe=valor)


def test_siglas_do_schema_sao_as_do_portal():
    faceta = json.loads(load_sample("stf", "collection/classes.json"))["result"]["aggregations"]["classes"]
    assert faceta["sum_other_doc_count"] == 0
    assert sorted(opcao.valor for opcao in CLASSES.opcoes) == sorted(balde["key"] for balde in faceta["buckets"])
