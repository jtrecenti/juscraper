"""Contratos offline dos modais do STM: a coluna ``modais`` do cjsg e ``baixar_modais``.

Cada modal é um GET em ``modal_jurisprudencia.php``, que devolve um fragmento
HTML. Os samples saem de ``tests/fixtures/capture/stm.py`` (ver
``samples/modais/README.md``).
"""
import re

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import BloqueioAntiBotWarning, PastaRecusadaError
from juscraper.courts.stm.download import BASE_URL, build_cjsg_params, build_modal_params
from juscraper.courts.stm.modais import COLUNAS_MODAIS, MODAL_URL, TIPOS_MODAL
from juscraper.courts.stm.parse import cjsg_parse_manager
from tests._helpers import avisos_de_falha, load_sample, load_sample_bytes, params_enviados

ID = "fde435a51e657229ddd7f670b2a704e3"  # o acórdão de cjsg/single_page.html
ID_VAZIO = "00a29c68e4e2bb49470a658c15b12c02"
ID_SEM_NOTAS = "0005e6ecf99453537a4916ce814ccadd"
ID_C1 = "0194b2f138c49034dbff62434598e666"


def _modal(id_documento: str, tipo: str, sample: str | None = None, **kwargs) -> None:
    if sample is not None:
        kwargs["body"] = load_sample_bytes("stm", f"modais/{sample}")
    responses.add(
        responses.GET,
        MODAL_URL,
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_modal_params("jurisprudencia", id_documento, tipo))],
        **kwargs,
    )


def _pedidos() -> list[tuple[str, str]]:
    """``(uuid, doc_type)`` de cada pedido de modal, na ordem."""
    params = [params_enviados(c.request) for c in responses.calls if str(c.request.url).startswith(MODAL_URL)]
    return [(str(p["uuid"]), str(p["doc_type"])) for p in params]


@pytest.fixture
def stm(mocker):
    mocker.patch("time.sleep")
    return jus.scraper("stm", sleep_time=0)


def _cjsg(sample: str) -> pd.DataFrame:
    return cjsg_parse_manager([load_sample("stm", f"cjsg/{sample}")])


# --- coluna ``modais`` do cjsg ---------------------------------------------


def test_cjsg_le_o_tipo_de_cada_botao_mesmo_com_os_atributos_em_varias_linhas():
    """Os atributos do botão vêm em várias linhas: uma leitura do HTML inteiro por regex perdia 2 de 3 botões."""
    html = load_sample("stm", "cjsg/single_page.html")
    # O formato que derrubava a leitura antiga: ``data-uuid`` e ``data-type`` em linhas diferentes.
    assert re.search(rf'data-uuid="{ID}"\s*\n\s*data-type="notas"', html)

    df = cjsg_parse_manager([html])

    assert df["modais"].tolist() == [list(TIPOS_MODAL)]


def test_cjsg_modais_de_cada_painel():
    """Cada painel traz os seus botões: os 100 da página com os três, e o acórdão só com indexação."""
    pagina = _cjsg("results_normal_page_01.html")
    assert len(pagina) == 100
    assert all(modais == list(TIPOS_MODAL) for modais in pagina["modais"])

    assert _cjsg("modais_so_indexacao.html")["modais"].tolist() == [["thesaurus"]]


def test_cjsg_sem_resultados_tem_a_coluna_modais():
    assert "modais" in _cjsg("no_results.html").columns


# --- baixar_modais ---------------------------------------------------------


