"""Retomada de lote que grava arquivo: o arquivo gravado que sumiu do destino é baixado de novo.

O item gravado na pasta sem falha não é pedido de novo, salvo o que o ``refazer`` do laço de itens
(:class:`~juscraper.utils.consulta_em_lote.LoteDeItens`) manda refazer: nos lotes que gravam arquivo, é o
:func:`~juscraper.utils.lote.arquivo_sumiu`. Sem ele, a retomada devolve o caminho de um arquivo que não existe mais,
sem ``motivo_falha``.

Todo método público com ``retomada`` cujo schema tem ``diretorio`` (a pasta dos arquivos) está numa de quatro listas
ou só entrega a entrada ao lote comum, o que ``so_entrega_ao_lote`` confere pelo fonte. As listas:
``DOWNLOADS_EM_LOTE`` (``tests/_retomada_pasta_completa.py``; o arquivo apagado de cada um é conferido em
``tests/test_retomada_pasta_completa.py``), ``CENARIOS`` (conferido aqui: um portal simulado grava a pasta e os
arquivos, um arquivo é apagado e a mesma chamada tem de baixá-lo de novo), ``REPRESENTADOS`` (roda o mesmo código de um
método das duas primeiras, o que o teste confere nas classes) ou ``PENDENTES`` (o motivo de não haver contrato: dívida
declarada, e não isenção).

Nos ``cpopg`` e ``cposg`` com peças (``PECAS``), a consulta refeita pede só a peça apagada, e a que falha ou não acha
o processo mantém a linha gravada, com aviso, até a retomada seguinte recuperar a peça: esta parte roda num método por
laço de itens (``SEM_O_PROCESSO``). No ``cpopg`` do eSAJ, a saída comparada é ``movimentacoes``, com o
``caminho_documento`` de cada PDF, sem ``file_path`` (o HTML na pasta temporária de cada chamada); no TJMS, o Chrome do
reCAPTCHA sai trocado por um gerador falso, e cada consulta refeita leva token.
"""
from __future__ import annotations

import inspect
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.cpopg import EsajCpopgScraper
from juscraper.courts._pje_api.download import DOCUMENTOS_PATH, AplicacaoPJe, documento_download_url
from juscraper.courts.trf1.client import APLICACAO_1G as TRF1_1G
from juscraper.courts.trf3.client import APLICACAO_2G as TRF3_2G
from tests import _pje_api
from tests._esaj import _cpopg_familia_contract as esaj
from tests._helpers import PDF_FALSO
from tests._retomada_pasta_completa import DOWNLOADS_EM_LOTE, Chamada, caminhos_gravados, entregues_ao_lote
from tests.schemas._registro import INPUT_SCHEMAS, parametros_explicitos, raspadores, resolve
from tests.tjpe import _cpopg_contract as tjpe
from tests.tjrr import _helpers as tjrr
from tests.tjsp._cpopg_contract import CNJ_INCIDENTE as TJSP_CNJ
from tests.tjsp._cpopg_documentos_contract import PUBLICOS as TJSP_PUBLICOS
from tests.tjsp._cpopg_documentos_contract import _registrar_processo as tjsp_processo
from tests.trf5 import _cpopg as trf5
from tests.trf5._cpopg import _busca as trf5_busca
from tests.trf5._cpopg import _formulario as trf5_formulario
from tests.trf5._cpopg import _peca as trf5_peca

_AMOSTRAS = Path(__file__).parent


class _Pecas(NamedTuple):
    """Um ``cpopg``/``cposg`` com ``download_pecas``: o portal com o processo e as peças.

    ``peca_url`` é o começo da URL de toda peça, para contar os pedidos de peça.
    """

    registrar: Callable[[Any], Chamada]
    peca_url: str


def _pecas_do_trf(sigla: str, registrar_portal: Callable[[], None], cnj: str) -> Callable[[Any], Chamada]:
    """O ``cpopg`` da família ``_trf`` com ``download_pecas``: o detalhe e as peças HTML."""

    def registrar(_mocker) -> Chamada:
        registrar_portal()
        return lambda pasta: jus.scraper(sigla, sleep_time=0).cpopg(
            [cnj], download_pecas=True, diretorio=pasta.parent / "pecas", retomada=pasta
        )

    return registrar


