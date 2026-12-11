"""Contratos (offline) da busca dividida por data na pasta antiga do Falcao (``retomada``).

A pasta gravada até a 0.6.0 segue lida e retomada pelo código antigo até a
0.8.0, com ``DeprecationWarning``; a fixture ``pasta_antiga`` leva a ele toda
pasta. A divisão na pasta nova está em ``test_listar_decisoes_retomada_contract.py``.

A coleta que passa do alcance é a que mais precisa do checkpoint: não cabe na cota
de um dia. Cada janela guarda as próprias páginas em ``janelas/``, e a retomada
refaz a mesma divisão lendo-as do disco, sem requisitá-las. Os contratos usam
a resposta simulada de ``test_falcao_divisao_contract`` (entrega de 10, contagem
até 20, 5 documentos por página).
"""
import json
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.falcao import _checkpoint
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import DATA_INICIO_PISO, SEARCH_URL
from juscraper.core.exceptions import ColetaParcialError, causa_original
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import relogio_do_intervalo, urls_enviadas
from tests.falcao._pasta_antiga import PASTA_ANTIGA
from tests.falcao.test_falcao_contract import AVISO_DE_ORDEM
from tests.falcao.test_falcao_divisao_contract import (
    _FIM,
    _INICIO,
    _JANELA,
    _POR_PAGINA,
    _TETO,
    _consulta,
    _metades,
    _registrar,
    reduzir_tetos,
)

_RECENTE, _ANTIGA = ("2024-01-03", "2024-01-04"), ("2024-01-01", "2024-01-02")
_DIVIDIDA = "dividida por data_juntada"

pytestmark = PASTA_ANTIGA


@pytest.fixture
def falcao(monkeypatch):
    reduzir_tetos(monkeypatch)
    return jus.scraper("falcao", verbose=0, sleep_time=0)


def _bloquear_na(responder: Callable, *numeros: int) -> None:
    """Troca o backend simulado por um que responde 429 (cota) nas requisições de ``numeros`` (1-based)."""
    contagem = {"pedidas": 0}

    def responder_ou_bloquear(request):
        contagem["pedidas"] += 1
        if contagem["pedidas"] in numeros:
            return 429, {"x-rate-limit-retry-after-seconds": "20880"}, ""
        return responder(request)

    responses.reset()
    responses.add_callback(responses.GET, SEARCH_URL, callback=responder_ou_bloquear)


def _pedidas() -> list[tuple[str | None, str | None, int]]:
    """(``dataInicio``, ``dataFim``, página) de cada requisição, na ordem."""
    return [(c.get("dataInicio"), c.get("dataFim"), int(c["page"]) + 1) for c in map(_consulta, urls_enviadas())]


def _manifesto(checkpoint: Path) -> dict:
    return cast(dict, json.loads((checkpoint / "manifest.json").read_text(encoding="utf-8")))


def _trocar_corte(checkpoint: Path, corte: str | None) -> None:
    """Troca a regra de corte do manifesto; ``None`` a tira, como o gravava a versão de antes do corte proporcional."""
    manifesto = _manifesto(checkpoint)
    manifesto["divisao"].pop("corte")
    if corte is not None:
        manifesto["divisao"]["corte"] = corte
    (checkpoint / "manifest.json").write_text(json.dumps(manifesto), encoding="utf-8")


def _baixar(falcao, checkpoint: Path, **extra) -> None:
    with pytest.warns(UserWarning, match=_DIVIDIDA):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA, **extra)


@responses.activate
def test_checkpoint_divide_a_busca_no_teto_e_baixa_inteira(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())

    with pytest.warns(UserWarning, match=_DIVIDIDA):
        df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert len(df) == 20
    assert df["idDocumentoAcordao"].is_unique
    # A página 1 da busca diz que ela passa do teto e é a da primeira janela: não é pedida de novo.
    assert _pedidas() == [(_INICIO, _FIM, 1), (*_RECENTE, 1), (*_RECENTE, 2), (*_ANTIGA, 1), (*_ANTIGA, 2)]
    assert sorted(p.name for p in checkpoint.iterdir()) == [
        ".lock", *(f"acordaos_{n:04d}.json" for n in range(1, 5)), "manifest.json",
    ]
    assert _manifesto(checkpoint)["divisao"] == {"fim": _FIM, "concluida": True, "corte": "proporcional"}


