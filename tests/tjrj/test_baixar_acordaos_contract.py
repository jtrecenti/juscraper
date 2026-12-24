"""Contratos offline do inteiro teor do TJRJ (``arq_ged``, ``baixar_acordao`` e ``baixar_acordaos``).

Os PDFs de ``samples/inteiro_teor/`` são fictícios, com o cabeçalho dos reais,
que citam as partes; que o PDF real é o da decisão da linha se confere ao vivo
(``test_cjsg.py``). As páginas de erro são as do portal.
"""
from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError
from juscraper.core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_NAO_PDF
from juscraper.courts.tjrj.acordao import ArqGedInvalidoError, DocumentoInexistenteError, InteiroTeorIndisponivelError
from juscraper.courts.tjrj.parse import cjsg_parse
from tests._helpers import load_sample_bytes, params_enviados
from tests.tjrj._acordao_contract import ACORDAO, MONOCRATICA, PDF, registrar, tabela
from tests.tjrj._cjsg import add_form_get, add_form_post, add_xhr, xhr_payload

INEXISTENTE = load_sample_bytes("tjrj", "inteiro_teor/documento_inexistente.html")
ERRO = load_sample_bytes("tjrj", "inteiro_teor/erro_na_obtencao.html")
TERCEIRO = "0004CE6B49BE3ED564D1B8CA76E07A22D19CC51819281747"


def _tjrj(sleep_time: float = 0):
    return jus.scraper("tjrj", sleep_time=sleep_time)


def _documentos(arquivo: str) -> list[dict]:
    documentos: list[dict] = xhr_payload(arquivo)["d"]["DocumentosConsulta"]
    return documentos


def _peca_da_linha(documento: dict) -> str:
    """O nome da peça que tem o ``ArqGed`` da linha entre as que o portal lista para a própria decisão."""
    decisao = next(d for d in documento["Decisoes"] if d["CodDoc"] == documento["CodDoc"])
    pecas = {decisao["ArqGed"]: decisao["DescrTipDoc"]}
    pecas |= {voto["ArqGed"]: voto["DescrTipDoc"] for voto in decisao["VotoJulgamento"]}
    peca: str = pecas[documento["ArqGed"]]
    return peca


@pytest.mark.parametrize("arquivo", ["xhr_page_01.json", "xhr_page_02.json", "xhr_single_page.json"])
def test_arq_ged_e_o_da_decisao_da_linha(arquivo):
    """Entre as decisões do processo em ``Decisoes``, a chave da linha é a da decisão de mesmo ``CodDoc``."""
    documentos = _documentos(arquivo)
    df = cjsg_parse([xhr_payload(arquivo)["d"]])

    assert list(df["arq_ged"]) == [d["ArqGed"] for d in documentos]
    assert not df["segredo_justica"].any()
    assert [_peca_da_linha(d) for d in documentos] == list(df["tipo_documento"])


def test_na_turma_recursal_o_arq_ged_e_o_do_voto():
    """A chave do "Acórdão" em ``Decisoes`` é a da súmula de julgamento, que não traz o voto."""
    assert {_peca_da_linha(d) for d in _documentos("xhr_turma_recursal.json")} == {"Voto de Julgamento"}


@pytest.mark.parametrize(
    "campos",
    [{"IndSegJust": True}, {"IndSegJust": None}, {"ArqGed": ""}],
    ids=["segredo", "sem-saber-se-e-segredo", "sem-documento"],
)
def test_decisao_sem_link_no_portal_sai_sem_arq_ged(campos):
    """No segredo, o portal troca o link por um aviso, embora o JSON traga a chave; nos de Alçada, ela vem ``""``."""
    pagina = xhr_payload("xhr_single_page.json")["d"]
    pagina["DocumentosConsulta"][0].update(campos)

    df = cjsg_parse([pagina])

    assert df["arq_ged"].isna().tolist() == [True, False]
    assert df["segredo_justica"].tolist() == [campos.get("IndSegJust", False), False]


@responses.activate
def test_pdf_e_gravado_como_veio(tmp_path):
    registrar(ACORDAO)

    caminho = _tjrj().baixar_acordao(ACORDAO, diretorio=tmp_path)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ACORDAO}.pdf"
    assert Path(caminho).read_bytes() == PDF
    assert len(responses.calls) == 1


@responses.activate
def test_sem_diretorio_grava_no_download_path(tmp_path):
    registrar(ACORDAO)

    caminho = jus.scraper("tjrj", download_path=str(tmp_path)).baixar_acordao(ACORDAO)

    assert Path(caminho) == tmp_path / "acordaos" / f"{ACORDAO}.pdf"


@responses.activate
def test_pdf_ja_baixado_volta_sem_pedido(tmp_path):
    destino = tmp_path / "acordaos" / f"{ACORDAO}.pdf"
    destino.parent.mkdir()
    destino.write_bytes(PDF)

    assert _tjrj().baixar_acordao(ACORDAO, diretorio=tmp_path) == str(destino)
    assert len(responses.calls) == 0


