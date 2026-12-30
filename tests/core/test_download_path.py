"""``download_path``: só nos raspadores que gravam nele, e criado só quando alguém o lê.

Construir um raspador sem ``download_path`` não pode deixar diretório para
trás. Antes, toda construção chamava ``tempfile.mkdtemp()`` e nada removia o
resultado, mesmo quando o raspador nunca gravava nele.

Raspador que não grava arquivos não aceita ``download_path``: o parâmetro
seria aceito sem efeito, como foi em 11 raspadores até a remoção.
"""
from __future__ import annotations

import inspect
import tempfile
import threading
import time
from pathlib import Path

import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.core.base import BaseScraper, PastaDeDownloadMixin
from tests._helpers import classe_da_sigla

# Os raspadores cujos métodos gravam em ``download_path``: páginas brutas e
# PDFs do eSAJ, peças do TJPE e dos TRFs, PDFs do TSE, do STM, do TJGO, do TJMG e do TJRJ, o PDF ou ZIP do TJPR,
# o HTML, PDF ou DOC do TJBA, o HTML do inteiro teor do TJPB, do TJPI, do TJSC e do TJTO e o JSON do Falcão. Raspador
# novo que grava entra aqui e herda ``PastaDeDownloadMixin``.
GRAVAM_EM_DOWNLOAD_PATH = frozenset({
    "tjac", "tjal", "tjam", "tjce", "tjms", "tjsp", "tjpe",
    "trf1", "trf3", "trf5", "stf", "tse", "stm",
    "tjba", "tjgo", "tjmg", "tjpb", "tjpi", "tjpr", "tjrj", "tjsc", "tjto", "trf2", "trf4", "falcao",
})


def _criados(raiz: Path) -> list[str]:
    return sorted(item.name for item in raiz.iterdir())


def test_so_aceita_download_path_quem_grava_nele():
    aceitam = {sigla for sigla in _SCRAPERS if "download_path" in inspect.signature(classe_da_sigla(sigla)).parameters}
    com_a_pasta = {sigla for sigla in _SCRAPERS if issubclass(classe_da_sigla(sigla), PastaDeDownloadMixin)}

    assert aceitam == GRAVAM_EM_DOWNLOAD_PATH
    assert com_a_pasta == GRAVAM_EM_DOWNLOAD_PATH


@pytest.mark.parametrize("sigla", sorted(set(_SCRAPERS) - GRAVAM_EM_DOWNLOAD_PATH))
def test_raspador_que_nao_grava_recusa_download_path(raiz_temporaria, sigla):
    with pytest.raises(TypeError, match="download_path"):
        jus.scraper(sigla, download_path=str(raiz_temporaria))

    raspador = jus.scraper(sigla)
    assert not hasattr(raspador, "set_download_path")
    assert not hasattr(raspador, "download_path")


@pytest.mark.parametrize("sigla", sorted(set(_SCRAPERS) - {"falcao"}))
def test_verbose_foi_removido(sigla):
    # Só no Falcão ``verbose`` tem efeito próprio: a barra de progresso das páginas.
    with pytest.raises(TypeError, match="verbose"):
        jus.scraper(sigla, verbose=1)

    assert not hasattr(jus.scraper(sigla), "set_verbose")


@pytest.mark.parametrize("sigla", sorted(_SCRAPERS))
def test_construir_raspador_nao_cria_diretorio(raiz_temporaria, sigla):
    jus.scraper(sigla)

    assert _criados(raiz_temporaria) == []


@pytest.mark.parametrize("sigla", sorted(GRAVAM_EM_DOWNLOAD_PATH))
def test_primeira_leitura_cria_o_diretorio_e_as_seguintes_o_reusam(raiz_temporaria, sigla):
    raspador = jus.scraper(sigla)

    primeiro = raspador.download_path
    segundo = raspador.download_path

    assert Path(primeiro).is_dir()
    assert Path(primeiro).parent == raiz_temporaria
    assert segundo == primeiro
    assert len(_criados(raiz_temporaria)) == 1


def test_cada_raspador_recebe_o_proprio_diretorio(raiz_temporaria):
    um = jus.scraper("tse")
    outro = jus.scraper("tse")

    assert um.download_path != outro.download_path
    assert len(_criados(raiz_temporaria)) == 2


def test_caminho_informado_e_criado_na_construcao_e_nada_mais(raiz_temporaria):
    destino = raiz_temporaria / "meus" / "downloads"

    raspador = jus.scraper("tse", download_path=str(destino))

    assert destino.is_dir()
    assert raspador.download_path == str(destino)
    assert _criados(raiz_temporaria) == ["meus"]


def test_set_download_path_com_none_volta_a_criar_sob_demanda(raiz_temporaria):
    destino = raiz_temporaria / "fixo"
    raspador = jus.scraper("tse", download_path=str(destino))

    raspador.set_download_path(None)

    assert _criados(raiz_temporaria) == ["fixo"]
    assert Path(raspador.download_path).parent == raiz_temporaria
    assert raspador.download_path != str(destino)


def test_atribuicao_direta_continua_valendo(raiz_temporaria):
    raspador = jus.scraper("tse")

    raspador.download_path = "/caminho/escolhido"

    assert raspador.download_path == "/caminho/escolhido"
    assert _criados(raiz_temporaria) == []


def test_tjsp_set_download_path_sem_argumento_troca_o_diretorio_sob_demanda(raiz_temporaria):
    raspador = jus.scraper("tjsp")
    anterior = raspador.download_path

    raspador.set_download_path()

    assert _criados(raiz_temporaria) == [Path(anterior).name]
    assert raspador.download_path != anterior
    assert len(_criados(raiz_temporaria)) == 2


def test_tjsp_nao_cria_o_caminho_informado(raiz_temporaria):
    # O TJSP sempre deixou a criação para os downloaders, que gravam em
    # subpastas do caminho. A base cria o caminho informado; o TJSP, não.
    destino = raiz_temporaria / "tjsp"

    raspador = jus.scraper("tjsp", download_path=str(destino))

    assert raspador.download_path == str(destino)
    assert not destino.exists()


def test_subclasse_que_nunca_chama_set_download_path_tambem_cria_sob_demanda(raiz_temporaria):
    class Minimo(PastaDeDownloadMixin, BaseScraper):
        """Subclasse que nunca chama ``set_download_path``."""

    raspador = Minimo("minimo")

    assert _criados(raiz_temporaria) == []
    assert Path(raspador.download_path).parent == raiz_temporaria
    assert Path(raspador.download_path).is_dir()


def test_threads_na_primeira_leitura_veem_o_mesmo_diretorio(raiz_temporaria, monkeypatch):
    # ``mkdtemp`` lento alarga a janela entre testar ``None`` e gravar o
    # caminho; sem trava, cada thread criaria o próprio diretório.
    original = tempfile.mkdtemp

    def mkdtemp_lento(*args, **kwargs):
        time.sleep(0.05)
        return original(*args, **kwargs)

    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp_lento)
    raspador = jus.scraper("tse")
    largada = threading.Barrier(4)
    vistos: list[str] = []

    def ler():
        largada.wait()
        vistos.append(raspador.download_path)

    threads = [threading.Thread(target=ler) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(set(vistos)) == 1
    assert len(_criados(raiz_temporaria)) == 1
