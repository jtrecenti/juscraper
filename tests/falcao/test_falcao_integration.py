"""Testes de integracao (rede real) para o agregador Falcao.

Rodam so com ``pytest -m integration``. O backend impoe rate limit por IP e,
estourada a janela, bloqueia por horas (429 com
``x-rate-limit-retry-after-seconds``); so libera paginas de tamanho 5 ou 10
para usuario nao autenticado. Por isso estes testes usam ``paginas=1`` e
``sleep_time`` folgado, numa instância só por módulo, e as buscas repetidas
entre testes saem de fixtures de módulo. O marker ``anti_bot``
converte o bloqueio do WAF (CloudFront) em xfail, porque ele depende do IP do
cliente.
"""
import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.aggregators.falcao.client import FalcaoScraper
from juscraper.aggregators.falcao.schemas import ORDENACOES

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


@pytest.fixture(scope="module")
def scraper() -> FalcaoScraper:
    return jus.scraper("falcao", verbose=0, sleep_time=1.5)


@pytest.fixture(scope="module")
def acordaos_dano_moral(scraper: FalcaoScraper) -> pd.DataFrame:
    return scraper.listar_decisoes("dano moral", paginas=1, tamanho_pagina=10)


@pytest.fixture(scope="module")
def sentencas_horas_extras(scraper: FalcaoScraper) -> pd.DataFrame:
    return scraper.listar_decisoes("horas extras", paginas=1, colecao="sentencas")


@pytest.fixture(scope="module")
def decisoesmonocraticas_horas_extras(scraper: FalcaoScraper) -> pd.DataFrame:
    return scraper.listar_decisoes("horas extras", paginas=1, colecao="decisoesmonocraticas")


