"""O ``cpopg`` do TJBA não existe porque o PJe de 1º grau exige Tencent Captcha (#370); o erro diz o motivo."""
import pytest

import juscraper as jus


def test_cpopg_explica_o_captcha_sem_requisicao():
    with pytest.raises(NotImplementedError, match="Tencent Captcha") as erro:
        jus.scraper("tjba").cpopg("0000000-00.0000.8.05.0001")
    assert "#370" in str(erro.value)
