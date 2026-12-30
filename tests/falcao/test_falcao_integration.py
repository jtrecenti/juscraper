"""Testes de integracao (rede real) para o agregador Falcao.

Rodam so com ``pytest -m integration``. O backend impoe rate limit por IP e,
estourada a janela, bloqueia por horas (429 com
``x-rate-limit-retry-after-seconds``); so libera paginas de tamanho 5 ou 10
para usuario nao autenticado. Por isso estes testes usam ``paginas=1`` e
``sleep_time`` folgado, numa instância só por módulo, e as buscas repetidas
entre testes saem de fixtures de módulo. Os filtros de seleção (``relator``,
``orgao_julgador``, ``prioridade`` e ``fase_processual``) vão pelo
``listar_decisoes_download``, que guarda a resposta crua: um pedido dá o total
(``quantidadeTotal``), comparado com o da busca sem o filtro, e a página 1,
conferida contra a coluna. Os valores são os da auditoria de 17/12/2026
(#1127). A busca tem janela de juntada curta (:data:`SEMANA`, :data:`DIA`)
porque a contagem para em 10000: sem ela, o total com o filtro também batia
no teto. O marker ``anti_bot``
converte o bloqueio do WAF (CloudFront) em xfail, porque ele depende do IP do
cliente.
"""
import json
from pathlib import Path

import pandas as pd
import pytest
import requests

import juscraper as jus
from juscraper.aggregators.falcao.client import FalcaoScraper
from juscraper.aggregators.falcao.parse import RESPOSTA
from juscraper.aggregators.falcao.schemas import ORDENACOES

pytestmark = [pytest.mark.integration, pytest.mark.anti_bot]


@pytest.fixture(scope="module")
def scraper() -> FalcaoScraper:
    return jus.scraper("falcao", verbose=0, sleep_time=1.5)


SEMANA = {"data_juntada_inicio": "2024-03-04", "data_juntada_fim": "2024-03-08"}
DIA = {"data_juntada_inicio": "2024-03-05", "data_juntada_fim": "2024-03-05"}


def _total(pasta: str | Path) -> int:
    """O total da página gravada em ``pasta`` (para em 10000); 0 sem página, que o download apaga quando vazia."""
    arquivos = list(Path(pasta).rglob("*.json"))
    if not arquivos:
        return 0
    total = RESPOSTA.n_resultados(json.loads(arquivos[0].read_text(encoding="utf-8")))
    assert total is not None
    return total


@pytest.fixture(scope="module")
def pasta_dano_moral(scraper: FalcaoScraper, tmp_path_factory: pytest.TempPathFactory) -> str:
    """Página 1 dos acórdãos de "dano moral", crua, pelo ``listar_decisoes_download``."""
    diretorio = tmp_path_factory.mktemp("dano_moral")
    return scraper.listar_decisoes_download(
        "dano moral", paginas=1, tamanho_pagina=10, diretorio=str(diretorio), **SEMANA,
    )


@pytest.fixture(scope="module")
def acordaos_dano_moral(scraper: FalcaoScraper, pasta_dano_moral: str) -> pd.DataFrame:
    return scraper.listar_decisoes_parse(pasta_dano_moral)


@pytest.fixture(scope="module")
def pasta_sentencas_horas_extras(scraper: FalcaoScraper, tmp_path_factory: pytest.TempPathFactory) -> str:
    diretorio = tmp_path_factory.mktemp("sentencas_horas_extras")
    return scraper.listar_decisoes_download(
        "horas extras", paginas=1, colecao="sentencas", diretorio=str(diretorio), **DIA,
    )


@pytest.fixture(scope="module")
def sentencas_horas_extras(scraper: FalcaoScraper, pasta_sentencas_horas_extras: str) -> pd.DataFrame:
    return scraper.listar_decisoes_parse(pasta_sentencas_horas_extras)


@pytest.fixture(scope="module")
def decisoesmonocraticas_horas_extras(scraper: FalcaoScraper) -> pd.DataFrame:
    return scraper.listar_decisoes("horas extras", paginas=1, colecao="decisoesmonocraticas")