def _trf5() -> None:
    trf5.registrar_ate_o_detalhe()
    trf5_peca()


def _trf5_sem_o_processo() -> None:
    trf5_formulario()
    trf5_busca("search_no_results.html")


def _tjpe() -> None:
    tjpe.registrar_form()
    tjpe.registrar_busca()
    tjpe.registrar_detalhe()
    responses.add(responses.GET, tjpe.DOC_URL, body=tjpe.DOCUMENTO, content_type="text/html")


def _pecas_do_pje_api(sigla: str, metodo: str, app: AplicacaoPJe, amostras: Path) -> _Pecas:
    """O ``cpopg`` ou o ``cposg`` da família ``_pje_api`` com ``download_pecas``: um PDF por documento."""
    numero = _pje_api.primeiro_resultado(amostras, "normal")["numeroProcesso"]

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
        return lambda pasta: getattr(jus.scraper(sigla, sleep_time=0), metodo)(
            [numero], download_pecas=True, diretorio=pasta.parent / "pecas", retomada=pasta
        )

    return _Pecas(registrar, f"{app.api_url}{DOCUMENTOS_PATH}/")


def _movimentacoes(raspador: EsajCpopgScraper, metodo: str, cnj: str, pasta: Path) -> pd.DataFrame:
    """``movimentacoes`` do ``cpopg`` (ou do ``cpopg_parse`` da pasta do ``cpopg_download``), sem ``file_path``."""
    diretorio = pasta.parent / "pecas"
    if metodo == "cpopg":
        tabelas = raspador.cpopg([cnj], download_pecas=True, diretorio=diretorio, retomada=pasta)
    else:
        baixada = raspador.cpopg_download([cnj], download_pecas=True, diretorio=diretorio, retomada=pasta)
        assert isinstance(baixada, str)
        tabelas = raspador.cpopg_parse(baixada)
    return tabelas["movimentacoes"].drop(columns="file_path")


def _pecas_do_esaj(sigla: str, metodo: str) -> _Pecas:
    """O ``cpopg`` ou o ``cpopg_download`` do eSAJ com ``download_pecas``: a página do processo e um PDF por documento.

    No TJSP, as movimentações vêm em três páginas do ``carregarMovimentacoesAjax.do``; nos demais, na página.
    """
    tjsp_ = sigla == "tjsp"
    cnj = TJSP_CNJ if tjsp_ else esaj.CNJS[sigla]

    def registrar(mocker) -> Chamada:
        if tjsp_:
            tjsp_processo()
        else:
            esaj.trocar_o_recaptcha(mocker)
            esaj.registrar_busca(sigla, cnj)
        for documento in TJSP_PUBLICOS if tjsp_ else esaj.publicos(sigla):
            esaj.registrar_documento(sigla, documento)
        return lambda pasta: _movimentacoes(
            jus.scraper(sigla, sleep_time=0, download_path=str(pasta.parent / "download")), metodo, cnj, pasta
        )

    return _Pecas(registrar, f"{esaj.base_url(sigla)}pastadigital/getPDF.do")


# O TJAC não muda nada da família e representa os outros; o TJSP pede as movimentações à parte, e o TJMS, o token.
_ESAJ = ("tjac", "tjms", "tjsp")
_TRF1_CPOPG = _AMOSTRAS / "trf1" / "samples" / "cpopg"
_TRF1_NUMERO = _pje_api.primeiro_resultado(_TRF1_CPOPG, "normal")["numeroProcesso"]

PECAS: dict[tuple[str, str], _Pecas] = {
    ("trf5", "cpopg"): _Pecas(_pecas_do_trf("trf5", _trf5, trf5.CNJ), trf5.DOC_URL),
    ("tjpe", "cpopg"): _Pecas(_pecas_do_trf("tjpe", _tjpe, tjpe.CNJ), tjpe.DOC_URL),
    ("trf1", "cpopg"): _pecas_do_pje_api("trf1", "cpopg", TRF1_1G, _TRF1_CPOPG),
    ("trf3", "cposg"): _pecas_do_pje_api("trf3", "cposg", TRF3_2G, _AMOSTRAS / "trf3" / "samples" / "cposg"),
    **{(sigla, "cpopg"): _pecas_do_esaj(sigla, "cpopg") for sigla in _ESAJ},
}


