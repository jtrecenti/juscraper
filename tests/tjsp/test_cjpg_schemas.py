"""Os schemas do cjpg do TJSP são os do eSAJ, com o que só o TJSP tem."""
from juscraper.courts._esaj import schemas as schemas_esaj
from juscraper.courts.tjsp import schemas as schemas_tjsp


def test_schemas_do_tjsp_sao_os_do_esaj():
    # Os do TJSP acrescentam aos do eSAJ o limite de ``pesquisa``, o ``fonte`` e as colunas do eproc.
    assert issubclass(schemas_tjsp.InputCJPGTJSP, schemas_esaj.InputCJPGEsaj)
    assert issubclass(schemas_tjsp.OutputCJPGTJSP, schemas_esaj.OutputCJPGEsaj)
