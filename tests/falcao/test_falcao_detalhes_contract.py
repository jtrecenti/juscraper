"""Contratos (offline) do Falcao que o teste de mutação mostrou sem conferência.

Repasse de ``verbose``, ``sleep_time`` e ``politica``; o nome do agregador nos
erros e avisos; os textos que orientam o usuário (``resume``, checkpoint
dividido, páginas preservadas); e os prefixos das pastas criadas.
"""
import logging
import re

import pytest
import responses

import juscraper as jus
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.client import FalcaoScraper
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.core.exceptions import PaginaInesperadaError
from tests._helpers import timeout_enviado
from tests.falcao.test_falcao_contract import _register, _sample
from tests.falcao.test_falcao_divisao_contract import _JANELA, _TETO, _metades, _registrar

_MENOS_RECENTE = {"ordenacao": "menos_recente"}


@pytest.fixture
def falcao():
    return jus.scraper("falcao", verbose=0, sleep_time=0)


def _responder_com(corpo: dict) -> None:
    responses.add(responses.GET, SEARCH_URL, json=corpo)


# --- verbose, sleep_time e politica chegam ao raspador ---


@responses.activate
def test_verbose_registra_o_total_no_log(caplog):
    _register("acordaos")
    _register("acordaos")

    with caplog.at_level(logging.INFO, logger="juscraper.aggregators.falcao.client"):
        jus.scraper("falcao", sleep_time=0).listar_decisoes("dano moral", paginas=1)
        assert "Falcao/acordaos: 5 resultados (teto 10000) em 1 paginas de 10." in caplog.messages
        caplog.clear()
        jus.scraper("falcao", verbose=0, sleep_time=0).listar_decisoes("dano moral", paginas=1)
        assert not any("resultados (teto" in mensagem for mensagem in caplog.messages)


@responses.activate
def test_sleep_time_default_espera_um_segundo_entre_as_requisicoes(mocker):
    dormir = mocker.patch("time.sleep")
    _register("acordaos", total=20)

    FalcaoScraper(verbose=0).listar_decisoes("dano moral", paginas=[1, 2], **_MENOS_RECENTE)

    assert dormir.called
    assert all(0.5 < chamada.args[0] <= 1.0 for chamada in dormir.call_args_list)


@responses.activate
def test_politica_chega_a_requisicao_da_busca():
    _register("acordaos")

    FalcaoScraper(verbose=0, sleep_time=0, politica={"listagem": {"timeout": 7}}).listar_decisoes(
        "dano moral", paginas=1
    )

    assert timeout_enviado(responses.calls[0].request) == 7


# --- o nome do agregador nos erros de conferência e nos avisos ---


@responses.activate
def test_contagem_menor_que_a_pagina_levanta_com_o_nome_do_agregador(falcao):
    _responder_com({**_sample("acordaos"), "quantidadeTotal": 2})

    with pytest.raises(PaginaInesperadaError, match=r"^Falcao: a página lida traz 5 resultado\(s\)") as erro:
        falcao.listar_decisoes("dano moral", paginas=1)

    assert erro.value.tribunal == "Falcao"


@responses.activate
def test_pagina_1_incompleta_levanta_com_o_nome_do_agregador(falcao):
    """A contagem diz 20 (duas páginas de 10), e a página 1 traz os 5 documentos do sample."""
    _responder_com({**_sample("acordaos"), "quantidadeTotal": 20})

    with pytest.raises(PaginaInesperadaError, match=r"^Falcao: a busca tem 2 páginas de 10") as erro:
        falcao.listar_decisoes("dano moral", paginas=[1, 2], **_MENOS_RECENTE)

    assert erro.value.tribunal == "Falcao"


@responses.activate
def test_pagina_vazia_dentro_do_total_levanta_com_o_nome_do_agregador(falcao):
    _register("acordaos", total=20, pagina=1)
    _responder_com({**_sample("acordaos"), "documentos": [], "quantidadeTotal": 20})

    with pytest.raises(PaginaInesperadaError) as erro:
        falcao.listar_decisoes("dano moral", paginas=[1, 2], **_MENOS_RECENTE)

    assert str(erro.value).startswith("Falcao: a página 2 da busca veio sem documentos")
    assert str(erro.value).endswith("porque a busca tem 20 resultados.")
    assert erro.value.tribunal == "Falcao"


_AVISO_DE_TETO = (
    "Falcao: a contagem parou no teto de 20 resultados, e o portal não informa o total real; a coleta para na "
    "página 2, e o resultado pode estar incompleto. Divida a busca em janelas de data_juntada_inicio/data_juntada_fim."
)


