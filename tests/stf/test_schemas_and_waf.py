"""Schema domain checks and WAF token helper for STF."""

import pytest
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ExtraAusenteError
from juscraper.courts.stf._waf import obter_waf_token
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


def test_contar_nao_aceita_tamanho_pagina():
    with pytest.raises(ValidationError):
        InputContarDecisoesSTF.model_validate({"pesquisa": "*", "tamanho_pagina": 10})


def test_resume_sem_checkpoint_dir_e_recusado():
    with pytest.raises(ValidationError, match=r"resume=True exige checkpoint_dir\."):
        InputListarDecisoesSTF(pesquisa="*", resume=True)


def test_resume_com_checkpoint_dir_passa(tmp_path):
    assert InputListarDecisoesSTF(pesquisa="*", resume=True, checkpoint_dir=tmp_path).resume


def test_listar_decisoes_recusa_resume_sem_checkpoint_dir_sem_rede(mocker):
    scraper = jus.scraper("stf")
    pedido = mocker.patch.object(scraper, "_request_with_retry")
    with pytest.raises(ValidationError, match=r"resume=True exige checkpoint_dir\."):
        scraper.listar_decisoes("dano moral", resume=True)
    pedido.assert_not_called()


def test_sem_playwright_orienta_a_instalar_o_extra(extra_ausente):
    extra_ausente("playwright.sync_api")
    with pytest.raises(ExtraAusenteError, match=r"^STF: .*juscraper\[waf\]"):
        obter_waf_token()