@responses.activate
@pytest.mark.parametrize(("bloqueada", "na_retomada"), [
    (3, [(*_RECENTE, 2), (*_ANTIGA, 1), (*_ANTIGA, 2)]),  # no meio da janela mais recente
    (4, [(*_ANTIGA, 1), (*_ANTIGA, 2)]),  # entre as janelas
])
def test_retomada_da_divisao_requisita_so_o_que_falta(falcao, tmp_path, bloqueada, na_retomada):
    checkpoint = tmp_path / "coleta"
    _bloquear_na(_registrar(_metades()), bloqueada)
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert any(str(checkpoint) in nota and "mesma retomada=" in nota for nota in captura.value.__notes__)
    assert _manifesto(checkpoint)["divisao"] == {"fim": _FIM, "concluida": False, "corte": "proporcional"}
    assert not list(checkpoint.glob("acordaos_*.json"))  # as páginas ficam nas janelas até o fim

    responses.reset()
    _registrar(_metades())
    # Sem o aviso da divisão: a primeira sessão já o emitiu, e o número seria o da busca inteira.
    df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert _pedidas() == na_retomada
    assert len(df) == 20
    assert df["idDocumentoAcordao"].is_unique
    assert not (checkpoint / "janelas").exists()


@responses.activate
def test_checkpoint_dividido_completo_nao_requisita(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())
    _baixar(falcao, checkpoint)
    responses.reset()

    df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert not responses.calls
    assert len(df) == 20


@responses.activate
def test_retomada_em_outro_dia_refaz_as_mesmas_janelas(falcao, tmp_path, monkeypatch):
    """Sem ``data_juntada_fim``, a primeira sessão fixa no manifesto o fim das janelas, fora da identidade da busca."""
    hoje = date(2024, 1, 4)
    # A mesma fonte da data de hoje da divisão sem checkpoint (``test_busca_sem_data_divide_a_partir_do_piso``).
    monkeypatch.setattr("juscraper.utils.divisao_por_data.hoje", lambda: hoje)
    meio = date(1900, 1, 1) + (hoje - date(1900, 1, 1)) // 2
    antiga = (DATA_INICIO_PISO, meio.isoformat())
    recente = ((meio + timedelta(days=1)).isoformat(), hoje.isoformat())
    totais = {(None, None): _TETO, antiga: 0, recente: 5}
    checkpoint = tmp_path / "coleta"
    _bloquear_na(_registrar(totais), 2)  # a cota acaba na primeira janela criada pela divisão
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(requests.HTTPError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, tamanho_pagina=_POR_PAGINA)
    # A página 1 da busca sem fim diz que ela passa do teto: a divisão a lê do disco, sem pedi-la com o fim.
    assert _pedidas() == [(None, None, 1), (*recente, 1)]

    monkeypatch.setattr("juscraper.utils.divisao_por_data.hoje", lambda: hoje + timedelta(days=1))
    responses.reset()
    _registrar(totais)
    with pytest.warns(UserWarning, match="somaram 5"):
        df = falcao.listar_decisoes(
            "dano moral", retomada=checkpoint, tamanho_pagina=_POR_PAGINA,
        )

    assert _pedidas() == [(*recente, 1), (*antiga, 1)]
    assert len(df) == 5
    assert _manifesto(checkpoint)["divisao"]["fim"] == hoje.isoformat()


@responses.activate
@pytest.mark.parametrize("mudanca", [{"paginas": [1]}, {"auto_chunk": False}])
def test_checkpoint_dividido_so_retoma_dividindo(falcao, tmp_path, mudanca):
    """As páginas da raiz são as da busca dividida, sem os repetidos: não seguem a numeração da busca."""
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())
    _baixar(falcao, checkpoint)
    responses.reset()

    with pytest.raises(ValueError, match="dividida por data de juntada"):
        falcao.listar_decisoes_download(
            "dano moral", retomada=checkpoint, **_JANELA, **mudanca,
        )
    assert not responses.calls


@responses.activate
def test_pagina_reprovada_na_divisao_e_requisitada_de_novo_na_retomada(falcao, tmp_path):
    """A página de fora da janela foi gravada antes da conferência; ela sai do disco, ou a retomada falharia sempre."""
    checkpoint = tmp_path / "coleta"
    _registrar(_metades(), data_fora="2023-12-31")
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(RespostaInesperadaDaDivisaoError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert not (checkpoint / "janelas" / "_".join(_RECENTE)).exists()

    responses.reset()
    _registrar(_metades())
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)

    assert _pedidas() == [(*_RECENTE, 1), (*_RECENTE, 2), (*_ANTIGA, 1), (*_ANTIGA, 2)]