@responses.activate
def test_baixar_modais_do_cjsg(stm):
    """Do DataFrame do cjsg: um pedido por botão do painel, com o texto limpo e o HTML bruto."""
    responses.add(
        responses.GET,
        BASE_URL,
        body=load_sample("stm", "cjsg/single_page.html"),
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_cjsg_params("0000088-44.2014.7.07.0007", 1, "numero"))],
    )
    for tipo in TIPOS_MODAL:
        _modal(ID, tipo, f"{tipo}.html")
    acordaos = stm.cjsg("0000088-44.2014.7.07.0007", buscar_em="numero")

    df = stm.baixar_modais(acordaos)

    assert _pedidos() == [(ID, tipo) for tipo in TIPOS_MODAL]
    assert list(df.columns) == COLUNAS_MODAIS
    assert df["tipo"].tolist() == list(TIPOS_MODAL)
    assert (df["id_documento"] == ID).all()
    assert df["vazio"].tolist() == [False] * 3
    assert df["motivo_falha"].isna().all()
    referencia, notas, indexacao = df["texto"]
    assert referencia.startswith("CPM (DECRETO-LEI 1.001/69) - ARTS. 69; 240")
    assert "<br" not in notas
    assert "\n" in notas
    assert indexacao.startswith("EX-SOLDADO EXÉRCITO, FURTO ATENUADO")
    assert df["html"].iloc[0] == load_sample("stm", "modais/referencia_legislativa.html")


@responses.activate
def test_so_pede_os_modais_que_o_painel_oferece(stm):
    """Com a coluna ``modais``, o acórdão só com indexação gera um pedido, e não três."""
    acordaos = _cjsg("modais_so_indexacao.html")
    id_documento = acordaos["id_documento"].iloc[0]
    _modal(id_documento, "thesaurus", "thesaurus.html")

    df = stm.baixar_modais(acordaos)

    assert _pedidos() == [(id_documento, "thesaurus")]
    assert df["tipo"].tolist() == ["thesaurus"]


@responses.activate
def test_tipos_escolhe_os_modais(stm):
    _modal(ID, "notas", "notas.html")

    df = stm.baixar_modais(_cjsg("single_page.html"), tipos=["notas"])

    assert _pedidos() == [(ID, "notas")]
    assert df["tipo"].tolist() == ["notas"]


@responses.activate
def test_modal_vazio_e_pedido_de_novo_e_sai_vazio(stm):
    """O modal só com tabulações é pedido de novo na segunda rodada; continuando assim, sai ``vazio``, sem falha.

    O aviso dos vazios sai à parte, como nas movimentações, e não o das falhas.
    """
    _modal(ID_VAZIO, "notas", "notas_vazio.html")

    with pytest.warns(UserWarning, match=r"sem texto a 1 modal\(is\) \(notas de 00a29c68") as avisos:
        df = stm.baixar_modais([ID_VAZIO], tipos=["notas"])

    assert avisos_de_falha(avisos) == []
    assert _pedidos() == [(ID_VAZIO, "notas")] * 2
    linha = df.iloc[0]
    assert linha["vazio"] == True  # noqa: E712 - a coluna é object, e a célula pode ser numpy.bool_
    assert linha["texto"] is None
    assert linha["motivo_falha"] is None
    assert linha["html"] == "\t" * 12


@responses.activate
def test_modal_vazio_que_volta_com_texto_na_segunda_vez(stm):
    """A resposta vazia pode ser erro passageiro: a segunda tentativa vale."""
    _modal(ID, "notas", "notas_vazio.html")
    _modal(ID, "notas", "notas.html")

    df = stm.baixar_modais([ID], tipos=["notas"])

    assert len(responses.calls) == 2
    assert df["vazio"].tolist() == [False]
    assert df["texto"].iloc[0].startswith("STF - AGRG NO RESP 1295601")


@responses.activate
def test_modal_so_com_tags_tambem_e_pedido_de_novo(stm):
    """``<br/>`` sem texto é modal vazio como o só de tabulações: pedido mais uma vez, sai ``vazio``."""
    _modal(ID_VAZIO, "notas", body="<br/>\t\t")

    with pytest.warns(UserWarning, match="sem texto"):
        df = stm.baixar_modais([ID_VAZIO], tipos=["notas"])

    assert len(responses.calls) == 2
    assert df["vazio"].tolist() == [True]
    assert df["texto"].tolist() == [None]


