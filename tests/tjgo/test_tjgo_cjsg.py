"""Integração do ``cjsg`` do TJGO: abre o Chrome da máquina para o Turnstile (precisa de rede, de tela e do extra).

As páginas 1 e 2 de ``TERMO`` são buscadas uma vez, na fixture ``brutos`` de
:class:`~tests._cjsg_integracao.CJSGComum`; a primeira leva o token, a
segunda vai sem ele, na mesma sessão. Toda a classe usa um Chrome só
(``_um_chrome``): 14 aberturas em 7 minutos deixaram o IP sem resposta do
Projudi por uns 15 minutos (23/12/2026).
"""
import os
import sys
from contextlib import contextmanager

import pytest

from juscraper.core.token_no_navegador import gerador_de_token
from juscraper.courts.tjgo import client
from juscraper.courts.tjgo.client import TJGOScraper
from juscraper.courts.tjgo.turnstile import TURNSTILE_DO_TJGO
from tests._cjsg_integracao import CJSGComum


@pytest.fixture(autouse=True)
def _playwright():
    pytest.importorskip("playwright", reason="o cjsg do TJGO precisa do extra navegador")


@pytest.mark.integration
@pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"),
    reason="o cjsg do TJGO abre uma janela do Chrome, e esta máquina não tem tela",
)
class TestCJSGTJGO(CJSGComum):
    """O ``cjsg`` do TJGO ao vivo."""

    raspador = TJGOScraper
    colunas_minimas = ("processo", "id_arquivo", "serventia", "relator", "data_julgamento", "texto")

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def _um_chrome(cls):
        """Abre o Chrome uma vez para a classe: cada coleta pede os tokens a ele, e não abre o seu."""
        pytest.importorskip("playwright", reason="o cjsg do TJGO precisa do extra navegador")
        with gerador_de_token(TURNSTILE_DO_TJGO) as gerar:

            @contextmanager
            def o_mesmo(_captcha, **_opcoes):
                yield gerar

            with pytest.MonkeyPatch.context() as monkeypatch:
                monkeypatch.setattr(client, "gerador_de_token", o_mesmo)
                yield

    def test_paginacao(self, pagina_1, paginas_1_e_2):
        """A página 2, sem token, traz decisões novas: a sessão ficou autorizada pela página 1."""
        super().test_paginacao(pagina_1, paginas_1_e_2)
        assert set(paginas_1_e_2["processo"]) - set(pagina_1["processo"])

    def test_busca_com_acento_e_busca_vazia(self, scraper):
        """O termo com acento vai em ISO-8859-1; a busca sem resultado volta vazia, sem erro nem aviso."""
        assert not scraper.cjsg("usucapião extraordinária", paginas=1).empty
        assert scraper.cjsg("juscraper_probe_zero_hits_xyzqwe").empty

    def test_filtro_id_instancia(self, scraper):
        """``151`` traz só as Turmas Recursais, e ``15``, só o Tribunal."""
        turmas = scraper.cjsg("direito", paginas=1, id_instancia=151)
        tribunal = scraper.cjsg("direito", paginas=1, id_instancia=15)
        assert not turmas.empty
        assert turmas["serventia"].str.contains("Turma Recursal").all()
        assert not tribunal.empty
        assert not tribunal["serventia"].str.contains("Turma Recursal").any()

    def test_filtro_id_area(self, scraper):
        """A área ``2`` traz só órgãos criminais."""
        df = scraper.cjsg("direito", paginas=1, id_area=2)
        assert not df.empty
        assert df["serventia"].str.contains("Criminal").all()

    def test_filtro_id_serventia_subtipo(self, scraper):
        """O órgão ``20`` traz só as Câmaras Criminais."""
        df = scraper.cjsg("direito", paginas=1, id_serventia_subtipo="20")
        assert not df.empty
        assert df["serventia"].str.contains("Câmara Criminal").all()

    def test_filtro_numero_processo(self, scraper, pagina_1):
        """O número do processo, com o termo vazio, basta à busca e traz só aquele processo."""
        numero = pagina_1["processo"].iloc[0]
        df = scraper.cjsg("", numero_processo=numero)
        assert not df.empty
        assert (df["processo"] == numero).all()
