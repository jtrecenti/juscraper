"""Contrato do ``numero_processo`` e do aviso da data de publicação no ``cjsg`` do TJRS."""
import warnings

import pytest
import responses

import juscraper as jus
from tests._helpers import load_sample
from tests.tjrs._cjsg_contract import BASE, _add_page

_EPROC = "5009294-05.2019.8.21.0021"
_THEMIS = "70068814219"
_CNJ_DO_THEMIS = "0091615-08.2016.8.21.7000"


@pytest.mark.parametrize(
    ("numero", "sample"),
    [
        (_EPROC, "acordao_eproc"),
        (f" {_EPROC.replace('-', '').replace('.', '')} ", "acordao_eproc"),
        (_THEMIS, "monocratica_themis"),
    ],
)
@responses.activate
def test_numero_vai_so_com_os_digitos_no_filtro_do_portal(numero, sample):
    digitos = "".join(c for c in numero if c.isdigit())
    _add_page("", 1, f"cjsg/inteiro_teor_completo_{sample}.json", numero_processo=digitos)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjrs").cjsg("", paginas=1, numero_processo=numero)

    assert len(df) == 1
    [linha] = df.to_dict("records")
    assert digitos in ("".join(c for c in linha["processo"] if c.isdigit()), linha["numero_themis"])


@responses.activate
def test_cnj_fora_do_eproc_avisa_do_numero_antigo():
    """O portal guarda a decisão do Themis só com o número antigo, e o CNJ dela dá zero."""
    _add_page("", 1, "cjsg/no_results.json", numero_processo="00916150820168217000")

    with pytest.warns(UserWarning, match="Themis.*número antigo"):
        df = jus.scraper("tjrs").cjsg("", paginas=1, numero_processo=_CNJ_DO_THEMIS)

    assert df.empty


@pytest.mark.parametrize("numero", ["", " ", "5009294-05.2019.8.21", "7006881421", "abc", f"{_EPROC}x"])
def test_numero_incompleto_levanta_antes_do_pedido(numero):
    """O campo vazio traria a base inteira, e o número incompleto, zero, os dois sem erro."""
    with pytest.raises(ValueError, match="numero_processo inválido"):
        jus.scraper("tjrs").cjsg("", paginas=1, numero_processo=numero)


@pytest.mark.parametrize(
    ("datas", "avisa"),
    [
        ({"data_publicacao_inicio": "01/01/2000", "data_publicacao_fim": "31/12/2001"}, True),
        ({"data_publicacao_inicio": "28/02/2005", "data_publicacao_fim": "31/03/2005"}, True),
        ({"data_publicacao_inicio": "01/03/2005", "data_publicacao_fim": "31/03/2005"}, False),
        ({"data_julgamento_inicio": "01/01/2000", "data_julgamento_fim": "31/12/2001"}, False),
        ({}, False),
    ],
)
@responses.activate
def test_data_de_publicacao_antes_de_marco_de_2005_avisa(datas, avisa):
    _add_page("dano", 1, "cjsg/no_results.json", **datas)

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjrs").cjsg("dano", paginas=1, **datas)

    assert ["data de publicação" in str(aviso.message) for aviso in avisos] == [True] * avisa


@responses.activate
def test_data_de_publicacao_so_com_o_fim_avisa():
    """Sem o início, o período alcança as decisões antigas."""
    responses.add(responses.POST, BASE, body=load_sample("tjrs", "cjsg/no_results.json"))

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjrs").cjsg("dano", paginas=1, data_publicacao_fim="31/12/2020")

    assert sum("março de 2005" in str(aviso.message) for aviso in avisos) == 1
