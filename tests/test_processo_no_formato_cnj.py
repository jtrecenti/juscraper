"""O número do processo dos ``cjsg`` e ``cjpg`` sai no formato CNJ (#1145, #12).

Quem cruza tabelas pelo número do processo perde linhas sem erro quando um
tribunal entrega o número fora do formato CNJ (``0000000-00.0000.0.00.0000``):
só os dígitos (TJRS, até #1145), o CNJ junto com o número antigo (TJES
``legado``) ou nada, quando o parser não acha o número (TJPI). Aqui, os samples
de todo ``cjsg`` e ``cjpg`` de :data:`~tests.schemas._output_columns.LEITURAS`
passam pelo parser público, e a coluna do número (``processo``; no ``cjpg`` do
eSAJ, ``id_processo``) tem de estar no formato CNJ em toda linha.

O número que a fonte não traz no formato CNJ e que o juscraper não tem como
converter (o anterior ao CNJ, sem o CNJ no registro) sai como veio e fica em
:data:`EXCECOES`, pela forma (expressão regular) e com o motivo. Forma nova fora
do CNJ reprova: converta no parser, se a fonte traz o CNJ, ou registre a forma
aqui. A exceção cuja forma sumiu dos samples também reprova
(``test_excecoes_ainda_casam_com_os_samples``). O gate lê só os samples: ao vivo, um tribunal pode
entregar decisões antigas com o número anterior ao CNJ que os samples não têm.
"""
from __future__ import annotations

import re
from typing import NamedTuple

import pandas as pd
import pytest

from juscraper.common.cnj import CNJ_FORMATADO_RE
from tests.schemas._output_columns import LEITURAS, resultados_lidos

#: A coluna do número do processo, na ordem em que é procurada.
COLUNAS_DO_NUMERO = ("processo", "id_processo")

ENDPOINTS = sorted(chave for chave in LEITURAS if chave[1] in {"cjsg", "cjpg"})


class Excecao(NamedTuple):
    """Uma forma de número que sai fora do formato CNJ, e por quê."""

    forma: str
    motivo: str


_SEM_CNJ = "o registro não traz o CNJ, e o número sai como veio"

#: (tribunal, endpoint) -> as formas fora do CNJ que o endpoint entrega como a fonte as manda.
EXCECOES: dict[tuple[str, str], tuple[Excecao, ...]] = {
    ("stm", "cjsg"): (
        Excecao(r"\d{4}\.\d{2}\.\d{6}-\d", f"número do STM anterior ao CNJ (2008.01.034516-7); {_SEM_CNJ}"),
    ),
    ("tse", "cjsg"): (
        Excecao(r"\d{1,6}", f"numeroProcesso das decisões do TSE anteriores ao CNJ (2614, de 1995); {_SEM_CNJ}"),
    ),
    ("tjdft", "cjsg"): (
        Excecao(
            r"\d{14}[A-Z]+",
            f"número do TJDFT anterior ao CNJ, com a sigla da classe (20151010074516APC); {_SEM_CNJ}",
        ),
    ),
    ("tjes", "cjsg"): (
        Excecao(r"\d{14}", "turma_recursal_legado: número antigo dos Juizados, sem CNJ"),
        # O valor exato, e não "15 a 19 dígitos", para não esconder uma regressão de
        # ``_cnj_sem_zeros_a_esquerda``, que deixaria todos os CNJ da Turma Recursal só com dígitos.
        Excecao(
            r"9598820148080545",
            "turma_recursal_legado: CNJ sem os zeros à esquerda com o dígito verificador errado na fonte",
        ),
    ),
    ("tjmt", "cjsg"): (
        Excecao(
            r"\d+/\d{4}", f"número da Turma Recursal no sistema Proteus, anterior ao CNJ (396/2007); {_SEM_CNJ}"
        ),
    ),
    ("tjpr", "cjsg"): (
        Excecao(r"\d{7}-\d", f"número do TJPR anterior ao CNJ (1196654-2); {_SEM_CNJ}"),
        Excecao(
            r"0000000-\d{2}\.\d{4}\.\d\.\d-\.\d/\d{2}",
            "o portal encaixa o número antigo com sufixo (1196654-2/01) na máscara do CNJ "
            f"(0000000-01.1966.5.4-.2/01); {_SEM_CNJ}",
        ),
    ),
    ("tjrn", "cjsg"): (
        Excecao(r"\d{11}", f"número do SAJ, anterior ao CNJ (20120028287, sistema SAJ); {_SEM_CNJ}"),
    ),
    ("tjrs", "cjsg"): (
        Excecao(
            r"\d{11}",
            "número do Themis, o sistema anterior ao eproc (70068814219); o CNJ não vem em campo do registro, só "
            "no cabeçalho do texto (inteiro_teor), e o número sai como veio",
        ),
    ),
    ("tjsc", "cjsg"): (
        Excecao(
            r"\d{4}\.\d{2}\.\d{2}\.\d{6}-\d",
            f"número das Turmas de Recursos anterior ao CNJ (2012.70.08.910001-0); {_SEM_CNJ}",
        ),
    ),
}


