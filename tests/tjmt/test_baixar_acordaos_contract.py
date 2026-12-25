"""Contratos offline de ``baixar_acordao`` e ``baixar_acordaos`` do TJMT, pela Consulta Processual.

Os samples trazem só o que o raspador lê (a resposta real tem CPF e filiação das partes), e o PDF é fictício; que o
PDF real é o da decisão da linha se confere ao vivo (``test_cjsg.py``).
"""
import json
from pathlib import Path

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_NAO_PDF,
)
from juscraper.courts.tjmt.acordao import (
    CONSULTA_URL,
    AcordaoNaoPdfError,
    DecisaoInvalidaError,
    DocumentoIndisponivelError,
)
from juscraper.courts.tjmt.parse import cjsg_tabela
from tests._helpers import load_sample_bytes, urls_enviadas
from tests.tjmt._acordao_contract import (
    CHAVE,
    CODIGO_2G,
    ID,
    NUMERO,
    PDF,
    PROCESSO,
    registrar,
    registrar_autos,
    registrar_documentos,
    registrar_pdf,
    sample,
    tabela,
)

NEGADO = load_sample_bytes("tjmt", "consulta_processual/acesso_negado.html")


def _tjmt(sleep_time: float = 0):
    return jus.scraper("tjmt", sleep_time=sleep_time)


@responses.activate
def test_pdf_e_o_do_documento_com_o_id_da_linha(tmp_path):
    """Dos três documentos dos autos de 2º grau, vai a chave do que tem o ``id``; os autos do 1º grau ficam de fora."""
    registrar()

    caminho = _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert Path(caminho) == tmp_path / "acordaos" / f"{NUMERO}_{ID}.pdf"
    assert Path(caminho).read_bytes() == PDF
    assert [url.removeprefix(CONSULTA_URL) for url in urls_enviadas()] == [
        f"/ProcessosJudiciais/v2?Skip=0&Take=20&numeroUnico={NUMERO}",
        f"/ProcessosJudiciais/{NUMERO}/{CODIGO_2G}",
        f"/DocumentosProcessosJudiciais/{NUMERO}/{CODIGO_2G}/documentos/{CHAVE}",
    ]


@responses.activate
def test_sem_diretorio_grava_no_download_path_e_nao_pede_de_novo(tmp_path):
    registrar()
    tjmt = jus.scraper("tjmt", sleep_time=0, download_path=str(tmp_path))

    caminho = tjmt.baixar_acordao(NUMERO, str(ID))
    assert tjmt.baixar_acordao(PROCESSO, f" {ID} ") == caminho

    assert Path(caminho) == tmp_path / "acordaos" / f"{NUMERO}_{ID}.pdf"
    assert len(responses.calls) == 3


@pytest.mark.parametrize(
    ("processo", "id_documento", "mensagem"),
    [
        ("396/2007", 2099, "não é um número CNJ"),
        (None, ID, "não é um número CNJ"),
        (PROCESSO, 0, "Proteus"),
        (PROCESSO, None, "Proteus"),
        (PROCESSO, "../1", "Proteus"),
        (PROCESSO, True, "Proteus"),
    ],
)
@responses.activate
def test_entrada_invalida_levanta_sem_pedido(tmp_path, processo, id_documento, mensagem):
    with pytest.raises(DecisaoInvalidaError, match=mensagem):
        _tjmt().baixar_acordao(processo, id_documento, diretorio=tmp_path)

    assert len(responses.calls) == 0


@responses.activate
def test_processo_que_a_consulta_nao_conhece(tmp_path):
    """A API responde 200, com ``itens`` nulo."""
    assert sample("autos_inexistentes.json")["itens"] is None
    registrar_autos(sample("autos_inexistentes.json"))

    with pytest.raises(DocumentoIndisponivelError, match="não traz o documento") as erro:
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert (erro.value.processo, erro.value.id_documento, erro.value.sigiloso) == (NUMERO, str(ID), False)


@pytest.mark.parametrize("campos", [{"idInstancia": 1}, {"numeroUnico": "0" * 20}], ids=["1o-grau", "outro-processo"])
@responses.activate
def test_autos_de_outro_grau_ou_de_outro_processo_nao_sao_abertos(tmp_path, campos):
    """O PJe do 1º grau tem a própria contagem de ids: o mesmo id lá seria de outro documento."""
    autos = sample("autos.json")
    for item in autos["itens"]:
        item.update(campos)
    registrar_autos(autos)

    with pytest.raises(DocumentoIndisponivelError):
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert len(responses.calls) == 1


@responses.activate
def test_procura_nos_varios_autos_de_2o_grau(tmp_path):
    autos = sample("autos.json")
    autos["itens"].insert(0, {"numeroUnico": NUMERO, "codigoProcesso": 7, "idInstancia": 2})
    registrar_autos(autos)
    registrar_documentos({"eventos": [{"documentos": None}, {"documentos": []}]}, codigo=7)
    registrar_documentos(sample("documentos.json"))
    registrar_pdf()

    assert Path(_tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)).read_bytes() == PDF


