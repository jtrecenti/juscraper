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
from juscraper.courts.tjba.download import GRAPHQL_URL as TJBA_URL
from juscraper.courts.tjdft.download import BASE_URL as TJDFT_URL
from juscraper.courts.tjpa.download import BASE_URL as TJPA_URL
from juscraper.courts.tjpb.download import SEARCH_URL as TJPB_URL
from juscraper.courts.tjrn.download import BASE_URL as TJRN_URL
from juscraper.courts.tjro.download import BASE_URL as TJRO_URL
from juscraper.courts.tjto.download import EMENTA_URL as TJTO_EMENTA_URL
from tests._helpers import chamadas_para
from tests.tjpb._helpers import add_get_classes

HTML = "<html><body>Sistema indisponivel</body></html>"


def _cjsg(scraper):
    return scraper.cjsg("dano moral", paginas=1)


def _cjsg_tjpb(scraper):
    add_get_classes()  # o cookie XSRF vem antes da busca
    return _cjsg(scraper)


def _ementa(scraper):
    return scraper.cjsg_ementa("uuid-de-teste")


@pytest.mark.parametrize(
    ("sigla", "metodo", "url", "chamar"),
    [
        ("tjba", responses.POST, TJBA_URL, _cjsg),
        ("tjdft", responses.POST, TJDFT_URL, _cjsg),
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