def _tjrr_cjsg(_mocker) -> Chamada:
    """O ``cjsg`` do TJRR com os PDFs das monocráticas: a página do PDF apagado é refeita inteira."""
    tjrr.registrar_portal_com_pdfs()
    return lambda pasta: jus.scraper("tjrr", sleep_time=0).cjsg(
        "dano moral", paginas=range(1, 3), diretorio=pasta.parent / "pdfs", retomada=pasta
    )


CENARIOS: dict[tuple[str, str], Callable[[Any], Chamada]] = {
    **{chave: pecas.registrar for chave, pecas in PECAS.items()},
    # O mesmo lote do cpopg: basta o arquivo apagado.
    **{(sigla, "cpopg_download"): _pecas_do_esaj(sigla, "cpopg_download").registrar for sigla in _ESAJ},
    ("tjrr", "cjsg"): _tjrr_cjsg,
}

#: Método que roda o mesmo código de outro, com o contrato: só mudam as constantes da classe (URL, sigla, política).
REPRESENTADOS: dict[tuple[str, str], tuple[str, str]] = {
    **{
        (sigla, metodo): ("tjac", metodo)
        for sigla in ("tjal", "tjam", "tjce") for metodo in ("cpopg", "cpopg_download")
    },
    ("trf3", "cpopg"): ("trf1", "cpopg"),
    ("trf1", "cposg"): ("trf3", "cposg"),
}

# O que a classe de um representado (ou do representante) pode trocar da família, por não tocar a retomada.
TROCAS_ACEITAS = {
    "_configure_session": "o adaptador TLS do TJCE",
    "_avisar_dos_numeros": "o aviso do TRF1 sobre os números de Minas, antes da consulta",
}

# Dívida de contrato: método com ``retomada`` que grava arquivo e devolve o caminho sem conferir que ele existe.
PENDENTES: dict[tuple[str, str], str] = {}


def _metodos() -> list[tuple[str, str]]:
    """Os métodos com ``retomada`` que gravam arquivo: pelo schema e, no ``<endpoint>_download``, pela assinatura.

    O ``<endpoint>_download`` não tem schema no registro: grava arquivo na retomada o que recebe ``retomada`` e
    ``download_pecas`` por nome (o ``diretorio`` dele pode só trocar a pasta dos HTML, que a retomada recusa, e o
    do ``_trf`` e do ``_pje_api`` recusa as peças).
    """
    metodos = set()
    for chave, (modulo, classe) in INPUT_SCHEMAS.items():
        if {"retomada", "diretorio"} <= set(resolve(modulo, classe).model_fields):
            metodos.add(chave)
        sigla, endpoint = chave
        twin = getattr(raspadores().get(sigla), f"{endpoint}_download", None)
        if twin is not None and {"retomada", "download_pecas"} <= parametros_explicitos(twin):
            metodos.add((sigla, f"{endpoint}_download"))
    return sorted(metodos)


METODOS = _metodos()


def test_todo_metodo_com_retomada_que_grava_arquivo_tem_contrato_ou_motivo():
    listados = [*DOWNLOADS_EM_LOTE, *CENARIOS, *REPRESENTADOS, *PENDENTES]
    repetidos = sorted({chave for chave in listados if listados.count(chave) > 1})
    assert not repetidos, f"Método em mais de uma lista de {Path(__file__).name}: {repetidos}"
    sem_lista = set(METODOS) - set(listados)
    faltam = sorted(sem_lista - entregues_ao_lote(sem_lista))
    assert not faltam, (
        "Método com retomada= que grava arquivo sem o contrato do arquivo apagado (a retomada o baixa de novo): "
        "ligue o refazer do laço de itens (arquivo_sumiu) e monte o cenário em CENARIOS (ou em "
        "DOWNLOADS_EM_LOTE, se usa baixar_em_lote e faz mais do que entregar a entrada a ela), aponte em "
        "REPRESENTADOS o método que roda o mesmo código ou "
        f"registre o motivo em PENDENTES. {faltam}"
    )
    fora = sorted(set(listados) - set(METODOS))
    assert not fora, f"Método sem retomada= ou sem diretorio em alguma lista de {Path(__file__).name}: {fora}"


