"""Integration tests for the TJRO scraper.

O firewall do TJRO bloqueia por alguns minutos o IP que faz muitos pedidos
seguidos. O marker ``anti_bot`` converte esse bloqueio, que depende do IP e do
que ele pediu antes, em xfail; qualquer outra falha continua vermelha.
"""
from typing import Any

import pandas as pd
import pytest

from juscraper.common.cnj import clean_cnj
from juscraper.courts.tjro.client import TJROScraper
from juscraper.courts.tjro.download import _RESPOSTA
from tests._cjsg_integracao import CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

pytestmark = pytest.mark.anti_bot

# A busca da auditoria de 17/12/2026 (#1127): "dano moral" em março de 2025, 2.029 ementas em 19/12/2026. As
# medições dos filtros abaixo são das ementas, o ``tipo`` padrão até a #1330.
DATAS_2025: dict[str, Any] = {"data_julgamento_inicio": "2025-03-01", "data_julgamento_fim": "2025-03-31", "paginas": 1}
MARCO_2025: dict[str, Any] = {**DATAS_2025, "tipo": ["EMENTA"]}


def _so_o_filtro(scraper: TJROScraper, sem: Any, com: Any, coluna: str, valores: set[Any]) -> None:
    """O total com o filtro cai, e a página 1 só traz ``valores`` na ``coluna``."""
    assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, sem)
    assert set(scraper.cjsg_parse(com)[coluna]) == valores


def _dois_valores(
    scraper: TJROScraper,
    sem: Any,
    coluna: str,
    primeiro: tuple[Any, str],
    segundo: tuple[Any, str],
) -> None:
    """Dois valores distintos têm resultados, não somam mais que ``sem`` e cada página 1 só traz o seu."""
    bruto_1, valor_1 = primeiro
    bruto_2, valor_2 = segundo
    _so_o_filtro(scraper, sem, bruto_1, coluna, {valor_1})
    _so_o_filtro(scraper, sem, bruto_2, coluna, {valor_2})
    soma = total_da_pagina_1(_RESPOSTA, bruto_1) + total_da_pagina_1(_RESPOSTA, bruto_2)
    assert soma <= total_da_pagina_1(_RESPOSTA, sem)