def _numeros(tribunal: str, endpoint: str) -> list[tuple[str, object]]:
    """``(arquivo, número)`` de cada linha dos samples do endpoint."""
    numeros: list[tuple[str, object]] = []
    for arquivo, tabela in resultados_lidos(tribunal, endpoint).items():
        if not isinstance(tabela, pd.DataFrame) or tabela.empty:
            continue
        coluna = next((coluna for coluna in COLUNAS_DO_NUMERO if coluna in tabela.columns), None)
        assert coluna, f"{tribunal}.{endpoint}: {arquivo} não traz nenhuma de {COLUNAS_DO_NUMERO}"
        numeros.extend((arquivo, numero) for numero in tabela[coluna])
    return numeros


def _excecao(tribunal: str, endpoint: str, numero: object) -> Excecao | None:
    if not isinstance(numero, str):
        return None
    return next((e for e in EXCECOES.get((tribunal, endpoint), ()) if re.fullmatch(e.forma, numero)), None)


CASOS = [pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}") for tribunal, endpoint in ENDPOINTS]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_numero_do_processo_no_formato_cnj(tribunal, endpoint):
    numeros = _numeros(tribunal, endpoint)
    assert numeros, f"{tribunal}.{endpoint}: nenhum sample com linhas"
    fora = [
        (arquivo, numero)
        for arquivo, numero in numeros
        if not (isinstance(numero, str) and CNJ_FORMATADO_RE.fullmatch(numero))
        and _excecao(tribunal, endpoint, numero) is None
    ]
    assert not fora, (
        f"{tribunal}.{endpoint}: {len(fora)} número(s) fora do formato CNJ, como {fora[:5]}. Converta no parser, "
        "se a fonte traz o CNJ, ou registre a forma em EXCECOES com o motivo."
    )


def test_excecoes_sao_de_endpoints_lidos():
    assert set(EXCECOES) <= set(ENDPOINTS)


@pytest.mark.parametrize(
    ("tribunal", "endpoint", "excecao"),
    [
        pytest.param(tribunal, endpoint, excecao, id=f"{tribunal}.{endpoint}:{excecao.forma}")
        for (tribunal, endpoint), excecoes in EXCECOES.items()
        for excecao in excecoes
    ],
)
def test_excecoes_ainda_casam_com_os_samples(tribunal, endpoint, excecao):
    """A forma que nenhum sample traz mais sai da lista no PR que a converte."""
    assert any(_excecao(tribunal, endpoint, numero) == excecao for _, numero in _numeros(tribunal, endpoint)), (
        f"{tribunal}.{endpoint}: nenhum sample traz {excecao.forma!r}; tire a exceção"
    )
