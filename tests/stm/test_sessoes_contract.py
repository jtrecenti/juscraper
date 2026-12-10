"""Contratos offline das sessões de julgamento (``listar_sessoes``) e das pautas (``pautas``) do STM.

As duas listas são o DataTables da consulta pública do eproc de 2º grau: POST
em ``externo_controlador.php?acao=...`` com ``draw``, ``start`` e ``length``.
Os samples saem de ``tests/fixtures/capture/stm.py`` (ver
``samples/sessoes/README.md`` e ``samples/pautas/README.md``).
"""
from __future__ import annotations

import copy
import datetime
import json
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher, urlencoded_params_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, InvalidJSONResponseError
from juscraper.core.failures import MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ENTRADA_INVALIDA, MOTIVO_RESPOSTA_INESPERADA
from juscraper.courts.stm.listar_sessoes_parse import COLUNAS as COLUNAS_SESSOES
from juscraper.courts.stm.listar_sessoes_parse import EPROC_URL
from juscraper.courts.stm.pautas_parse import COLUNAS as COLUNAS_PAUTAS
from juscraper.courts.stm.pautas_parse import ConsultaDePauta
from juscraper.courts.stm.sessoes_download import ACAO_PAUTA, ACAO_SESSOES, build_pauta_data, build_sessoes_data
from tests._helpers import corpo_form_enviado, load_sample

SESSAO_GRANDE = "721758561837668016358601900343"
OUTRA_SESSAO = "721701701302627142916357521426"


def _json(caminho: str) -> dict[str, Any]:
    pagina: dict[str, Any] = json.loads(load_sample("stm", caminho))
    return pagina


def _form(dados: dict[str, Any]) -> dict[str, str]:
    return {chave: str(valor) for chave, valor in dados.items()}


def _add(acao: str, dados: dict[str, Any], corpo: dict | str | Exception) -> None:
    """Registra a resposta do eproc ao formulário ``dados`` da ``acao``."""
    responses.add(
        responses.POST,
        EPROC_URL,
        body=corpo if isinstance(corpo, (str, Exception)) else json.dumps(corpo),
        content_type="application/json" if isinstance(corpo, dict) else "application/xml; charset=iso-8859-1",
        # O matcher do ``responses`` lê o corpo sem os campos vazios; ``_forms`` os confere.
        match=[
            query_param_matcher({"acao": acao}),
            urlencoded_params_matcher({chave: valor for chave, valor in _form(dados).items() if valor}),
        ],
    )


def _add_sessoes(pagina: int, corpo: dict | str | Exception, inicio: str | None = None, fim: str | None = None) -> None:
    _add(ACAO_SESSOES, build_sessoes_data(pagina, inicio, fim), corpo)


def _add_pauta(id_sessao: str, inicio: int, corpo: dict | str | Exception) -> None:
    _add(ACAO_PAUTA, build_pauta_data(id_sessao, inicio), corpo)


def _forms() -> list[dict[str, str]]:
    return [corpo_form_enviado(call.request) for call in responses.calls]


def _stm(sleep_time: float = 0):
    return jus.scraper("stm", sleep_time=sleep_time)


@pytest.fixture(autouse=True)
def sem_espera(mocker):
    mocker.patch("juscraper.core.intervalo.time.monotonic", return_value=0.0)  # a espera inteira
    return mocker.patch("time.sleep")


# --- listar_sessoes ---------------------------------------------------------------------------------------


@responses.activate
def test_listar_sessoes_pede_as_paginas_pelo_start_e_le_o_total(sem_espera):
    """``recordsTotal`` 304 dá 4 páginas de 100; as pedidas saem com ``start`` 0 e 300, nesta ordem."""
    _add_sessoes(1, _json("sessoes/todas_pagina_01.json"))
    _add_sessoes(4, _json("sessoes/todas_pagina_04.json"))

    df = _stm(sleep_time=2).listar_sessoes(paginas=[1, 4])

    assert [(f["start"], f["length"], f["txtDataInicial"], f["txtDataFinal"]) for f in _forms()] == [
        ("0", "100", "", ""), ("300", "100", "", ""),
    ]
    assert all(call.request.headers["X-Requested-With"] == "XMLHttpRequest" for call in responses.calls)
    assert sem_espera.call_args_list == [((2,),)]
    assert list(df.columns) == COLUNAS_SESSOES
    assert len(df) == 104
    assert df["id_sessao"].is_unique
    assert df["data_sessao"].is_monotonic_increasing
    assert df["data_sessao"].iloc[0] == datetime.date(2022, 8, 1)


