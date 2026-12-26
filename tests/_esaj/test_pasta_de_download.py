"""A pasta de download do ``cjsg`` e do ``cjpg`` do eSAJ fica quando a leitura ou o download falha.

``EsajSearchScraper._run_search`` baixa, lê e apaga a pasta. A mensagem do
erro de leitura (``_esaj/parse.py::ler_diretorio``) cita os arquivos perdidos;
se a pasta fosse apagada antes de o erro chegar, não haveria como abrir nem
reler a página perdida. Os contratos usam as capturas reais do TJMS, que tem
os dois endpoints, e o leitor de um arquivo falha por monkeypatch.
"""

import errno
import re
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.download import temporario
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.failures import notas_do_erro
from juscraper.courts._esaj import cjpg_parse as esaj_cjpg_parse
from juscraper.courts._esaj import parse as esaj_parse
from juscraper.courts._esaj.cjpg_download import cjpg_download
from juscraper.courts._esaj.download import pasta_da_chamada
from juscraper.courts.tjms.client import TJMSScraper
from tests._esaj.cjsg import add_get, add_post
from tests._helpers import falhar_leitura_em, load_sample_bytes
from tests.tjms._cjpg_contract import _add_pesquisar, _add_trocar_de_pagina

ESAJ = "https://esaj.tjms.jus.br"


def _registrar_cjsg() -> None:
    add_post("tjms", "dano moral")
    add_get("tjms", 1, "cjsg/results_normal_page_01.html")
    add_get("tjms", 2, "cjsg/results_normal_page_02.html")


def _registrar_cjpg() -> None:
    _add_pesquisar("dano moral", "cjpg/results_normal_page_01.html")
    _add_trocar_de_pagina(2, "cjpg/results_normal_page_02.html")


_ENDPOINTS = {
    "cjsg": (_registrar_cjsg, esaj_parse, "cjsg_linhas_do_arquivo"),
    "cjpg": (_registrar_cjpg, esaj_cjpg_parse, "cjpg_linhas_do_arquivo"),
}


@pytest.fixture(params=sorted(_ENDPOINTS))
def busca(request, tmp_path, mocker, monkeypatch):
    """Um endpoint com as duas páginas registradas; ``falhar(*arquivos)`` faz o leitor falhar neles."""
    nome = request.param
    registrar, modulo, leitor = _ENDPOINTS[nome]
    mocker.patch("time.sleep")
    # Como o ``@responses.activate``: os helpers do TJMS registram em ``responses.add``.
    responses.start()
    try:
        registrar()
        yield SimpleNamespace(
            nome=nome,
            pasta=tmp_path / nome,
            buscar=lambda: getattr(jus.scraper("tjms", download_path=str(tmp_path)), nome)(
                "dano moral", paginas=range(1, 3)
            ),
            falhar=lambda *arquivos, **kw: falhar_leitura_em(monkeypatch, modulo, leitor, *arquivos, **kw),
        )
    finally:
        responses.stop()
        responses.reset()


def _pasta_unica(raiz: Path) -> Path:
    [pasta] = raiz.iterdir()
    return pasta


def test_leitura_parcial_mantem_a_pasta_e_a_cita_no_erro(busca):
    """A página perdida continua no disco, na pasta que a mensagem cita.

    Antes, a pasta era apagada no ``finally``, e a mensagem citava
    ``<endpoint>_00002.html``, que não existia mais.
    """
    perdida = f"{busca.nome}_00002.html"
    busca.falhar(perdida)

    with pytest.raises(ColetaParcialError) as excecao:
        busca.buscar()

    pasta = _pasta_unica(busca.pasta)
    assert f"1 de 2 página(s) em {pasta.resolve()} falharam: {perdida}." in str(excecao.value)
    assert sorted(p.name for p in pasta.iterdir()) == [f"{busca.nome}_00001.html", perdida]
    assert len(excecao.value.resultado) > 0


def test_leitura_sem_nenhuma_pagina_mantem_a_pasta(busca):
    """O ``ValueError`` de nenhum arquivo lido também deixa a pasta, e a mensagem dele diz onde."""
    busca.falhar(f"{busca.nome}_00001.html", f"{busca.nome}_00002.html")

    with pytest.raises(ValueError, match=r"Nenhum dos 2 arquivo\(s\)") as excecao:
        busca.buscar()

    pasta = _pasta_unica(busca.pasta)
    assert f"em {pasta.resolve()} pôde" in str(excecao.value)
    assert len(list(pasta.glob(f"{busca.nome}_*.html"))) == 2


@pytest.mark.parametrize("erro", [ImportError, KeyboardInterrupt], ids=["instalacao-quebrada", "interrupcao"])
def test_erro_que_nao_vem_da_leitura_de_um_arquivo_leva_a_pasta_numa_nota(busca, erro):
    """A falha que a matriz propaga sobe como veio, e a pasta fica, citada numa nota.

    A interrupção manual no meio da leitura também deixa a pasta: antes, ela
    a apagava com as páginas já baixadas.
    """
    busca.falhar(f"{busca.nome}_00002.html", erro=erro)

    with pytest.raises(erro) as excecao:
        busca.buscar()

    pasta = _pasta_unica(busca.pasta)
    assert excecao.value.__notes__ == [f"Os arquivos baixados ficaram em {pasta.resolve()}."]
    assert (pasta / f"{busca.nome}_00002.html").exists()


