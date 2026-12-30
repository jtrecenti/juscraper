"""Contratos offline do inteiro teor do TJMG (``id_acordao``, ``baixar_acordaos``).

O PDF de ``samples/inteiro_teor/`` é fictício, porque o real cita as partes; que
o PDF real é o do acórdão da linha se confere ao vivo (``test_cjsg.py``). O
espelho, a página do acórdão com o botão do PDF, é o do portal, sem corte.
"""
import re
from html import unescape
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import (
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_NAO_PDF,
    EntradaInvalidaError,
)
from juscraper.courts.tjmg.acordao import (
    AcordaoNaoEncontradoError,
    InteiroTeorIndisponivelError,
    parametros_do_pdf,
)
from juscraper.courts.tjmg.parse import cjsg_parse
from tests._baixar_um import baixar_um
from tests._helpers import load_sample, load_sample_bytes, params_enviados
from tests.tjmg._acordao_contract import ID_ACORDAO, PDF, registrar, tabela

pytestmark = pytest.mark.usefixtures("pausas")

NAO_ENCONTRADO = load_sample_bytes("tjmg", "cjsg/acordao_nao_encontrado.html")
OUTRO = "9-1-24-755692-1-0"
MESMO_RECURSO = "9-1-24-755692-1-1"


def _tjmg(**opcoes):
    return jus.scraper("tjmg", **opcoes)


def _pagina(nome: str) -> str:
    return load_sample("tjmg", f"cjsg/{nome}.html", encoding="iso-8859-1")


def test_id_acordao_leva_ao_mesmo_endereco_do_botao_do_espelho():
    """Os números da linha da busca, nos parâmetros da rota, dão o endereço que o portal põe no botão."""
    linha = cjsg_parse([_pagina("results_normal_page_01")]).iloc[0]
    espelho = _pagina("espelho_acordao")
    botao = re.search(r"document\.location\.href='(relatorioEspelhoAcordao\.do\?[^']+)'", espelho)

    assert linha["id_acordao"] == ID_ACORDAO
    assert linha["processo_interno"] in espelho
    assert botao is not None
    assert dict(parse_qsl(urlsplit(unescape(botao.group(1))).query)) == parametros_do_pdf(ID_ACORDAO)


def test_espelho_traz_o_acordao_inteiro_ate_a_sumula():
    """O texto que falta na busca: a tabela só tem a ementa, e o acórdão segue até os votos e a súmula."""
    ementa = cjsg_parse([_pagina("results_normal_page_01")])["ementa"][0]
    linhas = (html_para_texto(_pagina("espelho_acordao").split('id="panel1"')[1]) or "").splitlines()

    assert f"EMENTA: {ementa}" in linhas
    assert linhas.index("A C Ó R D Ã O") < linhas.index("V O T O") < linhas.index(
        'SÚMULA: "NEGARAM PROVIMENTO AO RECURSO"'
    )


@pytest.mark.parametrize(
    "pagina", ["results_normal_page_01", "results_normal_page_02", "single_page", "categorizada_acordaos_page_01"]
)
def test_toda_linha_da_busca_tem_o_seu_id_acordao(pagina):
    df = cjsg_parse([_pagina(pagina)])

    assert df["id_acordao"].notna().all()
    assert df["id_acordao"].is_unique


@responses.activate
def test_pdf_e_gravado_como_veio_sem_abrir_a_sessao_do_captcha(tmp_path):
    registrar(ID_ACORDAO)

    caminho = baixar_um(_tjmg().baixar_acordaos, tmp_path, id_acordao=ID_ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID_ACORDAO}.pdf"
    assert Path(caminho).read_bytes() == PDF
    assert len(responses.calls) == 1


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    registrar(ID_ACORDAO)

    caminho = baixar_um(_tjmg(download_path=str(tmp_path)).baixar_acordaos, id_acordao=ID_ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID_ACORDAO}.pdf"


