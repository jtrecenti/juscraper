"""Regras do schema ``InputCJSGTJRO`` que valem so para o TJRO.

As tabelas que cruzam tribunais ficam em ``tests/schemas/test_domain_rejection.py``.
"""
from __future__ import annotations

import pandas as pd
import pytest

from juscraper.common.identidade import identidade_da_busca
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.tjro.schemas import InputCJSGTJRO
from juscraper.utils.pagination.retomada import Retomada, abrir_retomada


class TestTJROOrgaoJulgadorIntZero:
    """TJRO ``orgao_julgador`` aceita ``int | str | None`` e preserva o ``0`` (int).

    O ``0`` não pode ser confundido com ``None`` nem com ``""``. Protege o
    ternário ``inp.orgao_julgador if inp.orgao_julgador is not None else ""``
    no client (o ingênuo ``or ""`` quebraria o caso).
    """

    def test_orgao_julgador_zero_int_preserved(self):
        inp = InputCJSGTJRO(pesquisa="x", orgao_julgador=0)
        assert inp.orgao_julgador == 0
        assert inp.orgao_julgador is not None

    def test_orgao_julgador_colegiado_zero_int_preserved(self):
        inp = InputCJSGTJRO(pesquisa="x", orgao_julgador_colegiado=0)
        assert inp.orgao_julgador_colegiado == 0
        assert inp.orgao_julgador_colegiado is not None


@pytest.mark.parametrize("filtros", [{}, {"tipo": None}, {"tipo": []}], ids=["sem_tipo", "tipo_none", "lista_vazia"])
def test_tipo_padrao_e_a_ementa_e_o_acordao_tambem_na_identidade_da_retomada(filtros):
    """Sem ``tipo``, a ementa e o acórdão; o padrão entra na identidade da busca.

    Assim, a pasta de ``retomada`` começada com o padrão antigo (``tipo`` vazio, que era só ``EMENTA``) não é
    continuada com o novo, o que juntaria duas buscas diferentes na mesma tabela.
    """
    inp = InputCJSGTJRO(pesquisa="dano moral", **filtros)

    assert inp.tipo == ["EMENTA", "ACÓRDÃO"]
    assert identidade_da_busca(inp, tribunal="TJRO", metodo="cjsg")["busca"]["tipo"] == ["EMENTA", "ACÓRDÃO"]


def test_tipo_informado_vale_como_veio():
    assert InputCJSGTJRO(pesquisa="x", tipo=["EMENTA"]).tipo == ["EMENTA"]


#: A busca que a pasta gravava antes da #1330, com o ``tipo`` vazio: uma cópia fixa, porque aquela pasta não muda.
BUSCA_ANTES_DA_1330: dict[str, object] = {
    "auto_chunk": True, "data_julgamento_inicio": None, "data_julgamento_fim": None, "pesquisa": "dano moral",
    "tipo": None, "numero_processo": None, "relator": None, "orgao_julgador": None, "orgao_julgador_colegiado": None,
    "classe": None, "instancia": None, "termo_exato": False, "paginas": None,
}


def test_pasta_com_o_tipo_padrao_antigo_continua_so_com_as_ementas(tmp_path):
    """A pasta gravada com o ``tipo`` vazio de antes, que era só ``EMENTA``, é a de ``tipo=["EMENTA"]``.

    A coleta com o padrão novo (ementa e acórdão) é recusada, em vez de juntar as páginas só de ementas às de
    ementas e acórdãos; com ``tipo=["EMENTA"]``, a pasta continua. A identidade leva o tamanho de página da época,
    que o raspador de hoje recusa (``tests/test_tamanho_da_pagina_contract.py``).
    """
    paginas_de_10 = {"tamanho_pagina": 10}
    pasta = tmp_path / "coleta"
    retomada = Retomada(pasta, {"tribunal": "TJRO", "metodo": "cjsg", "busca": BUSCA_ANTES_DA_1330}, None)
    retomada.gravar(1, pd.DataFrame({"processo": ["1"]}), None)
    retomada.fechar()

    padrao = InputCJSGTJRO(pesquisa="dano moral", retomada=pasta)
    with (
        pytest.raises(PastaRecusadaError, match="tipo"),
        abrir_retomada(padrao, tribunal="TJRO", metodo="cjsg", identidade=paginas_de_10),
    ):
        pass
    so_ementas = InputCJSGTJRO(pesquisa="dano moral", tipo=["EMENTA"], retomada=pasta)
    with abrir_retomada(so_ementas, tribunal="TJRO", metodo="cjsg", identidade=paginas_de_10) as continuada:
        assert continuada is not None
        assert set(continuada.gravadas()) == {1}
