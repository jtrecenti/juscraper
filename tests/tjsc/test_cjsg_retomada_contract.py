"""Contrato da retomada no ``cjsg`` do TJSC com a pasta de uma versão anterior."""
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import gravar_meta_da_retomada
from tests.tjsc._cjsg_contract import _add_page

#: A busca gravada antes da #1332, sem ``tipo_documento``: uma cópia fixa, porque a pasta daquela versão não muda.
BUSCA_ANTERIOR: dict[str, object] = {
    "data_publicacao_inicio": None, "data_publicacao_fim": None,
    "data_julgamento_inicio": None, "data_julgamento_fim": None,
    "pesquisa": "dano moral", "buscar_em": "ementa", "processo": None,
    "paginas": {"inicio": 1, "fim": 2, "passo": 1},
}


@responses.activate
def test_pasta_gravada_sem_tipo_documento_retoma_so_a_busca_sem_o_filtro(tmp_path):
    """Sem o filtro vinham todos os tipos: a mesma busca continua, e a de um tipo só é outra."""
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    tjsc = jus.scraper("tjsc")
    antes = tjsc.cjsg("dano moral", paginas=1, retomada=tmp_path)
    gravar_meta_da_retomada(tmp_path, "identidade", {"tribunal": "TJSC", "metodo": "cjsg", "busca": BUSCA_ANTERIOR})

    depois = tjsc.cjsg("dano moral", paginas=1, retomada=tmp_path)

    assert len(depois) == len(antes) > 0
    assert len(responses.calls) == 1
    with pytest.raises(PastaRecusadaError, match="parâmetros que diferem: tipo_documento"):
        tjsc.cjsg("dano moral", paginas=1, retomada=tmp_path, tipo_documento="Sentenças")
