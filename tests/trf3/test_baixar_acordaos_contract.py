"""Contratos offline do inteiro teor dos acórdãos do TRF3 (``baixar_acordaos``).

A lista de acórdãos do processo (``Acordao/PesquisarDocumento``) dá, por data
de publicação, o endereço do documento (samples ``cjsg/acordao_*.html``, de
24/12/2026).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.common.texto import html_para_texto
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVO_SEM_ACORDAO,
    EntradaInvalidaError,
    notas_do_erro,
)
from juscraper.courts.trf3.acordao import AcordaoDeOutraDataError, ProcessoSemAcordaoError
from juscraper.courts.trf3.cjsg_download import NOTA_SEM_TLS
from tests._baixar_um import baixar_um
from tests._helpers import AKAMAI_SENSOR_403, load_sample, load_sample_bytes, trocar_todas
from tests.trf3._acordao_contract import (
    PROCESSO,
    PROCESSO_PJE,
    PUBLICACAO,
    PUBLICACAO_PJE,
    ROTA,
    ROTA_PJE,
    registrar_acordao,
    registrar_documento,
    registrar_lista,
    sample,
    tabela,
)

pytestmark = pytest.mark.usefixtures("pausas")

SEM_ACORDAO = "0000001-99.2013.4.03.6100"
NUMERO = "00171127420114030000"


def _trf3():
    return jus.scraper("trf3")


def _busca(nome: str) -> pd.DataFrame:
    df: pd.DataFrame = _trf3().cjsg_parse([load_sample("trf3", f"cjsg/{nome}.html")])
    return df


def _texto(nome: str) -> str:
    return html_para_texto(sample(nome).decode("utf-8")) or ""


@pytest.mark.parametrize(
    ("processo", "publicacao", "rota", "nome"),
    [(PROCESSO, PUBLICACAO, ROTA, "gedpro"), (PROCESSO_PJE, PUBLICACAO_PJE, ROTA_PJE, "pje")],
    ids=["gedpro", "pje"],
)
@responses.activate
def test_baixa_o_acordao_da_data_e_nao_o_outro_do_processo(tmp_path, processo, publicacao, rota, nome):
    """As duas listas trazem dois acórdãos; só a rota do da data está registrada."""
    registrar_lista(processo, sample(f"lista_{nome}"))
    registrar_documento(rota, sample(f"documento_{nome}"))

    caminho = Path(baixar_um(_trf3().baixar_acordaos, tmp_path, processo=processo, data_publicacao=publicacao))

    numero = "".join(filter(str.isdigit, processo))
    assert caminho == tmp_path / "acordaos" / f"{numero}_{publicacao.isoformat()}.html"
    assert caminho.read_bytes() == sample(f"documento_{nome}")
    assert len(responses.calls) == 2


@responses.activate
def test_pdf_dos_acordaos_antigos_sai_com_a_extensao_dele(tmp_path):
    """Os acervos de até 2009 (Ita e Sita) respondem com PDF."""
    lista = trocar_todas(sample("lista_gedpro").decode(), ROTA, "BuscarDocumentoIta/63104208274390")
    pdf = load_sample_bytes("trf3", "cpopg_pecas/documento.pdf")
    registrar_lista(PROCESSO, lista.encode())
    registrar_documento("BuscarDocumentoIta/63104208274390", pdf)

    caminho = Path(baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao="23/11/2012"))

    assert caminho.name == f"{NUMERO}_2012-11-23.pdf"
    assert caminho.read_bytes() == pdf
    # A segunda chamada acha o PDF, qualquer que seja a extensão.
    assert baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao=PUBLICACAO) == str(caminho)
    assert len(responses.calls) == 2


def test_documento_antigo_tem_o_voto_que_a_busca_nao_traz():
    """Na busca, só vem o resultado, em ``decisao``; no documento, vai da ementa à assinatura do voto."""
    linha = _busca("acordaos_2012").set_index("processo").loc[PROCESSO]
    linhas = _texto("documento_gedpro").splitlines()

    assert linha["data_publicacao"] == PUBLICACAO
    assert linha["inteiro_teor"] is None
    assert str(linha["decisao"]) in "\n".join(linhas)
    assert {"EMENTA", "RELATÓRIO", "VOTO", "É o voto."} <= set(linhas)
    assert linhas[-1].startswith("Data e Hora:")


def test_documento_do_pje_vai_ate_a_assinatura():
    texto = _texto("documento_pje")
    linha = _busca("results_normal_page_01").set_index("processo").loc[PROCESSO_PJE]

    assert linha["data_publicacao"] == PUBLICACAO_PJE
    assert "RELATÓRIO" in texto.splitlines()
    assert texto.splitlines()[-1] == "Relatora do Acórdão"


@pytest.mark.parametrize("nome", ["monocraticas_page_01", "monocraticas_turmas_recursais_page_01"])
def test_monocratica_traz_a_decisao_inteira_no_inteiro_teor_da_busca(nome):
    """O ``inteiro_teor`` das monocráticas é o cabeçalho e a decisão, que ``ementa`` repete sem ele."""
    df = _busca(nome)

    for bruta, bruto in zip(df["ementa"].tolist(), df["inteiro_teor"].tolist(), strict=True):
        ementa, teor = " ".join(bruta.split()), " ".join(bruto.split())
        assert teor.startswith("PODER JUDICIÁRIO")
        assert teor.endswith(ementa[-300:])
        assert ementa in teor


@responses.activate
def test_processo_sem_acordao_na_lista_levanta(tmp_path):
    registrar_lista(SEM_ACORDAO, sample("lista_vazia"))

    with pytest.raises(ProcessoSemAcordaoError, match="00000019920134036100"):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=SEM_ACORDAO, data_publicacao=PUBLICACAO)


@responses.activate
def test_data_fora_da_lista_nao_baixa_outro_acordao(tmp_path):
    """O acórdão de outra data (os embargos, por exemplo) não serve no lugar do pedido."""
    registrar_lista(PROCESSO, sample("lista_gedpro"))

    with pytest.raises(AcordaoDeOutraDataError, match=r"24/11/2012, só em 23/11/2012, 28/03/2014"):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao="2012-11-24")

    assert len(responses.calls) == 1
    assert not (tmp_path / "acordaos").exists()


@pytest.mark.parametrize(
    ("de", "para", "mensagem"),
    [
        ("28/03/2014", "23/11/2012", "2 acórdãos publicados em 23/11/2012"),
        (f'value="{NUMERO}"', 'value="1"', "não é a lista de acórdãos"),
        ("BuscarDocumentoGedpro", "Outra", "link fora do formato"),
        ("<li ", "<p ", "sem nenhum link"),
    ],
    ids=["data-repetida", "outro-processo", "link-novo", "sem-link"],
)
@responses.activate
def test_lista_que_nao_diz_qual_e_o_acordao_levanta(tmp_path, de, para, mensagem):
    registrar_lista(PROCESSO, trocar_todas(sample("lista_gedpro").decode(), de, para).encode())

    with pytest.raises(PaginaInesperadaError, match=mensagem):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao=PUBLICACAO)


@pytest.mark.parametrize(
    "corpo",
    [
        # A página real do id que o Gedpro não conhece, com o id trocado pelo pedido.
        trocar_todas(sample("documento_invalido").decode(), "[1]", "[2468852]").encode(),
        sample("documento_pje"),
        b"",
    ],
    ids=["documento-invalido", "outro-documento", "vazio"],
)
@responses.activate
def test_resposta_que_nao_e_o_documento_levanta_e_nao_grava(tmp_path, corpo):
    registrar_lista(PROCESSO, sample("lista_gedpro"))
    registrar_documento(ROTA, corpo)

    with pytest.raises(PaginaInesperadaError, match="não é o acórdão do processo"):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao=PUBLICACAO)

    assert not (tmp_path / "acordaos").exists()


@responses.activate
def test_documento_do_pje_de_outro_processo_levanta(tmp_path):
    registrar_lista(PROCESSO_PJE, sample("lista_pje"))
    registrar_documento(ROTA_PJE, sample("documento_gedpro"))

    with pytest.raises(PaginaInesperadaError, match="não é o acórdão do processo"):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO_PJE, data_publicacao=PUBLICACAO_PJE)


@pytest.mark.parametrize(
    ("processo", "publicacao"),
    [
        (None, PUBLICACAO), ("", PUBLICACAO), ("123", PUBLICACAO), (f"{PROCESSO}x", PUBLICACAO),
        (PROCESSO, None), (PROCESSO, pd.NaT), (PROCESSO, "x"),
    ],
)
@responses.activate
def test_entrada_invalida_levanta_sem_pedido(tmp_path, processo, publicacao):
    with pytest.raises(EntradaInvalidaError):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=processo, data_publicacao=publicacao)

    assert len(responses.calls) == 0


@responses.activate
def test_403_do_akamai_levanta_o_bloqueio(tmp_path):
    registrar_lista(PROCESSO, AKAMAI_SENSOR_403, status=403)

    with pytest.raises(BotChallengeBlockedError):
        baixar_um(_trf3().baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao=PUBLICACAO)


@responses.activate
def test_lote_uma_linha_por_acordao_com_o_motivo_e_a_pausa(pausas, tmp_path):
    registrar_acordao()
    registrar_lista(SEM_ACORDAO, sample("lista_vazia"))
    registrar_lista(PROCESSO_PJE, b"<html>manutencao</html>")
    linhas = tabela(
        (PROCESSO, PUBLICACAO),
        (PROCESSO, None),
        (SEM_ACORDAO, PUBLICACAO),
        (PROCESSO, "2012-11-24"),
        (PROCESSO_PJE, PUBLICACAO_PJE),
    )

    with pytest.warns(UserWarning, match="4 download"):
        df = _trf3().baixar_acordaos(linhas, diretorio=tmp_path)

    assert list(df.columns) == ["processo", "data_publicacao", "caminho_acordao", "motivo_falha"]
    assert list(df["motivo_falha"]) == [
        None, MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_ENCONTRADO, MOTIVO_SEM_ACORDAO, MOTIVO_RESPOSTA_INESPERADA,
    ]
    assert df.loc[0, "caminho_acordao"] == str(tmp_path / "acordaos" / f"{NUMERO}_2012-11-23.html")
    assert df.loc[1:, "caminho_acordao"].isna().all()
    assert pausas == [1.0] * 4


@responses.activate
def test_lote_o_bloqueio_encerra(tmp_path):
    registrar_lista(PROCESSO, AKAMAI_SENSOR_403, status=403)

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _trf3().baixar_acordaos(
            tabela((PROCESSO, PUBLICACAO), (PROCESSO_PJE, PUBLICACAO_PJE)), diretorio=tmp_path
        )

    assert list(df["motivo_falha"]) == [MOTIVO_BLOQUEIO_ANTI_BOT] * 2
    assert len(responses.calls) == 1


@responses.activate
def test_lote_le_a_saida_do_cjsg(tmp_path):
    cjsg = _busca("acordaos_2012")
    cjsg = cjsg[cjsg["processo"] == PROCESSO]
    registrar_acordao()

    df = _trf3().baixar_acordaos(cjsg, diretorio=tmp_path)

    assert list(df.columns) == [*cjsg.columns, "caminho_acordao", "motivo_falha"]
    assert df["motivo_falha"].isna().all()


@responses.activate
def test_lote_monocratica_sai_sem_acordao_e_sem_pedido(tmp_path):
    """O processo pode ter acórdão publicado no mesmo dia, e ele não é a decisão da linha."""
    registrar_acordao()
    linhas = tabela(*[(PROCESSO, PUBLICACAO)] * 3).assign(
        base=["monocraticas", "monocraticas_turmas_recursais", "acordaos"]
    )

    with pytest.warns(UserWarning, match="2 download"):
        df = _trf3().baixar_acordaos(linhas, diretorio=tmp_path)

    assert list(df["motivo_falha"]) == [MOTIVO_SEM_ACORDAO, MOTIVO_SEM_ACORDAO, None]
    assert len(responses.calls) == 2


@pytest.mark.usefixtures("tls_real")
@pytest.mark.parametrize("com_tls", [False, True])
def test_timeout_sem_o_tls_de_navegador_diz_como_instalar_o_extra(mocker, tmp_path, com_tls):
    mocker.patch("juscraper.courts.trf3.cjsg_download.tls_navegador_disponivel", return_value=com_tls)
    trf3 = _trf3()
    mocker.patch.object(trf3, "_request_with_retry", side_effect=requests.Timeout("sem resposta"))

    with pytest.raises(requests.Timeout) as info:
        baixar_um(trf3.baixar_acordaos, tmp_path, processo=PROCESSO, data_publicacao=PUBLICACAO)

    assert notas_do_erro(info.value) == ([] if com_tls else [NOTA_SEM_TLS])