@responses.activate
def test_janela_com_contagem_desatualizada_e_baixada_de_novo(falcao, tmp_path):
    """A página 1 lida do disco traz a contagem de outra sessão; se o índice mudou, a janela inteira recomeça."""
    checkpoint = tmp_path / "coleta"
    _bloquear_na(_registrar(_metades()), 3)  # recebe a página 1 da janela mais recente, com 10 documentos
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(ColetaParcialError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)

    encolhida = {**_metades(), _RECENTE: 5}  # a página 2 da janela vem vazia, dentro da contagem antiga
    responses.reset()
    _registrar(encolhida)
    with pytest.raises(ColetaParcialError, match="parou na janela"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert not (checkpoint / "janelas" / "_".join(_RECENTE)).exists()

    responses.reset()
    _registrar(encolhida)
    with pytest.warns(UserWarning, match="somaram 15"):
        df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert _pedidas() == [(*_RECENTE, 1), (*_ANTIGA, 1), (*_ANTIGA, 2)]
    assert len(df) == 15


@responses.activate
def test_checkpoint_com_paginas_de_coleta_sem_divisao_segue_sem_dividir(falcao, tmp_path):
    """Dividir apagaria as páginas já gravadas e a cota gasta nelas; o aviso diz como baixar a busca inteira."""
    checkpoint = tmp_path / "coleta"
    _bloquear_na(_registrar(_metades()), 2)
    with pytest.warns(UserWarning, match="só entrega os 10 primeiros"), pytest.raises(requests.HTTPError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, auto_chunk=False, **_JANELA)

    responses.reset()
    _registrar(_metades())
    with pytest.warns(UserWarning, match="coleta sem divisão por data, que segue sem dividir.*use outra pasta"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)

    assert _pedidas() == [(_INICIO, _FIM, 2)]
    assert sorted(p.name for p in checkpoint.glob("acordaos_*.json")) == [f"acordaos_{n:04d}.json" for n in range(1, 3)]
    assert "divisao" not in _manifesto(checkpoint)


@responses.activate
def test_pasta_completa_de_antes_do_limite_retoma_sem_requisitar_nem_avisar(falcao, tmp_path, monkeypatch):
    """A coleta sem divisão terminada quando o backend entregava a busca inteira tem todas as páginas."""
    checkpoint = tmp_path / "coleta"
    _registrar({(_INICIO, _FIM): 15})
    with monkeypatch.context() as antes_do_limite:
        antes_do_limite.setattr(falcao_client, "_ALCANCE", _TETO)
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    responses.reset()

    # filterwarnings=error: o aviso de que a coleta para no alcance viraria falha.
    df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert not responses.calls
    assert len(df) == 15


@responses.activate
def test_pasta_de_antes_do_limite_com_paginas_alem_dele_retoma_com_paginas_none(falcao, tmp_path, monkeypatch):
    """As páginas além do alcance, de ``paginas`` explícitas, voltam da pasta, e o aviso diz onde a coleta parou."""
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())
    with monkeypatch.context() as antes_do_limite:
        antes_do_limite.setattr(falcao_client, "_ALCANCE", _TETO)
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, paginas=range(1, 4), **_JANELA)
    responses.reset()

    with pytest.raises(ValueError, match="só entrega as 2 primeiras páginas"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, paginas=range(1, 4), **_JANELA)
    with pytest.warns(UserWarning, match="a coleta para na página 3, e os demais não foram baixados. A pasta"):
        df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert not responses.calls
    assert len(df) == 15


@responses.activate
def test_retomada_com_selecao_alem_do_total_e_pasta_sem_paginas_nao_requisita(falcao, tmp_path):
    """A pasta só com o total registrado (a página pedida passou dele) não tem página gravada para conferir."""
    checkpoint = tmp_path / "coleta"
    _registrar({(_INICIO, _FIM): 5})
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, paginas=[2], **_JANELA)
    responses.reset()

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, paginas=[2], **_JANELA)

    assert not responses.calls


