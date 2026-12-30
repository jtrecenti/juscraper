"""Integração dos downloads de acórdão do TJSP, pelo ``cd_acordao`` do cjsg e pela movimentação do processo.

Os códigos e processos são os dos samples de ``test_acordao_cjsg_contract.py``
e de ``test_acordao_contract.py``: o acórdão 20401626 e os processos
1502870-48.2020.8.26.0161 (a apelação, julgada em 21/09/2026) e
1041967-28.2025.8.26.0100 (os embargos, com o acórdão de 25/11/2026 ainda no
incidente).
"""
from pathlib import Path

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjsp.client import TJSPScraper
from tests._baixar_um import baixar_um

pytestmark = pytest.mark.integration

CD_ACORDAO, CD_FORO = "20401626", "0"
CNJ_APELACAO = "1502870-48.2020.8.26.0161"
CNJ_EMBARGOS = "1041967-28.2025.8.26.0100"


def test_baixar_acordao_numa_sessao_nova_sem_login(tmp_path):
    """Sessão recém-criada, sem passar pelo cjsg: o ``casChecked`` basta para o PDF vir (#714)."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    caminho = Path(baixar_um(scraper.baixar_acordaos, cd_acordao=CD_ACORDAO, cd_foro=CD_FORO))

    assert caminho.name == f"{CD_ACORDAO}.pdf"
    assert caminho.read_bytes().startswith(b"%PDF")


def test_baixar_acordaos(tjsp: TJSPScraper, tmp_path):
    cjsg = pd.DataFrame({"cd_acordao": [CD_ACORDAO], "cd_foro": [CD_FORO]})

    resultado = tjsp.baixar_acordaos(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_de_monocraticas(tjsp: TJSPScraper, tmp_path):
    """O ``cd_acordao`` da monocrática baixa o PDF dela pela mesma rota (#1342)."""
    cjsg = tjsp.cjsg(
        "recurso", paginas=1, tipo_decisao="monocratica",
        data_julgamento_inicio="01/05/2021", data_julgamento_fim="30/06/2021",
    ).head(2)

    resultado = tjsp.baixar_acordaos(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None, None]
    assert all(Path(caminho).read_bytes().startswith(b"%PDF") for caminho in resultado["caminho_acordao"])


def test_baixar_acordao_por_processo(tjsp: TJSPScraper, tmp_path):
    caminho = baixar_um(
        tjsp.baixar_acordaos_por_processo, str(tmp_path), processo=CNJ_EMBARGOS, data_julgamento="25/11/2026"
    )

    assert Path(caminho).read_bytes().startswith(b"%PDF")


def test_baixar_acordaos_por_processo(tjsp: TJSPScraper, tmp_path):
    cjsg = pd.DataFrame({"processo": [CNJ_APELACAO], "data_julgamento": ["21/09/2026"]})

    resultado = tjsp.baixar_acordaos_por_processo(cjsg, diretorio=str(tmp_path))

    assert resultado["motivo_falha"].tolist() == [None]
    assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