@responses.activate
def test_documento_sigiloso_nao_e_pedido(tmp_path):
    documentos = sample("documentos.json")
    for evento in documentos["eventos"]:
        for documento in evento["documentos"]:
            documento["sigiloso"] = True
    registrar_autos(sample("autos.json"))
    registrar_documentos(documentos)

    with pytest.raises(DocumentoIndisponivelError, match="sigiloso") as erro:
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert erro.value.sigiloso
    assert len(responses.calls) == 2


@pytest.mark.parametrize(
    ("corpo", "mensagem"),
    [
        ({}, "itens"),
        ({"itens": "x"}, "itens"),
        ({"itens": ["x"]}, "itens"),
        (["FULANA DE TAL"], "objeto JSON"),
        ({"itens": [{"numeroUnico": NUMERO, "idInstancia": 2}]}, "codigoProcesso"),
        ({"itens": []}, "0 dos None autos"),
        ({"itens": [], "totalRegistros": 21}, "0 dos 21 autos"),
    ],
    ids=["sem-lista", "texto", "itens-texto", "lista-no-topo", "sem-codigo", "sem-total", "autos-de-fora"],
)
@responses.activate
def test_consulta_em_outra_forma_nao_vira_nao_encontrado(tmp_path, corpo, mensagem):
    """O erro não cita o corpo, que na resposta real traz dados das partes."""
    registrar_autos(corpo)

    with pytest.raises(PaginaInesperadaError, match=mensagem) as erro:
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert "FULANA" not in str(erro.value)


@responses.activate
def test_documento_sem_a_chave_nao_e_pedido(tmp_path):
    registrar_autos(sample("autos.json"))
    registrar_documentos({"eventos": [{"documentos": [{"idDocumento": ID, "chaveAcesso": None}]}]})

    with pytest.raises(PaginaInesperadaError, match="chaveAcesso"):
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert len(responses.calls) == 2


@responses.activate
def test_decisao_do_proteus_nao_e_pedida(tmp_path):
    """Os acórdãos do Proteus têm id de outra contagem, que no PJe pode ser de outro documento."""
    with pytest.warns(UserWarning, match="1 download"):
        df = _tjmt().baixar_acordaos(tabela(358130).assign(origem="Proteus"), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_ENTRADA_INVALIDA]
    assert len(responses.calls) == 0


@responses.activate
def test_resposta_que_nao_e_pdf_nao_e_gravada(tmp_path):
    registrar_autos(sample("autos.json"))
    registrar_documentos(sample("documentos.json"))
    registrar_pdf(b"<html><title>FULANA DE TAL</title></html>")

    with pytest.raises(AcordaoNaoPdfError, match="sem PDF") as erro:
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert erro.value.motivo == MOTIVO_NAO_PDF
    assert "FULANA" not in str(erro.value)
    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_acesso_negado_encerra_o_lote_na_primeira_resposta(tmp_path):
    """Sem nova tentativa: o firewall responderia o mesmo às linhas seguintes."""
    responses.add(responses.GET, f"{CONSULTA_URL}/ProcessosJudiciais/v2", body=NEGADO, status=403)

    with pytest.warns(UserWarning, match="2 download"):
        df = _tjmt().baixar_acordaos(tabela(ID, 1), diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_BLOQUEIO_ANTI_BOT] * 2
    assert len(responses.calls) == 1


@responses.activate
def test_acesso_negado_levanta_no_avulso(tmp_path):
    responses.add(responses.GET, f"{CONSULTA_URL}/ProcessosJudiciais/v2", body=NEGADO, status=403)

    with pytest.raises(BotChallengeBlockedError, match="TJMT"):
        _tjmt().baixar_acordao(PROCESSO, ID, diretorio=tmp_path)


@responses.activate
def test_lote_uma_linha_por_decisao_com_o_motivo_da_falha(tmp_path):
    registrar()

    with pytest.warns(UserWarning, match="2 download") as avisos:
        df = _tjmt().baixar_acordaos(tabela(ID, 0, 999), diretorio=tmp_path)

    assert list(df.columns) == ["processo", "id", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{NUMERO}_{ID}.pdf")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert "não traz o documento nos autos de 2º grau" in str(avisos[0].message)


@responses.activate
def test_lote_le_a_monocratica_sem_texto_do_cjsg(tmp_path):
    """O ``id`` da jurisprudência é o ``idDocumento`` da Consulta Processual."""
    pagina = json.loads(load_sample_bytes("tjmt", "cjsg/monocraticas_publicacao_0001.json"))
    cjsg = cjsg_tabela([pagina]).head(1)
    assert cjsg["inteiro_teor"].isna().all()
    registrar()

    df = _tjmt().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()


@responses.activate
def test_espera_sleep_time_entre_os_tres_pedidos(pausas, tmp_path):
    registrar()

    _tjmt(sleep_time=2.0).baixar_acordao(PROCESSO, ID, diretorio=tmp_path)

    assert pausas == [2.0, 2.0]
