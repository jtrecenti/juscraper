"""Retomada de lote que grava arquivo: o arquivo gravado que sumiu do destino é baixado de novo.

O item gravado na pasta sem falha não é pedido de novo, salvo o que o ``refazer`` do laço de itens
(:class:`~juscraper.utils.consulta_em_lote.LoteDeItens`) manda refazer: nos lotes que gravam arquivo, é o
:func:`~juscraper.utils.lote.arquivo_sumiu`. Sem ele, a retomada devolve o caminho de um arquivo que não existe mais,
sem ``motivo_falha``.

Todo método público com ``retomada`` cujo schema tem ``diretorio`` (a pasta dos arquivos) está em ``CENARIOS``
(um portal simulado grava a pasta e os arquivos, um arquivo é apagado e a mesma chamada tem de baixá-lo de novo) ou em
``PENDENTES`` (o motivo de não haver contrato: dívida declarada, e não isenção).
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._pje_api.download import AplicacaoPJe, documento_download_url
from juscraper.courts.trf1.client import APLICACAO_1G as TRF1_1G
from juscraper.courts.trf1.client import APLICACAO_2G as TRF1_2G
from juscraper.courts.trf3.client import APLICACAO_1G as TRF3_1G
from juscraper.courts.trf3.client import APLICACAO_2G as TRF3_2G
from tests import _pje_api
from tests._helpers import PDF_FALSO
from tests._retomada_pasta_completa import DOWNLOADS_EM_LOTE, Chamada, acordao_do_cjsg
from tests.schemas._registro import INPUT_SCHEMAS, resolve
from tests.tjpe import _cpopg_contract as tjpe
from tests.trf5._cpopg import CNJ as TRF5_CNJ
from tests.trf5._cpopg import _peca as trf5_peca
from tests.trf5._cpopg import registrar_ate_o_detalhe as trf5_ate_o_detalhe

_AMOSTRAS = Path(__file__).parent


def _pecas_do_trf(sigla: str, registrar_portal: Callable[[], None], cnj: str) -> Callable[[Any], Chamada]:
    """O ``cpopg`` da família ``_trf`` com ``download_pecas``: o detalhe e as peças HTML."""

    def registrar(_mocker) -> Chamada:
        registrar_portal()
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cpopg(
            [cnj], download_pecas=True, diretorio=pasta.parent / "pecas", retomada=pasta
        )

    return registrar


def _trf5() -> None:
    trf5_ate_o_detalhe()
    trf5_peca()


def _tjpe() -> None:
    tjpe.registrar_form()
    tjpe.registrar_busca()
    tjpe.registrar_detalhe()
    responses.add(responses.GET, tjpe.DOC_URL, body=tjpe.DOCUMENTO, content_type="text/html")


def _pecas_do_pje_api(sigla: str, metodo: str, app: AplicacaoPJe, amostras: Path) -> Callable[[Any], Chamada]:
    """O ``cpopg`` ou o ``cposg`` da família ``_pje_api`` com ``download_pecas``: um PDF por documento."""

    def registrar(_mocker) -> Chamada:
        _pje_api.registrar_processo(app, amostras, "normal")
        documentos = _pje_api.itens_do_cenario(amostras, "normal", "documentos")
        assert documentos, f"o cenário normal de {amostras} tem de ter documento"
        for documento in documentos:
            responses.add(
                responses.GET,
                documento_download_url(app.api_url, documento["id"]),
                body=PDF_FALSO,
                content_type="application/pdf",
            )
        numero = _pje_api.primeiro_resultado(amostras, "normal")["numeroProcesso"]
        return lambda pasta: getattr(jus.scraper(sigla, sleep_time=0), metodo)(
            [numero], download_pecas=True, diretorio=pasta.parent / "pecas", retomada=pasta
        )

    return registrar


CENARIOS: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    **DOWNLOADS_EM_LOTE,
    # Fora de DOWNLOADS_EM_LOTE: a pasta completa do TJMS tem o contrato do lote em tests/test_retomada_contract.py.
    ("tjms", "baixar_acordaos"): acordao_do_cjsg("tjms"),
    ("trf5", "cpopg"): _pecas_do_trf("trf5", _trf5, TRF5_CNJ),
    ("tjpe", "cpopg"): _pecas_do_trf("tjpe", _tjpe, tjpe.CNJ),
    ("trf1", "cpopg"): _pecas_do_pje_api("trf1", "cpopg", TRF1_1G, _AMOSTRAS / "trf1" / "samples" / "cpopg"),
    ("trf1", "cposg"): _pecas_do_pje_api("trf1", "cposg", TRF1_2G, _AMOSTRAS / "trf1" / "samples" / "cposg"),
    ("trf3", "cpopg"): _pecas_do_pje_api("trf3", "cpopg", TRF3_1G, _AMOSTRAS / "trf3" / "samples" / "cpopg"),
    ("trf3", "cposg"): _pecas_do_pje_api("trf3", "cposg", TRF3_2G, _AMOSTRAS / "trf3" / "samples" / "cposg"),
}

# Dívida de contrato: método com ``retomada`` que grava arquivo e devolve o caminho sem conferir que ele existe.
PENDENTES: dict[tuple[str, str], str] = dict.fromkeys(
    [(sigla, "cpopg") for sigla in ("tjac", "tjal", "tjam", "tjce", "tjms", "tjsp")],
    "o caminho_documento das movimentações vem do parse, e não de um download em lote com refazer: com retomada, "
    "o PDF de download_pecas apagado do diretorio sai com o caminho que não existe",
)

METODOS = sorted(
    chave
    for chave, (modulo, classe) in INPUT_SCHEMAS.items()
    if {"retomada", "diretorio"} <= set(resolve(modulo, classe).model_fields)
)


def _caminhos(tabela: pd.DataFrame) -> list[str]:
    """Os caminhos gravados na saída: um por linha na coluna ``caminho_*``, a lista do processo em ``pecas``."""
    coluna = next(c for c in tabela.columns if c == "pecas" or str(c).startswith("caminho_"))
    celulas = [celula if isinstance(celula, list) else [celula] for celula in tabela[coluna]]
    return [caminho for lista in celulas for caminho in lista if isinstance(caminho, str)]


def test_todo_metodo_com_retomada_que_grava_arquivo_tem_contrato_ou_motivo():
    listados = [*CENARIOS, *PENDENTES]
    repetidos = sorted({chave for chave in listados if listados.count(chave) > 1})
    assert not repetidos, f"Método em mais de uma lista de {Path(__file__).name}: {repetidos}"
    faltam = sorted(set(METODOS) - set(listados))
    assert not faltam, (
        "Método com retomada= que grava arquivo sem o contrato do arquivo apagado (a retomada o baixa de novo): "
        "ligue o refazer do laço de itens (arquivo_sumiu) e monte o cenário em CENARIOS ou registre o motivo em "
        f"PENDENTES. {faltam}"
    )
    fora = sorted(set(listados) - set(METODOS))
    assert not fora, f"Método sem retomada= ou sem diretorio em alguma lista de {Path(__file__).name}: {fora}"


@pytest.mark.parametrize("chave", list(CENARIOS), ids=[".".join(chave) for chave in CENARIOS])
@responses.activate
def test_retomada_baixa_de_novo_o_arquivo_apagado(chave, mocker, tmp_path):
    """O arquivo gravado e depois apagado é pedido de novo; a saída repete a da coleta, com o caminho que existe.

    Antes, nos lotes sem ``refazer``, a retomada devolvia o caminho do arquivo apagado, sem ``motivo_falha``.
    """
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave](mocker)
    pasta = tmp_path / "pasta"
    gravada = chamar(pasta)
    caminhos = _caminhos(gravada)
    assert caminhos, "a coleta que grava a pasta tem de gravar arquivo"
    apagado = Path(caminhos[-1])
    conteudo = apagado.read_bytes()
    apagado.unlink()
    responses.calls.reset()

    repetida = chamar(pasta)

    assert responses.calls, "a retomada tem de pedir de novo o arquivo apagado"
    assert apagado.read_bytes() == conteudo
    pd.testing.assert_frame_equal(repetida, gravada)
    responses.calls.reset()

    pd.testing.assert_frame_equal(chamar(pasta), gravada)
    assert not responses.calls, "com o arquivo de volta, a pasta completa não pede nada"