@responses.activate
def test_modal_vazio_que_volta_sem_corpo_continua_vazio(stm):
    """O modal veio só com espaços e, na segunda rodada, sem corpo: ele existe, e a linha sai ``vazio``."""
    _modal(ID_VAZIO, "notas", "notas_vazio.html")
    _modal(ID_VAZIO, "notas", "notas_ausente.html")

    with pytest.warns(UserWarning, match="sem texto a 1 modal") as avisos:
        df = stm.baixar_modais([ID_VAZIO], tipos=["notas"])

    assert avisos_de_falha(avisos) == []
    linha = df.iloc[0]
    assert linha["vazio"] == True  # noqa: E712 - a coluna é object, e a célula pode ser numpy.bool_
    assert linha["motivo_falha"] is None
    assert linha["html"] == "\t" * 12


@responses.activate
def test_falha_passageira_e_uma_resposta_sem_corpo_nao_viram_nao_encontrado(stm):
    """Uma resposta sem corpo sozinha não decide: depois de uma falha passageira, o modal sai vazio, e não ausente.

    ``nao_encontrado`` é definitivo, e a retomada não pediria mais o modal.
    """
    _modal(ID_SEM_NOTAS, "notas", status=503)
    _modal(ID_SEM_NOTAS, "notas", status=503)
    _modal(ID_SEM_NOTAS, "notas", status=503)
    _modal(ID_SEM_NOTAS, "notas", "notas_ausente.html")

    with pytest.warns(UserWarning, match="sem texto a 1 modal") as avisos:
        df = stm.baixar_modais([ID_SEM_NOTAS], tipos=["notas"])

    assert avisos_de_falha(avisos) == []
    assert df["motivo_falha"].tolist() == [None]
    assert df["vazio"].tolist() == [True]


@responses.activate
def test_aspas_do_windows_1252_saem_como_caracteres_no_texto(stm):
    """O modal traz os controles C1 U+0093 e U+0094 no lugar de “l”; ``texto`` sai com as aspas, ``html`` como veio."""
    _modal(ID_C1, "referencia_legislativa", "referencia_legislativa_c1.html")

    linha = stm.baixar_modais([ID_C1], tipos=["referencia_legislativa"]).iloc[0]

    assert "Arts. 58; 70, II, “l”; 72" in linha["texto"]
    assert not re.search("[\x80-\x9f]", linha["texto"])
    assert "\x93l\x94" in linha["html"]


@responses.activate
def test_modal_sem_corpo_sai_nao_encontrado_com_aviso(stm):
    """O acórdão sem o modal: o portal responde sem corpo, nas duas vezes; a linha sai ``nao_encontrado``."""
    _modal(ID_SEM_NOTAS, "notas", "notas_ausente.html")

    with pytest.warns(UserWarning, match=r"nao_encontrado: o portal respondeu sem corpo"):
        df = stm.baixar_modais(ID_SEM_NOTAS, tipos=["notas"])

    assert len(responses.calls) == 2
    linha = df.iloc[0]
    assert linha["motivo_falha"] == "nao_encontrado"
    assert linha["vazio"] is None
    assert linha["texto"] is None


@responses.activate
def test_falha_de_um_modal_nao_derruba_o_lote(stm):
    _modal(ID, "referencia_legislativa", status=404)
    _modal(ID, "notas", "notas.html")
    _modal(ID, "thesaurus", "thesaurus.html")

    with pytest.warns(UserWarning, match=r"1 consulta\(s\) de modal falharam.*referencia_legislativa de fde435"):
        df = stm.baixar_modais([ID])

    assert df["motivo_falha"].tolist() == ["http_404", None, None]
    assert df["texto"].iloc[0] is None
    assert df["texto"].notna().tolist() == [False, True, True]


@responses.activate
def test_pagina_inteira_no_lugar_do_modal_e_resposta_inesperada(stm):
    _modal(ID, "notas", body="<!DOCTYPE html><html><body>Erro</body></html>")

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = stm.baixar_modais([ID], tipos=["notas"])

    assert df["motivo_falha"].tolist() == ["resposta_inesperada"]


@responses.activate
def test_bloqueio_do_waf_encerra_o_lote(stm):
    """A página do WAF no modal encerra o lote: os modais seguintes saem ``bloqueio_anti_bot`` sem pedido."""
    _modal(ID, "referencia_legislativa", body=load_sample("stm", "cjsg/waf_rejected.html"))

    with pytest.warns(BloqueioAntiBotWarning):
        df = stm.baixar_modais([ID, ID_VAZIO])

    assert len(responses.calls) == 1
    assert len(df) == 6
    assert set(df["motivo_falha"]) == {"bloqueio_anti_bot"}


