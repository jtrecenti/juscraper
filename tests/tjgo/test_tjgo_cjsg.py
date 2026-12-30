"""Integração do ``cjsg`` do TJGO: abre o Chrome da máquina para o Turnstile (precisa de rede, de tela e do extra).

As páginas 1 e 2 de ``TERMO`` são buscadas uma vez, na fixture ``brutos`` de
:class:`~tests._cjsg_integracao.CJSGComum`; a primeira leva o token, a
segunda vai sem ele, na mesma sessão. Toda a classe usa um raspador e um
Chrome só (``scraper``): 14 aberturas em 7 minutos deixaram o IP sem
resposta do Projudi por uns 15 minutos (23/12/2026).
"""
import os
import sys
from datetime import date, time
from pathlib import Path

import pytest

from juscraper.courts.tjgo.client import TJGOScraper
from juscraper.courts.tjgo.turnstile import TURNSTILE_DO_TJGO
from tests._baixar_um import baixar_um
from tests._cjsg_integracao import CJSGComum


@pytest.fixture(autouse=True)
def _playwright():
    pytest.importorskip("playwright", reason="o cjsg do TJGO precisa do extra navegador")


def _conferir_pdf(caminho: str) -> None:
    pdf = Path(caminho).read_bytes()
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf[-1024:]


@pytest.mark.integration
@pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
    reason="o cjsg do TJGO abre uma janela do Chrome, e esta máquina não tem tela",
)
class TestCJSGTJGO(CJSGComum):
    """O ``cjsg`` do TJGO ao vivo."""

    raspador = TJGOScraper
    colunas_minimas = (
        "processo", "id_arquivo", "orgao_julgador", "relator", "data_publicacao", "data_hora_publicacao", "texto",
        "ementa",
    )

    @pytest.fixture(scope="class")
    @classmethod
    def scraper(cls):
        """Um raspador para a classe; o Chrome dos tokens abre aqui, fora dos testes, e fecha no fim da classe."""
        pytest.importorskip("playwright", reason="o cjsg do TJGO precisa do extra navegador")
        with cls.raspador() as tjgo:
            tjgo._gerador_de_token(TURNSTILE_DO_TJGO)()  # noqa: SLF001 - abre o Chrome antes do primeiro teste
            yield tjgo

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """A página 2, sem token, traz decisões novas: a sessão ficou autorizada pela página 1."""
        super().test_paginacao(pagina_1, paginas_1_e_2)
        assert set(paginas_1_e_2["processo"]) - set(pagina_1["processo"])

    def test_busca_com_acento_e_busca_vazia(self, scraper):
        """O termo com acento vai em ISO-8859-1; a busca sem resultado volta vazia, sem erro nem aviso."""
        assert not scraper.cjsg("usucapião extraordinária", paginas=1).empty
        assert scraper.cjsg("juscraper_probe_zero_hits_xyzqwe").empty

    def test_uma_instancia_por_vez(self, scraper):
        """As Turmas Recursais e de Uniformização numa busca, e só o Tribunal na outra."""
        turmas = scraper.cjsg("direito", paginas=1, segundo_grau=False)
        tribunal = scraper.cjsg("direito", paginas=1, turmas_recursais=False)
        assert not turmas.empty
        assert turmas["orgao_julgador"].str.contains("Turma Recursal|Turma de Uniformização").all()
        assert set(turmas["instancia"]) == {"turma_recursal"}
        assert not tribunal.empty
        assert set(tribunal["instancia"]) == {"segundo_grau"}
        assert not tribunal["orgao_julgador"].str.contains("Turma Recursal").any()

    def test_filtro_id_area(self, scraper):
        """A área ``2`` traz só órgãos criminais."""
        df = scraper.cjsg("direito", paginas=1, id_area=2)
        assert not df.empty
        assert df["orgao_julgador"].str.contains("Criminal").all()

    def test_filtro_id_serventia_subtipo(self, scraper):
        """O órgão ``20`` traz só as Câmaras Criminais."""
        df = scraper.cjsg("direito", paginas=1, id_serventia_subtipo="20")
        assert not df.empty
        assert df["orgao_julgador"].str.contains("Câmara Criminal").all()

    def test_data_publicacao_e_a_que_o_filtro_compara(self, scraper):
        """O "Julgado em" da página é o dia pedido no filtro de publicação, e não o do julgamento."""
        dia = date(2025, 5, 14)
        df = scraper.cjsg("recurso", paginas=1, data_publicacao_inicio=dia, data_publicacao_fim=dia)
        assert not df.empty
        assert set(df["data_publicacao"]) == {dia}
        assert set(df["data_hora_publicacao"].dt.date) == {dia}
        assert (df["data_hora_publicacao"].dt.time != time.min).any()

    def test_filtro_numero_processo(self, scraper, pagina_1):
        """O número do processo, com o termo vazio, basta à busca e traz só aquele processo."""
        numero = pagina_1["processo"].iloc[0]
        df = scraper.cjsg("", numero_processo=numero)
        assert not df.empty
        assert (df["processo"] == numero).all()

    def test_baixar_acordaos(self, scraper, tmp_path):
        """O arquivo da própria busca vem sem token e chega inteiro."""
        df = scraper.cjsg("dano moral", paginas=1).head(1)
        baixados = scraper.baixar_acordaos(df, diretorio=tmp_path)
        assert list(baixados["motivo_falha"]) == [None]
        _conferir_pdf(baixados["caminho_acordao"].iloc[0])

    def test_baixar_acordao_de_outra_sessao(self, scraper, tmp_path):
        """O arquivo que a sessão não listou (de "usucapião extraordinária", em 24/12/2026) vem com um token."""
        _conferir_pdf(baixar_um(scraper.baixar_acordaos, tmp_path, id_arquivo="588056327"))
