"""Schema domain checks and WAF token helper for STF."""

import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.courts.stf.schemas import InputContarDecisoesSTF, InputListarDecisoesSTF


def test_tamanho_pagina_acima_de_250_e_rejeitado():
    with pytest.raises(ValidationError):
        InputListarDecisoesSTF(pesquisa="*", tamanho_pagina=251)


def test_base_fora_do_dominio_e_rejeitada():
    with pytest.raises(ValidationError):
        InputContarDecisoesSTF.model_validate({"pesquisa": "*", "base": "informativos"})


def test_defaults():
    inp = InputListarDecisoesSTF(pesquisa="*")
    assert (inp.base, inp.classe, inp.buscar_em, inp.tamanho_pagina) == ("decisoes", None, "ementa", 250)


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
    with pytest.raises(ExtraAusenteError, match=r"^STF: .*juscraper\[navegador\].*waf_token=") as erro:
        stf._renovar_token()  # noqa: SLF001 - a renovacao do cookie, sem a busca que a dispara
    assert "waf_token=" in str(erro.value)


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
@pytest.mark.parametrize("valor", [[""], ["RE", " "], ["RE", None]])
def test_classe_recusa_item_vazio(schema, valor):
    """Antes, ``classe=["RE", " "]`` ia ao ``terms`` com a sigla em branco."""
    with pytest.raises(ValidationError, match="classe não aceita item vazio"):
        schema(pesquisa="x", classe=valor)


@pytest.mark.parametrize("schema", [InputListarDecisoesSTF, InputContarDecisoesSTF])
@pytest.mark.parametrize("valor", ["", " ", []])
def test_classe_em_branco_e_sem_filtro(schema, valor):
    assert schema(pesquisa="x", classe=valor).classe is None
