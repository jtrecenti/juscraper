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
def test_pasta_de_paginas_de_10_e_recusada_so_pelo_tamanho_da_pagina(tmp_path):
    """Sem o filtro vinham todos os tipos, e isso não mudou; a página 2 de 10 não é a página 2 de 100 (#1458)."""
    _add_page("dano moral", 1, "cjsg/results_normal_page_01.html")
    tjsc = jus.scraper("tjsc")
    tjsc.cjsg("dano moral", paginas=1, retomada=tmp_path)
    gravar_meta_da_retomada(tmp_path, "identidade", {"tribunal": "TJSC", "metodo": "cjsg", "busca": BUSCA_ANTERIOR})

    with pytest.raises(PastaRecusadaError, match=r"\(parâmetros que diferem: tamanho_pagina \(10 na pasta, 100 agora"):
        tjsc.cjsg("dano moral", paginas=1, retomada=tmp_path)

    assert len(responses.calls) == 1
