"""Contratos offline das movimentações dos processos físicos (``movimentacoes``) do STM.

Cada processo é um GET em ``modal_feitos.php?doc_type=movimentacoes``. Os
samples saem de ``tests/fixtures/capture/stm.py`` (ver
``samples/movimentacoes/README.md``).
"""
import math

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_RESPOSTA_INESPERADA,
    LoteEncerradoError,
)
from juscraper.courts.stm.download import build_modal_params
from juscraper.courts.stm.lote import PAUSA_ANTES_DA_SEGUNDA_RODADA
from juscraper.courts.stm.movimentacoes_download import MODAL_URL
from juscraper.courts.stm.movimentacoes_parse import COLUNAS, movimentacoes_parse_manager
from tests._helpers import load_sample, load_sample_bytes, params_enviados

COM_DOCUMENTO = "a7fc40acdc77117f9b4b94aad657d928"
COMPLEMENTO_E_DOCUMENTO = "6311bbae5cc48a9c47d54d1cd860e405"
SINAIS_SOLTOS = "d8927820fa9da84109420f51ae00df41"
VAZIO = "711353f21c4f5720aa2e6e192358e9e8"
MOJIBAKE = "4f10fc44959c2538eb047cd5e78f085a"
CONTROLES_C1 = "97c7a02d8f659688f60d4955e9b12f8d"


def _add(id_processo: str, sample: str | None = None, *, body: str | bytes | None = None, status: int = 200) -> None:
    """Registra a resposta do modal para ``id_processo``; registrada duas vezes, sai na ordem."""
    responses.add(
        responses.GET,
        MODAL_URL,
        body=load_sample("stm", f"movimentacoes/{sample}") if sample is not None else (body or ""),
        status=status,
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_modal_params("feitos", id_processo, "movimentacoes"))],
    )


def _pedidos() -> list[str]:
    return [str(params_enviados(call.request)["uuid"]) for call in responses.calls]


def _stm():
    return jus.scraper("stm", sleep_time=0)


@responses.activate
def test_movimentacoes_de_um_processo_com_o_link_do_documento(mocker):
    """O link do documento sai em ``url_documento``, fora da descrição, e ``ordem`` conta a partir da mais recente."""
    mocker.patch("time.sleep")
    _add(COM_DOCUMENTO, "com_documento.html")

    df = _stm().movimentacoes(COM_DOCUMENTO)

    assert list(df.columns) == COLUNAS
    assert len(df) == 47
    assert list(df["ordem"]) == list(range(1, 48))
    assert (df["id_processo"] == COM_DOCUMENTO).all()
    assert pd.api.types.is_datetime64_any_dtype(df["data"])
    assert df["data"].is_monotonic_decreasing
    assert df.loc[0, "data"] == pd.Timestamp("2016-04-20 17:33:07")
    assert df.loc[0, "descricao"] == "RECEBIMENTO PELO ARQUIVO (AUTOS FINDOS - ENCERRAMENTO)"
    assert df.loc[0, "complemento"] == "CAIXA Nº 252 DES."
    com_link = df[df["url_documento"].notna()]
    assert len(com_link) == 2
    assert com_link["url_documento"].str.fullmatch(r"http://www2\.stm\.jus\.br/upload/sam/.+\.PDF").all()
    assert not df["descricao"].str.contains("<").any()
    assert com_link["complemento"].isna().all()
    assert not df["vazio"].any()
    assert df["motivo_falha"].isna().all()


@responses.activate
def test_complemento_com_quebras_de_linha_e_documento_na_mesma_movimentacao(mocker):
    mocker.patch("time.sleep")
    _add(COMPLEMENTO_E_DOCUMENTO, "complemento_e_documento.html")

    df = _stm().movimentacoes([COMPLEMENTO_E_DOCUMENTO])

    assert len(df) == 48
    julgamento = df[df["url_documento"].notna()].iloc[0]
    assert julgamento["descricao"].startswith("JULGAMENTO - SEM RESOLUÇÃO DE MÉRITO")
    assert julgamento["complemento"].startswith("CPJ Ex em 07/06/16")
    assert "<" not in julgamento["complemento"]
    assert df["complemento"].str.contains("\n", na=False).any()
    assert not df["complemento"].str.contains("<br", na=False).any()


@responses.activate
def test_sinais_soltos_no_complemento_ficam_no_texto(mocker):
    """``<<MPM>>`` não é tag: fica no complemento, e a movimentação não se perde."""
    mocker.patch("time.sleep")
    _add(SINAIS_SOLTOS, "sinais_soltos.html")

    df = _stm().movimentacoes([SINAIS_SOLTOS])

    assert len(df) == 62
    assert df["complemento"].str.contains("<<MPM>>", regex=False, na=False).any()