def test_leitura_que_passa_apaga_a_pasta(busca):
    assert len(busca.buscar()) > 0
    assert list(busca.pasta.iterdir()) == []


@pytest.mark.parametrize(
    "ruins",
    [
        pytest.param(["janela_2/cjsg_00002.html"], id="coleta-parcial"),
        pytest.param(["janela_2/cjsg_00001.html", "janela_2/cjsg_00002.html"], id="nenhuma-pagina"),
    ],
)
def test_auto_chunk_cita_a_pasta_da_janela_que_falhou(tmp_path, mocker, monkeypatch, ruins):
    """Cada janela é um ``cjsg`` de janela única: a pasta dela fica, e o erro do auto-chunk a cita."""
    html = load_sample_bytes("tjms", "cjsg/results_normal_page_01.html")
    pastas: list[Path] = []

    def baixar(*_args, **_kwargs):
        pasta = tmp_path / "cjsg" / f"janela_{len(pastas) + 1}"
        pasta.mkdir(parents=True)
        (pasta / "cjsg_00001.html").write_bytes(html)
        (pasta / "cjsg_00002.html").write_bytes(html)
        pastas.append(pasta)
        return str(pasta)

    mocker.patch.object(TJMSScraper, "_cjsg_baixar", side_effect=baixar)  # cada janela
    falhar_leitura_em(monkeypatch, esaj_parse, "cjsg_linhas_do_arquivo", *ruins)

    with pytest.raises(ColetaParcialError, match=r"auto_chunk: 1 de 3 janela\(s\)") as excecao:
        jus.scraper("tjms", download_path=str(tmp_path)).cjsg(
            "dano moral", data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024"
        )

    assert re.search(rf"em {re.escape(str(pastas[1].resolve()))} (falharam|pôde)", str(excecao.value))
    assert (pastas[1] / "cjsg_00002.html").exists()
    # As janelas lidas por inteiro foram apagadas.
    assert not pastas[0].exists()
    assert not pastas[2].exists()
    assert isinstance(excecao.value.resultado, pd.DataFrame)


def test_auto_chunk_cita_a_pasta_da_janela_cujo_download_falhou(tmp_path, mocker):
    """A nota do download que falha entra no resumo do auto-chunk, que mostra só o ``repr`` de cada janela."""
    html = load_sample_bytes("tjms", "cjsg/results_normal_page_01.html")
    pastas: list[Path] = []

    def baixar(*_args, **_kwargs):
        with pasta_da_chamada(str(tmp_path), "cjsg") as pasta:
            pastas.append(pasta)
            (pasta / "cjsg_00001.html").write_bytes(html)
            if len(pastas) == 2:
                raise ValueError("captcha na página 2")
            return str(pasta)

    mocker.patch.object(TJMSScraper, "_cjsg_baixar", side_effect=baixar)  # cada janela

    with pytest.raises(ColetaParcialError, match=r"auto_chunk: 1 de 3 janela\(s\)") as excecao:
        jus.scraper("tjms", download_path=str(tmp_path)).cjsg(
            "dano moral", data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024"
        )

    assert f"captcha na página 2') Os arquivos baixados ficaram em {pastas[1].resolve()}." in str(excecao.value)
    assert (pastas[1] / "cjsg_00001.html").exists()
    assert not pastas[0].exists()
    assert not pastas[2].exists()


@responses.activate
def test_download_do_cjsg_que_falha_mantem_a_pasta_com_as_paginas_gravadas(tmp_path, mocker):
    """A página 2 repete a 1 e o download para: a página 1 fica, e o erro diz onde."""
    mocker.patch("time.sleep")
    add_post("tjms", "dano moral")
    add_get("tjms", 1, "cjsg/results_normal_page_01.html")
    add_get("tjms", 2, "cjsg/results_normal_page_01.html")

    with pytest.raises(PaginaInesperadaError) as excecao:
        jus.scraper("tjms", download_path=str(tmp_path)).cjsg("dano moral", paginas=range(1, 3))

    pasta = _pasta_unica(tmp_path / "cjsg")
    assert excecao.value.__notes__ == [f"Os arquivos baixados ficaram em {pasta.resolve()}."]
    assert [p.name for p in pasta.iterdir()] == ["cjsg_00001.html"]


def _cjpg_com_falha_no_download(tmp_path, mocker, paginas):
    mocker.patch("time.sleep")
    _registrar_cjpg()
    mocker.patch("juscraper.courts._esaj.cjpg_download._pedir_pagina", side_effect=OSError("disco cheio"))
    with pytest.raises(OSError, match="disco cheio") as excecao:
        jus.scraper("tjms", download_path=str(tmp_path)).cjpg("dano moral", paginas=paginas)
    return excecao.value