@responses.activate
def test_retomada_pede_so_o_que_falta(stm, tmp_path):
    """A falha passageira fica na pasta; a segunda chamada pede só esse modal, e a tabela junta os três."""
    pasta = tmp_path / "modais"
    _modal(ID, "referencia_legislativa", "referencia_legislativa.html")
    _modal(ID, "notas", status=404)
    _modal(ID, "thesaurus", "thesaurus.html")
    with pytest.warns(UserWarning, match="http_404"):
        primeira = stm.baixar_modais([ID], retomada=pasta)
    assert primeira["motivo_falha"].tolist() == [None, "http_404", None]
    responses.reset()

    _modal(ID, "notas", "notas.html")
    df = stm.baixar_modais([ID], retomada=pasta)

    assert _pedidos() == [(ID, "notas")]
    assert df["tipo"].tolist() == list(TIPOS_MODAL)
    assert df["motivo_falha"].isna().all()
    assert df["texto"].notna().all()


@responses.activate
def test_retomada_com_outra_entrada_e_recusada(stm, tmp_path):
    _modal(ID, "notas", "notas.html")
    stm.baixar_modais([ID], tipos=["notas"], retomada=tmp_path)

    with pytest.raises(PastaRecusadaError):
        stm.baixar_modais([ID, ID_VAZIO], tipos=["notas"], retomada=tmp_path)
    assert len(responses.calls) == 1


@responses.activate
def test_retomada_aceita_os_mesmos_tipos_em_outra_ordem(stm, tmp_path):
    """``tipos`` em outra ordem, repetido ou com os três é a mesma coleta: a pasta é aceita, sem pedido novo."""
    _modal(ID, "referencia_legislativa", "referencia_legislativa.html")
    _modal(ID, "notas", "notas.html")
    _modal(ID, "thesaurus", "thesaurus.html")
    stm.baixar_modais([ID], retomada=tmp_path)

    df = stm.baixar_modais([ID], tipos=["thesaurus", "notas", "notas", "referencia_legislativa"], retomada=tmp_path)

    assert len(responses.calls) == 3
    assert df["tipo"].tolist() == list(TIPOS_MODAL)


def test_cjsg_vazio_nao_pede_nada(stm):
    df = stm.baixar_modais(_cjsg("no_results.html"))

    assert df.empty
    assert list(df.columns) == COLUNAS_MODAIS


@pytest.mark.parametrize(
    ("acordaos", "tipos"),
    [
        (pd.DataFrame({"processo": ["x"]}), None),
        ([ID], ["ementa"]),
        ([ID], []),
        # Percorridos, dariam as chaves ou os bytes como ids.
        ({"id_documento": ID}, None),
        (ID.encode(), None),
        (bytearray(ID.encode()), None),
    ],
    ids=["sem-id_documento", "tipo-desconhecido", "tipos-vazio", "dict", "bytes", "bytearray"],
)
def test_entrada_sem_a_coluna_ou_com_tipo_invalido_levanta_antes_de_pedir(stm, acordaos, tipos):
    with responses.RequestsMock() as rsps, pytest.raises(ValidationError):
        stm.baixar_modais(acordaos, tipos=tipos)
    assert not rsps.calls


def test_id_documento_invalido_vira_linha_entrada_invalida_sem_pedido(stm):
    """A célula vazia e o id fora da forma do portal não derrubam o lote: saem ``entrada_invalida``, sem pedido."""
    acordaos = pd.DataFrame({"id_documento": [None, float("nan"), "  ", "nao-e-id"], "modais": [["notas"]] * 4})

    with responses.RequestsMock() as rsps, pytest.warns(UserWarning, match="entrada_invalida"):
        df = stm.baixar_modais(acordaos)

    assert not rsps.calls
    assert df["id_documento"].tolist() == [None, None, None, "nao-e-id"]
    assert df["motivo_falha"].tolist() == ["entrada_invalida"] * 4
    assert df["texto"].isna().all()
