"""Respostas do PJe do TRF5 para os contratos do ``cpopg``, registradas no ``responses``.

Servem aos contratos de ``tests/trf5/`` e aos da família em ``tests/_trf/``.
"""
from __future__ import annotations

from typing import Any

import responses

from tests._helpers import load_sample, load_sample_bytes, url_enviada

# O TRF5 serve o formulário e o detalhe em latin-1, com este cabeçalho; os
# samples guardam os bytes crus.
HTML_LATIN1 = "text/html;charset=ISO-8859-1"
_CONSULTA = "https://pje1g.trf5.jus.br/pjeconsulta/ConsultaPublica/"
LIST_URL = f"{_CONSULTA}listView.seam"
DETAIL_URL = f"{_CONSULTA}DetalheProcessoConsultaPublica/listView.seam"
DOC_URL = f"{_CONSULTA}DetalheProcessoConsultaPublica/documentoSemLoginHTML.seam"
LOGIN_URL = "https://pje1g.trf5.jus.br/pjeconsulta/login.seam"
# Corpo da peça: o visualizador real (``peca.html``, gravado por
# ``tests/fixtures/capture/trf5.py``), que o download confere pelo link
# "Gerar PDF" e grava sem mudar um byte.
DOCUMENTO = load_sample_bytes("trf5", "cpopg/peca.html")
# O processo de ``search_one_result.html``, só com os dígitos e no formato da página.
CNJ = "00584573120254058000"
PROCESSO = "0058457-31.2025.4.05.8000"
# Um número que a busca não acha (``search_no_results.html``).
CNJ_AUSENTE = "00000000020994050000"
# O processo do detalhe paginado (24 movimentações em 2 páginas de 15, 2 peças).
CNJ_PAGINADO = "08102157820254058300"


def _formulario() -> None:
    responses.add(
        responses.GET, LIST_URL, body=load_sample_bytes("trf5", "cpopg/form_initial.html"), content_type=HTML_LATIN1
    )


def _busca(sample: str = "search_one_result.html", **kwargs: Any) -> None:
    responses.add(responses.POST, LIST_URL, body=load_sample("trf5", f"cpopg/{sample}"), **kwargs)


def _detalhe(detalhe: str | bytes = "detail_normal.html", tribunal: str = "trf5") -> None:
    """O detalhe: os bytes dados ou o sample ``detalhe`` de ``tribunal``."""
    if isinstance(detalhe, str):
        detalhe = load_sample_bytes(tribunal, f"cpopg/{detalhe}")
    responses.add(responses.GET, DETAIL_URL, body=detalhe, content_type=HTML_LATIN1)


def _pagina_2(**kwargs: Any) -> None:
    """A página 2 do paginador das movimentações do detalhe paginado."""
    responses.add(
        responses.POST,
        DETAIL_URL,
        body=load_sample_bytes("trf5", "cpopg/movs_page_2.html"),
        content_type="text/xml;charset=UTF-8",
        **kwargs,
    )


def _registrar_ate_o_detalhe(detalhe: str = "detail_normal.html", tribunal: str = "trf5") -> None:
    """Formulário e busca com um resultado do TRF5, e o sample ``detalhe`` de ``tribunal`` como detalhe."""
    _formulario()
    _busca()
    _detalhe(detalhe, tribunal)


def _detalhe_paginado(detalhe: bytes) -> None:
    """O detalhe com o paginador das movimentações e a página 2 dele."""
    _detalhe(detalhe)
    _pagina_2()


def _buscas(*samples: str) -> None:
    """O formulário (em toda sessão), o detalhe e as buscas, na ordem, cada uma com ``search_<sample>.html``."""
    _formulario()
    _detalhe()
    for sample in samples:
        _busca(f"search_{sample}.html")


def _peca(status: int = 200, body: bytes = DOCUMENTO) -> None:
    responses.add(responses.GET, DOC_URL, status=status, body=body, content_type="text/html")


def _peca_redirecionada_ao_login() -> None:
    """A peça com a sessão expirada: 302 para o login, 302 para o formulário de busca."""
    responses.add(responses.GET, DOC_URL, status=302, headers={"Location": f"{LOGIN_URL}?cid=1015723"})
    responses.add(responses.GET, LOGIN_URL, status=302, headers={"Location": LIST_URL})
    responses.add(
        responses.GET,
        LIST_URL,
        body=load_sample_bytes("trf5", "cpopg/peca_sessao_expirada.html"),
        content_type=HTML_LATIN1,
    )


def _pedidos() -> list[str]:
    """A etapa de cada pedido enviado, na ordem, com os saltos dos redirecionamentos."""
    etapas = {
        ("GET", LIST_URL): "formulario",
        ("POST", LIST_URL): "busca",
        ("GET", DETAIL_URL): "detalhe",
        ("POST", DETAIL_URL): "pagina",
        ("GET", DOC_URL): "peca",
        ("GET", LOGIN_URL): "login",
    }
    return [etapas[(str(c.request.method), url_enviada(c.request).split("?")[0])] for c in responses.calls]
