"""Resposta 200 que não é JSON nos portais JSON: nova tentativa e erro com a URL, não ``JSONDecodeError``.

O perfil HTTP desses raspadores exige JSON (``expect_json``), como no TJES,
TJRS e TJMT: o corpo vazio ou HTML (manutenção, proxy, WAF) é retentado e,
persistindo, levanta ``InvalidJSONResponseError`` com a URL, o status e o
início do corpo.
"""

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import InvalidJSONResponseError
from juscraper.courts.stf.download import BASE_URL as STF_URL
from juscraper.courts.tjba.download import GRAPHQL_URL as TJBA_URL
from juscraper.courts.tjdft.download import BASE_URL as TJDFT_URL
from juscraper.courts.tjes.download import BASE_URL as TJES_BASE_URL
from juscraper.courts.tjpa.download import BASE_URL as TJPA_URL
from juscraper.courts.tjpb.download import SEARCH_URL as TJPB_URL
from juscraper.courts.tjrn.download import BASE_URL as TJRN_URL
from juscraper.courts.tjro.download import BASE_URL as TJRO_URL
from juscraper.courts.tjto.download import EMENTA_URL as TJTO_EMENTA_URL
from tests._helpers import chamadas_para
from tests.tjmt.test_cjsg_contract import API_URL as TJMT_URL
from tests.tjmt.test_cjsg_contract import _add_config as add_config_tjmt
from tests.tjpb._helpers import add_get_classes

HTML = "<html><body>Sistema indisponivel</body></html>"
# Começo da mensagem de cada falha: o corpo que não é JSON e o JSON fora da forma.
SEM_JSON = "^Resposta sem JSON válido em "
FORA_DA_FORMA = "^Resposta JSON fora da forma esperada em "
TJES_URL = f"{TJES_BASE_URL}/search"


def _cjsg(scraper):
    return scraper.cjsg("dano moral", paginas=1)


def _cjsg_tjpb(scraper):
    add_get_classes()  # o cookie XSRF vem antes da busca
    return _cjsg(scraper)


def _listar_stf(scraper):
    return scraper.listar_decisoes("dano moral", paginas=1)


def _contar_stf(scraper):
    return scraper.contar_decisoes("dano moral")


def _cjsg_tjmt(scraper):
    add_config_tjmt()  # a URL da API e o token vêm dos scripts do portal
    return _cjsg(scraper)


def _ementa(scraper):
    return scraper.cjsg_ementa("uuid-de-teste")


@pytest.mark.parametrize(
    ("sigla", "metodo", "url", "chamar"),
    [
        ("stf", responses.POST, STF_URL, _listar_stf),
        ("stf", responses.POST, STF_URL, _contar_stf),
        ("tjba", responses.POST, TJBA_URL, _cjsg),
        ("tjdft", responses.POST, TJDFT_URL, _cjsg),
        ("tjmt", responses.GET, TJMT_URL, _cjsg_tjmt),
        ("tjpa", responses.POST, TJPA_URL, _cjsg),
        ("tjpb", responses.POST, TJPB_URL, _cjsg_tjpb),
        ("tjrn", responses.POST, TJRN_URL, _cjsg),
        ("tjro", responses.POST, TJRO_URL, _cjsg),
        ("tjto", responses.GET, TJTO_EMENTA_URL, _ementa),
    ],
)
@responses.activate
def test_corpo_que_nao_e_json_retenta_e_levanta_com_a_url(mocker, sigla, metodo, url, chamar):
    """Três tentativas e ``InvalidJSONResponseError`` com a URL e o início do corpo."""
    mocker.patch("time.sleep")
    responses.add(metodo, url, body=HTML, status=200, content_type="text/html")

    with pytest.raises(InvalidJSONResponseError, match="Sistema indisponivel") as info:
        chamar(jus.scraper(sigla))

    assert info.value.url.startswith(url)
    assert len(chamadas_para(url)) == 3
    info.match(SEM_JSON)


_SEM_EXPECT_JSON = [
    ("stf", responses.POST, STF_URL, _listar_stf),
    ("tjba", responses.POST, TJBA_URL, _cjsg),
    ("tjdft", responses.POST, TJDFT_URL, _cjsg),
    ("tjes", responses.GET, TJES_URL, _cjsg),
    ("tjmt", responses.GET, TJMT_URL, _cjsg_tjmt),
    ("tjpa", responses.POST, TJPA_URL, _cjsg),
    ("tjpb", responses.POST, TJPB_URL, _cjsg_tjpb),
    ("tjrn", responses.POST, TJRN_URL, _cjsg),
    ("tjro", responses.POST, TJRO_URL, _cjsg),
    ("tjto", responses.GET, TJTO_EMENTA_URL, _ementa),
]


@pytest.mark.parametrize(("sigla", "metodo", "url", "chamar"), _SEM_EXPECT_JSON)
@responses.activate
def test_sem_expect_json_levanta_com_a_url_na_primeira(sigla, metodo, url, chamar):
    """Com ``expect_json`` desligado, o corpo é lido por ``exigir_json``, sem ``JSONDecodeError`` cru."""
    responses.add(metodo, url, body=HTML, status=200, content_type="text/html")

    perfil = {"tjmt": "busca", "tjto": "ementa"}.get(sigla, "cjsg")
    scraper = jus.scraper(sigla, politica={perfil: {"expect_json": False}})

    with pytest.raises(InvalidJSONResponseError, match="Sistema indisponivel") as info:
        chamar(scraper)

    assert info.value.url.startswith(url)
    assert len(chamadas_para(url)) == 1
    info.match(SEM_JSON)


@pytest.mark.parametrize(("sigla", "metodo", "url", "chamar"), _SEM_EXPECT_JSON)
@responses.activate
def test_json_que_nao_e_objeto_levanta_com_a_url(sigla, metodo, url, chamar):
    """Uma lista no lugar do objeto sai o mesmo erro, com a mensagem de JSON fora da forma."""
    responses.add(metodo, url, json=[], status=200)

    with pytest.raises(InvalidJSONResponseError, match=FORA_DA_FORMA) as info:
        chamar(jus.scraper(sigla))

    assert info.value.url.startswith(url)
    assert info.value.forma_errada


@pytest.mark.parametrize(
    "corpo",
    [
        {"response": []},
        {"response": {"docs": {}}},
        {"response": {"docs": [1]}},
        # O envelope de erro do Solr, sem ``response``, e a resposta sem ``docs`` viravam ementa vazia.
        {"responseHeader": {"status": 400}, "error": {"msg": "undefined field"}},
        {"response": {"numFound": 0}},
    ],
)
@responses.activate
def test_tjto_ementa_fora_da_forma_levanta_com_a_url(corpo):
    """O objeto sem ``response.docs`` em lista de objetos levantava ``AttributeError`` ou virava ementa vazia."""
    responses.add(responses.GET, TJTO_EMENTA_URL, json=corpo, status=200)

    with pytest.raises(InvalidJSONResponseError, match=FORA_DA_FORMA) as info:
        _ementa(jus.scraper("tjto"))

    assert info.value.url.startswith(TJTO_EMENTA_URL)
