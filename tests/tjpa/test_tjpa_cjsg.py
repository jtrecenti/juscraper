"""Integration tests for the TJPA scraper."""
import time
import warnings
from datetime import date

import pandas as pd
import pytest
import requests

from juscraper.courts.tjpa.client import TJPAScraper
from juscraper.courts.tjpa.download import _RESPOSTA, MAX_RESULTS, build_cjsg_payload, post_cjsg
from juscraper.courts.tjpa.schemas import InputCJSGTJPA
from juscraper.courts.tjpa.subdivisao import Pedaco, pedacos_do_dia
from juscraper.utils.divisao import ForaDasListas
from tests._cjsg_integracao import CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1
from tests.fixtures.capture._util import request_fn_da_sessao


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

    # Filtros conferidos na auditoria de 17/12/2026 (#1127): o total (``data.totalElements``) cai em relação ao
    # da mesma busca sem o filtro, e a página 1 com o filtro só traz o valor na coluna. O termo é "pix", que fica
    # abaixo do teto de 10.000 da contagem (1.442 em 18/12/2026), sem janela de data, que perde as monocráticas.

    @pytest.fixture(scope="class")
    @classmethod
    def total_pix(cls, scraper: TJPAScraper) -> int:
        return total_da_pagina_1(_RESPOSTA, scraper.cjsg_download("pix", paginas=1))

    def test_filtro_relator(self, scraper: TJPAScraper, total_pix: int):
        relator = "LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES"
        com = scraper.cjsg_download("pix", paginas=1, relator=relator)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["relator"].str.upper()) == {relator}

    def test_relator_orgao_e_classe_pelo_nome_da_opcao(self, scraper: TJPAScraper):
        """Sem acento e em minúsculas, o nome vai como o catálogo o escreve e dá o total do valor exato."""
        exato = scraper.cjsg_download(
            "pix", paginas=1, relator="LUANA DE NAZARETH AMARAL HENRIQUES SANTALICES",
            orgao_julgador_colegiado="2ª Turma de Direito Privado", classe="apelação cível",
        )
        digitado = scraper.cjsg_download(
            "pix", paginas=1, relator="luana de nazareth amaral henriques santalices",
            orgao_julgador_colegiado="2a turma de direito privado", classe="apelação cível",
        )
        assert total_da_pagina_1(_RESPOSTA, digitado) == total_da_pagina_1(_RESPOSTA, exato) > 0

    def test_filtro_orgao_julgador_colegiado(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, orgao_julgador_colegiado="2ª Turma de Direito Privado")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["orgao_julgador_colegiado"]) == {"2ª Turma de Direito Privado"}

    def test_filtro_classe(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, classe="apelação cível")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["classe"].str.upper()) == {"APELAÇÃO CÍVEL"}

    def test_filtro_assunto(self, scraper: TJPAScraper, total_pix: int):
        """O processo tem vários assuntos; o pedido é um deles."""
        com = scraper.cjsg_download("pix", paginas=1, assunto="Perdas e Danos")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assuntos = scraper.cjsg_parse(com)["assunto"]
        assert len(assuntos) > 0
        assert assuntos.str.contains("Perdas e Danos", na=False).all()

    def test_filtro_tipo(self, scraper: TJPAScraper, total_pix: int):
        com = scraper.cjsg_download("pix", paginas=1, tipo=["decisão monocrática"])
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_pix
        assert set(scraper.cjsg_parse(com)["tipo"]) == {"Decisão Monocrática"}

    def test_filtro_origem(self, scraper: TJPAScraper, total_pix: int):
        """O padrão é só o Tribunal de Justiça; somar as turmas recursais faz o total subir.

        As turmas recursais têm poucos acórdãos com "pix" (a auditoria achou 1), e a página 1 pode vir só do
        Tribunal de Justiça: a página confere que cada origem é uma das pedidas.
        """
        origens = ["tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais"]
        com = scraper.cjsg_download("pix", paginas=1, origem=origens)
        assert total_da_pagina_1(_RESPOSTA, com) > total_pix
        origens_da_pagina = scraper.cjsg_parse(com)["origem"]
        assert len(origens_da_pagina) > 0
        assert set(origens_da_pagina.str.lower()) <= set(origens)


def _total(payload: dict) -> int:
    """Total que o BFF informa para o corpo cru, sem a validação do juscraper."""
    resposta = post_cjsg(request_fn_da_sessao(requests.Session()), payload)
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


_DIA_1970 = {"data_julgamento_inicio": "1970-01-01", "data_julgamento_fim": "1970-01-01"}


@pytest.mark.integration
def test_dia_1970_sai_sem_data_de_julgamento():
    """A decisão do dia 01/01/1970, a data ausente do índice, sai com ``data_julgamento`` vazia (18/12/2026)."""
    df = TJPAScraper().cjsg("", paginas=1, **_DIA_1970)

    assert len(df) == 100
    assert df["data_julgamento"].isna().all()
    assert df["data_documento"].notna().all()


@pytest.mark.integration
def test_dia_1970_subdividido_em_pedacos_abaixo_do_teto():
    """Sentinela da subdivisão: as facetas do dia 01/01/1970 partem o Tribunal de Justiça abaixo do teto.

    Só conta, sem baixar as listas: o dia inteiro, e os relatores e órgãos
    acima do teto (5 pedidos em 18/12/2026, para 118.505 decisões em 107
    pedaços). Se falhar, o portal mudou as facetas ou o filtro: rever
    ``tjpa/subdivisao.py``.
    """
    sessao = request_fn_da_sessao(requests.Session())
    pedidos: list[InputCJSGTJPA] = []

    def pedir(filtros: InputCJSGTJPA) -> dict:
        if pedidos:
            time.sleep(1)
        pedidos.append(filtros)
        pagina: dict = post_cjsg(sessao, build_cjsg_payload(filtros, pagina_0based=0)).json()
        return pagina

    inp = InputCJSGTJPA(pesquisa="")
    primeira = pedir(inp.model_copy(update=_DIA_1970))
    relatores = primeira["data"]["facets"]["relatores"]

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        itens = pedacos_do_dia(inp, date(1970, 1, 1), primeira, pedir=pedir, teto=MAX_RESULTS)
    pedacos = [item for item in itens if isinstance(item, Pedaco)]
    fora = [item for item in itens if isinstance(item, ForaDasListas)]

    assert primeira["data"]["excedeuLimiteTecnico"] is True
    assert len(pedidos) <= 10
    assert all(pedaco.contagem is not None and pedaco.contagem < MAX_RESULTS for pedaco in pedacos)
    # A classe deixa de fora poucas decisões (as de fora das 10 classes mais frequentes, 21 em 18/12/2026).
    assert all(item.n is not None and item.n < 1_000 for item in fora)
    soma = sum(pedaco.contagem or 0 for pedaco in pedacos)
    assert soma > 100_000
    assert soma >= 0.999 * sum(relator["count"] for relator in relatores)