@responses.activate
def test_resposta_vazia_e_pedida_de_novo_na_segunda_rodada(mocker):
    """O vazio da primeira rodada pode ser falha passageira: a segunda, depois da pausa, traz as movimentações."""
    sleep = mocker.patch("time.sleep")
    _add(VAZIO, body="")
    _add(VAZIO, "com_documento.html")
    _add(COM_DOCUMENTO, "com_documento.html")

    df = _stm().movimentacoes([VAZIO, COM_DOCUMENTO])

    assert _pedidos() == [VAZIO, COM_DOCUMENTO, VAZIO]
    assert mocker.call(PAUSA_ANTES_DA_SEGUNDA_RODADA) in sleep.call_args_list
    assert list(df.groupby("id_processo", sort=False).size()) == [47, 47]
    assert not df["vazio"].any()


@pytest.mark.parametrize(
    "corpo", [load_sample("stm", "movimentacoes/vazio.html"), "<hr/>\n"], ids=["vazio", "separador"]
)
@responses.activate
def test_resposta_vazia_nas_duas_rodadas_sai_vazio_com_aviso(mocker, corpo):
    """O corpo vazio, ou só com o separador, conta como resposta sem movimentação."""
    mocker.patch("time.sleep")
    _add(VAZIO, body=corpo)
    _add(VAZIO, body=corpo)
    _add(COM_DOCUMENTO, "com_documento.html")

    with pytest.warns(UserWarning, match=rf"respondeu vazio a 1 processo\(s\).*{VAZIO}"):
        df = _stm().movimentacoes([VAZIO, COM_DOCUMENTO])

    assert _pedidos() == [VAZIO, COM_DOCUMENTO, VAZIO]
    vazio = df[df["id_processo"] == VAZIO]
    assert len(vazio) == 1
    assert bool(vazio["vazio"].item())
    assert vazio["motivo_falha"].item() is None
    assert pd.isna(vazio["ordem"].item())
    assert len(df) == 48


def test_id_invalido_sai_entrada_invalida_sem_pedido(mocker):
    """A célula vazia de um processo eletrônico (``None``, ``NaN``) e o id fora da forma não vão à rede."""
    mocker.patch("time.sleep")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        with pytest.warns(UserWarning, match="3 consulta"):
            df = _stm().movimentacoes(pd.Series([None, math.nan, "7000068-04.2026.7.04.0004"]))
        assert not rsps.calls
    assert list(df["motivo_falha"]) == [MOTIVO_ENTRADA_INVALIDA] * 3
    assert not df["vazio"].any()


@responses.activate
def test_resposta_fora_da_forma_falha_o_processo_e_e_pedida_de_novo(mocker):
    """Uma página no lugar do fragmento recusa o processo inteiro, em vez de devolver parte das movimentações."""
    mocker.patch("time.sleep")
    pagina = "<html><body><h1>Erro</h1></body></html>"
    _add(COM_DOCUMENTO, body=pagina)
    _add(COM_DOCUMENTO, body=pagina)

    with pytest.warns(UserWarning, match=MOTIVO_RESPOSTA_INESPERADA):
        df = _stm().movimentacoes([COM_DOCUMENTO])

    assert _pedidos() == [COM_DOCUMENTO, COM_DOCUMENTO]
    assert list(df["motivo_falha"]) == [MOTIVO_RESPOSTA_INESPERADA]


def test_mojibake_no_fim_do_trecho_e_desfeito():
    r"""O par ``"Ã\xa0"`` (o ``à``) no fim da descrição não perde o segundo caractere para o ``strip``."""
    (movimentacao,) = movimentacoes_parse_manager([(COM_DOCUMENTO, "01/01/2020 10:00:00 - Remessa Ã\xa0", None)])[
        "descricao"
    ]
    assert movimentacao == "Remessa à"


def test_parse_recusa_data_impossivel():
    with pytest.raises(PaginaInesperadaError, match="data possível"):
        movimentacoes_parse_manager([(COM_DOCUMENTO, "31/02/2016 10:00:00 - BAIXA", None)])


@responses.activate
def test_retomada_aceita_celula_vazia_do_pandas(mocker, tmp_path):
    """``pd.NA`` (coluna com tipo anulável) sai ``entrada_invalida``, também com a pasta da retomada."""
    mocker.patch("time.sleep")
    with pytest.warns(UserWarning, match="entrada_invalida"):
        df = _stm().movimentacoes(pd.Series([pd.NA], dtype="string"), retomada=tmp_path / "movs")

    assert df["motivo_falha"].tolist() == [MOTIVO_ENTRADA_INVALIDA]


def test_parse_recusa_trecho_que_nao_e_movimentacao():
    fragmento = load_sample("stm", "movimentacoes/com_documento.html") + "<hr/>texto solto sem data"
    with pytest.raises(PaginaInesperadaError, match="texto solto"):
        movimentacoes_parse_manager([(COM_DOCUMENTO, fragmento, None)])