@responses.activate
def test_pasta_dividida_antes_do_limite_parte_de_novo_a_janela_acima_dele(falcao, tmp_path, monkeypatch):
    """A janela que cabia no teto antigo é partida de novo na retomada; o que já estava no disco é reaproveitado."""
    checkpoint = tmp_path / "coleta"
    totais: dict[tuple[str | None, str | None], int] = {(_INICIO, _FIM): _TETO, _RECENTE: 15, _ANTIGA: 15}
    por_dia = {"2024-01-01": 5, "2024-01-02": 10, "2024-01-03": 5, "2024-01-04": 10}
    totais.update({(dia, dia): n for dia, n in por_dia.items()})
    with monkeypatch.context() as antes_do_limite:
        # Antes do limite, a metade com 15 documentos cabia: a busca se dividia só em metades.
        antes_do_limite.setattr(falcao_client, "_ALCANCE", 15)
        _bloquear_na(_registrar(totais), 3)  # a cota acaba na página 2 da metade mais recente
        with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(ColetaParcialError):
            falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert _pedidas() == [(_INICIO, _FIM, 1), (*_RECENTE, 1), (*_RECENTE, 2)]

    responses.reset()
    _registrar(totais)
    df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    # A busca e a página 1 da metade mais recente vêm do disco; as metades, acima de 10, se partem em dias.
    assert _pedidas() == [
        ("2024-01-04", "2024-01-04", 1), ("2024-01-04", "2024-01-04", 2), ("2024-01-03", "2024-01-03", 1),
        (*_ANTIGA, 1),
        ("2024-01-02", "2024-01-02", 1), ("2024-01-02", "2024-01-02", 2), ("2024-01-01", "2024-01-01", 1),
    ]
    assert len(df) == 30
    assert df["idDocumentoAcordao"].is_unique
    assert not (checkpoint / "janelas").exists()


# A busca de 01 a 04/01/2024 com 19 documentos, o total real (a contagem para em 20): o corte proporcional a divide
# em ceil(19 / 8) = 3 partes, com a sobra na mais antiga, e o corte ao meio, de antes dele, nas duas metades.
_DIA_3, _DIA_4 = ("2024-01-03", "2024-01-03"), (_FIM, _FIM)
_PROPORCIONAL: dict[tuple[str | None, str | None], int] = {(_INICIO, _FIM): 19, _ANTIGA: 9, _DIA_3: 5, _DIA_4: 5}
_AO_MEIO: dict[tuple[str | None, str | None], int] = {(_INICIO, _FIM): 19, _ANTIGA: 9, _RECENTE: 10}