@pytest.mark.integration
class TestCJSGTJRO(CJSGComum):
    """Tests for cjsg of TJRO."""

    raspador = TJROScraper
    colunas_minimas = ("processo", "ementa", "relator")

    def test_filtro_numero_processo_com_mascara(self, scraper: TJROScraper) -> None:
        """O número com a máscara traz o processo (o índice guarda só os dígitos; antes, 0 resultados)."""
        df = scraper.cjsg("dano moral", numero_processo="7003840-67.2024.8.22.0001", paginas=1)
        assert len(df) > 0
        assert {clean_cnj(p) for p in df["processo"]} == {"70038406720248220001"}

    # Filtros conferidos ao vivo contra a busca da auditoria (``marco_2025``). A classe toda faz 15 pedidos:
    # passa de um IP parado havia horas, numa rodada só; o firewall do TJRO bloqueia o IP por horas depois de poucos
    # pedidos, e depois de um bloqueio o limite cai: esperar horas antes de rodar de novo, e sondar com poucos pedidos.

    @pytest.fixture(scope="class")
    @classmethod
    def marco_2025(cls, scraper: TJROScraper) -> Any:
        return scraper.cjsg_download("dano moral", **MARCO_2025)

    def test_filtro_tipo(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O padrão traz as ementas e os acórdãos: 2.029 e 2.322 em 19/12/2026.

        Cada tipo é uma lista, e o padrão é a soma das duas. A ementa sai em ``ementa`` e o acórdão, inteiro, em
        ``inteiro_teor`` (#1330).
        """
        ementas = scraper.cjsg_parse(marco_2025)
        assert set(ementas["tipo"]) == {"EMENTA"}
        assert ementas["ementa"].notna().any()
        assert ementas["inteiro_teor"].isna().all()
        com = scraper.cjsg_download("dano moral", tipo=["ACÓRDÃO"], **DATAS_2025)
        assert total_da_pagina_1(_RESPOSTA, com) > 0
        padrao = scraper.cjsg_download("dano moral", **DATAS_2025)
        assert total_da_pagina_1(_RESPOSTA, padrao) == (
            total_da_pagina_1(_RESPOSTA, marco_2025) + total_da_pagina_1(_RESPOSTA, com)
        )
        acordaos = scraper.cjsg_parse(com)
        assert set(acordaos["tipo"]) == {"ACÓRDÃO"}
        assert acordaos["ementa"].isna().all()
        assert acordaos["inteiro_teor"].notna().any()

    def test_filtro_relator(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O nome inteiro, e não cada palavra: 207 de 2.029 em 19/12/2026 (em ``ds_nome``, 221 com outro OLIVEIRA).

        A página 1 de um relator só não basta quando o nome tem muitas decisões: em ``ds_nome``, o nome inteiro
        vinha primeiro e "OSNY CLARO DE OLIVEIRA JUNIOR" só aparecia depois dela. Confere dois relatores com
        sobrenome em comum (soma <= base e página 1 limpa em ambos); o valor em minúsculas e com espaço sobrando
        confere que vai como o índice o guarda.
        """
        roberto = scraper.cjsg_download("dano moral", relator=" roberto gil de oliveira ", **MARCO_2025)
        osny = scraper.cjsg_download("dano moral", relator="OSNY CLARO DE OLIVEIRA JUNIOR", **MARCO_2025)
        _dois_valores(
            scraper,
            marco_2025,
            "relator",
            (roberto, "ROBERTO GIL DE OLIVEIRA"),
            (osny, "OSNY CLARO DE OLIVEIRA JUNIOR"),
        )

    def test_filtro_orgao_julgador(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O órgão 12, o gabinete do Des. Torres Ferreira: 81 de 2.029 em 19/12/2026."""
        com = scraper.cjsg_download("dano moral", orgao_julgador=12, **MARCO_2025)
        _so_o_filtro(scraper, marco_2025, com, "orgao_julgador", {"Gabinete Des. Torres Ferreira"})

    def test_filtro_orgao_julgador_colegiado(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O colegiado 22, a 3ª Câmara Cível: 198 de 2.029 em 19/12/2026."""
        com = scraper.cjsg_download("dano moral", orgao_julgador_colegiado=22, **MARCO_2025)
        _so_o_filtro(scraper, marco_2025, com, "orgao_julgador_colegiado", {"3ª Câmara Cível"})

    def test_filtro_classe(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """A classe inteira, e não cada palavra dela: 683 apelações de 2.029 em 19/12/2026.

        A página 1 não basta: quando a busca casava cada palavra, "APELAÇÃO CÍVEL" trazia 1.944, com as
        apelações primeiro e o "RECURSO INOMINADO CÍVEL" depois, e este, 1.918. Duas classes diferentes não
        somam mais que a busca sem filtro. O valor em minúsculas e com espaço sobrando confere que vai como o
        índice o guarda.
        """
        apelacao = scraper.cjsg_download("dano moral", classe=" apelação cível ", **MARCO_2025)
        recurso = scraper.cjsg_download("dano moral", classe="RECURSO INOMINADO CÍVEL", **MARCO_2025)
        _dois_valores(
            scraper,
            marco_2025,
            "classe",
            (apelacao, "APELAÇÃO CÍVEL"),
            (recurso, "RECURSO INOMINADO CÍVEL"),
        )

    def test_filtro_termo_exato(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """A expressão exata, o termo entre aspas: 1.198 de 2.029 em 19/12/2026 (com o campo ``termoExato``, 0)."""
        com = scraper.cjsg_download("dano moral", termo_exato=True, **MARCO_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, marco_2025)
        ementas = scraper.cjsg_parse(com)["ementa"].fillna("").str.lower()
        assert ementas.str.contains(r"dano\s+moral", regex=True).all()

    def test_filtro_instancia(self, scraper: TJROScraper) -> None:
        """As ementas são todas de 2º grau e as sentenças, de 1º: a busca das duas é a base.

        Em 19/12/2026, "dano moral" em março de 2025 tinha 2.029 ementas e 4.682 sentenças, e o 1º grau trazia
        as 4.682.
        """
        tipos = ["EMENTA", "SENTENÇA"]
        sem = scraper.cjsg_download("dano moral", tipo=tipos, **DATAS_2025)
        com = scraper.cjsg_download("dano moral", tipo=tipos, instancia=[1], **DATAS_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, sem)
        assert set(pd.to_numeric(scraper.cjsg_parse(com)["grau_jurisdicao"])) == {1}