def _familia(classe: type, metodo: str) -> type:
    """A classe que define ``metodo`` para ``classe``."""
    return next(base for base in classe.__mro__ if metodo in vars(base))


def _trocas(classe: type, familia: type) -> set[str]:
    """Os métodos e propriedades de ``familia`` que ``classe`` troca; as constantes (em maiúsculas) e a política não."""
    return {
        nome for nome in dir(familia)
        if not nome.startswith("__") and not nome.isupper() and nome != "perfis_http"
        and inspect.getattr_static(classe, nome) is not inspect.getattr_static(familia, nome)
    }


def test_representado_roda_o_mesmo_codigo_do_representante():
    """O método sem cenário próprio e o que o representa vêm da mesma classe, e nenhum dos dois troca nada dela."""
    for (sigla, metodo), (sigla_do_rep, metodo_do_rep) in REPRESENTADOS.items():
        assert (sigla_do_rep, metodo_do_rep) in CENARIOS
        assert metodo == metodo_do_rep
        classe, representante = raspadores()[sigla], raspadores()[sigla_do_rep]
        familia = _familia(classe, metodo)
        assert familia is _familia(representante, metodo), f"{sigla}.{metodo} tem código próprio: monte o cenário dele"
        trocas = (_trocas(classe, familia) | _trocas(representante, familia)) - set(TROCAS_ACEITAS)
        assert not trocas, (
            f"{sigla}.{metodo} ou {sigla_do_rep}.{metodo} troca {sorted(trocas)} de {familia.__name__}: "
            f"monte em CENARIOS o cenário de {sigla}.{metodo}"
        )


@pytest.mark.parametrize("chave", list(CENARIOS), ids=[".".join(chave) for chave in CENARIOS])
@responses.activate
def test_retomada_baixa_de_novo_so_o_arquivo_apagado(chave, mocker, tmp_path):
    """O arquivo gravado e depois apagado é pedido de novo; a saída repete a da coleta, com o caminho que existe.

    Das peças do processo, só a apagada é pedida: as que estão em ``diretorio`` ficam sem pedido.

    Antes, nos lotes sem ``refazer``, a retomada devolvia o caminho do arquivo apagado, sem ``motivo_falha``.
    """
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave](mocker)
    pasta = tmp_path / "pasta"
    gravada = chamar(pasta)
    caminhos = caminhos_gravados(gravada)
    assert caminhos, "a coleta que grava a pasta tem de gravar arquivo"
    apagado = Path(caminhos[-1])
    conteudo = apagado.read_bytes()
    apagado.unlink()
    responses.calls.reset()

    repetida = chamar(pasta)

    assert responses.calls, "a retomada tem de pedir de novo o arquivo apagado"
    if chave in PECAS:
        pedidas = [url for call in responses.calls if (url := str(call.request.url)).startswith(PECAS[chave].peca_url)]
        assert len(pedidas) == 1, f"só a peça apagada é pedida, de {len(caminhos)}: {pedidas}"
    assert apagado.read_bytes() == conteudo
    pd.testing.assert_frame_equal(repetida, gravada)
    responses.calls.reset()

    pd.testing.assert_frame_equal(chamar(pasta), gravada)
    assert not responses.calls, "com o arquivo de volta, a pasta completa não pede nada"


# O cpopg do eSAJ já compara o ``diretorio`` absoluto: o relativo, de outra pasta corrente, é outra busca, e a pasta
# a recusa (``EsajCpopgScraper._cpopg_na_retomada``).
_DIRETORIO_COMO_PASSADO = [chave for chave in CENARIOS if chave[0] not in _ESAJ]


