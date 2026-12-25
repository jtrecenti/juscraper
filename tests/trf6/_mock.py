"""Respostas do eproc do TRF6 e HTMLs de detalhe derivados dos samples, compartilhados pelos testes offline."""
from __future__ import annotations

import re

import responses

from juscraper.common.cnj import clean_cnj
from tests._helpers import corpo_form_enviado, load_sample_bytes

GET_URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
POST_URL = "https://eproc1g.trf6.jus.br/eproc/externo_controlador.php"
FAKE_CAPTCHA = "abc1"
CNJS = ["00000000020994060000", "00000000030994060000", "00000000040994060000", "10052295520234063801"]


def form(sample: str = "cpopg/form_initial.html") -> None:
    """Registra uma resposta ao GET do formulário."""
    responses.add(responses.GET, GET_URL, body=load_sample_bytes("trf6", sample))


def busca(sample: str) -> None:
    """Registra uma resposta ao POST da busca, a partir de um sample."""
    responses.add(responses.POST, POST_URL, body=load_sample_bytes("trf6", sample))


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
    """O sample real com a faixa dos polos (dois rótulos) trocada por uma de um só rótulo, como a do MPF."""
    novo, n = re.subn(
        r'<th class="infraTh" width="50%">[^<]*</th><th class="infraTh" width="50%">[^<]*</th>',
        f'<th class="infraTh" colspan="2">{rotulo}</th>',
        detalhe(sample),
    )
    assert n == 1, sample
    return novo
