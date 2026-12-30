"""Contratos offline do inteiro teor do TJPI (``baixar_acordaos``).

O portal responde com a página da decisão, com HTTP 404 ao id que não conhece
e com HTTP 500 às súmulas (samples ``cjsg/documento_*.html``, de 25/12/2026).
"""

from pathlib import Path

import pytest
import requests
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    EntradaInvalidaError,
)
from juscraper.courts.tjpi.acordao import DocumentoIndisponivelError
from tests._baixar_um import baixar_um
from tests._helpers import load_sample, trocar
from tests.tjpi._acordao_contract import ID_ACORDAO, ID_INEXISTENTE, ID_TERMINATIVA, documento, registrar, tabela

pytestmark = pytest.mark.usefixtures("pausas")

OUTRO = "33533691"
SUMULA = "96"


def _tjpi():
    return jus.scraper("tjpi")


def _linhas(caminho: str) -> list[str]:
    return (html_para_texto(Path(caminho).read_text(encoding="utf-8")) or "").splitlines()


def _pagina(*partes: tuple[str, str]) -> bytes:
    blocos = "".join(f'<h4> {titulo} </h4><div class="text-justify">{texto}</div>' for titulo, texto in partes)
    return f'<html><body><div class="card-body">{blocos}</div></body></html>'.encode()


@responses.activate
def test_acordao_e_gravado_como_veio_e_vai_ate_a_assinatura(tmp_path):
    registrar(ID_ACORDAO)

    caminho = baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=ID_ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID_ACORDAO}.html"
    assert Path(caminho).read_bytes() == documento("acordao")
    linhas = _linhas(caminho)
    assert {"ACÓRDÃO", "RELATÓRIO", "É o relatório.", "VOTO", "É como voto."} <= set(linhas)
    fim = linhas.index("Detalhes")
    assert linhas[fim - 3:fim] == [
        "Oficie-se aos juízos suscitante e suscitado para ciência imediata desta decisão.",
        "Desembargador OLÍMPIO JOSÉ PASSOS GALVÃO",
        "Relator",
    ]


@responses.activate
def test_decisao_terminativa_vai_ate_a_assinatura(tmp_path):
    registrar(ID_TERMINATIVA, documento("terminativa"))

    linhas = _linhas(baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=ID_TERMINATIVA))

    assert "DECISÃO TERMINATIVA" in linhas
    assert "Desembargador Agrimar Rodrigues de Araújo" in linhas


@pytest.mark.parametrize(
    ("corpo", "erro"),
    [
        (_pagina(("Ementa", "DIREITO CIVIL."), ("Acórdão", " <p>&nbsp;</p> ")), DocumentoIndisponivelError),
        (_pagina(("Ementa", "DIREITO CIVIL.")), DocumentoIndisponivelError),
        (
            _pagina(("Decisão Terminativa", "<div>(TJPI - \nAPELAÇÃO CÍVEL - Data 1/1/2026 )</div>")),
            DocumentoIndisponivelError,
        ),
        (
            trocar(_pagina(("Ementa", "DIREITO CIVIL.")), b"</div></body>", "<h4>Acórdão</h4></div></body>".encode()),
            DocumentoIndisponivelError,
        ),
        (_pagina(), PaginaInesperadaError),
        (b"<html><body>Manuten\xc3\xa7\xc3\xa3o</body></html>", PaginaInesperadaError),
        (b"", PaginaInesperadaError),
    ],
    ids=[
        "acordao-em-branco", "so-a-ementa", "so-a-citacao", "acordao-sem-bloco", "sem-blocos", "outra-pagina", "vazia",
    ],
)
@responses.activate
def test_resposta_sem_o_texto_levanta_e_nao_grava(tmp_path, corpo, erro):
    registrar(ID_ACORDAO, corpo)

    with pytest.raises(erro, match=ID_ACORDAO):
        baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=ID_ACORDAO)

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_decisao_so_com_imagem_e_gravada(tmp_path):
    registrar(ID_ACORDAO, _pagina(("Ementa", "DIREITO CIVIL."), ("Acórdão", '<img src="data:image/png;base64,AAAA">')))

    assert Path(baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=ID_ACORDAO)).exists()


