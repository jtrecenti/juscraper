"""``diretorio`` com ``retomada`` nos ``*_download`` do eSAJ levanta ``ValueError``, sem pedido.

Antes, a ``retomada`` levava o resultado para a pasta dela e o ``diretorio``
ficava vazio, sem aviso. A mensagem é a do ``listar_decisoes_download`` do
Falcão. O ``responses`` sem nada registrado recusa qualquer pedido, e nenhuma
das duas pastas é criada.
"""

import re

import pytest
import responses

import juscraper as jus
from tests._helpers import datas_da_fonte

MENSAGEM = f"^{re.escape('Use retomada ou diretorio, não os dois: a retomada já define onde gravar.')}$"

CNJ = "0000564-95.2025.8.26.0068"

BUSCAS = [
    *((sigla, "cjsg_download") for sigla in ("tjsp", "tjac", "tjal", "tjam", "tjce", "tjms")),
    *((sigla, "cjpg_download") for sigla in ("tjsp", "tjms")),
]


def _recusa_sem_pedido(chamar, tmp_path) -> None:
    diretorio, retomada = tmp_path / "html", tmp_path / "coleta"
    with responses.RequestsMock(), pytest.raises(ValueError, match=MENSAGEM):
        chamar(diretorio=diretorio, retomada=retomada)
    assert not diretorio.exists()
    assert not retomada.exists()


@pytest.mark.parametrize(("sigla", "metodo"), BUSCAS)
def test_busca_recusa_diretorio_com_retomada(sigla, metodo, tmp_path):
    raspador = jus.scraper(sigla, download_path=str(tmp_path / "download"))
    _recusa_sem_pedido(lambda **pastas: getattr(raspador, metodo)("dano moral", paginas=1, **pastas), tmp_path)


@pytest.mark.parametrize("metodo", ["cjsg_download", "cjpg_download"])
@pytest.mark.parametrize("fonte", ["eproc", "ambos"])
def test_tjsp_com_eproc_recusa_diretorio_com_retomada(metodo, fonte, tmp_path):
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"))
    dias = {"data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "02/12/2026"}
    datas = datas_da_fonte(metodo, fonte, dias)
    _recusa_sem_pedido(lambda **pastas: getattr(tjsp, metodo)("dano moral", fonte=fonte, **datas, **pastas), tmp_path)


CONSULTAS = [
    (sigla, metodo)
    for sigla in ("tjsp", "tjac", "tjal", "tjam", "tjce", "tjms") for metodo in ("cpopg_download", "cposg_download")
]


@pytest.mark.parametrize(("sigla", "metodo"), CONSULTAS)
def test_consulta_recusa_diretorio_com_retomada(sigla, metodo, tmp_path):
    """No ``cpopg_download``, sem ``download_pecas=True``, que leva os PDFs para ``diretorio``."""
    raspador = jus.scraper(sigla, download_path=str(tmp_path / "download"))
    _recusa_sem_pedido(lambda **pastas: getattr(raspador, metodo)(CNJ, **pastas), tmp_path)
