"""O token da busca do TJPB: um pedido da lista de classes por raspador, e outro só quando o token não vale mais."""
import time

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, RetryExhaustedError
from juscraper.courts.tjpb.download import CLASSES_URL, SEARCH_URL, LidoDoPortal
from tests._helpers import load_sample

_DUAS_HORAS = 7200


def _lista(token: str) -> None:
    """Uma resposta da lista de classes, com a validade que o portal manda."""
    responses.add(
        responses.GET, CLASSES_URL, json=[],
        headers={"Set-Cookie": f"XSRF-TOKEN={token}; Max-Age={_DUAS_HORAS}; path=/"},
    )


def _busca(*, recusa: tuple[str, ...] = (), renova: str | None = None) -> None:
    """O POST da busca: 500 para o token em ``recusa``; com ``renova``, a resposta traz o cookie com validade nova."""
    def responder(request):
        if request.headers["X-XSRF-TOKEN"] in recusa:
            return (500, {}, "Whoops, looks like something went wrong.")
        cookie = {"Set-Cookie": f"XSRF-TOKEN={renova}; Max-Age={_DUAS_HORAS}; path=/"} if renova else {}
        return (200, cookie, load_sample("tjpb", "cjsg/no_results.json"))

    responses.add_callback(responses.POST, SEARCH_URL, callback=responder, content_type="application/json")


def _ja_buscou(*listas: str, recusa: tuple[str, ...], **politica: object):
    """O raspador que já fez uma busca, com o primeiro token; daí em diante o portal recusa os de ``recusa``."""
    for token in listas:
        _lista(token)
    _busca()
    tjpb = jus.scraper("tjpb", politica={"cjsg": politica})
    tjpb.cjsg("dano moral", paginas=1)
    responses.remove(responses.POST, SEARCH_URL)
    _busca(recusa=recusa)
    return tjpb


def _pedidos() -> list[str]:
    """``lista`` ou o token enviado, na ordem dos pedidos."""
    return [
        "lista" if c.request.method == "GET" else c.request.headers["X-XSRF-TOKEN"] for c in responses.calls
    ]


def _lido(tjpb: object) -> LidoDoPortal:
    lido = tjpb.__dict__["_catalogos"]
    assert isinstance(lido, LidoDoPortal)
    return lido


@pytest.fixture(autouse=True)
def _sem_espera(mocker):
    mocker.patch("time.sleep")


@responses.activate
def test_duas_buscas_pedem_a_lista_uma_vez():
    _lista("um")
    _busca()
    tjpb = jus.scraper("tjpb")

    tjpb.cjsg("dano moral", paginas=1)
    tjpb.cjsg("dano material", paginas=1, decisoes="todas")

    assert _pedidos() == ["lista", "um", "um", "um"]


@responses.activate
def test_cada_raspador_tem_o_seu_token():
    _lista("um")
    _lista("dois")
    _busca()

    jus.scraper("tjpb").cjsg("dano moral", paginas=1)
    jus.scraper("tjpb").cjsg("dano moral", paginas=1)

    assert _pedidos() == ["lista", "um", "lista", "dois"]


@responses.activate
def test_token_vencido_e_trocado_antes_da_busca():
    _lista("um")
    _lista("dois")
    _busca()
    tjpb = jus.scraper("tjpb")

    tjpb.cjsg("dano moral", paginas=1)
    _lido(tjpb).vence = time.time()
    tjpb.cjsg("dano moral", paginas=1)

    assert _pedidos() == ["lista", "um", "lista", "dois"]


@responses.activate
def test_cada_resposta_da_busca_estende_a_validade():
    """O portal renova a sessão a cada resposta: buscas seguidas não trocam o token, mesmo depois das duas horas."""
    _lista("um")
    _busca(renova="um")
    tjpb = jus.scraper("tjpb")
    tjpb.cjsg("dano moral", paginas=1)
    quase_vencido = time.time() + _DUAS_HORAS / 10
    _lido(tjpb).vence = quase_vencido

    tjpb.cjsg("dano moral", paginas=1)

    assert (_lido(tjpb).vence or 0) > quase_vencido
    assert _pedidos() == ["lista", "um", "um"]


@responses.activate
def test_token_recusado_e_trocado_na_segunda_tentativa():
    """A sessão que cai antes da validade: o portal responde 500, e a tentativa seguinte já leva outro token."""
    tjpb = _ja_buscou("um", "dois", recusa=("um",))

    df = tjpb.cjsg("dano moral", paginas=1)

    assert df.empty
    assert _pedidos() == ["lista", "um", "um", "lista", "dois"]


