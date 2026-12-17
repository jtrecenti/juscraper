"""Raspador do Tribunal Regional Federal da 1ª Região (TRF1).

Consulta processual pública do PJe do TRF1 (1º e 2º grau). Em novembro de 2026 o
endereço JSF (``pje1g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/listView.seam``)
passou a responder 404, e a raiz ``.../consultapublica/ConsultaPublica/``
passou a servir a aplicação Angular que o TRF3 já usava, sobre a mesma API
JSON, em ``.../consultapublica/api``. O fluxo fica em
:class:`juscraper.courts._pje_api.base.PJeAPIScraper`. Ao contrário da do
TRF3, a aplicação do TRF1 não manda o cabeçalho ``x-pagina-origem``.

O 2º grau é a mesma aplicação, em
``pje2g-consultapublica.trf1.jus.br/consultapublica/ConsultaPublica/``, com a
API em ``.../consultapublica/api`` (``assets/env.js``, sem captcha
configurado), as mesmas rotas e também sem ``x-pagina-origem``. O endereço
JSF antigo (``pje2g.trf1.jus.br/consultapublica/ConsultaPublica/listView.seam``)
redireciona para ela. A diferença está na frente: o host de 1º grau
respondeu sem bloqueio a requisições do ``requests`` de IP de datacenter,
enquanto o de 2º grau fica atrás do Cloudflare, que respondeu 403 com o
desafio ``cf-mitigated: challenge`` ao ``requests`` e 200 à mesma requisição
com TLS de navegador (medido em 02/12/2026). Por isso só a instalação de 2º
grau declara ``tls_navegador``, e só o ``cposg`` exige o extra
``juscraper[tls]``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import ClassVar

from ...core.http import RequestPolicy
from .._pje_api.base import PJeAPIScraper
from .._pje_api.download import AplicacaoPJe
from .._pje_api.schemas import CnjInputPJe
from .schemas import InputCpopgTRF1, InputCposgTRF1

#: Raiz da API da consulta pública de 1º grau.
API_URL_1G = "https://pje1g-consultapublica.trf1.jus.br/consultapublica/api"
#: Raiz da API da consulta pública de 2º grau.
API_URL_2G = "https://pje2g-consultapublica.trf1.jus.br/consultapublica/api"

APLICACAO_1G = AplicacaoPJe("TRF1", API_URL_1G)
APLICACAO_2G = AplicacaoPJe("TRF1", API_URL_2G, tls_navegador=True)


class TRF1Scraper(PJeAPIScraper):
    """Raspador do TRF1: consulta pública do PJe (1º e 2º grau).

    ``cpopg`` consulta o 1º grau com o ``requests``. ``cposg`` consulta o 2º
    grau com TLS de navegador e exige o extra ``juscraper[tls]``.

    Perfis HTTP ajustáveis com ``politica=``: ``"api"`` (busca e detalhe,
    timeout de leitura de 60 s) e ``"documento"`` (PDF das peças, timeout de
    leitura de 120 s), sem nova tentativa em timeout ou erro de conexão.
    """

    TRIBUNAL_NAME: str = APLICACAO_1G.tribunal
    APLICACAO_1G: ClassVar[AplicacaoPJe] = APLICACAO_1G
    APLICACAO_2G: ClassVar[AplicacaoPJe] = APLICACAO_2G
    INPUT_CPOPG: type[CnjInputPJe] = InputCpopgTRF1
    INPUT_CPOSG: type[CnjInputPJe] = InputCposgTRF1
    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "api": RequestPolicy(timeout=(10.0, 60.0), expect_json=True),
        "documento": RequestPolicy(timeout=(10.0, 120.0)),
    }
