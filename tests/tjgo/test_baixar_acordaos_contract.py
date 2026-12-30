"""Contratos offline do inteiro teor do TJGO (``baixar_acordaos``).

O PDF de ``samples/inteiro_teor/`` é fictício, com o cabeçalho do real, que
cita as partes; as páginas de recusa e de erro são as do portal. Cada arquivo é
pedido sem token e, na recusa, com um token novo do fixture ``tokens``
(``token-1``, ``token-2``...).
"""
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_NAO_PDF,
    EntradaInvalidaError,
)
from juscraper.core.token_no_navegador import TOKENS_POR_RECUSA, TokenDoCaptchaError
from juscraper.courts.tjgo.acordao import ArquivoIndisponivelError, InteiroTeorIndisponivelError
from juscraper.courts.tjgo.download import TurnstileRecusadoError
from juscraper.courts.tjgo.turnstile import TURNSTILE_DO_TJGO
from tests._baixar_um import baixar_um
from tests._helpers import load_sample_bytes, trocar_o_chrome_dos_tokens
from tests.tjgo._acordao_contract import IDS, PDF, RECUSADO, pedidos, registrar, tabela
from tests.tjgo._helpers import TAMANHO_DOS_SAMPLES, responder

ID, OUTRO, TERCEIRO = IDS
INDISPONIVEL = load_sample_bytes("tjgo", "inteiro_teor/indisponivel.html")
OUTRA_PAGINA = load_sample_bytes("tjgo", "cjsg/no_results.html")


pytestmark = pytest.mark.usefixtures("pausas", "tokens")


def _tjgo(sleep_time: float = 0):
    return jus.scraper("tjgo", sleep_time=sleep_time)


@responses.activate
def test_arquivo_da_propria_busca_vem_sem_token_e_como_veio(tmp_path, tokens):
    registrar(ID)

    caminho = baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID}.pdf"
    assert Path(caminho).read_bytes() == PDF
    assert pedidos() == [(ID, "")]
    assert tokens == []


@responses.activate
def test_a_recusa_e_tentada_de_novo_com_um_token_novo(tmp_path):
    registrar(ID, RECUSADO)
    registrar(ID, RECUSADO, token="token-1")
    registrar(ID, token="token-2")

    caminho = baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID)

    assert Path(caminho).read_bytes() == PDF
    assert pedidos() == [(ID, ""), (ID, "token-1"), (ID, "token-2")]


@responses.activate
def test_a_recusa_de_todos_os_tokens_levanta(tmp_path):
    for token in ("", "token-1", "token-2", "token-3"):
        registrar(ID, RECUSADO, token=token)

    with pytest.raises(TurnstileRecusadoError, match=f"recusou o token do Turnstile {TOKENS_POR_RECUSA} vezes.*{ID}"):
        baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID)

    assert len(pedidos()) == TOKENS_POR_RECUSA + 1
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    registrar(ID)

    caminho = baixar_um(jus.scraper("tjgo", download_path=str(tmp_path)).baixar_acordaos, id_arquivo=ID)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ID}.pdf"


@responses.activate
def test_pdf_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ID}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF)

    assert baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID) == str(destino)
    assert len(responses.calls) == 0


@pytest.mark.parametrize("id_arquivo", ["", "abc", f"../{ID}", None, float("nan")])
@responses.activate
def test_id_fora_da_forma_levanta_sem_pedido(tmp_path, id_arquivo):
    with pytest.raises(EntradaInvalidaError, match="id_arquivo"):
        baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=id_arquivo)

    assert len(responses.calls) == 0


@responses.activate
def test_id_que_voltou_do_csv_como_numero_serve(tmp_path):
    registrar(ID)

    assert Path(baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=float(ID))).name == f"{ID}.pdf"