def _confere_inteiro_teor(df: pd.DataFrame) -> None:
    """``inteiro_teor`` em todas as linhas, sem tag, sem imagem em base64 e sem o ``<![CDATA[`` do TST (#1331)."""
    textos = df["inteiro_teor"]
    assert textos.notna().all()
    assert not textos.str.contains(r"<\w+[^>]*>|base64|CDATA|\]\]>", regex=True).any()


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

    def test_inteiro_teor_em_texto_em_acordaos(self, acordaos_dano_moral):
        _confere_inteiro_teor(acordaos_dano_moral)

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
        if colecao != "precedentes":
            _confere_inteiro_teor(df)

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

    def test_filtro_relator(self, pasta_dano_moral, tmp_path):
        """A relatora da auditoria de 17/12/2026; a página 1 só traz acórdãos dela."""
        relatora = "DULCE MARIA SOLER GOMES RIJO"
        pasta = self.scraper.listar_decisoes_download(
            "dano moral", paginas=1, tamanho_pagina=10, relator=relatora, diretorio=str(tmp_path), **SEMANA,
        )
        assert 0 < _total(pasta) < _total(pasta_dano_moral)
        assert set(self.scraper.listar_decisoes_parse(pasta)["relator"]) == {relatora}

    def test_filtro_orgao_julgador(self, pasta_dano_moral, tmp_path):
        """Nos acórdãos, o órgão julgador é a turma (``turma``, em caixa alta em parte dos TRTs e "03ª" no TRT3)."""
        pasta = self.scraper.listar_decisoes_download(
            "dano moral", paginas=1, tamanho_pagina=10, orgao_julgador="3ª Turma", diretorio=str(tmp_path), **SEMANA,
        )
        assert 0 < _total(pasta) < _total(pasta_dano_moral)
        assert set(self.scraper.listar_decisoes_parse(pasta)["turma"].str.upper().str.lstrip("0")) == {"3ª TURMA"}

    def test_turma_sem_o_zero_traz_a_do_trt3(self, tmp_path):
        """O TRT3 escreve "01ª Turma", e o TRT18, "1ª TURMA": o nome sem o zero traz as duas grafias (#1539)."""
        pasta = self.scraper.listar_decisoes_download(
            "dano moral", paginas=1, tamanho_pagina=10, tribunais=["TRT3", "TRT18"],
            orgao_julgador="1ª TURMA", diretorio=str(tmp_path), **SEMANA,
        )
        assert set(self.scraper.listar_decisoes_parse(pasta)["turma"]) == {"01ª Turma", "1ª TURMA"}

    def test_filtro_prioridade(self, pasta_dano_moral, tmp_path):
        """O valor é o rótulo do site, "Acidente de Trabalho"; cada documento traz a lista de prioridades."""
        pasta = self.scraper.listar_decisoes_download(
            "dano moral", paginas=1, tamanho_pagina=10, prioridade="Acidente de Trabalho", diretorio=str(tmp_path),
            **SEMANA,
        )
        assert 0 < _total(pasta) < _total(pasta_dano_moral)
        prioridades = self.scraper.listar_decisoes_parse(pasta)["prioridades"]
        assert len(prioridades) > 0
        assert all("Acidente de Trabalho" in lista for lista in prioridades)

    def test_filtro_fase_processual(self, pasta_sentencas_horas_extras, tmp_path):
        """O backend usa os códigos ``CO``, ``EX``, ``LIQ`` e ``ARQ``, e a fase só existe nas sentenças (17/12/2026)."""
        pasta = self.scraper.listar_decisoes_download(
            "horas extras", paginas=1, colecao="sentencas", fase_processual="EX", diretorio=str(tmp_path), **DIA,
        )
        assert 0 < _total(pasta) < _total(pasta_sentencas_horas_extras)
        assert set(self.scraper.listar_decisoes_parse(pasta)["faseProcessual"]) == {"Execução"}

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


def test_contagem_por_tribunal_soma_o_total_da_busca(scraper, tmp_path):
    """A soma dos tribunais é o total da busca; e a contagem só com o fim do período, que leva o piso, traz números."""
    dia = {"data_juntada_inicio": "2024-03-04", "data_juntada_fim": "2024-03-04"}
    contagem = scraper.contar_por_tribunal("dano moral", **dia)
    busca = scraper.listar_decisoes_download("dano moral", paginas=1, diretorio=tmp_path, **dia)
    assert contagem["n"].sum() == _total(busca)
    assert scraper.contar_por_tribunal(data_juntada_fim="2020-12-31")["n"].sum() > 0


def test_contagem_por_tribunal_filtra_a_colecao_e_o_periodo(scraper):
    """O TST não tem sentenças, e o começo do período tira documentos da contagem."""
    marco = scraper.contar_por_tribunal(
        colecao="sentencas", data_juntada_inicio="2024-03-01", data_juntada_fim="2024-03-31"
    ).set_index("tribunal")["n"]
    fim_de_marco = scraper.contar_por_tribunal(
        colecao="sentencas", data_juntada_inicio="2024-03-25", data_juntada_fim="2024-03-31"
    ).set_index("tribunal")["n"]
    assert marco["TST"] == 0
    assert 0 < fim_de_marco.sum() < marco.sum()


def test_nome_em_outra_caixa_e_sem_acento_traz_o_mesmo_total(scraper, tmp_path):
    """O backend dá zero ao relator sem acento e à classe em minúsculas: a lista do site os leva à grafia dela."""
    dia = {"data_juntada_inicio": "2024-03-04", "data_juntada_fim": "2024-03-04"}
    exato, digitado = (
        _total(scraper.listar_decisoes_download("dano moral", paginas=1, diretorio=tmp_path, **dia, **filtros))
        for filtros in (
            {"relator": "Emerson José Alves Lage", "classe": "ROT"},
            {"relator": "emerson jose alves lage", "classe": "rot"},
        )
    )
    assert 0 < exato == digitado
