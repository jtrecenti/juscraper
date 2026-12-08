"""Testes ao vivo dos modais do STM (precisam de rede).

O WAF do portal recusa pedidos conforme o IP de origem; com o marker
``anti_bot``, esse bloqueio vira ``xfail`` e qualquer outra falha continua
reprovando.
"""
import pytest

import juscraper as jus
from juscraper.courts.stm.modais import TIPOS_MODAL

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


@pytest.fixture(scope="module")
def stm():
    return jus.scraper("stm")


def test_baixar_modais_do_cjsg_ao_vivo(stm):
    """Do cjsg ao texto dos três modais de um acórdão que tem os três botões."""
    acordaos = stm.cjsg("0000088-44.2014.7.07.0007", buscar_em="numero")
    assert acordaos["modais"].tolist() == [list(TIPOS_MODAL)]

    df = stm.baixar_modais(acordaos)

    assert df["tipo"].tolist() == list(TIPOS_MODAL)
    assert df["motivo_falha"].isna().all()
    assert df["texto"].notna().all()
    assert df["texto"].iloc[0].startswith("CPM")


def test_baixar_modais_vazio_e_ausente_ao_vivo(stm):
    """O modal de notas vazio sai ``vazio``, num aviso à parte; o do acórdão sem botão de notas, ``nao_encontrado``.

    Os dois são pedidos de novo na segunda rodada.
    """
    with pytest.warns(UserWarning, match="nao_encontrado"), pytest.warns(UserWarning, match="sem texto a 1 modal"):
        df = stm.baixar_modais(
            ["00a29c68e4e2bb49470a658c15b12c02", "0005e6ecf99453537a4916ce814ccadd"], tipos=["notas"]
        )

    vazio, ausente = df.to_dict("records")
    assert vazio["vazio"] is True
    assert vazio["motivo_falha"] is None
    assert ausente["motivo_falha"] == "nao_encontrado"