class TestFalcaoIntegration:
    @pytest.fixture(autouse=True)
    def setup(self, scraper: FalcaoScraper):
        self.scraper = scraper

    def test_busca_simples(self, acordaos_dano_moral):
        df = acordaos_dano_moral
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
        assert {"processo", "colecao", "tribunal", "classe_sigla"}.issubset(df.columns)
        assert (df["colecao"] == "acordaos").all()
        assert not [c for c in df.columns if c.startswith("highlight")]

    def test_ementa_presente_e_sem_html_em_acordaos(self, acordaos_dano_moral):
        df = acordaos_dano_moral
        ementas = df["ementa"].dropna()
        assert len(ementas) > 0
        assert not ementas.str.contains(r"<\w+[^>]*>", regex=True).any()

    @pytest.mark.parametrize(
        "colecao",
        ["sentencas", "decisoesmonocraticas", "precedentes", "recursorevista"],
    )
    def test_outras_colecoes(self, colecao):
        df = self.scraper.listar_decisoes("trabalho", paginas=1, colecao=colecao)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
        assert (df["colecao"] == colecao).all()
        assert df["processo"].notna().all()
        assert df["processo"].is_unique

    @pytest.mark.parametrize("colecao", ["sentencas", "decisoesmonocraticas"])
    def test_relator_preenchido_em_juiz_singular(self, request, colecao):
        df = request.getfixturevalue(f"{colecao}_horas_extras")
        assert df["relator"].notna().all()
        assert (df["relator"] != "").all()

    def test_classe_sigla_serve_de_filtro(self, sentencas_horas_extras):
        df = sentencas_horas_extras
        sigla = df["classe_sigla"].dropna().iloc[0]
        filtrado = self.scraper.listar_decisoes("horas extras", paginas=1, colecao="sentencas", classe=sigla)
        assert len(filtrado) > 0
        assert (filtrado["classe_sigla"] == sigla).all()

    def test_filtro_tribunal(self):
        df = self.scraper.listar_decisoes("recurso", paginas=1, tribunais="TST")
        assert len(df) > 0
        assert (df["tribunal"] == "TST").all()

    def test_filtro_tem_ementa(self):
        """``tem_ementa=True`` traz só documentos com ementa (com ``temEmenta=true``, o backend dava 0)."""
        df = self.scraper.listar_decisoes("dano moral", paginas=1, tem_ementa=True)
        assert len(df) > 0
        assert df["ementa"].notna().all()

    def test_filtro_somente_ementa(self):
        """A busca só nas ementas traz resultados com ementa (sem ``temEmenta=S``, o backend dava 0)."""
        df = self.scraper.listar_decisoes("dano moral", paginas=1, somente_ementa=True)
        assert len(df) > 0
        assert df["ementa"].notna().all()

    def test_filtro_data_juntada(self):
        df = self.scraper.listar_decisoes(
            "trabalho",
            paginas=1,
            data_juntada_inicio="2023-01-01",
            data_juntada_fim="2023-01-31",
        )
        assert len(df) > 0

    def test_filtro_data_juntada_fim_sozinho(self):
        """O backend rejeita ``dataFim`` sem ``dataInicio``; o client envia um piso."""
        df = self.scraper.listar_decisoes("trabalho", paginas=1, data_juntada_fim="2020-12-31")
        assert len(df) > 0
        datas = pd.to_datetime(df["data_juntada"], format="%d/%m/%Y")
        assert (datas <= pd.Timestamp("2020-12-31")).all()

    @pytest.mark.parametrize("ordenacao", ORDENACOES)
    def test_ordenacao_explicita_com_data(self, ordenacao):
        """``ordenacao`` com data de juntada passa (em 05/12/2026, o 400 passageiro parecia recusá-la)."""
        df = self.scraper.listar_decisoes(
            "dano moral", paginas=1, tamanho_pagina=5, ordenacao=ordenacao,
            data_juntada_inicio="2024-03-01", data_juntada_fim="2024-03-31",
        )
        assert len(df) == 5
        datas = pd.to_datetime(df["data_juntada"], format="%d/%m/%Y")
        assert datas.between(pd.Timestamp("2024-03-01"), pd.Timestamp("2024-03-31")).all()
        if ordenacao == "menos_recente":
            assert datas.is_monotonic_increasing
        elif ordenacao == "mais_recente":
            assert datas.is_monotonic_decreasing

    def test_coleta_com_retomada(self, tmp_path, mocker):
        """A coleta com ``retomada`` (que manda ``menos_recente``) e data; repetida, sai da pasta sem pedido."""
        filtros = {"paginas": range(1, 3), "tamanho_pagina": 5, "retomada": tmp_path / "coleta",
                   "data_juntada_inicio": "2024-03-01", "data_juntada_fim": "2024-03-31"}
        primeira = self.scraper.listar_decisoes("dano moral", **filtros)
        assert len(primeira) == 10
        # O id do documento, e não o processo: um processo pode ter dois acórdãos juntados no mesmo dia.
        assert primeira["idDocumentoAcordao"].is_unique

        pedidos = mocker.spy(requests.Session, "send")
        segunda = self.scraper.listar_decisoes("dano moral", **filtros)
        assert pedidos.call_count == 0
        pd.testing.assert_frame_equal(primeira, segunda)

    def test_coleta_integral_acima_de_200_documentos_divide_por_data(self):
        """O backend recusa a página além do 200º documento (05/12/2026): a coleta integral divide por data.

        Uma busca que passa um pouco de 200 (medido em 05/12/2026: 153 de 04 a 06/03/2024 e 204 até o dia 7),
        para gastar o mínimo da cota: cerca de 23 pedidos.
        """
        with pytest.warns(UserWarning, match="dividida por data_juntada"):
            df = self.scraper.listar_decisoes(
                "dano moral", tribunais="TST", data_juntada_inicio="2024-03-04", data_juntada_fim="2024-03-07",
            )
        assert len(df) > 200
        assert df["idDocumentoAcordao"].is_unique
        datas = pd.to_datetime(df["data_juntada"], format="%d/%m/%Y")
        assert datas.between("2024-03-04", "2024-03-07").all()

    def test_paginacao_tamanho_10(self, acordaos_dano_moral):
        assert len(acordaos_dano_moral) == 10

    def test_download_e_parse(self, tmp_path):
        pasta = self.scraper.listar_decisoes_download(
            "dano moral", paginas=1, diretorio=str(tmp_path)
        )
        df = self.scraper.listar_decisoes_parse(pasta)
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0
