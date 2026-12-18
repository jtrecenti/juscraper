"""Integration tests for the TJPA scraper."""
import pandas as pd
import pytest
import requests

from juscraper.courts.tjpa.client import TJPAScraper
from juscraper.courts.tjpa.download import build_cjsg_payload, post_cjsg
from juscraper.courts.tjpa.exceptions import FiltroDeDataIncompletoWarning
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from tests._cjsg_integracao import CJSGComum


@pytest.mark.integration
class TestCJSGTJPA(CJSGComum):
    """Tests for cjsg of TJPA."""

    raspador = TJPAScraper
    colunas_minimas = ("processo", "ementa", "relator", "data_julgamento")

    def test_filtro_data(self, scraper: TJPAScraper):
        """Date filter works."""
        df = scraper.cjsg(
            "direito",
            data_julgamento_inicio="2024-01-01",
            data_julgamento_fim="2024-06-30",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0


def _pedir(metodo: str, url: str, **kwargs) -> requests.Response:
    """O ``request_fn`` de :func:`post_cjsg` sem as tentativas do perfil, que não importam à sentinela."""
    kwargs.pop("perfil")
    return requests.request(metodo, url, timeout=60, **kwargs)


def _total(payload: dict) -> int:
    """Total que o BFF informa para o corpo cru, sem a validação do juscraper."""
    resposta = post_cjsg(_pedir, payload)
    resposta.raise_for_status()
    return int(resposta.json()["data"]["totalElements"])


def _corpo(**campos) -> dict:
    corpo = build_cjsg_payload(InputCJSGTJPA(pesquisa="dano moral"), pagina_0based=0)
    corpo.update(size=1, **campos)
    return corpo


_TR = ["turmas recursais dos juizados especiais"]
_MONOCRATICA = ["decisão monocrática"]


@pytest.mark.integration
def test_conduta_monocraticas_sem_data_de_julgamento():
    """Sentinela da conduta que ``InputCJSGTJPA._avisa_dos_filtros_de_data`` avisa (18/12/2026).

    As monocráticas desde 2022 têm o julgamento em 01/01/1970 no índice, e a
    busca só delas a partir de 2023 volta vazia. Se falhar, o portal mudou:
    rever a recusa e os avisos de ``tjpa/schemas.py``.
    """
    sem_data = _total(_corpo(origem=_TR, tipo=_MONOCRATICA))
    em_1970 = _total(_corpo(
        origem=_TR, tipo=_MONOCRATICA, dataJulgamentoInicio="1970-01-01", dataJulgamentoFim="1970-01-01",
    ))
    desde_2023 = _total(_corpo(tipo=_MONOCRATICA, dataJulgamentoInicio="2023-01-01", dataJulgamentoFim="2025-12-31"))

    assert desde_2023 == 0
    assert em_1970 > sem_data / 2


@pytest.mark.integration
def test_conduta_data_de_publicacao_rara_e_valores_sem_acento():
    """Sentinela: poucos acórdãos têm data de publicação, e ``tipo`` sem acento dá zero (18/12/2026)."""
    julgados = _total(_corpo(tipo=["acórdão"], dataJulgamentoInicio="2025-10-01", dataJulgamentoFim="2025-10-31"))
    publicados = _total(_corpo(tipo=["acórdão"], dataPublicacaoInicio="2025-10-01", dataPublicacaoFim="2025-10-31"))
    sem_acento = _total(_corpo(tipo=["acordao"]))

    assert publicados * 10 < julgados
    assert sem_acento == 0


@pytest.mark.integration
def test_cjsg_filtro_de_publicacao_avisa_ao_vivo():
    with pytest.warns(FiltroDeDataIncompletoWarning, match="publicação"):
        df = TJPAScraper().cjsg(
            "dano moral", paginas=1, data_publicacao_inicio="2026-03-01", data_publicacao_fim="2026-03-31",
        )
    assert len(df) > 0