@pytest.mark.parametrize("arq_ged", ["", "abc", f"{ACORDAO}0", f"../{ACORDAO[3:]}", None, float("nan")])
@responses.activate
def test_arq_ged_fora_da_forma_levanta_sem_pedido(tmp_path, arq_ged):
    with pytest.raises(ArqGedInvalidoError, match="segredo de justiça"):
        _tjrj().baixar_acordao(arq_ged, diretorio=tmp_path)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("corpo", "erro", "motivo"),
    [
        (INEXISTENTE, DocumentoInexistenteError, MOTIVO_NAO_ENCONTRADO),
        (ERRO, InteiroTeorIndisponivelError, MOTIVO_NAO_PDF),
    ],
    ids=["chave-desconhecida", "outro-erro"],
)
@responses.activate
def test_pagina_de_erro_levanta_e_nao_grava(tmp_path, corpo, erro, motivo):
    registrar(ACORDAO, corpo=corpo)

    with pytest.raises(erro, match=ACORDAO) as excecao:
        _tjrj().baixar_acordao(ACORDAO, diretorio=tmp_path)

    assert type(excecao.value) is erro
    assert excecao.value.motivo == motivo
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_lote_uma_linha_por_decisao_com_o_motivo_da_falha(tmp_path):
    registrar(ACORDAO)
    registrar(MONOCRATICA, corpo=INEXISTENTE)
    registrar(TERCEIRO, corpo=ERRO)

    with pytest.warns(UserWarning, match="3 download") as avisos:
        df = _tjrj().baixar_acordaos(tabela(ACORDAO, None, MONOCRATICA, TERCEIRO), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "arq_ged", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_NAO_PDF]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{ACORDAO}.pdf")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "respondeu Documento inexistente" in str(avisos[0].message)
    assert len(responses.calls) == 3


@responses.activate
def test_lote_espera_sleep_time_entre_os_documentos(pausas, tmp_path):
    for chave in (ACORDAO, MONOCRATICA, TERCEIRO):
        registrar(chave)

    _tjrj(sleep_time=2.0).baixar_acordaos(tabela(ACORDAO, MONOCRATICA, TERCEIRO), diretorio=tmp_path)

    assert pausas == [2.0, 2.0]


@responses.activate
def test_documento_espera_sleep_time_depois_da_busca(pausas, tmp_path):
    add_form_get()
    add_form_post("dano moral", ano_inicio="2024", ano_fim="2024")
    add_xhr(0, "xhr_page_01.json")
    registrar(MONOCRATICA)
    tjrj = _tjrj(sleep_time=2.0)

    df = tjrj.cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1)
    tjrj.baixar_acordao(df["arq_ged"][0], diretorio=tmp_path)

    assert pausas == [2.0]


@responses.activate
def test_lote_com_retomada_baixa_so_o_que_falta(tmp_path, mocker):
    """O disco cheio no segundo PDF encerra o lote; a retomada pede só ele e o seguinte."""
    pasta = tmp_path / "retomada"
    cjsg = tabela(ACORDAO, MONOCRATICA, TERCEIRO)
    for chave in (ACORDAO, MONOCRATICA, TERCEIRO):
        registrar(chave)
    gravar = Path.write_bytes

    def sem_espaco(destino: Path, conteudo: bytes) -> int:
        if MONOCRATICA in destino.name:
            raise OSError(28, "No space left on device")
        return gravar(destino, conteudo)

    remendo = mocker.patch.object(Path, "write_bytes", sem_espaco)
    with pytest.raises(ColetaParcialError):
        _tjrj().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)
    mocker.stop(remendo)
    responses.calls.reset()

    df = _tjrj().baixar_acordaos(cjsg, diretorio=tmp_path, retomada=pasta)

    pedidos = [params_enviados(call.request)["GEDID"] for call in responses.calls]
    assert pedidos == [MONOCRATICA, TERCEIRO]
    assert df["motivo_falha"].isna().all()
    assert df["caminho_acordao"].notna().all()


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    """A tabela do ``cjsg`` entra como veio, com todas as colunas, e ganha as duas do lote."""
    cjsg = cjsg_parse([xhr_payload("xhr_page_01.json")["d"]]).head(1)
    registrar(MONOCRATICA)

    df = _tjrj().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{MONOCRATICA}.pdf")


@responses.activate
def test_lote_baixa_uma_linha_por_decisao_do_processo(tmp_path):
    """A receita do docstring do ``cjsg``: as decisões de ``decisoes``, também pela pasta de ``retomada``."""
    cjsg = cjsg_parse([xhr_payload("xhr_page_01.json")["d"]]).head(1)
    todas = pd.json_normalize(cast("list[dict[str, Any]]", cjsg.to_dict("records")), "decisoes", "processo")
    for chave in todas["arq_ged"]:
        registrar(chave)

    df = _tjrj().baixar_acordaos(todas, diretorio=tmp_path, retomada=tmp_path / "retomada")

    assert list(df["cod_documento"]) == [5424661, 5448958, 5571864]
    assert set(df["processo"]) == set(cjsg["processo"])
    assert df["caminho_acordao"].notna().all()


@responses.activate
def test_retomada_do_cjsg_devolve_as_decisoes_iguais(tmp_path):
    add_form_get()
    add_form_post("dano moral", ano_inicio="2024", ano_fim="2024")
    add_xhr(0, "xhr_page_01.json")

    df = _tjrj().cjsg("dano moral", ano_inicio=2024, ano_fim=2024, paginas=1, retomada=tmp_path / "pasta")

    assert df.to_dict("records") == cjsg_parse([xhr_payload("xhr_page_01.json")["d"]]).to_dict("records")
