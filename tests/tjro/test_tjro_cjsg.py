"""Integration tests for the TJRO scraper.

O firewall do TJRO bloqueia por alguns minutos o IP que faz muitos pedidos
seguidos. O marker ``anti_bot`` converte esse bloqueio, que depende do IP e do
que ele pediu antes, em xfail; qualquer outra falha continua vermelha.
"""
from typing import Any

import pytest

from juscraper.courts.tjro.client import TJROScraper
from juscraper.courts.tjro.download import _RESPOSTA
from juscraper.utils.cnj import clean_cnj
from tests._cjsg_integracao import CJSGComum
from tests._filtros_ao_vivo import total_da_pagina_1

pytestmark = pytest.mark.anti_bot

# A busca da auditoria de 17/12/2026 (#1127): "dano moral" em março de 2025, 2.029 ementas em 19/12/2026.
MARCO_2025: dict[str, Any] = {"data_julgamento_inicio": "2025-03-01", "data_julgamento_fim": "2025-03-31", "paginas": 1}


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

    # Filtros conferidos ao vivo: o total (``hits.total``) cai em relação ao da busca da auditoria sem o filtro
    # (fixture ``marco_2025``), e a página 1 com o filtro só traz o valor na coluna. São cerca de 10 pedidos,
    # abaixo do volume que o firewall bloqueia num IP parado (``docs/_dev/integracao.md``).

    @pytest.fixture(scope="class")
    @classmethod
    def marco_2025(cls, scraper: TJROScraper) -> Any:
        return scraper.cjsg_download("dano moral", **MARCO_2025)

    def test_filtro_tipo(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """Os acórdãos no lugar das ementas, o padrão: 2.322 contra 2.029 em 19/12/2026.

        O tipo troca a lista, e não a restringe: o total não cai, e a conferência é pela coluna.
        """
        assert set(scraper.cjsg_parse(marco_2025)["tipo"]) == {"EMENTA"}
        com = scraper.cjsg_download("dano moral", tipo=["ACÓRDÃO"], **MARCO_2025)
        assert total_da_pagina_1(_RESPOSTA, com) > 0
        assert set(scraper.cjsg_parse(com)["tipo"]) == {"ACÓRDÃO"}

    def test_filtro_relator(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """221 de 2.029 em 19/12/2026."""
        relator = "ROBERTO GIL DE OLIVEIRA"
        com = scraper.cjsg_download("dano moral", relator=relator, **MARCO_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, marco_2025)
        assert set(scraper.cjsg_parse(com)["relator"]) == {relator}

    def test_filtro_orgao_julgador(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O órgão 12, o gabinete do Des. Torres Ferreira: 81 de 2.029 em 19/12/2026."""
        com = scraper.cjsg_download("dano moral", orgao_julgador=12, **MARCO_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, marco_2025)
        assert set(scraper.cjsg_parse(com)["orgao_julgador"]) == {"Gabinete Des. Torres Ferreira"}

    def test_filtro_orgao_julgador_colegiado(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """O colegiado 22, a 3ª Câmara Cível: 198 de 2.029 em 19/12/2026."""
        com = scraper.cjsg_download("dano moral", orgao_julgador_colegiado=22, **MARCO_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, marco_2025)
        assert set(scraper.cjsg_parse(com)["orgao_julgador_colegiado"]) == {"3ª Câmara Cível"}

    def test_filtro_classe(self, scraper: TJROScraper, marco_2025: Any) -> None:
        """A classe inteira, e não cada palavra dela: 683 apelações de 2.029 em 19/12/2026.

        A página 1 não basta: quando a busca casava cada palavra, "APELAÇÃO CÍVEL" trazia 1.944, com as
        apelações primeiro e o "RECURSO INOMINADO CÍVEL" depois, e este, 1.918. Duas classes diferentes não
        somam mais que a busca sem filtro. O valor em minúsculas confere que vai em maiúsculas, como o índice o
        guarda.
        """
        sem = total_da_pagina_1(_RESPOSTA, marco_2025)
        apelacao = scraper.cjsg_download("dano moral", classe="Apelação Cível", **MARCO_2025)
        recurso = scraper.cjsg_download("dano moral", classe="RECURSO INOMINADO CÍVEL", **MARCO_2025)
        n_apelacao = total_da_pagina_1(_RESPOSTA, apelacao)
        n_recurso = total_da_pagina_1(_RESPOSTA, recurso)
        assert n_apelacao > 0
        assert n_recurso > 0
        assert n_apelacao + n_recurso <= sem
        assert set(scraper.cjsg_parse(apelacao)["classe"]) == {"APELAÇÃO CÍVEL"}

    def test_filtro_instancia(self, scraper: TJROScraper) -> None:
        """As ementas são todas de 2º grau e as sentenças, de 1º: a busca das duas é a base.

        Em 19/12/2026, "dano moral" em março de 2025 tinha 2.029 ementas e 4.682 sentenças, e o 1º grau trazia
        as 4.682.
        """
        tipos = ["EMENTA", "SENTENÇA"]
        sem = scraper.cjsg_download("dano moral", tipo=tipos, **MARCO_2025)
        com = scraper.cjsg_download("dano moral", tipo=tipos, instancia=[1], **MARCO_2025)
        assert 0 < total_da_pagina_1(_RESPOSTA, com) < total_da_pagina_1(_RESPOSTA, sem)
        assert set(scraper.cjsg_parse(com)["grau_jurisdicao"].astype(str)) == {"1"}
