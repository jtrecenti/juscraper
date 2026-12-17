"""``capture_acordao_samples`` grava as páginas do processo com o texto livre cortado e as opções da pseudonimização.

As páginas do modal de incidentes do TJAM voltam a ter nomes "reais" (inventados)
e texto livre que os cita (#1103): o texto da decisão numa movimentação, a
sustentação oral nos julgamentos e a cidade da "Origem" com o sobrenome do
advogado. O ``preparar`` do acórdão e o texto neutro da família tiram essas
sobras; a palavra usada em outro sentido sai pelo ``ignorar`` do caso ou do
bloco de fora.
"""
from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import responses

from juscraper.courts.tjam.client import TJAMScraper
from tests import _helpers
from tests._helpers import registrar_rota_acordao
from tests.fixtures.capture import _pseudonimizar, _util
from tests.fixtures.capture._pseudonimizar import (
    REPO_ROOT,
    TEXTO_OMITIDO,
    apagar_ao_gravar,
    gravacao_conjunta,
    lote_pseudonimizado,
    pseudonimizar_lote,
)
from tests.fixtures.capture._util import CasoDeAcordao, capture_acordao_samples

CENARIO = "modal_incidentes"
CNJ = "0627605-27.2013.8.04.0001"
JULGAMENTO = "26/05/2025"
APELACAO = "show_P00008GJO0000.html"
NOMES = {
    "Parte Ficticia 1": "Joana Exemplar Teixeira",
    "Advogado Ficticio 1": "Otavio Zanetti Quintela",
    "Advogado Ficticio 2": "Helena Fontoura Bastos",
}
ORIGEM = "Comarca de Manaus / Capital - Fórum Ministro Henoch Reis / 15ª Vara Cível e de Acidentes de Trabalho"
# A cidade da "Origem" com o sobrenome do advogado, como em "Comarca de Bastos".
ORIGEM_COM_SOBRENOME = "Comarca de Bastos / Foro de Bastos / Vara Única"
# Fica na pasta digital, que a captura grava como vem: só o ``ignorar`` a deixa passar.
EDIFICIO = "<p>Edifício Exemplar</p>"


