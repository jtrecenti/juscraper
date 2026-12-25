"""O campo de texto cru da API que não é texto sai vazio, com aviso, sem derrubar a página.

Os parsers mandam o campo a ``texto_em_linhas`` ou ``html_para_texto``, que
levantavam ``TypeError`` com ``True``, número ou objeto. Agora passam antes por
:func:`juscraper.common.texto.campo_de_texto`: o campo sai vazio, com um
``UserWarning`` que diz o campo e o processo, e o resto da linha sai como sempre.
Cada caso troca o campo num registro de um sample real, lido como em
``tests/schemas/_output_columns.py::LEITURAS``, e compara a linha com a do sample
intacto. O TJDFT tem o teste próprio, pela busca, em ``tests/tjdft/test_cjsg_inteiro_teor.py``.
"""
from __future__ import annotations

import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

import juscraper as jus
from tests.schemas._output_columns import LEITURAS, TESTS


@dataclass(frozen=True)
class Caso:
    tribunal: str
    arquivo: str
    registro: Callable[[Any], dict]
    """O registro do JSON do sample em que ``campos`` são trocados."""
    campos: tuple[str, ...]
    vazias: tuple[str, ...]
    """A coluna que sai vazia e as outras que saem do campo (o relator do SAJ, no TJRN)."""

    def dados(self) -> Any:
        return json.loads((TESTS / self.tribunal / "samples" / "cjsg" / self.arquivo).read_text(encoding="utf-8"))

    def linha(self, dados: Any, pasta: Path) -> pd.Series:
        """A primeira linha do parser sobre ``dados``, lidos como o sample em ``LEITURAS``."""
        arquivo = pasta / self.arquivo
        arquivo.write_text(json.dumps(dados), encoding="utf-8")
        leitura = LEITURAS[(self.tribunal, "cjsg")]
        parser = leitura.parser or jus.scraper(self.tribunal).cjsg_parse
        resultado = parser(*leitura.entrada(arquivo))
        return (resultado if isinstance(resultado, pd.DataFrame) else pd.DataFrame(resultado)).iloc[0]


def _hits(dados: Any) -> Any:
    return dados["hits"]["hits"][0]["_source"]


def _tjmt(dados: Any) -> Any:
    return dados["value"]["resultados"][0]


def _tse(dados: Any) -> Any:
    return dados["content"][0]


CASOS = {
    # No 2º grau do SAJ, o relator sai do ``inteiro_teor`` cru, que também não pode levantar.
    "tjrn-inteiro_teor": Caso(
        "tjrn", "inteiro_teor_completo_acordao_saj.json", _hits, ("inteiro_teor",), ("inteiro_teor", "relator")
    ),
    "tjrn-ementa": Caso("tjrn", "decisoes_acordao.json", _hits, ("ementa",), ("ementa",)),
    "tjro-ds_modelo_documento": Caso(
        "tjro", "inteiro_teor_completo.json", _hits, ("ds_modelo_documento",), ("inteiro_teor",)
    ),
    "tjmt-documento": Caso("tjmt", "results_normal_page_01.json", _tjmt, ("documento",), ("inteiro_teor",)),
    "tjmt-conteudo": Caso("tjmt", "results_normal_page_01.json", _tjmt, ("conteudo",), ("ementa",)),
    "tjba-conteudo": Caso(
        "tjba", "decisao_saj.json", lambda d: d["data"]["filter"]["decisoes"][0], ("conteudo",), ("inteiro_teor",)
    ),
    "tjba-ementa": Caso(
        "tjba", "decisao_pje_mono.json", lambda d: d["data"]["filter"]["decisoes"][0], ("ementa",),
        ("ementa", "inteiro_teor"),
    ),
    "tse-textoEmenta": Caso("tse", "single_page.json", _tse, ("textoEmenta",), ("ementa",)),
    "tse-textoDecisao": Caso("tse", "single_page.json", _tse, ("textoDecisao",), ("decisao",)),
    "tjrj-TextoSemFormat-e-Texto": Caso(
        "tjrj", "xhr_single_page.json", lambda d: d["d"]["DocumentosConsulta"][0], ("TextoSemFormat", "Texto"),
        ("ementa",),
    ),
}


@pytest.mark.parametrize("valor", [True, 7, {"texto": "x"}], ids=["bool", "numero", "objeto"])
@pytest.mark.parametrize("caso", CASOS.values(), ids=CASOS)
def test_campo_que_nao_e_texto_sai_vazio_com_aviso(caso: Caso, valor: object, tmp_path: Path):
    intacto = caso.dados()
    trocado = copy.deepcopy(intacto)
    registro = caso.registro(trocado)
    for campo in caso.campos:
        assert registro.get(campo), f"o sample não traz {campo}"
        registro[campo] = valor

    campos = "|".join(caso.campos)
    with pytest.warns(UserWarning, match=rf"campo ({campos}) do registro .+ veio como {type(valor).__name__}"):
        linha = caso.linha(trocado, tmp_path)

    antes = caso.linha(intacto, tmp_path)
    assert antes[caso.vazias[0]]
    assert pd.isna(linha[caso.vazias[0]]) or linha[caso.vazias[0]] == ""
    pd.testing.assert_series_equal(linha.drop(list(caso.vazias)), antes.drop(list(caso.vazias)))


def test_tjrj_sem_texto_sem_formatacao_le_o_texto_com_a_marcacao(tmp_path: Path):
    """O ``TextoSemFormat`` que não é texto não esconde o ``Texto``: a ementa sai dele, como sem ``TextoSemFormat``."""
    caso = CASOS["tjrj-TextoSemFormat-e-Texto"]
    sem, trocado = caso.dados(), caso.dados()
    del caso.registro(sem)["TextoSemFormat"]
    caso.registro(trocado)["TextoSemFormat"] = True

    with pytest.warns(UserWarning, match="campo TextoSemFormat do registro 0257396-79.2019.8.19.0001 veio como bool"):
        linha = caso.linha(trocado, tmp_path)

    assert linha["ementa"].startswith("AGRAVOS INTERNOS EM APELAÇÕES CÍVEIS.")
    assert linha["ementa"] == caso.linha(sem, tmp_path)["ementa"]