@responses.activate
def test_checkpoint_corta_a_busca_com_total_real_na_proporcao_e_grava_a_regra(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _registrar(_PROPORCIONAL)
    _baixar(falcao, checkpoint)

    assert _pedidas() == [
        (_INICIO, _FIM, 1), (*_DIA_4, 1), (*_DIA_3, 1), (*_ANTIGA, 1), (*_ANTIGA, 2),
    ]
    assert _manifesto(checkpoint)["divisao"]["corte"] == "proporcional"
    assert len(falcao.listar_decisoes_parse(str(checkpoint))) == 19


@responses.activate
def test_pasta_dividida_ao_meio_antes_do_corte_proporcional_retoma_com_as_mesmas_janelas(
    falcao, tmp_path, monkeypatch
):
    """A pasta sem a regra de corte, gravada antes dela, refaz as metades e lê do disco o que já veio."""
    checkpoint = tmp_path / "coleta"
    with monkeypatch.context() as antes_do_corte:
        antes_do_corte.setattr(_checkpoint.Checkpoint, "corte_proporcional", property(lambda _: False))
        _bloquear_na(_registrar(_AO_MEIO), 3)  # a cota acaba na página 2 da metade mais recente
        with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(ColetaParcialError):
            falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert _pedidas() == [(_INICIO, _FIM, 1), (*_RECENTE, 1), (*_RECENTE, 2)]
    _trocar_corte(checkpoint, None)

    responses.reset()
    _registrar(_AO_MEIO)  # as janelas do corte proporcional respondem 404
    df = falcao.listar_decisoes("dano moral", retomada=checkpoint, **_JANELA)

    assert _pedidas() == [(*_RECENTE, 2), (*_ANTIGA, 1), (*_ANTIGA, 2)]
    assert len(df) == 19
    assert df["idDocumentoAcordao"].is_unique


@responses.activate
def test_pasta_com_regra_de_corte_desconhecida_e_recusada_antes_de_requisitar(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _registrar(_PROPORCIONAL)
    _baixar(falcao, checkpoint)
    _trocar_corte(checkpoint, "outra")
    responses.reset()

    with pytest.raises(ValueError, match="regra de corte 'outra'"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert not responses.calls


@responses.activate
def test_checkpoint_dividido_na_relevancia_avisa_da_ordem_uma_vez(falcao, tmp_path):
    _registrar(_metades())
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.warns(UserWarning, match=AVISO_DE_ORDEM) as avisos:
        falcao.listar_decisoes_download(
            "dano moral", retomada=tmp_path / "coleta", ordenacao="mais_relevante", **_JANELA,
        )
    assert len([a for a in avisos if AVISO_DE_ORDEM in str(a.message)]) == 1


@responses.activate
def test_so_a_requisicao_espera_o_sleep_time(falcao, tmp_path, mocker):
    """A página lida do disco não espera: a retomada de um checkpoint grande não dorme à toa."""
    falcao.sleep_time = 5
    pausas = relogio_do_intervalo(mocker)
    checkpoint = tmp_path / "coleta"
    _registrar(_metades())
    _baixar(falcao, checkpoint)
    assert pausas == [5] * (len(responses.calls) - 1)  # entre as requisições, não antes da primeira

    pausas.clear()
    responses.reset()  # sem backend: requisição levantaria ConnectionError
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)
    assert not responses.calls
    assert not pausas


@responses.activate
@pytest.mark.parametrize("inicio", ["2024-01-04", "2024-01-05"])
def test_checkpoint_sem_fim_de_um_dia_so_pede_a_pagina_1_com_o_fim(falcao, tmp_path, monkeypatch, inicio):
    """A janela de um dia (ou com início depois de hoje) não é partida: a página 1 pedida sem o fim não entra nela."""
    hoje = date(2024, 1, 4)
    monkeypatch.setattr("juscraper.utils.divisao_por_data.hoje", lambda: hoje)
    janela = (inicio, hoje.isoformat())
    _registrar({(inicio, None): _TETO, janela: _TETO})
    with pytest.warns(UserWarning, match=rf"em 1 dia, .*: {inicio} \(pelo menos"):
        falcao.listar_decisoes_download(
            "dano moral", retomada=tmp_path / "coleta", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=inicio,
        )
    assert _pedidas()[:2] == [(inicio, None, 1), (*janela, 1)]


@responses.activate
def test_dia_unico_acima_do_alcance_que_falha_no_meio_aponta_a_pasta_antiga(falcao, tmp_path):
    """O dia só acima do alcance não se divide, e a mensagem da divisão pediria ``paginas=``, que a pasta recusa."""
    dia, checkpoint = "2024-01-03", tmp_path / "coleta"
    responder = _registrar({(dia, dia): _TETO})

    def falhar_na_segunda(request):
        return (404, {}, "") if _consulta(request.url)["page"] == "1" else responder(request)

    responses.reset()
    responses.add_callback(responses.GET, SEARCH_URL, callback=falhar_na_segunda)
    with (
        pytest.warns(UserWarning, match=f"em 1 dia, os resultados passam .*{dia}"),
        pytest.raises(ColetaParcialError, match=r"^Falcao: a coleta parou \(") as captura,
    ):
        falcao.listar_decisoes(
            "dano moral", retomada=checkpoint, tamanho_pagina=_POR_PAGINA, data_juntada_inicio=dia, data_juntada_fim=dia
        )

    assert "paginas=" not in str(captura.value)
    assert any(str(checkpoint) in nota and "mesma retomada=" in nota for nota in captura.value.__notes__)
    assert isinstance(causa_original(captura.value), requests.HTTPError)
    assert len(captura.value.resultado) == _POR_PAGINA


@responses.activate
def test_falha_na_divisao_da_pasta_antiga_diz_a_janela_e_nao_as_datas_a_pedir(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _bloquear_na(_registrar(_metades()), 3)
    with pytest.warns(UserWarning, match=_DIVIDIDA), pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, **_JANELA)

    assert str(captura.value).startswith(f"Falcao: a coleta dividida por data_juntada parou na janela de {_RECENTE[0]}")
    assert "data_juntada_inicio e data_juntada_fim" not in str(captura.value)
