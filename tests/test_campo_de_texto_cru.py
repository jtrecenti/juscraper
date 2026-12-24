"""O campo de texto cru da API que não é texto sai vazio, com aviso, sem derrubar a página.

Os parsers mandam o campo a ``texto_em_linhas`` ou ``html_para_texto``, que
levantavam ``TypeError`` com ``True``, número ou objeto. Agora passam antes por
:func:`juscraper.common.texto.campo_de_texto`: o campo sai vazio, com um
``UserWarning`` que diz o campo e o processo, e o resto da linha sai como sempre.
Cada caso troca o campo num registro de um sample real e compara a linha com a
do sample intacto. O TJDFT tem o teste próprio, pela busca, em
``tests/tjdft/test_cjsg_inteiro_teor.py``.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd
import pytest

from juscraper.courts.tjmt.parse import cjsg_tabela as tjmt_tabela
from juscraper.courts.tjrj.parse import cjsg_parse as tjrj_parse
from juscraper.courts.tjrn.parse import cjsg_parse_manager as tjrn_parse
from juscraper.courts.tjro.parse import cjsg_parse_manager as tjro_parse
from juscraper.courts.tse.parse import cjsg_tabela as tse_tabela
from tests._helpers import load_sample


@dataclass(frozen=True)
class Caso:
    tribunal: str
    arquivo: str
    parser: Callable[[list], pd.DataFrame]
    entrada: Callable[[Any], list]
    """A lista que o download entrega ao parser, a partir do JSON do sample."""
    registro: Callable[[Any], dict]
    """O registro do JSON em que ``campos`` são trocados."""
    campos: tuple[str, ...]
    vazias: tuple[str, ...]
    """A coluna que sai vazia e as outras que saem do campo (o relator do SAJ, no TJRN)."""

    def linha(self, dados: Any) -> pd.Series:
        return self.parser(self.entrada(dados)).iloc[0]


def _hits(dados: Any) -> Any:
    return dados["hits"]["hits"][0]["_source"]


CASOS = {
    # No 2º grau do SAJ, o relator sai do ``inteiro_teor`` cru, que também não pode levantar.
    "tjrn-inteiro_teor": Caso(
        "tjrn", "inteiro_teor_completo_acordao_saj.json", tjrn_parse, lambda d: [d], _hits,
        ("inteiro_teor",), ("inteiro_teor", "relator"),
    ),
    "tjrn-ementa": Caso("tjrn", "decisoes_acordao.json", tjrn_parse, lambda d: [d], _hits, ("ementa",), ("ementa",)),
    "tjro-ds_modelo_documento": Caso(
        "tjro", "inteiro_teor_completo.json", tjro_parse, lambda d: [d], _hits,
        ("ds_modelo_documento",), ("inteiro_teor",),
    ),
    "tjmt-documento": Caso(
        "tjmt", "results_normal_page_01.json", tjmt_tabela, lambda d: [d], lambda d: d["value"]["resultados"][0],
        ("documento",), ("inteiro_teor",),
    ),
    "tjmt-conteudo": Caso(
        "tjmt", "results_normal_page_01.json", tjmt_tabela, lambda d: [d], lambda d: d["value"]["resultados"][0],
        ("conteudo",), ("ementa",),
    ),
    "tse-textoEmenta": Caso(
        "tse", "single_page.json", tse_tabela, lambda d: d["content"], lambda d: d["content"][0],
        ("textoEmenta",), ("ementa",),
    ),
    "tse-textoDecisao": Caso(
        "tse", "single_page.json", tse_tabela, lambda d: d["content"], lambda d: d["content"][0],
        ("textoDecisao",), ("decisao",),
    ),
    "tjrj-TextoSemFormat-e-Texto": Caso(
        "tjrj", "xhr_single_page.json", tjrj_parse, lambda d: [d["d"]], lambda d: d["d"]["DocumentosConsulta"][0],
        ("TextoSemFormat", "Texto"), ("ementa",),
    ),
}


def _dados(caso: Caso) -> Any:
    return json.loads(load_sample(caso.tribunal, f"cjsg/{caso.arquivo}"))


@pytest.mark.parametrize("valor", [True, 7, {"texto": "x"}], ids=["bool", "numero", "objeto"])
@pytest.mark.parametrize("caso", CASOS.values(), ids=CASOS)
def test_campo_que_nao_e_texto_sai_vazio_com_aviso(caso: Caso, valor: object):
    intacto = _dados(caso)
    trocado = copy.deepcopy(intacto)
    registro = caso.registro(trocado)
    for campo in caso.campos:
        assert registro.get(campo), f"o sample não traz {campo}"
        registro[campo] = valor

    campos = "|".join(caso.campos)
    with pytest.warns(UserWarning, match=rf"campo ({campos}) do registro .+ veio como {type(valor).__name__}"):
        linha = caso.linha(trocado)

    antes = caso.linha(intacto)
    assert antes[caso.vazias[0]]
    assert pd.isna(linha[caso.vazias[0]]) or linha[caso.vazias[0]] == ""
    pd.testing.assert_series_equal(linha.drop(list(caso.vazias)), antes.drop(list(caso.vazias)))


def test_tjrj_sem_texto_sem_formatacao_le_o_texto_com_a_marcacao():
    """O ``TextoSemFormat`` que não é texto não esconde o ``Texto``: a ementa sai dele, como sem ``TextoSemFormat``."""
    caso = CASOS["tjrj-TextoSemFormat-e-Texto"]
    sem, trocado = _dados(caso), _dados(caso)
    del caso.registro(sem)["TextoSemFormat"]
    caso.registro(trocado)["TextoSemFormat"] = True

    with pytest.warns(UserWarning, match="campo TextoSemFormat do registro 0257396-79.2019.8.19.0001 veio como bool"):
        linha = caso.linha(trocado)

    assert linha["ementa"].startswith("AGRAVOS INTERNOS EM APELAÇÕES CÍVEIS.")
    assert linha["ementa"] == caso.linha(sem)["ementa"]