@responses.activate
def test_erro_do_portal_com_token_novo_nao_pede_outra_lista():
    """O 500 com o token que acabou de sair do portal não é recusa: as tentativas levam o mesmo."""
    _lista("um")
    _busca(recusa=("um",))

    with pytest.raises(RetryExhaustedError):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1)

    assert _pedidos() == ["lista", "um", "um", "um"]


@responses.activate
def test_erro_no_meio_da_busca_nao_troca_o_token_que_o_portal_acabou_de_aceitar():
    _lista("um")
    _busca()
    tjpb = jus.scraper("tjpb", politica={"cjsg": {"max_retries": 1}})
    tjpb.cjsg("dano moral", paginas=1)
    responses.remove(responses.POST, SEARCH_URL)
    responses.add(responses.POST, SEARCH_URL, body=load_sample("tjpb", "cjsg/results_normal_page_01.json"))
    responses.add(responses.POST, SEARCH_URL, status=500)

    with pytest.raises(ColetaParcialError):
        tjpb.cjsg("dano moral", paginas=range(1, 3))

    assert _pedidos() == ["lista", "um", "um", "um"]


@responses.activate
def test_portal_fora_do_ar_custa_uma_lista_por_busca():
    """O mesmo que antes de o token ser guardado: uma lista e as três tentativas."""
    tjpb = _ja_buscou("um", "dois", "tres", recusa=("um", "dois", "tres"))

    for _ in range(2):
        with pytest.raises(RetryExhaustedError):
            tjpb.cjsg("dano moral", paginas=1)

    assert _pedidos() == ["lista", "um", "um", "lista", "dois", "dois", "lista", "tres", "tres", "tres"]


@pytest.mark.parametrize(
    ("politica", "erro"),
    [({"max_retries": 1}, RetryExhaustedError), ({"retryable_statuses": {429, 503}}, requests.HTTPError)],
)
@responses.activate
def test_sem_outra_tentativa_a_busca_seguinte_leva_token_novo(politica, erro):
    tjpb = _ja_buscou("um", "dois", recusa=("um",), **politica)
    with pytest.raises(erro):
        tjpb.cjsg("dano moral", paginas=1)

    tjpb.cjsg("dano moral", paginas=1)

    assert _pedidos() == ["lista", "um", "um", "lista", "dois"]


@responses.activate
def test_a_lista_de_classes_que_veio_com_o_token_serve_a_busca_seguinte():
    cookie = {"Set-Cookie": f"XSRF-TOKEN=um; Max-Age={_DUAS_HORAS}; path=/"}
    responses.add(responses.GET, CLASSES_URL, json=[{"id_classe_judicial": 1, "classe": "Apelação"}], headers=cookie)
    _busca()
    tjpb = jus.scraper("tjpb")

    for id_classe in (None, "1", "1"):
        tjpb.cjsg("dano moral", paginas=1, id_classe=id_classe)

    assert _pedidos() == ["lista", "um", "um", "um"]


@responses.activate
def test_lista_de_classes_ilegivel_e_pedida_de_novo_na_busca_seguinte():
    cookie = {"Set-Cookie": f"XSRF-TOKEN=um; Max-Age={_DUAS_HORAS}; path=/"}
    responses.add(responses.GET, CLASSES_URL, body="<html></html>", headers=cookie)
    responses.add(responses.GET, CLASSES_URL, json=[{"id_classe_judicial": 1, "classe": "Apelação"}], headers=cookie)
    _busca()
    tjpb = jus.scraper("tjpb")
    with pytest.warns(UserWarning, match="não pôde ser lida"):
        tjpb.cjsg("dano moral", paginas=1, id_classe="999")

    with pytest.warns(UserWarning, match="não está na lista"):
        tjpb.cjsg("dano moral", paginas=1, id_classe="999")

    assert _pedidos() == ["lista", "um", "lista", "um"]


@responses.activate
def test_buscas_seguidas_esperam_o_sleep_time(pausas):
    _lista("um")
    _busca()
    tjpb = jus.scraper("tjpb", sleep_time=2)

    tjpb.cjsg("dano moral", paginas=1)
    tjpb.cjsg("dano material", paginas=1)

    assert pausas == [2, 2]  # lista e busca; busca e busca