@pytest.fixture
def paginas(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """As páginas do cenário com os nomes "reais" e o texto livre que os cita, servidas pelo ``responses``."""
    pasta = tmp_path / "tjam" / "samples" / "acordao" / CENARIO
    shutil.copytree(_helpers._SAMPLES_ROOT / "tjam" / "samples" / "acordao" / CENARIO, pasta)  # noqa: SLF001
    for arquivo in pasta.iterdir():
        texto = arquivo.read_text(encoding="utf-8")
        for ficticio, real in NOMES.items():
            texto = texto.replace(ficticio, real)
        arquivo.write_text(texto.replace(ORIGEM, ORIGEM_COM_SOBRENOME), encoding="utf-8")
    apelacao = pasta / APELACAO
    texto = apelacao.read_text(encoding="utf-8")
    assert texto.count(TEXTO_OMITIDO) > 2
    # A primeira omissão é o texto de uma movimentação; a última, a decisão de um julgamento.
    texto = texto.replace(TEXTO_OMITIDO, "Intimada a Sra. Teixeira para contrarrazões", 1)
    inicio, _, fim = texto.rpartition(TEXTO_OMITIDO)
    apelacao.write_text(f"{inicio}Sustentação Oral realizada pelo Dr. Otavio Quintela{fim}", encoding="utf-8")
    pasta_digital = pasta / "pasta_P00008GJO0000_74.html"
    pasta_digital.write_text(pasta_digital.read_text(encoding="utf-8") + EDIFICIO, encoding="utf-8")

    monkeypatch.setattr(_helpers, "_SAMPLES_ROOT", tmp_path)
    monkeypatch.setattr("time.sleep", lambda _segundos: None)
    # O cenário no repositório, onde as famílias valem, sem criar a pasta nem apagar os samples dele.
    monkeypatch.setattr(_util, "samples_dir_for", lambda tribunal, endpoint: _destino(endpoint, tribunal))
    registrar_rota_acordao("tjam", CENARIO, TJAMScraper.BASE_URL, TJAMScraper.CPOSG_PATH)
    return pasta


def _destino(endpoint: str, tribunal: str) -> Path:
    return REPO_ROOT / "tests" / tribunal / "samples" / endpoint.replace(CENARIO, "captura_de_teste")


@pytest.fixture
def escrever(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """A gravação do arquivo pronto, depois da pseudonimização do ``dump``."""
    mock = MagicMock()
    monkeypatch.setattr(_pseudonimizar, "escrever", mock)
    return mock


def _com_ignorar_no_caso() -> None:
    capture_acordao_samples("tjam", [CasoDeAcordao(CENARIO, CNJ, JULGAMENTO, ignorar=("Exemplar",))])


def _com_ignorar_no_bloco_de_fora() -> None:
    with gravacao_conjunta(ignorar=("Exemplar",)):
        capture_acordao_samples("tjam", [(CENARIO, CNJ, JULGAMENTO)])


@pytest.mark.parametrize("capturar", [_com_ignorar_no_caso, _com_ignorar_no_bloco_de_fora], ids=["caso", "de-fora"])
@responses.activate
@pytest.mark.usefixtures("paginas")
def test_grava_o_lote_sem_o_texto_livre_e_sem_os_nomes(escrever: MagicMock, capturar: Callable[[], None]) -> None:
    capturar()

    gravados = {caminho.name: conteudo.decode("utf-8") for (caminho, conteudo), _ in escrever.call_args_list}
    assert APELACAO in gravados
    assert "pasta_P00008GJO0000_74.html" in gravados
    for nome, texto in gravados.items():
        for palavra in ("Teixeira", "Quintela", "Zanetti", "Fontoura", "Joana", "Otavio", "Helena"):
            assert palavra not in texto, (nome, palavra)
    apelacao = gravados[APELACAO]
    assert "Intimada a Sra." not in apelacao
    assert "Sustentação Oral realizada" not in apelacao
    assert ORIGEM_COM_SOBRENOME in apelacao
    assert "Parte Ficticia 1" in apelacao


@responses.activate
@pytest.mark.usefixtures("paginas")
def test_sobra_sem_saida_nao_grava_nada(escrever: MagicMock) -> None:
    """Sem o ``ignorar``, a palavra da pasta digital é sobra, e nenhum arquivo do lote é gravado."""
    with pytest.raises(RuntimeError, match=r"pasta_P00008GJO0000_74\.html: .*\['Exemplar'\]"):
        capture_acordao_samples("tjam", [(CENARIO, CNJ, JULGAMENTO)])

    escrever.assert_not_called()


def test_bloco_de_dentro_soma_as_opcoes_do_de_fora(monkeypatch: pytest.MonkeyPatch) -> None:
    vistos: list[dict] = []

    def lote(arquivos: dict, **opcoes: tuple[str, ...]) -> dict:
        vistos.append(opcoes)
        return arquivos

    monkeypatch.setattr(_pseudonimizar, "pseudonimizar_lote", lote)
    with (
        gravacao_conjunta(ignorar=("Manaus",), partes=("Joana Exemplar",)),
        # Um nome só, sem a tupla, conta como um item.
        lote_pseudonimizado(ignorar="Bastos", representantes=("Otavio Quintela",)),
    ):
        pass

    assert vistos == [
        {"ignorar": ("Manaus", "Bastos"), "partes": ("Joana Exemplar",), "representantes": ("Otavio Quintela",)}
    ]


def test_nome_passado_a_mao_fora_do_lote_nao_toma_o_numero_do_achado() -> None:
    """A parte de um bloco de fora vale para vários processos; onde ela não aparece, a numeração não muda."""
    caminho = REPO_ROOT / "tests" / "tjsp" / "samples" / "cpopg" / "x.html"
    pagina = "<p>Joana Exemplar Teixeira, CPF 123.456.789-09</p>".encode()

    gravado = pseudonimizar_lote({caminho: pagina}, partes=("Rui Ausente Moreira",))[caminho]

    assert gravado == b"<p>Parte Ficticia 1, CPF 000.000.000-00</p>"


def _capturar_dentro_de_outro_bloco(antigo: Path, *, recusar: bool) -> None:
    """Um script que regrava o cenário dentro de um bloco de fora, e um lote depois dele que pode ser recusado."""
    with gravacao_conjunta():
        with gravacao_conjunta():
            apagar_ao_gravar([antigo])
        assert antigo.exists()
        if recusar:
            raise RuntimeError("lote recusado")


def test_samples_antigos_so_saem_quando_o_bloco_de_fora_grava(tmp_path: Path) -> None:
    antigo = tmp_path / "search.html"
    antigo.write_text("antigo", encoding="utf-8")

    with pytest.raises(RuntimeError, match="lote recusado"):
        _capturar_dentro_de_outro_bloco(antigo, recusar=True)
    assert antigo.exists()

    _capturar_dentro_de_outro_bloco(antigo, recusar=False)
    assert not antigo.exists()


_MOVIMENTACAO = (
    '<tr class="movimentacaoProcesso"><td class="dataMovimentacaoProcesso">05/06/2025</td><td></td>'
    '<td style="x" class="descricaoMovimentacaoProcesso"><a class="linkMovVincProc" cdDocumento="28">Acórdão</a>'
    '<br/><span style="font-style: italic;">Intimada a Sra. Teixeira</span></td></tr>'
)
_JULGAMENTOS = (
    '<h2 class="subtitle">Julgamentos</h2></div><table><tr class="label"><td>Data</td><td>Situação</td>'
    '<td width="*" >Decisão</td></tr></table><table><tr class="fundoClaro"> <td width="150">09/12/2024</td>'
    '<td width="220"">Vista Pedida pelo Membro</td><td width="*">Sustentação Oral pelo Dr. Otavio Quintela</td></tr>'
    "</table>"
)


def test_preparar_do_acordao_corta_o_texto_da_movimentacao_e_a_decisao_do_julgamento() -> None:
    fora = '<span style="font-style: italic;">Ajuda da busca</span>'
    depois = '<table><tr class="fundoClaro"><td>a</td><td>b</td><td>Outra tabela</td></tr></table>'

    pronto = _pseudonimizar.preparar_esaj_acordao(fora + _MOVIMENTACAO + _JULGAMENTOS + depois)

    assert "Teixeira" not in pronto
    assert "Quintela" not in pronto
    assert pronto.count(TEXTO_OMITIDO) == 2
    # Fica o que o parser lê (a data, o link, a situação do julgamento) e o itálico fora das movimentações.
    assert fora in pronto
    assert depois in pronto
    assert '<a class="linkMovVincProc" cdDocumento="28">Acórdão</a>' in pronto
    assert "Vista Pedida pelo Membro" in pronto
    assert _pseudonimizar.preparar_esaj_acordao(pronto) == pronto


def test_cpopg_e_cposg_guardam_o_texto_da_movimentacao() -> None:
    """Os parsers do cpopg (``observacao``) e do cposg do TJSP (``descricao``) leem o itálico: só o acórdão o corta."""
    for pasta in ("cpopg", "cposg"):
        familias = _pseudonimizar.familias_de(REPO_ROOT / "tests" / "tjsp" / "samples" / pasta / "x.html")
        assert familias
        assert all(familia.preparar(_MOVIMENTACAO) == _MOVIMENTACAO for familia in familias)


def test_origem_e_composicao_do_julgamento_sao_neutras() -> None:
    pagina = (
        '<span class="unj-label">Origem</span><div><span title="Comarca de Bastos">Comarca de Bastos</span></div>'
        '<span class="unj-label">Valor da ação</span><div><span>Bastos</span></div>'
        '<table><tr class="fundoClaro itemComposicaoJulgamento"><td>Relator</td><td>Rui Bastos Lima</td></tr></table>'
    )

    neutros = _pseudonimizar.neutro_esaj(pagina)

    assert "Comarca de Bastos" in neutros
    assert "Rui Bastos Lima" in neutros
    assert "Bastos" not in neutros
