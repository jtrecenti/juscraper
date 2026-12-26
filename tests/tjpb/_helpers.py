"""Helpers compartilhados pelos contratos de jurisprudência do TJPB."""

import json

import responses

from juscraper.courts.tjpb.download import CLASSES_URL
from juscraper.courts.tjpb.schemas import LISTAS_DE_IDS
from tests._helpers import load_sample

XSRF_COOKIE = "contrato%2Fcsrf"
LARAVEL_COOKIE = "contrato-session"


def add_get_classes(*, with_cookie: bool = True) -> None:
    """Registra a resposta do GET de classes e os cookies de sessão do TJPB."""
    headers = (
        [
            ("Set-Cookie", f"XSRF-TOKEN={XSRF_COOKIE}; Path=/"),
            ("Set-Cookie", f"laravel_session={LARAVEL_COOKIE}; Path=/"),
        ]
        if with_cookie else []
    )
    responses.add(
        responses.GET,
        CLASSES_URL,
        json=json.loads(load_sample("tjpb", "cjsg/lista_id_classe.json")),
        status=200,
        headers=headers,
    )


def add_get_lista(filtro: str) -> None:
    """Registra a lista do portal que confere ``id_orgao_julgador`` ou ``id_relator``."""
    responses.add(
        responses.GET, LISTAS_DE_IDS[filtro][0], body=load_sample("tjpb", f"cjsg/lista_{filtro}.json"),
        content_type="application/json",
    )