@responses.activate
def test_pdf_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ID_ACORDAO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF)

    assert baixar_um(_tjmg().baixar_acordaos, tmp_path, id_acordao=f" {ID_ACORDAO} ") == str(destino)
    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    "valor", ["", "1.0000.24.506095-9/001", "0042948-04.2016.8.13.0407", "24-1-0-506095-1", "../24-1-0-1-1-0", None, 24]
)
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, valor):
    with pytest.raises(EntradaInvalidaError, match="24-1-0-506095-1-0"):
        baixar_um(_tjmg().baixar_acordaos, tmp_path, id_acordao=valor)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("corpo", "erro", "motivo"),
    [
        (NAO_ENCONTRADO, AcordaoNaoEncontradoError, MOTIVO_NAO_ENCONTRADO),
        (load_sample_bytes("tjmg", "cjsg/form_acordao.html"), InteiroTeorIndisponivelError, MOTIVO_NAO_PDF),
    ],
    ids=["chave-desconhecida", "outra-pagina"],
)
@responses.activate
def test_pagina_no_lugar_do_pdf_levanta_e_nao_grava(tmp_path, corpo, erro, motivo):
    registrar(ID_ACORDAO, corpo)

    with pytest.raises(erro, match=ID_ACORDAO) as excecao:
        baixar_um(_tjmg().baixar_acordaos, tmp_path, id_acordao=ID_ACORDAO)

    assert type(excecao.value) is erro
    assert excecao.value.motivo == motivo
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_lote_uma_linha_por_acordao_com_o_motivo_e_a_pausa(pausas, tmp_path):
    """Os dois acórdãos do mesmo recurso, que só o último número separa, vão para arquivos diferentes."""
    registrar(OUTRO)
    registrar(MESMO_RECURSO, PDF + b"\n")
    registrar(ID_ACORDAO, NAO_ENCONTRADO)

    with pytest.warns(UserWarning, match="2 download") as avisos:
        df = _tjmg(sleep_time=2.0).baixar_acordaos(tabela(OUTRO, None, MESMO_RECURSO, ID_ACORDAO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id_acordao", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, None, MOTIVO_NAO_ENCONTRADO]
    assert Path(df.loc[0, "caminho_acordao"]).read_bytes() == PDF
    assert Path(df.loc[2, "caminho_acordao"]).read_bytes() == PDF + b"\n"
    assert df.loc[[1, 3], "caminho_acordao"].isna().all()
    assert "Acórdão não encontrado" in str(avisos[0].message)
    assert f"{ID_ACORDAO}: {MOTIVO_NAO_ENCONTRADO}" in str(avisos[0].message)
    assert pausas == [2.0, 2.0]


@responses.activate
def test_lote_com_retomada_baixa_so_o_que_falta(tmp_path, mocker):
    """O disco cheio no segundo PDF encerra o lote; a retomada pede só ele e o seguinte."""
    pasta = tmp_path / "retomada"
    cjsg = tabela(ID_ACORDAO, OUTRO, MESMO_RECURSO)
    for chave in (ID_ACORDAO, OUTRO, MESMO_RECURSO):
        registrar(chave)
    gravar = Path.write_bytes

    def sem_espaco(destino: Path, conteudo: bytes) -> int:
        if OUTRO in destino.name:
            raise OSError(28, "No space left on device")
        return gravar(destino, conteudo)

    remendo = mocker.patch.object(Path, "write_bytes", sem_espaco)
    with pytest.raises(ColetaParcialError):
        _tjmg().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)
    mocker.stop(remendo)
    responses.calls.reset()

    df = _tjmg().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)

    assert [params_enviados(call.request)["sequencialAcordao"] for call in responses.calls] == ["0", "1"]
    assert df["motivo_falha"].isna().all()
    assert df["caminho_acordao"].notna().all()


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A tabela do ``cjsg`` entra como veio, com todas as colunas, e ganha as duas do lote."""
    cjsg = cjsg_parse([_pagina("results_normal_page_01")]).head(1)
    registrar(ID_ACORDAO)

    df = _tjmg().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{ID_ACORDAO}.pdf")