@pytest.mark.parametrize(
    ("corpo", "erro", "motivo"),
    [
        (INDISPONIVEL, ArquivoIndisponivelError, MOTIVO_NAO_ENCONTRADO),
        (OUTRA_PAGINA, InteiroTeorIndisponivelError, MOTIVO_NAO_PDF),
    ],
    ids=["indisponivel", "outra-pagina"],
)
@responses.activate
def test_resposta_sem_pdf_levanta_sem_gastar_token(tmp_path, tokens, corpo, erro, motivo):
    registrar(ID, corpo)

    with pytest.raises(erro, match=ID) as excecao:
        baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID)

    assert type(excecao.value) is erro
    assert excecao.value.motivo == motivo
    assert tokens == []
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_aviso_desconhecido_do_portal_sai_na_mensagem(tmp_path):
    aviso = "Limite de downloads atingido."
    registrar(ID, OUTRA_PAGINA.replace(b"mensagemErro = ''", f"mensagemErro = '{aviso}'".encode("iso-8859-1")))

    with pytest.raises(InteiroTeorIndisponivelError, match=aviso):
        baixar_um(_tjgo().baixar_acordaos, tmp_path, id_arquivo=ID)


@responses.activate
def test_lote_uma_linha_por_decisao_com_o_motivo_da_falha(tmp_path):
    registrar(ID)
    registrar(OUTRO, INDISPONIVEL)
    registrar(TERCEIRO, OUTRA_PAGINA)

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjgo().baixar_acordaos(tabela(ID, None, OUTRO, TERCEIRO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id_arquivo", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_NAO_PDF]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{ID}.pdf")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "arquivo não disponível ou bloqueado" in str(avisos[0].message)


@responses.activate
def test_lote_para_no_segundo_arquivo_seguido_com_os_tokens_recusados(tmp_path):
    responder(RECUSADO)

    with pytest.warns(UserWarning, match="3 download"):
        df = _tjgo().baixar_acordaos(tabela(*IDS), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_CAPTCHA_ESGOTADO] * 3
    assert {id_arquivo for id_arquivo, _ in pedidos()} == {ID, OUTRO}


@responses.activate
def test_lote_para_quando_o_chrome_nao_da_o_token(tmp_path, mocker):
    def sem_token() -> str:
        raise TokenDoCaptchaError(TURNSTILE_DO_TJGO, "prazo esgotado")

    trocar_o_chrome_dos_tokens(mocker, sem_token)
    registrar(ID)
    registrar(OUTRO, RECUSADO)

    with pytest.warns(UserWarning, match="2 download"):
        df = _tjgo().baixar_acordaos(tabela(*IDS), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [None, MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_BLOQUEIO_ANTI_BOT]
    assert pedidos() == [(ID, ""), (OUTRO, "")]


@responses.activate
def test_lote_le_a_saida_do_cjsg_e_espera_sleep_time_entre_os_pedidos(pausas, tmp_path):
    responder("results_normal_page_01.html")
    tjgo = _tjgo(sleep_time=2.0)
    cjsg = tjgo.cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES).head(3)
    assert tuple(cjsg["id_arquivo"]) == IDS
    responses.reset()
    pausas.clear()
    for id_arquivo in IDS:
        registrar(id_arquivo)

    df = tjgo.baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()
    # Também entre a busca e o primeiro arquivo.
    assert pausas == [2.0, 2.0, 2.0]


@responses.activate
def test_lote_com_retomada_baixa_so_o_que_falta(tmp_path, mocker):
    """O disco cheio no segundo PDF encerra o lote; a retomada pede só ele e o seguinte."""
    pasta = tmp_path / "retomada"
    for id_arquivo in IDS:
        registrar(id_arquivo)
    gravar = Path.write_bytes

    def sem_espaco(destino: Path, conteudo: bytes) -> int:
        if OUTRO in destino.name:
            raise OSError(28, "No space left on device")
        return gravar(destino, conteudo)

    remendo = mocker.patch.object(Path, "write_bytes", sem_espaco)
    with pytest.raises(ColetaParcialError):
        _tjgo().baixar_acordaos(tabela(*IDS), diretorio=tmp_path, retomada=pasta)
    mocker.stop(remendo)
    responses.calls.reset()

    df = _tjgo().baixar_acordaos(tabela(*IDS), diretorio=tmp_path, retomada=pasta)

    assert pedidos() == [(OUTRO, ""), (TERCEIRO, "")]
    assert df["motivo_falha"].isna().all()
    assert df["caminho_acordao"].notna().all()