@responses.activate
def test_primeira_sessao_do_trimestre_sai_com_os_valores_do_eproc():
    _add_sessoes(1, _json("sessoes/primeiro_trimestre_2024.json"), "01/01/2024", "31/03/2024")

    df = _stm().listar_sessoes(data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/03/2024")

    assert len(df) == 11
    assert pd.api.types.is_datetime64_any_dtype(df["hora_prevista"])
    linha = df.iloc[0]
    assert linha["id_sessao"] == OUTRA_SESSAO
    assert linha["data_sessao"] == datetime.date(2024, 2, 1)
    assert linha["hora_prevista"] == pd.Timestamp("2024-02-01 13:30:00")
    assert linha["hora_inicio"] == pd.Timestamp("2024-02-01 13:30:00")
    assert (linha["orgao"], linha["sigla_orgao"], linha["tipo"]) == ("Tribunal Pleno", "PLENARIO", "Ordinária")
    assert linha["virtual"] is False or linha["virtual"] == False  # noqa: E712 - bool do numpy
    assert linha["presidente"] == "Min. FRANCISCO JOSELI PARENTE CAMELO"
    assert len(linha["participantes"]) == 14
    assert "Min. JOSÉ COÊLHO FERREIRA" in linha["participantes"]
    # O endereço do relatório sai do ``window.open`` do link, absoluto e com os espaços codificados.
    assert linha["url_pauta"].startswith(f"{EPROC_URL}?acao=pauta_sessao_julgamento&")
    assert "desorgao=Tribunal%20Pleno" in linha["url_pauta"]
    assert linha["url_pauta"].endswith(f"idsessao={OUTRA_SESSAO}&sinVirtual=N")
    assert linha["url_ata"] is None
    assert linha["outros_campos"] == {}
    assert set(df["virtual"]) == {True, False}


@responses.activate
def test_sessao_marcada_sai_sem_hora_de_inicio():
    """As 4 últimas sessões ainda não aconteceram: ``HoraInicio`` vazia vira ``NaT``."""
    _add_sessoes(1, _json("sessoes/todas_pagina_01.json"))
    _add_sessoes(4, _json("sessoes/todas_pagina_04.json"))

    df = _stm().listar_sessoes(paginas=[1, 4]).tail(4)

    assert df["hora_inicio"].isna().all()
    assert df["hora_prevista"].notna().all()


@responses.activate
def test_datas_vao_ao_eproc_em_dd_mm_aaaa_e_o_lado_que_falta_fica_aberto():
    _add_sessoes(1, _json("sessoes/primeiro_trimestre_2024.json"), "01/01/2024", "31/03/2024")
    _add_sessoes(1, _json("sessoes/primeiro_trimestre_2024.json"), "01/01/2024", None)

    _stm().listar_sessoes(data_julgamento_inicio="2024-01-01", data_julgamento_fim=datetime.date(2024, 3, 31))
    _stm().listar_sessoes(data_julgamento_inicio="01/01/2024")

    assert [(f["txtDataInicial"], f["txtDataFinal"]) for f in _forms()] == [
        ("01/01/2024", "31/03/2024"), ("01/01/2024", ""),
    ]


@responses.activate
def test_busca_sem_sessoes_devolve_as_colunas():
    _add_sessoes(1, _json("sessoes/sem_sessoes.json"), "01/01/2010", "31/12/2010")

    df = _stm().listar_sessoes(data_julgamento_inicio="01/01/2010", data_julgamento_fim="31/12/2010")

    assert len(responses.calls) == 1
    assert df.empty
    assert list(df.columns) == COLUNAS_SESSOES


@responses.activate
def test_erro_do_eproc_em_xml_com_status_200_levanta():
    """O eproc responde 200 com XML no erro; sem a conferência do JSON, viraria busca vazia ou ``KeyError``."""
    _add_sessoes(1, load_sample("stm", "sessoes/erro_data.xml"), "01/01/2024", "31/03/2024")

    with pytest.raises(InvalidJSONResponseError, match="Incorrect DATE value"):
        _stm().listar_sessoes(data_julgamento_inicio="01/01/2024", data_julgamento_fim="31/03/2024")


def test_kwarg_desconhecido_e_data_invalida_levantam_antes_de_pedir():
    with pytest.raises(TypeError, match="data_julgamento_inicio"):
        _stm().listar_sessoes(data_julgamento_inico="01/01/2024")
    with pytest.raises(ValueError, match="data_julgamento"):
        _stm().listar_sessoes(data_julgamento_inicio="31/02/2024")
    with pytest.raises(ValueError, match="data_julgamento"):
        _stm().listar_sessoes(data_julgamento_inicio="01/02/2024", data_julgamento_fim="01/01/2024")


def test_kwarg_desconhecido_cita_o_metodo_chamado_mesmo_com_data_em_date():
    """A data em ``date`` ao lado do kwarg errado não vira erro de tipo: sai o ``TypeError`` com a sugestão."""
    with pytest.raises(TypeError, match=r"STMScraper\.listar_sessoes\(\).*retomda.*retomada"):
        _stm().listar_sessoes(data_julgamento_inicio=datetime.date(2025, 1, 1), retomda="x")
    with pytest.raises(TypeError, match=r"STMScraper\.pautas\(\).*kwarg_inventado"):
        _stm().pautas(SESSAO_GRANDE, kwarg_inventado=1)


@responses.activate
def test_chave_nova_do_eproc_vai_para_outros_campos():
    pagina = _json("sessoes/primeiro_trimestre_2024.json")
    for registro in pagina["data"]:
        registro["NovaChave"] = "valor"
    _add_sessoes(1, pagina)

    df = _stm().listar_sessoes(paginas=1)

    assert (df["outros_campos"] == {"NovaChave": "valor"}).all()


@responses.activate
def test_listar_sessoes_com_retomada_pede_so_a_pagina_que_faltou(tmp_path):
    _add_sessoes(1, _json("sessoes/todas_pagina_01.json"))
    _add_sessoes(4, _json("sessoes/todas_pagina_04.json"))
    sem_retomada = _stm().listar_sessoes(paginas=[1, 4])
    responses.reset()

    _add_sessoes(1, _json("sessoes/todas_pagina_01.json"))
    _add_sessoes(4, requests.ConnectionError("queda na página 4"))
    with pytest.raises(ColetaParcialError) as erro:
        _stm().listar_sessoes(paginas=[1, 4], retomada=tmp_path)
    assert len(erro.value.resultado) == 100
    responses.reset()

    _add_sessoes(1, _json("sessoes/todas_pagina_01.json"))
    _add_sessoes(4, _json("sessoes/todas_pagina_04.json"))
    df = _stm().listar_sessoes(paginas=[1, 4], retomada=tmp_path)

    # A página 1 é pedida de novo pelo total, como no cjsg; a 4, a que faltou.
    assert [f["start"] for f in _forms()] == ["0", "300"]
    pd.testing.assert_frame_equal(df, sem_retomada)


# --- pautas -----------------------------------------------------------------------------------------------


@responses.activate
def test_pauta_de_uma_sessao_com_os_processos_em_ordem(recwarn):
    _add_pauta(SESSAO_GRANDE, 0, _json("pautas/pauta_38_processos.json"))

    df = _stm().pautas(SESSAO_GRANDE)

    assert _forms() == [_form(build_pauta_data(SESSAO_GRANDE, 0))]
    assert list(df.columns) == COLUNAS_PAUTAS
    assert len(df) == 38
    assert (df["id_sessao"] == SESSAO_GRANDE).all()
    assert df["ordem"].tolist() == list(range(1, 39))
    assert df["processo"].str.fullmatch(r"\d{7}-\d{2}\.\d{4}\.7\.\d{2}\.\d{4}").all()
    assert df.loc[0, "processo"] == "7000521-56.2025.7.00.0000"
    assert df.loc[0, "assunto"] == "Art. 302, CPM - Ingresso clandestino"
    assert (df["sigla_orgao"] == "PLENARIO").all()  # a mesma coluna de listar_sessoes, a sigla do órgão
    assert df["sigilo"].dtype == "Int64"
    assert (df["sigilo"] == 0).all()
    assert df["url_processo"].str.startswith(f"{EPROC_URL}?acao=processo_seleciona_publica&").all()
    assert df["id_item"].is_unique
    assert df["motivo_falha"].isna().all()
    assert not [w for w in recwarn if issubclass(w.category, UserWarning)]


def _trechos(primeiro: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """A pauta de 38 processos partida em dois trechos, como o eproc a entregaria com ``length`` menor."""
    pagina = _json("pautas/pauta_38_processos.json")
    um, dois = copy.deepcopy(pagina), copy.deepcopy(pagina)
    um["data"], dois["data"] = pagina["data"][:primeiro], pagina["data"][primeiro:]
    return um, dois


@responses.activate
def test_pauta_que_vem_em_dois_trechos_pede_o_resto_pelo_start():
    um, dois = _trechos(20)
    _add_pauta(SESSAO_GRANDE, 0, um)
    _add_pauta(SESSAO_GRANDE, 20, dois)

    df = _stm().pautas([SESSAO_GRANDE])

    assert [f["start"] for f in _forms()] == ["0", "20"]
    assert df["ordem"].tolist() == list(range(1, 39))


@responses.activate
def test_pauta_com_processo_repetido_falha_so_aquela_sessao():
    """O trecho seguinte que repete processos levantaria coleta menor sem erro; sai ``resposta_inesperada``."""
    um, _ = _trechos(20)
    repetido = copy.deepcopy(um)
    repetido["data"] = um["data"][:18]
    _add_pauta(SESSAO_GRANDE, 0, um)
    _add_pauta(SESSAO_GRANDE, 20, repetido)
    _add_pauta(OUTRA_SESSAO, 0, _json("pautas/pauta_38_processos.json"))

    with pytest.warns(UserWarning, match=rf"sessão {SESSAO_GRANDE}: {MOTIVO_RESPOSTA_INESPERADA}"):
        df = _stm().pautas([SESSAO_GRANDE, OUTRA_SESSAO])

    falha = df[df["id_sessao"] == SESSAO_GRANDE]
    assert len(falha) == 1
    assert falha["motivo_falha"].item() == MOTIVO_RESPOSTA_INESPERADA
    assert falha["processo"].isna().all()
    assert (df["id_sessao"] == OUTRA_SESSAO).sum() == 38


@responses.activate
def test_pauta_vazia_avisa_e_nao_sai_linha():
    desconhecida = "9" * 30
    _add_pauta(desconhecida, 0, _json("pautas/sessao_desconhecida.json"))

    with pytest.warns(UserWarning, match=f"não trouxe processo pautado em 1 sessão.*{desconhecida}"):
        df = _stm().pautas(desconhecida)

    assert df.empty
    assert list(df.columns) == COLUNAS_PAUTAS


@responses.activate
def test_id_fora_da_forma_sai_entrada_invalida_sem_pedido():
    with pytest.warns(UserWarning, match="2 consulta"):
        df = _stm().pautas(["123", None])

    assert len(responses.calls) == 0
    assert df["motivo_falha"].tolist() == [MOTIVO_ENTRADA_INVALIDA] * 2
    assert df["id_sessao"].tolist() == ["123", None]


def test_lote_encerrado_guarda_o_id_das_sessoes_nao_pedidas(mocker):
    """O bloqueio encerra o lote; a sessão seguinte sai com o motivo e com o id da entrada, e não ``None``."""
    mocker.patch(
        "juscraper.courts.stm.sessoes_download._consultar_pauta",
        side_effect=lambda _fn, id_sessao, _sleep: ConsultaDePauta(id_sessao, None, MOTIVO_BLOQUEIO_ANTI_BOT),
    )
    outra = "1" * 30

    with pytest.warns(UserWarning, match=f"sessão {outra}: {MOTIVO_BLOQUEIO_ANTI_BOT}"):
        df = _stm().pautas([SESSAO_GRANDE, outra])

    assert df["id_sessao"].tolist() == [SESSAO_GRANDE, outra]
    assert df["motivo_falha"].tolist() == [MOTIVO_BLOQUEIO_ANTI_BOT] * 2


@responses.activate
def test_erro_em_xml_na_pauta_vira_motivo():
    _add_pauta(SESSAO_GRANDE, 0, load_sample("stm", "sessoes/erro_data.xml"))

    with pytest.warns(UserWarning, match="json_invalido"):
        df = _stm().pautas(SESSAO_GRANDE)

    assert df["motivo_falha"].tolist() == ["json_invalido"]
    assert df["outros_campos"].tolist() == [{}]


@responses.activate
def test_pautas_com_retomada_pedem_so_a_sessao_que_falhou(tmp_path):
    pauta = _json("pautas/pauta_38_processos.json")
    _add_pauta(SESSAO_GRANDE, 0, pauta)
    _add_pauta(OUTRA_SESSAO, 0, pauta)
    sem_retomada = _stm().pautas([SESSAO_GRANDE, OUTRA_SESSAO])
    responses.reset()

    _add_pauta(SESSAO_GRANDE, 0, pauta)
    _add_pauta(OUTRA_SESSAO, 0, requests.ConnectionError("queda"))
    with pytest.warns(UserWarning, match="conexao"):
        _stm().pautas([SESSAO_GRANDE, OUTRA_SESSAO], retomada=tmp_path)
    responses.reset()

    _add_pauta(OUTRA_SESSAO, 0, pauta)
    df = _stm().pautas([SESSAO_GRANDE, OUTRA_SESSAO], retomada=tmp_path)

    assert [f["idSessao"] for f in _forms()] == [OUTRA_SESSAO]
    pd.testing.assert_frame_equal(df, sem_retomada)


@responses.activate
def test_pauta_vazia_com_retomada_e_pedida_de_novo(tmp_path):
    """A sessão marcada sem pauta ainda pode ganhar processos: a retomada pede de novo a pauta que veio vazia."""
    _add_pauta(SESSAO_GRANDE, 0, _json("pautas/sessao_desconhecida.json"))
    with pytest.warns(UserWarning, match="não trouxe processo pautado"):
        vazia = _stm().pautas(SESSAO_GRANDE, retomada=tmp_path)
    assert vazia.empty
    responses.reset()

    _add_pauta(SESSAO_GRANDE, 0, _json("pautas/pauta_38_processos.json"))
    df = _stm().pautas(SESSAO_GRANDE, retomada=tmp_path)

    assert [f["idSessao"] for f in _forms()] == [SESSAO_GRANDE]
    assert len(df) == 38
    assert df["motivo_falha"].isna().all()


def test_id_sessao_aceita_a_coluna_e_recusa_o_que_nao_e_colecao():
    with pytest.raises(TypeError, match="id_sessao"):
        _stm().pautas(721758561837668016358601900343)
    with pytest.raises(TypeError, match="retomada"):
        _stm().pautas(SESSAO_GRANDE, retomda="pasta")


@pytest.mark.parametrize(
    ("entrada", "mensagem"),
    [
        (pd.DataFrame({"id_sessao": [SESSAO_GRANDE], "orgao": ["x"]}), r'coleção.*df\["id_sessao"\]'),
        ({"id_sessao": SESSAO_GRANDE}, r'coleção.*df\["id_sessao"\]'),
        (SESSAO_GRANDE.encode(), "coleção"),
        (bytearray(SESSAO_GRANDE.encode()), "coleção"),
    ],
    ids=["dataframe", "dict", "bytes", "bytearray"],
)
def test_id_sessao_recusa_tabela_dicionario_e_bytes_sem_pedido(entrada, mensagem):
    # Percorridos, dariam os nomes das colunas, as chaves ou os bytes como ids.
    with responses.RequestsMock() as rsps, pytest.raises(TypeError, match=mensagem):
        _stm().pautas(entrada)
    assert not rsps.calls
