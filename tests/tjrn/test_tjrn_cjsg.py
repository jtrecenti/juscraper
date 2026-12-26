"""Integration tests for the TJRN scraper."""

from typing import Any

import pytest

from juscraper.courts.tjrn.client import TJRNScraper
from juscraper.courts.tjrn.download import _RESPOSTA, BASE_URL, build_cjsg_payload
from juscraper.courts.tjrn.schemas import InputCJSGTJRN
from tests._cjsg_integracao import TERMO, CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

MARCO_2025: dict[str, Any] = {"data_julgamento_inicio": "2025-03-01", "data_julgamento_fim": "2025-03-31", "paginas": 1}


@pytest.mark.integration
class TestCJSGTJRN(CJSGComum):
    """Tests for cjsg of TJRN."""

    raspador = TJRNScraper
    colunas_minimas = ("processo", "ementa", "relator", "tipo_decisao")

    def test_colunas_esperadas(self, pagina_1):
        """Result contains expected minimum columns, with relator and tipo_decisao filled."""
        super().test_colunas_esperadas(pagina_1)
        assert pagina_1["relator"].notna().all()
        assert set(pagina_1["tipo_decisao"]) <= {"Acórdão", "Decisão", "Sentença"}

    @pytest.mark.parametrize(
        ("decisoes", "pesquisa", "filtros"),
        [
            ("Acórdão", "dano moral", {}),
            ("Decisão", "", {}),
            ("Sentença", "", {}),
            ("Sentença", "", {"grau": "1"}),
            ("Decisão", "", {"grau": "1"}),
            ("Decisão", "", {"jurisdicoes": "TJ"}),
            ("Decisão", "", {"jurisdicoes": "TR"}),
        ],
    )
    def test_filtro_decisoes_traz_so_o_tipo_pedido(self, scraper: TJRNScraper, decisoes, pesquisa, filtros):
        """Cada valor de ``decisoes`` traz resultados, todos do tipo pedido.

        O tipo vem em ``tipo_teor`` na resposta bruta. Monocraticas e sentencas
        nao tem ementa, onde ``pesquisa`` busca: vao sem termo, por periodo.
        ``filtros`` cobre as combinacoes com grau e jurisdicao que o schema
        aceita: a sentenca no 1o grau e a monocratica nos dois graus.
        """
        brutos = scraper.cjsg_download(
            pesquisa,
            paginas=1,
            decisoes=decisoes,
            data_julgamento_inicio="2026-11-01",
            data_julgamento_fim="2026-11-20",
            **filtros,
        )
        assert isinstance(brutos, list)
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {h["_source"]["tipo_teor"] for h in hits} == {decisoes}

    @pytest.mark.parametrize("jurisdicoes", ["TJ", "TR"])
    def test_filtro_jurisdicoes_traz_so_a_jurisdicao_pedida(self, scraper: TJRNScraper, jurisdicoes):
        """Cada valor de ``jurisdicoes`` traz so colegiados da jurisdicao pedida.

        ``"TJ"`` traz orgaos do Tribunal de Justica e ``"TR"``, Turmas Recursais
        e Turma de Uniformizacao; a jurisdicao e conferida pelo ``colegiado``.
        """
        df = scraper.cjsg("dano moral", paginas=1, jurisdicoes=jurisdicoes)
        colegiados = df["colegiado"].dropna()
        assert len(colegiados) > 0
        assert all(("Turma" in c) == (jurisdicoes == "TR") for c in colegiados)
        # Busca na ementa, que so os acordaos tem: "Acórdão" existe nas duas jurisdicoes.
        assert set(df["tipo_decisao"]) == {"Acórdão"}

    @pytest.mark.parametrize(
        "filtros",
        [
            {"jurisdicoes": "TJ", "grau": "1"},
            {"jurisdicoes": "TR", "grau": "1"},
            {"decisoes": "Sentença", "grau": "2"},
            {"decisoes": "Sentença", "jurisdicoes": "TJ"},
            {"decisoes": "Sentença", "jurisdicoes": "TR"},
            {"decisoes": "Acórdão", "grau": "1"},
        ],
    )
    def test_filtros_de_graus_diferentes_voltam_vazios(self, scraper: TJRNScraper, filtros):
        """Filtros de graus diferentes voltam sem resultados no portal.

        E a prova de que ``InputCJSGTJRN`` pode recusar as combinacoes: como a
        API publica levanta ``ValidationError``, o payload vai direto pela
        sessao do scraper, sem passar pelo schema. ``"TJ"``, ``"TR"`` e
        ``"Acórdão"`` so existem no 2o grau, e ``"Sentença"`` so no 1o. Vai sem
        termo, por periodo, porque sentencas e decisoes de 1o grau nao tem
        ementa; o mesmo periodo traz resultados sem o filtro cruzado
        (``test_filtro_decisoes_traz_so_o_tipo_pedido`` e
        ``test_filtro_grau_traz_so_o_grau_pedido``).
        """
        # ``model_construct`` pula os validadores que recusam a combinacao.
        payload = build_cjsg_payload(InputCJSGTJRN.model_construct(
            pesquisa="",
            data_julgamento_inicio="01-11-2026",
            data_julgamento_fim="20-11-2026",
            **filtros,
        ))
        resp = scraper.session.post(BASE_URL, json=payload, timeout=60)
        resp.raise_for_status()
        assert resp.json()["hits"]["hits"] == []

    @pytest.mark.parametrize(
        "filtros",
        [
            {"decisoes": "Sentença"},
            {"grau": "1"},
            {"decisoes": "Decisão", "jurisdicoes": "TJ"},
            {"decisoes": "Decisão", "jurisdicoes": "TR"},
            {"decisoes": "Decisão", "sistema": "PJE"},
        ],
    )
    def test_termo_na_ementa_sem_ementa_volta_vazio(self, scraper: TJRNScraper, filtros):
        """Com termo na ementa, os filtros sem ementa voltam sem resultados.

        E a prova de que ``InputCJSGTJRN`` pode recusar as combinacoes: como a
        API publica levanta ``ValidationError``, o payload vai direto pela
        sessao do scraper. So os acordaos tem ementa; as monocraticas com
        ementa sao poucas do SAJ, de 2008, sem jurisdicao. Sem
        data, porque a recusa vale para qualquer periodo; o mesmo termo traz
        resultados sem o filtro e no inteiro teor
        (``test_inteiro_teor_busca_termo_em_sentencas``).
        """
        resp = scraper.session.post(
            BASE_URL,
            json=build_cjsg_payload(InputCJSGTJRN.model_construct(pesquisa="dano moral", **filtros)),
            timeout=60,
        )
        resp.raise_for_status()
        assert resp.json()["hits"]["total"] == 0

    @pytest.mark.parametrize("sistema", ["PJE", "SAJ"])
    def test_filtro_sistema_traz_so_o_sistema_pedido(self, scraper: TJRNScraper, sistema):
        """Cada valor de ``sistema`` traz so processos do sistema pedido."""
        df = scraper.cjsg("dano moral", paginas=1, sistema=sistema)
        assert len(df) > 0
        assert set(df["sistema"]) == {sistema}

    @pytest.mark.parametrize("grau", ["1", "2"])
    def test_filtro_grau_traz_so_o_grau_pedido(self, scraper: TJRNScraper, grau):
        """Cada valor de ``grau`` traz so decisoes do grau pedido.

        Vai sem termo, por periodo, porque decisoes de 1o grau nao tem ementa.
        O backend grava ``grau`` como inteiro no PJe e como texto no SAJ.
        """
        brutos = scraper.cjsg_download(
            "",
            paginas=1,
            grau=grau,
            data_julgamento_inicio="2026-11-01",
            data_julgamento_fim="2026-11-20",
        )
        assert isinstance(brutos, list)
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {str(h["_source"]["grau"]) for h in hits} == {grau}

    def test_filtro_numero_processo(self, scraper: TJRNScraper, brutos: list):
        """Só os dígitos do número CNJ; a coluna traz o número com máscara.

        Conferido na auditoria de 17/12/2026 (#1127). Em 18/12/2026, 1 resultado contra 368.122 da página 1
        crua de ``TERMO`` (fixture ``brutos``).
        """
        com = scraper.cjsg_download(TERMO, paginas=1, numero_processo="08175502920248205004")
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, brutos)
        assert set(scraper.cjsg_parse(com)["processo"]) == {"0817550-29.2024.8.20.5004"}

    def test_inteiro_teor_busca_termo_em_sentencas(self, scraper: TJRNScraper):
        """Termo no inteiro teor traz sentencas, que nao tem ementa.

        Na ementa (default), a mesma busca dava 0 sentencas em 26/11/2026.
        O tipo vem em ``tipo_teor`` na resposta bruta.
        """
        brutos = scraper.cjsg_download(
            "dano moral", paginas=1, buscar_em="inteiro_teor", decisoes="Sentença",
        )
        assert isinstance(brutos, list)
        hits = brutos[0]["hits"]["hits"]
        assert hits
        assert {h["_source"]["tipo_teor"] for h in hits} == {"Sentença"}

    # Os quatro filtros abaixo vão como lista de nomes; até dezembro de 2026 iam como texto solto,
    # que o servidor ignorava: a busca trazia os mesmos 1.185 resultados com e sem o filtro.

    def test_filtro_relator_traz_so_o_relator(self, scraper: TJRNScraper):
        df = scraper.cjsg("dano moral", relator="Paulo Luciano Maia Marques", **MARCO_2025)
        assert len(df) > 0
        assert set(df["relator"]) == {"PAULO LUCIANO MAIA MARQUES"}

    def test_filtro_orgao_julgador_traz_so_o_orgao(self, scraper: TJRNScraper):
        df = scraper.cjsg("dano moral", orgao_julgador="GABINETE 2 DA 3ª TURMA RECURSAL", **MARCO_2025)
        assert len(df) > 0
        assert set(df["orgao_julgador"]) == {"Gabinete 2 da 3ª Turma Recursal"}

    def test_filtro_colegiado_traz_so_o_colegiado(self, scraper: TJRNScraper):
        df = scraper.cjsg("dano moral", colegiado="primeira camara civel", **MARCO_2025)
        assert len(df) > 0
        assert set(df["colegiado"]) == {"Primeira Câmara Cível"}

    def test_filtro_classe_traz_so_a_classe(self, scraper: TJRNScraper):
        df = scraper.cjsg("dano moral", classe="apelacao civel", **MARCO_2025)
        assert len(df) > 0
        assert set(df["classe"]) == {"APELAÇÃO CÍVEL"}

    def test_filtro_classe_junta_as_grafias_do_pje_e_do_saj(self, scraper: TJRNScraper):
        """A do SAJ, que não está na lista do formulário, vai com a do PJe: 7.733 e 5.682 em 26/12/2026."""
        periodo: dict[str, Any] = {
            "data_julgamento_inicio": "2015-01-01", "data_julgamento_fim": "2020-12-31", "paginas": 1
        }
        juntas = scraper.cjsg_download("dano moral", buscar_em="inteiro_teor", classe="Apelação Cível", **periodo)
        do_pje = scraper.cjsg_download("dano moral", buscar_em="inteiro_teor", classe="APELAÇÃO CÍVEL", **periodo)
        assert total_da_pagina_1(_RESPOSTA, juntas) > total_da_pagina_1(_RESPOSTA, do_pje) > 0
