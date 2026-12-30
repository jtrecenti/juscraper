"""O número do processo sai em ``processo``, no formato CNJ (#1145, #12).

Quem cruza tabelas pelo número do processo perde linhas sem erro quando um
tribunal entrega o número com outro nome (``id_processo``, ``numeroProcesso``,
``numero_processo``) ou fora do formato CNJ (``0000000-00.0000.0.00.0000``):
só os dígitos (TJRS, até #1145; DataJud, JusBR e PDPJ, até #12), o CNJ junto
com o número antigo (TJES ``legado``) ou nada, quando o parser não acha o número
(TJPI). Aqui, os samples de todo endpoint de
:data:`~tests.schemas._output_columns.LEITURAS` passam pelo parser público, e a
coluna ``processo`` tem de estar no formato CNJ em toda linha. Os ``cjsg``,
``cjpg`` e os de :data:`COM_PROCESSO` têm de trazer a coluna em toda tabela
com linhas; nos demais, a coluna, se houver, é conferida, e o endpoint cujo
``processo`` não é o número CNJ fica em :data:`FORA_DO_GATE`, com o motivo.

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

import pytest

from juscraper.common.cnj import CNJ_FORMATADO_RE
from tests.schemas._output_columns import LEITURAS, resultados_lidos, tabelas_do_resultado

#: Endpoints, além dos ``cjsg`` e ``cjpg``, que têm de trazer o número em ``processo``.
COM_PROCESSO = frozenset({
    ("datajud", "listar_processos"),
    ("jusbr", "cpopg"),
    ("pdpj", "pesquisa"),
    ("tjms", "baixar_sentencas"),
    ("tjsp", "baixar_sentencas"),
    *((sigla, "cpopg") for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")),
})

#: (tribunal, endpoint) -> por que a coluna ``processo`` dele não é conferida.
FORA_DO_GATE: dict[tuple[str, str], str] = {
    ("falcao", "listar_decisoes"): "na coleção precedentes, ``processo`` é a chave do precedente (TST-SUM-392)",
    ("stf", "baixar_acordaos"): "o STF numera pela classe (ACO 312 AgR), sem CNJ",
    ("stf", "baixar_pecas"): "o STF numera pela classe (ADI 3220), sem CNJ",
    ("stf", "listar_decisoes"): "o STF numera pela classe (Rcl 53688 AgR), sem CNJ",
    ("stf", "listar_informativos"): "o STF numera pela classe (ADI 2945), sem CNJ",
    ("stf", "listar_pecas"): "o STF numera pela classe (ADI 3220), sem CNJ",
    ("stf", "consultar_processos"): "o STF numera pela classe (ADI 3220); o CNJ sai em id_cnj",
    ("stm", "listar_processos"): "o STM guarda os processos anteriores ao CNJ em várias formas (273/93, 7/93-1)",
    ("tjpe", "cpopg"): "a página que não é o detalhe sai com ``processo`` vazio e o número pedido em ``id_cnj``",
    ("trf5", "cpopg"): "a página que não é o detalhe sai com ``processo`` vazio e o número pedido em ``id_cnj``",
}

OBRIGATORIOS = sorted(chave for chave in LEITURAS if chave[1] in {"cjsg", "cjpg"} or chave in COM_PROCESSO)
ENDPOINTS = sorted(set(LEITURAS) - set(FORA_DO_GATE))


class Excecao(NamedTuple):
    """Uma forma de número que sai fora do formato CNJ, e por quê."""

    forma: str
    motivo: str


_SEM_CNJ = "o registro não traz o CNJ, e o número sai como veio"

_TJPR = (
    Excecao(r"\d{6,7}-\d", f"número do TJPR anterior ao CNJ (1196654-2; em 2003, 138114-2); {_SEM_CNJ}"),
    Excecao(
        r"0000000-\d{2}\.\d{4}\.\d\.\d-\.\d/\d{2}",
        "o portal encaixa o número antigo com sufixo (1196654-2/01) na máscara do CNJ "
        f"(0000000-01.1966.5.4-.2/01); {_SEM_CNJ}",
    ),
)

_TURMAS_DO_TJSC = (
    Excecao(
        r"\d{4}\.\d{2}\.\d{2}\.\d{6}-\d",
        f"número das Turmas de Recursos anterior ao CNJ (2012.70.08.910001-0); {_SEM_CNJ}",
    ),
)

_ANTERIORES_DO_TRF4 = (
    Excecao(
        r"(\d{4}\.\d{2}\.\d{2}\.\d{6}|\d{2}\.\d{2}\.\d{5})-\d",
        f"número da Justiça Federal anterior ao CNJ (2001.04.01.012045-6; 98.04.00932-3); {_SEM_CNJ}",
    ),
)

_RECURSO_DO_TJBA = (
    Excecao(
        r"\d{7}-\d{2}\.\d{4}\.8\.05\.\d{4}/\d{5}",
        "SAJ: CNJ com o número do recurso interno (0000725-61.2008.8.05.0141/50000), que o separa do recorrido",
    ),
)

#: (tribunal, endpoint) -> as formas fora do CNJ que o endpoint entrega como a fonte as manda.
EXCECOES: dict[tuple[str, str], tuple[Excecao, ...]] = {
    ("stm", "cjsg"): (
        Excecao(r"\d{4}\.\d{2}\.\d{6}-\d", f"número do STM anterior ao CNJ (2008.01.034516-7); {_SEM_CNJ}"),
    ),
    ("tse", "cjsg"): (
        Excecao(r"\d{1,6}", f"numeroProcesso das decisões do TSE anteriores ao CNJ (2614, de 1995); {_SEM_CNJ}"),
    ),
    ("stm", "baixar_inteiros_teores"): (
        Excecao(r"\d{4}\.\d{2}\.\d{6}-\d", f"número do STM anterior ao CNJ (2008.01.034516-7); {_SEM_CNJ}"),
    ),
    ("tjba", "cjsg"): _RECURSO_DO_TJBA,
    ("tjba", "baixar_acordaos"): _RECURSO_DO_TJBA,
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
    ("tjpr", "cjsg"): _TJPR,
    ("tjpr", "baixar_acordaos"): _TJPR,
    ("tjrn", "cjsg"): (
        Excecao(r"\d{11}", f"número do SAJ, anterior ao CNJ (20120028287, sistema SAJ); {_SEM_CNJ}"),
    ),
    ("tjrs", "cjsg"): (
        Excecao(r"\d{9}", f"número do TJRS e do Tribunal de Alçada anterior ao CNJ (597251875, de 1997); {_SEM_CNJ}"),
    ),
    ("tjsc", "cjsg"): _TURMAS_DO_TJSC,
    ("tjsc", "baixar_acordaos"): _TURMAS_DO_TJSC,
    ("trf4", "cjsg"): _ANTERIORES_DO_TRF4,
    ("trf4", "baixar_acordaos"): _ANTERIORES_DO_TRF4,
}


def _numeros(tribunal: str, endpoint: str) -> list[tuple[str, object]]:
    """``(arquivo, número)`` de cada linha dos samples do endpoint que tem a coluna ``processo``."""
    obrigatorio = (tribunal, endpoint) in OBRIGATORIOS
    numeros: list[tuple[str, object]] = []
    for arquivo, resultado in resultados_lidos(tribunal, endpoint).items():
        cheias = [tabela for tabela in tabelas_do_resultado(resultado).values() if not tabela.empty]
        com_numero = [tabela for tabela in cheias if "processo" in tabela.columns]
        if obrigatorio and cheias:
            assert com_numero, f"{tribunal}.{endpoint}: {arquivo} não traz a coluna processo"
        numeros.extend((arquivo, numero) for tabela in com_numero for numero in tabela["processo"])
    return numeros


def _no_formato_cnj(numero: object) -> bool:
    return isinstance(numero, str) and CNJ_FORMATADO_RE.fullmatch(numero) is not None


def _excecao(tribunal: str, endpoint: str, numero: object) -> Excecao | None:
    if not isinstance(numero, str):
        return None
    return next((e for e in EXCECOES.get((tribunal, endpoint), ()) if re.fullmatch(e.forma, numero)), None)


CASOS = [pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}") for tribunal, endpoint in ENDPOINTS]


@pytest.mark.parametrize(("tribunal", "endpoint"), CASOS)
def test_numero_do_processo_no_formato_cnj(tribunal, endpoint):
    numeros = _numeros(tribunal, endpoint)
    if (tribunal, endpoint) in OBRIGATORIOS:
        assert numeros, f"{tribunal}.{endpoint}: nenhum sample com linhas"
    fora = [
        (arquivo, numero)
        for arquivo, numero in numeros
        if not _no_formato_cnj(numero) and _excecao(tribunal, endpoint, numero) is None
    ]
    assert not fora, (
        f"{tribunal}.{endpoint}: {len(fora)} número(s) fora do formato CNJ, como {fora[:5]}. Converta no parser, "
        "se a fonte traz o CNJ, ou registre a forma em EXCECOES com o motivo."
    )


def test_listas_sao_de_endpoints_lidos():
    assert set(EXCECOES) <= set(ENDPOINTS)
    assert set(LEITURAS) >= COM_PROCESSO
    assert set(FORA_DO_GATE) <= set(LEITURAS) - set(OBRIGATORIOS)


@pytest.mark.parametrize(
    ("tribunal", "endpoint"),
    [pytest.param(tribunal, endpoint, id=f"{tribunal}.{endpoint}") for tribunal, endpoint in FORA_DO_GATE],
)
def test_fora_do_gate_ainda_tem_numero_fora_do_cnj(tribunal, endpoint):
    """O endpoint que passou a sair no formato CNJ sai de FORA_DO_GATE."""
    assert not all(_no_formato_cnj(numero) for _, numero in _numeros(tribunal, endpoint)), (
        f"{tribunal}.{endpoint}: todo processo dos samples está no formato CNJ; tire-o de FORA_DO_GATE"
    )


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
