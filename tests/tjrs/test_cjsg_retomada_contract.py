"""Contrato da retomada no ``cjsg`` do TJRS com a pasta de uma versão anterior."""
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import gravar_meta_da_retomada
from tests.tjrs._cjsg_contract import _add_page

#: A busca que a 0.7.0 gravava, sem ``buscar_em``: uma cópia fixa, porque a pasta daquela versão não muda.
BUSCA_DA_0_7_0: dict[str, object] = {
    "data_publicacao_inicio": None, "data_publicacao_fim": None,
    "data_julgamento_inicio": "01/03/2016", "data_julgamento_fim": "31/03/2016",
    "pesquisa": "dano moral", "classe": None, "assunto": None, "orgao_julgador": None,
    "relator": None, "tipo_processo": None, "secao": None,
    "paginas": {"inicio": 1, "fim": 2, "passo": 1},
}


@responses.activate
def test_pasta_gravada_sem_buscar_em_pela_0_7_0_retoma_so_a_busca_na_ementa(tmp_path):
    """A 0.7.0 só procurava na ementa: a mesma busca continua, e a no inteiro teor é outra."""
    datas = {"data_julgamento_inicio": "01/03/2016", "data_julgamento_fim": "31/03/2016"}
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.json", **datas)
    tjrs = jus.scraper("tjrs")
    antes = tjrs.cjsg("dano moral", paginas=1, retomada=tmp_path, **datas)
    gravar_meta_da_retomada(tmp_path, "identidade", {"tribunal": "TJRS", "metodo": "cjsg", "busca": BUSCA_DA_0_7_0})

    depois = tjrs.cjsg("dano moral", paginas=1, retomada=tmp_path, **datas)

    assert len(depois) == len(antes) > 0
    assert len(responses.calls) == 1
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: buscar_em"):
        tjrs.cjsg("dano moral", paginas=1, retomada=tmp_path, buscar_em="inteiro_teor", **datas)