@responses.activate
def test_aviso_de_teto_cita_o_agregador_e_a_data_de_juntada(falcao, monkeypatch, tmp_path):
    """O mesmo aviso na coleta e na retomada do checkpoint completo, que lê o total do manifesto."""
    monkeypatch.setattr(falcao_client, "_MAX_RESULTADOS", 20)
    checkpoint = tmp_path / "coleta"
    _register("acordaos", total=20)

    with pytest.warns(UserWarning, match=f"^{re.escape(_AVISO_DE_TETO)}$"):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint, auto_chunk=False)
    responses.reset()
    with pytest.warns(UserWarning, match=f"^{re.escape(_AVISO_DE_TETO)}$"):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint, resume=True, auto_chunk=False)

    assert len(responses.calls) == 0


@responses.activate
def test_aviso_da_divisao_cita_o_agregador(falcao, monkeypatch):
    monkeypatch.setattr(falcao_client, "_MAX_RESULTADOS", _TETO)
    _registrar(_metades())

    with pytest.warns(UserWarning, match=r"^Falcao: a busca tem pelo menos 20 resultados"):
        falcao.listar_decisoes("dano moral", **_JANELA)


# --- textos que orientam o usuário ---


def test_resume_sem_checkpoint_dir_diz_o_que_falta(falcao):
    with pytest.raises(ValueError, match=r"^resume=True exige checkpoint_dir\.$"):
        falcao.listar_decisoes("dano moral", resume=True)


def test_checkpoint_dir_e_diretorio_juntos_dizem_qual_usar(falcao, tmp_path):
    mensagem = "Use checkpoint_dir ou diretorio, não os dois: o checkpoint já define onde gravar."

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        falcao.listar_decisoes_download("dano moral", diretorio=str(tmp_path), checkpoint_dir=tmp_path / "c")


def test_data_juntada_fim_antes_do_piso_explica_o_inicio_enviado(falcao):
    mensagem = (
        "'data_juntada_fim' (1899-12-31) é anterior a 1900-01-01, "
        "o início que a busca envia quando só o limite superior é informado."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        falcao.listar_decisoes("dano moral", data_juntada_fim="1899-12-31")


@responses.activate
def test_checkpoint_dividido_so_retoma_com_a_mesma_divisao(falcao, monkeypatch, tmp_path):
    monkeypatch.setattr(falcao_client, "_MAX_RESULTADOS", _TETO)
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint, **_JANELA)
    mensagem = (
        f"O checkpoint em {checkpoint} guarda uma busca dividida por data de juntada; "
        "retome com paginas=None e auto_chunk=True."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint, resume=True, paginas=1, **_JANELA)


@responses.activate
def test_falha_com_checkpoint_anota_como_retomar(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _responder_com({"userMessage": "erro"})

    with pytest.raises(PaginaInesperadaError) as erro:
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint)

    assert erro.value.__notes__ == [
        f"Checkpoint da coleta em {checkpoint}. "
        "Repita a chamada com resume=True para requisitar só as páginas que faltam."
    ]


@responses.activate
def test_falha_sem_checkpoint_preserva_as_paginas_em_pasta_do_falcao(falcao, temporarios):
    _register("acordaos", total=20, pagina=1)
    _responder_com({"userMessage": "erro"})

    with pytest.raises(PaginaInesperadaError) as erro:
        falcao.listar_decisoes("dano moral", paginas=[1, 2], **_MENOS_RECENTE)

    pasta, = temporarios.iterdir()
    assert pasta.name.startswith("falcao_")
    assert erro.value.__notes__ == [
        f"Páginas recebidas preservadas em {pasta}. "
        "Use listar_decisoes_parse nesse diretório para recuperar o resultado parcial."
    ]


@responses.activate
def test_download_grava_em_subpasta_com_a_colecao_no_nome(falcao, tmp_path):
    _register("acordaos")

    pasta = falcao.listar_decisoes_download("dano moral", paginas=1, diretorio=str(tmp_path))

    assert pasta.startswith(str(tmp_path / "falcao_acordaos_"))


@pytest.mark.parametrize("extra", [{}, {"checkpoint_dir": "coleta"}], ids=["sem-checkpoint", "com-checkpoint"])
def test_kwarg_com_erro_de_digitacao_sugere_o_filtro_e_cita_o_metodo(falcao, tmp_path, extra):
    extra = {k: tmp_path / v for k, v in extra.items()}

    with pytest.raises(
        TypeError,
        match=r"^FalcaoScraper\.listar_decisoes\(\) got unexpected keyword argument\(s\): "
        r"'tribunal' \(você quis dizer 'tribunais'\?\)",
    ):
        falcao.listar_decisoes("dano moral", tribunal="TST", **extra)