@responses.activate
def test_download_do_cjpg_que_falha_mantem_a_pasta_com_a_pagina_gravada(tmp_path, mocker):
    erro = _cjpg_com_falha_no_download(tmp_path, mocker, range(1, 3))

    pasta = _pasta_unica(tmp_path / "cjpg")
    assert erro.__notes__ == [f"Os arquivos baixados ficaram em {pasta.resolve()}."]
    assert [p.name for p in pasta.iterdir()] == ["cjpg_00001.html"]


@responses.activate
def test_download_do_cjpg_que_falha_sem_pagina_gravada_apaga_a_pasta(tmp_path, mocker):
    """Sem nenhuma página gravada, a pasta vazia sai e o erro não cita nada."""
    erro = _cjpg_com_falha_no_download(tmp_path, mocker, [2])

    assert list((tmp_path / "cjpg").iterdir()) == []
    assert not notas_do_erro(erro)


def _gravacao_que_cai_em(monkeypatch, prefixo: str) -> None:
    """A escrita do arquivo cujo nome começa com ``prefixo`` cai logo depois de aberto, com o arquivo já criado."""
    abrir = Path.open

    def abrir_e_cair(self, mode="r", *args, **kwargs):
        arquivo = abrir(self, mode, *args, **kwargs)
        if "w" in mode and self.name.startswith(prefixo):
            arquivo.close()
            raise OSError(errno.ENOSPC, "disco cheio")
        return arquivo

    monkeypatch.setattr(Path, "open", abrir_e_cair)


def test_queda_no_meio_da_gravacao_nao_deixa_pagina_cortada(busca, monkeypatch):
    """A página 2 que cai no meio da escrita não fica na pasta com o nome final.

    Antes, o ``cjsg`` gravava por ``open("w")`` e o ``cjpg`` por
    ``write_text`` direto no destino: a página cortada ficava como
    ``<endpoint>_00002.html``, que o parse lia como página completa.
    """
    _gravacao_que_cai_em(monkeypatch, f"{busca.nome}_00002")

    with pytest.raises(OSError, match="disco cheio"):
        busca.buscar()

    assert [p.name for p in _pasta_unica(busca.pasta).iterdir()] == [f"{busca.nome}_00001.html"]


def test_leitura_da_pasta_ignora_o_temporario(tmp_path):
    """O temporário (``cjsg_00002.html.tmp``) que uma queda deixa não é lido como página."""
    (tmp_path / "cjsg_00001.html").write_text("<html></html>", encoding="utf-8")
    temporario(tmp_path / "cjsg_00002.html").write_text("<html><body>cort", encoding="utf-8")
    (tmp_path / "cjsg_00003.htm").write_text("<html></html>", encoding="utf-8")
    lidos: list[str] = []

    def ler(arquivo: Path) -> pd.DataFrame:
        lidos.append(arquivo.name)
        return pd.DataFrame()

    esaj_parse.ler_diretorio(tmp_path, ler, lambda lidas: lidas[0], endpoint="cjsg")

    assert lidos == ["cjsg_00001.html", "cjsg_00003.htm"]


def _interromper_depois_da_pagina_1(download_path: Path) -> None:
    with pasta_da_chamada(str(download_path), "cjsg") as pasta:
        (pasta / "cjsg_00001.html").write_text("x", encoding="utf-8")
        raise KeyboardInterrupt


def test_interrupcao_no_download_mantem_a_pasta_com_as_paginas_gravadas(tmp_path):
    """Ctrl+C na página 1500 do ``cjsg_download`` não apaga as 1499 já baixadas."""
    with pytest.raises(KeyboardInterrupt) as excecao:
        _interromper_depois_da_pagina_1(tmp_path)
    pasta = _pasta_unica(tmp_path / "cjsg")
    assert excecao.value.__notes__ == [f"Os arquivos baixados ficaram em {pasta.resolve()}."]


def test_cjpg_download_usa_pasta_propria_por_chamada(tmp_path, mocker):
    """Duas buscas no mesmo segundo não dividem a pasta, como no ``cjsg``.

    Com a pasta mantida após a leitura que falha, a pasta dividida faria a
    busca seguinte ler as páginas da anterior e apagá-las no sucesso.
    """
    mocker.patch("time.sleep")
    html = load_sample_bytes("tjms", "cjpg/single_page.html")
    resposta = mocker.Mock(text=html.decode("utf-8"), content=html, status_code=200)
    mocker.patch("juscraper.courts._esaj.cjpg_download.fetch_cjpg_first_page", return_value=resposta)
    congelado = mocker.patch("juscraper.courts._esaj.download.datetime")
    congelado.now.return_value.astimezone.return_value.strftime.return_value = "20261201120000"

    raspador = jus.scraper("tjms", download_path=str(tmp_path))
    raspador.session = mocker.Mock()
    inp = raspador.INPUT_CJPG(pesquisa="x")
    primeira = cjpg_download(raspador, inp)
    segunda = cjpg_download(raspador, inp)

    assert primeira != segunda
    assert Path(primeira).parent == Path(segunda).parent == tmp_path / "cjpg"
    assert Path(primeira).name.startswith("20261201120000_")