@responses.activate
def test_404_de_outra_origem_nao_vale_como_documento_inexistente(tmp_path):
    registrar(ID_ACORDAO, b"<html>proxy</html>", status=404)

    with pytest.raises(requests.HTTPError):
        baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=ID_ACORDAO)


@pytest.mark.parametrize("valor", ["", "  ", "33715097a", "../../etc/passwd", None, 1.5])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="id_documento do cjsg"):
        baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=valor)

    assert len(responses.calls) == 0


@responses.activate
def test_documento_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ID_ACORDAO}.html"
    destino.parent.mkdir()
    destino.write_text("<p>texto</p>", encoding="utf-8")

    assert baixar_um(_tjpi().baixar_acordaos, tmp_path, id_documento=f" {ID_ACORDAO} ") == str(destino)
    assert len(responses.calls) == 0


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    registrar(ID_ACORDAO)

    caminho = baixar_um(jus.scraper("tjpi", download_path=str(tmp_path)).baixar_acordaos, id_documento=ID_ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID_ACORDAO}.html"


@responses.activate
def test_lote_uma_linha_por_documento_com_o_motivo(mocker, tmp_path):
    registrar(ID_ACORDAO)
    registrar(ID_INEXISTENTE, documento("inexistente"), status=404)
    registrar(OUTRO, b"<html></html>")
    registrar(SUMULA, b"We're sorry, but something went wrong.", status=500)
    mocker.patch("time.sleep")

    with pytest.warns(UserWarning, match="4 download") as avisos:
        df = _tjpi().baixar_acordaos(
            tabela(ID_ACORDAO, None, ID_INEXISTENTE, OUTRO, SUMULA), diretorio=tmp_path
        )

    assert list(df.columns) == ["processo", "id_documento", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA, "retry_esgotado_500",
    ]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{ID_ACORDAO}.html")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "o portal não tem o inteiro teor" in str(avisos[0].message)


@responses.activate
def test_lote_pausa_entre_dois_pedidos(pausas, tmp_path):
    registrar(ID_ACORDAO)
    registrar(ID_TERMINATIVA, documento("terminativa"))

    _tjpi().baixar_acordaos(tabela(ID_ACORDAO, ID_TERMINATIVA), diretorio=tmp_path)

    assert pausas == [1.0]


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A primeira linha da busca, com ``inteiro_teor`` vazio, leva ao acórdão do mesmo processo."""
    cjsg = _tjpi().cjsg_parse([load_sample("tjpi", "cjsg/acordaos.html")]).head(1)
    registrar(ID_ACORDAO)

    df = _tjpi().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
    assert any(df.loc[0, "processo"] in linha for linha in _linhas(df.loc[0, "caminho_acordao"]))


@responses.activate
def test_lote_retomado_pede_so_o_que_falta(tmp_path):
    """O id que o portal não conhece é definitivo; o erro do portal é pedido de novo."""
    registrar(ID_ACORDAO)
    registrar(ID_INEXISTENTE, documento("inexistente"), status=404)
    registrar(OUTRO, b"<html>proxy</html>", status=404)
    entrada = tabela(ID_ACORDAO, ID_INEXISTENTE, OUTRO)

    with pytest.warns(UserWarning, match="2 download"):
        _tjpi().baixar_acordaos(entrada, diretorio=tmp_path / "html", retomada=tmp_path / "coleta")
    responses.reset()
    registrar(OUTRO)
    with pytest.warns(UserWarning, match="1 download"):
        df = _tjpi().baixar_acordaos(entrada, diretorio=tmp_path / "html", retomada=tmp_path / "coleta")

    assert list(df["motivo_falha"]) == [None, MOTIVO_NAO_ENCONTRADO, None]
    assert len(responses.calls) == 1