@pytest.mark.parametrize("chave", _DIRETORIO_COMO_PASSADO, ids=[".".join(c) for c in _DIRETORIO_COMO_PASSADO])
@responses.activate
def test_retomar_de_outra_pasta_corrente_acha_os_arquivos(chave, mocker, tmp_path, monkeypatch):
    """Com ``diretorio`` relativo, o caminho vai absoluto para a pasta, e retomar de outra pasta corrente não pede nada.

    Os cenários gravam os arquivos ao lado da pasta (ou nela): com a pasta relativa, o ``diretorio`` também o é.
    """
    mocker.patch("time.sleep")
    chamar = CENARIOS[chave](mocker)
    uma, outra = tmp_path / "uma", tmp_path / "outra"
    uma.mkdir()
    monkeypatch.chdir(uma)
    gravada = chamar(Path("pasta"))
    caminhos = caminhos_gravados(gravada)
    assert caminhos
    assert all(Path(caminho).is_absolute() for caminho in caminhos)
    shutil.copytree(uma / "pasta", outra / "pasta")
    monkeypatch.chdir(outra)
    responses.calls.reset()

    pd.testing.assert_frame_equal(chamar(Path("pasta")), gravada)
    assert not responses.calls, "os arquivos gravados existem: a pasta completa não pede nada"


# O portal que não acha o processo e o número no aviso, num método por laço de itens com ``sem_dados`` (o do eSAJ, o do
# ``_pje_api`` e o do ``_trf``): os demais de PECAS usam o mesmo laço, e a página sem o processo de cada tribunal, os
# contratos do ``cpopg`` dele conferem.
SEM_O_PROCESSO: dict[tuple[str, str], tuple[Callable[[], None], str]] = {
    ("tjms", "cpopg"): (
        lambda: esaj.registrar_busca("tjms", esaj.CNJS["tjms"], "cpopg/search_sem_informacoes.html"),
        esaj.CNJS["tjms"],
    ),
    ("trf1", "cpopg"): (
        lambda: _pje_api.registrar_busca(TRF1_1G, _TRF1_CPOPG, "sem_resultado", _TRF1_NUMERO),
        "".join(filter(str.isdigit, _TRF1_NUMERO)),
    ),
    ("trf5", "cpopg"): (_trf5_sem_o_processo, trf5.CNJ),
}


@pytest.mark.parametrize("falha", ["sem_o_processo", "sem_conexao"])
@pytest.mark.parametrize("chave", list(SEM_O_PROCESSO), ids=[".".join(chave) for chave in SEM_O_PROCESSO])
@responses.activate
def test_consulta_refeita_sem_o_processo_mantem_a_linha_gravada(chave, falha, mocker, tmp_path):
    """A consulta refeita que não acha o processo, ou que falha, não apaga a linha gravada; a seguinte recupera.

    Antes, a linha gravada com os dados do processo dava lugar à linha só com ``id_cnj``: sem o processo na
    busca, sem motivo nem peças, e o processo nunca mais era pedido. Sem rota registrada, todo pedido falha
    por conexão (o ``responses`` recusa a URL).
    """
    mocker.patch("time.sleep")
    registrar = PECAS[chave].registrar
    sem_o_processo, cnj = SEM_O_PROCESSO[chave]
    pasta = tmp_path / "pasta"
    chamar = registrar(mocker)
    gravada = chamar(pasta)
    apagada = Path(caminhos_gravados(gravada)[-1])
    conteudo = apagada.read_bytes()
    apagada.unlink()
    responses.reset()
    if falha == "sem_o_processo":
        sem_o_processo()

    with pytest.warns(UserWarning, match=f"consulta refeita voltou sem os dados de 1 item.*{cnj}"):
        mantida = chamar(pasta)

    assert responses.calls or falha == "sem_conexao"
    pd.testing.assert_frame_equal(mantida, gravada)
    assert not apagada.exists()

    responses.reset()
    registrar(mocker)
    pd.testing.assert_frame_equal(chamar(pasta), gravada)
    assert apagada.read_bytes() == conteudo
