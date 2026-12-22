"""Offline contract tests for TJPB cjsg.

The TJPB Laravel/PJe search requires a GET on the classes API to establish
the session and receive the ``XSRF-TOKEN`` cookie, which is then sent in
the header of every search POST. Each contract test mocks the GET and POST(s).
"""
from typing import Any

import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjpb.download import CLASSES_URL, SEARCH_URL, build_cjsg_payload
from juscraper.courts.tjpb.schemas import InputCJSGTJPB
from tests._helpers import corpo_enviado, load_sample
from tests.tjpb._helpers import LARAVEL_COOKIE, add_get_classes


def _add_post(pesquisa: str, page: int, sample_path: str) -> None:
    responses.add(
        responses.POST,
        SEARCH_URL,
        body=load_sample("tjpb", sample_path),
        status=200,
        content_type="application/json",
        match=[json_params_matcher(
            build_cjsg_payload(InputCJSGTJPB(pesquisa=pesquisa), page=page),
        )],
    )


@responses.activate
def test_cjsg_xsrf_token_is_sent_in_header_and_not_body(mocker):
    """The classes GET opens the session; every POST carries its CSRF cookie in the header, not in the JSON body."""
    mocker.patch("time.sleep")
    add_get_classes()
    _add_post("dano moral", page=1, sample_path="cjsg/results_normal_page_01.json")
    _add_post("dano moral", page=2, sample_path="cjsg/results_normal_page_02.json")

    jus.scraper("tjpb").cjsg("dano moral", paginas=range(1, 3))

    assert responses.calls[0].request.url == CLASSES_URL
    post_calls = [c for c in responses.calls if c.request.method == "POST"]
    assert len(post_calls) == 2
    for call in post_calls:
        assert call.request.headers["X-XSRF-TOKEN"] == "contrato/csrf"
        assert "XSRF-TOKEN=contrato%2Fcsrf" in call.request.headers["Cookie"]
        assert f"laravel_session={LARAVEL_COOKIE}" in call.request.headers["Cookie"]
        assert "_token" not in corpo_enviado(call.request)


@responses.activate
def test_cjsg_falha_sem_cookie_xsrf(mocker):
    """Missing CSRF cookie produces an informative error before the POST."""
    mocker.patch("time.sleep")
    add_get_classes(with_cookie=False)

    with pytest.raises(RuntimeError, match="XSRF-TOKEN"):
        jus.scraper("tjpb").cjsg("dano moral", paginas=1)

    assert [call.request.method for call in responses.calls] == ["GET"]


def test_build_cjsg_payload_rejeita_chamada_posicional_antiga():
    """A assinatura antiga ``(token, pesquisa)`` falha alto em vez de montar payload errado."""
    chamada_antiga: Any = build_cjsg_payload
    with pytest.raises(TypeError):
        chamada_antiga("TOKEN", "dano moral")
