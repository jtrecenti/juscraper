"""Respostas do eproc do TRF6 e HTMLs de detalhe derivados dos samples, compartilhados pelos testes offline."""
from __future__ import annotations

import re
from typing import Any

import responses

from juscraper.common.cnj import clean_cnj
from tests._helpers import corpo_form_enviado, load_sample_bytes

GET_URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
POST_URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
FAKE_CAPTCHA = "abc1"
CNJS = ["00000000020994060000", "00000000030994060000", "00000000040994060000", "10052295520234063801"]

DETALHE_PATH = "externo_controlador.php?acao=processo_seleciona_publica&num_processo=1&hash=0"
LINK_DOS_EVENTOS = r'<a style="color:red;" href="[^"]*eventos=true[^"]*">[^<]*</a>'


def form(sample: str = "cpopg/form_initial.html") -> None:
    """Registra uma resposta ao GET do formulário."""
    responses.add(
        responses.GET, GET_URL, body=load_sample_bytes("trf6", sample),
        match=[responses.matchers.query_param_matcher({"acao": "processo_consulta_publica"})],
    )


def busca(sample: str) -> None:
    """Registra a resposta à busca, a partir de um sample: o detalhe, por :func:`achou`, ou a do próprio POST."""
    if sample.startswith("cpopg/detail_"):
        achou(detalhe(sample.removeprefix("cpopg/")))
    else:
        responses.add(responses.POST, POST_URL, body=load_sample_bytes("trf6", sample))


def achou(html: str) -> None:
    """Registra a busca que acha o processo: o 302 e o detalhe, que com ``eventos=true`` vem sem o link."""
    redireciona()
    eventos(body=re.sub(LINK_DOS_EVENTOS, "", html).encode("latin-1"))


def redireciona() -> None:
    """Registra o 302 do POST da busca para o detalhe."""
    responses.add(responses.POST, POST_URL, status=302, headers={"Location": DETALHE_PATH})


def eventos(**resposta: Any) -> None:
    """Registra uma resposta ao GET do detalhe com ``eventos=true``."""
    responses.add(
        responses.GET, GET_URL, **resposta,
        match=[responses.matchers.query_param_matcher({"eventos": "true", "hash": "0"}, strict_match=False)],
    )


def buscados() -> list[str]:
    """Os CNJs pedidos à busca, na ordem."""
    corpos = [corpo_form_enviado(chamada.request) for chamada in responses.calls]
    return [clean_cnj(corpo["txtNumProcesso"]) for corpo in corpos if "txtNumProcesso" in corpo]


def detalhe(sample: str) -> str:
    """O HTML do sample de ``cpopg``, decodificado como o portal o serve (latin-1)."""
    return load_sample_bytes("trf6", f"cpopg/{sample}").decode("latin-1")


def sem(padrao: str, html: str) -> str:
    """``html`` sem o trecho de ``padrao``, que tem de existir uma vez."""
    novo, n = re.subn(padrao, "", html, flags=re.DOTALL)
    assert n == 1, padrao
    return novo


def sem_faixa_dupla(rotulo: str, sample: str = "detail_cumprimento_sentenca.html") -> str:
    """O sample real, sem o link de todos os eventos, com a faixa dos polos trocada por uma de um só rótulo."""
    novo, n = re.subn(
        r'<th class="infraTh" width="50%">[^<]*</th><th class="infraTh" width="50%">[^<]*</th>',
        f'<th class="infraTh" colspan="2">{rotulo}</th>',
        sem(LINK_DOS_EVENTOS, detalhe(sample)),
    )
    assert n == 1, sample
    return novo