@responses.activate
def test_waf_encerra_o_lote_sem_segunda_rodada(mocker):
    mocker.patch("time.sleep")
    _add(COM_DOCUMENTO, "com_documento.html")
    responses.add(
        responses.GET,
        MODAL_URL,
        body=load_sample_bytes("stm", "cjsg/waf_rejected.html"),
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_modal_params("feitos", VAZIO, "movimentacoes"))],
    )

    with pytest.warns(UserWarning, match=MOTIVO_BLOQUEIO_ANTI_BOT):
        df = _stm().movimentacoes([COM_DOCUMENTO, VAZIO, SINAIS_SOLTOS])

    assert _pedidos() == [COM_DOCUMENTO, VAZIO]
    falhas = df[df["motivo_falha"].notna()]
    assert list(falhas["id_processo"]) == [VAZIO, SINAIS_SOLTOS]
    assert set(falhas["motivo_falha"]) == {MOTIVO_BLOQUEIO_ANTI_BOT}


@responses.activate
def test_retomada_pede_so_o_que_falta_e_os_vazios(mocker, tmp_path):
    """O bloqueio grava o que veio antes; a retomada pede o bloqueado, o seguinte e de novo o vazio."""
    mocker.patch("time.sleep")
    ids = [VAZIO, COM_DOCUMENTO, SINAIS_SOLTOS]
    pasta = tmp_path / "movs"
    _add(VAZIO, "vazio.html")
    responses.add(
        responses.GET,
        MODAL_URL,
        body=load_sample_bytes("stm", "cjsg/waf_rejected.html"),
        content_type="text/html; charset=utf-8",
        match=[query_param_matcher(build_modal_params("feitos", COM_DOCUMENTO, "movimentacoes"))],
    )
    # O bloqueio levanta, sem a segunda rodada; a pasta guarda o vazio com o motivo interno, e a retomada o pede.
    with pytest.raises(ColetaParcialError) as erro:
        _stm().movimentacoes(ids, retomada=pasta)
    assert isinstance(erro.value.__cause__, LoteEncerradoError)
    assert _pedidos() == [VAZIO, COM_DOCUMENTO]

    responses.reset()
    _add(VAZIO, "vazio.html")
    _add(COM_DOCUMENTO, "com_documento.html")
    _add(SINAIS_SOLTOS, "sinais_soltos.html")
    with pytest.warns(UserWarning, match="respondeu vazio"):
        df = _stm().movimentacoes(ids, retomada=pasta)

    # 1ª rodada: os três (o vazio volta); 2ª rodada: o vazio de novo.
    assert _pedidos() == [VAZIO, COM_DOCUMENTO, SINAIS_SOLTOS, VAZIO]
    assert list(df.drop_duplicates("id_processo")["id_processo"]) == ids
    assert len(df) == 1 + 47 + 62
    assert df["motivo_falha"].isna().all()
    assert df.loc[df["id_processo"] == VAZIO, "vazio"].all()


def test_id_processo_aceita_um_id_e_recusa_o_que_nao_e_colecao():
    stm = _stm()
    with pytest.raises(TypeError, match="coleção"):
        stm.movimentacoes(123)
    with pytest.raises(TypeError, match="pagina"):
        stm.movimentacoes([COM_DOCUMENTO], pagina=1)


@pytest.mark.parametrize(
    ("entrada", "mensagem"),
    [
        (pd.DataFrame({"id_processo": [COM_DOCUMENTO], "numero": ["1"]}), r'coleção.*df\["id_processo"\]'),
        ({"id_processo": COM_DOCUMENTO}, r'coleção.*df\["id_processo"\]'),
        (COM_DOCUMENTO.encode(), "coleção"),
        (bytearray(COM_DOCUMENTO.encode()), "coleção"),
    ],
    ids=["dataframe", "dict", "bytes", "bytearray"],
)
def test_id_processo_recusa_tabela_dicionario_e_bytes_sem_pedido(entrada, mensagem):
    # Percorridos, dariam os nomes das colunas, as chaves ou os bytes como ids.
    with responses.RequestsMock() as rsps, pytest.raises(TypeError, match=mensagem):
        _stm().movimentacoes(entrada)
    assert not rsps.calls


@responses.activate
def test_mojibake_em_uma_e_em_duas_camadas_e_desfeito(mocker):
    r"""O mojibake em uma camada ("OfÃ\xadcio") e em duas ("DecisÃ\x83Â£o") volta ao texto que codificava."""
    mocker.patch("time.sleep")
    _add(MOJIBAKE, "mojibake.html")

    df = _stm().movimentacoes(MOJIBAKE)

    textos = pd.concat([df["descricao"], df["complemento"]]).dropna()
    assert "Ofício 1268/2015" in set(textos)
    assert "MPM ciente da Decisão de Arquivamento." in set(textos)
    assert not textos.str.contains("[ÂÃ][\x80-\xbf]").any()


@responses.activate
def test_aspas_do_windows_1252_soltas_saem_como_caracteres(mocker):
    r"""As aspas que o portal põe como controles C1 fora de um par de mojibake ("alínea \x93e\x94") saem “ ”."""
    mocker.patch("time.sleep")
    _add(CONTROLES_C1, "controles_c1.html")

    df = _stm().movimentacoes(CONTROLES_C1)

    textos = pd.concat([df["descricao"], df["complemento"]]).dropna()
    assert textos.str.endswith("alínea “e”, do CPPM.").any()
    assert not textos.str.contains("[\x80-\x9f]").any()
