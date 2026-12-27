"""Respostas do PJe 1.x de uma seção judiciária da 5ª Região, dos samples de ``tests/trf5/samples/pje1x/``."""
from __future__ import annotations

import responses

from tests._helpers import load_sample_bytes, url_enviada

from ._cpopg import HTML_LATIN1

# A ação civil pública de ``busca.html`` e ``detalhe.html``: 60 movimentações em 4 páginas, 30 peças.
CNJ = "08100529620234058000"
PROCESSO = "0810052-96.2023.4.05.8000"
# Outro número de Alagoas, que o PJe 1.x não acha (``busca_vazia.html``).
CNJ_AUSENTE = "00000000020994058000"
ID_DA_PECA = "31d9ef1f959fc25e38bdeef60154a8e1"
CODIGO = "123456"

# A resposta do ``pje.jfal.jus.br`` de 26/12/2026 (HTTP 200), sem as imagens e o endereço de contato. Não é sample
# porque capturá-la de novo exigiria provocar o bloqueio.
REQUISICAO_REJEITADA = """<html><head><title>Requisição - Rejeitada</title></head>
<table><tr><td> Por motivos de segurança, seu acesso ao serviço foi bloqueado.</td></tr></table>
<table><tr><td><br> Seu support ID é: 12312373896182551509 <br> Seu IP é: <%IP::client_addr%></td></tr></table>
</html>""".encode()


def base(uf: str = "al") -> str:
    return f"https://pje.jf{uf}.jus.br/pjeconsulta/"


def _url(etapa: str, uf: str) -> str:
    detalhe = "ConsultaPublica/DetalheProcessoConsultaPublica/"
    return base(uf) + {
        "busca": "ConsultaPublica/listView.seam",
        "captcha": "seam/resource/captcha",
        "detalhe": f"{detalhe}listView.seam",
        "peca": f"{detalhe}documentoSemLoginHTML.seam",
        "erro": "error.seam",
    }[etapa]


def sample(nome: str) -> bytes:
    return load_sample_bytes("trf5", f"pje1x/{nome}")


def formulario(uf: str = "al") -> None:
    """O formulário e a imagem do captcha, em toda sessão."""
    responses.add(responses.GET, _url("busca", uf), body=sample("form.html"), content_type=HTML_LATIN1)
    responses.add(responses.GET, _url("captcha", uf), body=sample("captcha.jpg"), content_type="image/jpeg")


def buscas(*nomes: str, uf: str = "al") -> None:
    """As buscas, na ordem, cada uma com o sample ``<nome>.html``; a última se repete."""
    for nome in nomes:
        responses.add(
            responses.POST, _url("busca", uf), body=sample(f"{nome}.html"), content_type="text/xml;charset=UTF-8"
        )


def secao_bloqueada(uf: str) -> None:
    """A página de bloqueio do firewall no lugar do formulário da seção."""
    responses.add(responses.GET, _url("busca", uf), body=REQUISICAO_REJEITADA, content_type=HTML_LATIN1)


def detalhe() -> None:
    """O detalhe e as páginas 2 a 4 das movimentações."""
    responses.add(responses.GET, _url("detalhe", "al"), body=sample("detalhe.html"), content_type=HTML_LATIN1)
    for pagina in (2, 3, 4):
        responses.add(
            responses.POST, _url("detalhe", "al"), body=sample(f"movs_page_{pagina}.html"),
            content_type="text/xml;charset=UTF-8",
        )


def pecas() -> None:
    """A peça para todo id."""
    responses.add(responses.GET, _url("peca", "al"), body=sample("peca.html"), content_type=HTML_LATIN1)


def pecas_na_pagina_de_erro() -> None:
    """A peça que não existe: 302 para o ``error.seam``."""
    responses.add(responses.GET, _url("peca", "al"), status=302, headers={"Location": _url("erro", "al")})
    responses.add(responses.GET, _url("erro", "al"), body=sample("peca_erro.html"), content_type=HTML_LATIN1)


def pedidos(uf: str = "al") -> list[str]:
    """``MÉTODO etapa`` de cada pedido enviado ao PJe 1.x de ``uf``, na ordem."""
    etapas = {_url(etapa, uf): etapa for etapa in ("busca", "captcha", "detalhe", "peca", "erro")}
    enviados = [(c.request.method, url_enviada(c.request).split("?")[0]) for c in responses.calls]
    return [f"{metodo} {etapas[url]}" for metodo, url in enviados if url in etapas]
