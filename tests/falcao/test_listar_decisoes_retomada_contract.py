"""Contratos (offline) da retomada do Falcao no motor comum (``retomada=``, refs #9).

A pasta nova ou vazia grava no formato comum (tabelas em JSON com gzip, ``manifest.json`` e
``indice.jsonl``), pelo laço de páginas comum ou pela divisão por data, e
segue a regra única da retomada: a mesma busca continua sem pedir o que está
gravado; outra busca, a pasta corrompida ou com arquivos alheios levanta
``PastaRecusadaError`` antes de requisitar; o total que muda avisa; a falha
com página gravada levanta ``ColetaParcialError`` com a pasta. A pasta antiga
do Falcao (JSON, até a 0.6.0) segue lida e retomada, com
``DeprecationWarning``, até a 0.8.0.
"""
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
import responses

import juscraper as jus
from juscraper.aggregators.falcao import _checkpoint
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.utils.divisao_por_data import baixar_dividindo_por_data
from juscraper.utils.pagination.retomada import FORMATO
from tests._helpers import pasta_da_retomada, urls_enviadas
from tests.falcao._pasta_antiga import AVISO_PASTA_ANTIGA
from tests.falcao.test_falcao_contract import TAMANHO_PADRAO, _paginas_pedidas, _register
from tests.falcao.test_falcao_divisao_contract import (
    _JANELA,
    _POR_PAGINA,
    _TETO,
    _consulta,
    _metades,
    _registrar,
    reduzir_tetos,
)

_DIVIDIDA = "dividida por data_juntada"
#: A janela dos contratos da divisão, com os tipos que ``listar_decisoes`` recebe em ``**kwargs``.
_NA_JANELA: dict[str, Any] = dict(_JANELA)


def _bloquear_a_partir_da(pedido: int) -> None:
    """Troca o backend simulado: do ``pedido``-ésimo pedido (1-based) em diante, a cota acaba (429 de horas)."""
    callbacks = [r for r in responses.registered() if hasattr(r, "callback")]
    contagem = {"pedidos": 0}

    def responder(request):
        contagem["pedidos"] += 1
        if contagem["pedidos"] >= pedido:
            return 429, {"x-rate-limit-retry-after-seconds": "20880"}, ""
        for registro in callbacks:
            if all(matcher(request)[0] for matcher in registro.match):
                return registro.callback(request)
        return 404, {}, ""

    responses.reset()
    responses.add_callback(responses.GET, SEARCH_URL, callback=responder)


def _interromper(falcao, pasta: Path, pedido: int, **busca) -> ColetaParcialError:
    """Primeira sessão: a cota acaba no ``pedido``-ésimo pedido, e a coleta para com o que está na pasta."""
    _bloquear_a_partir_da(pedido)
    with pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes_download("dano moral", retomada=pasta, **busca)
    assert isinstance(captura.value.__cause__, requests.HTTPError)
    responses.reset()
    return captura.value


@responses.activate
def test_interrupcao_e_retomada_sem_repetir_dao_a_coleta_sem_retomada(falcao, tmp_path):
    _register("acordaos", total=40)
    sem_retomada = falcao.listar_decisoes("dano moral")
    responses.reset()

    _register("acordaos", total=40)
    parcial = _interromper(falcao, tmp_path / "coleta", 3)
    assert len(parcial.resultado) == 2 * TAMANHO_PADRAO
    _register("acordaos", total=40)
    df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta")

    # A página 1 volta, para decidir se a busca passou do alcance desde a primeira sessão, e depois só as que faltam.
    assert _paginas_pedidas() == [1, 3, 4]
    pd.testing.assert_frame_equal(df, sem_retomada)
    # Sem o JSON cru de cada página: o manifesto é o único JSON da pasta.
    assert [p.name for p in (tmp_path / "coleta").rglob("*.json")] == ["manifest.json"]
    assert json.loads((tmp_path / "coleta" / "manifest.json").read_text(encoding="utf-8"))["formato"] == FORMATO
    responses.reset()

    # A pasta completa do laço comum pede só a página 1, que diz se a busca passou do alcance (CHANGELOG, #1013).
    _register("acordaos", total=40)
    assert falcao.listar_decisoes_download("dano moral", retomada=tmp_path / "coleta") == str(tmp_path / "coleta")
    assert _paginas_pedidas() == [1]
    pd.testing.assert_frame_equal(falcao.listar_decisoes_parse(tmp_path / "coleta"), sem_retomada)


@responses.activate
def test_busca_abaixo_do_teto_com_auto_chunk_grava_a_pasta_do_laco_comum(falcao, tmp_path):
    """A página 1 decide: com ``auto_chunk``, a busca que cabe nos 200 faz os pedidos e grava a pasta de ``False``.

    Antes, ela ia inteira à divisão, que a gravava por janela e fixava o fim
    da divisão no manifesto (docs/_dev/paginacao.md > Definição de pronto da paginação, item 8).
    """
    _register("acordaos", total=40)
    falcao.listar_decisoes_download("dano moral", auto_chunk=False, retomada=tmp_path / "sem")
    sem_auto_chunk = _paginas_pedidas()
    responses.calls.reset()

    falcao.listar_decisoes_download("dano moral", retomada=tmp_path / "com")

    assert _paginas_pedidas() == sem_auto_chunk == [1, 2, 3, 4]
    arquivos, divisao, caminhos = pasta_da_retomada(tmp_path / "com")
    assert (arquivos, divisao) == pasta_da_retomada(tmp_path / "sem")[:2]
    assert divisao is None
    assert caminhos == {"": "laco"}
    pd.testing.assert_frame_equal(
        falcao.listar_decisoes_parse(tmp_path / "com"), falcao.listar_decisoes_parse(tmp_path / "sem")
    )


@responses.activate
def test_pasta_abaixo_do_teto_gravada_pela_divisao_segue_retomavel(falcao, monkeypatch, tmp_path):
    """A pasta da busca que cabia nos 200, gravada pela divisão antes de a página 1 decidir, termina pela divisão.

    Ela não tem caminho gravado, só o fim da divisão (``Retomada.caminho``):
    a retomada pede a página 1, que conta a janela, e as que faltam, como a
    divisão de antes.
    """
    _register("acordaos", total=40)
    sem_retomada = falcao.listar_decisoes("dano moral")
    responses.reset()

    with monkeypatch.context() as antes:  # como o Falcão gravava antes: toda busca integral pela divisão
        antes.setattr(
            falcao_client, "baixar_com_teto",
            lambda busca, _paginas, inicio, fim, **opcoes: baixar_dividindo_por_data(
                busca, inicio, fim, retomada=opcoes["retomada"]
            ),
        )
        _register("acordaos", total=40)
        _interromper(falcao, tmp_path / "coleta", 3)
    _, divisao, caminhos = pasta_da_retomada(tmp_path / "coleta")
    assert divisao is not None
    assert not caminhos

    _register("acordaos", total=40)
    df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta")

    assert _paginas_pedidas() == [1, 3, 4]
    pd.testing.assert_frame_equal(df, sem_retomada)
    assert pasta_da_retomada(tmp_path / "coleta")[1:] == (divisao, {})


@responses.activate
def test_divisao_interrompida_retoma_sem_repetir_e_da_a_coleta_sem_retomada(monkeypatch, tmp_path):
    reduzir_tetos(monkeypatch)
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _registrar(_metades())
    with pytest.warns(UserWarning, match=_DIVIDIDA):
        sem_retomada = falcao.listar_decisoes("dano moral", **_NA_JANELA)
    responses.reset()

    _registrar(_metades())
    with pytest.warns(UserWarning, match=_DIVIDIDA):
        _interromper(falcao, tmp_path / "coleta", 3, **_NA_JANELA)
    _registrar(_metades())
    # Sem o aviso da divisão (filterwarnings=error): a primeira sessão já o emitiu.
    df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", **_NA_JANELA)

    pedidas = [(c["dataInicio"], c["dataFim"], int(c["page"]) + 1) for c in map(_consulta, urls_enviadas())]
    recente, antiga = ("2024-01-03", "2024-01-04"), ("2024-01-01", "2024-01-02")
    # A janela interrompida é contada de novo (a página 1) e continua; a antiga, que não foi visitada, é baixada.
    assert pedidas == [(*recente, 1), (*recente, 2), (*antiga, 1), (*antiga, 2)]
    pd.testing.assert_frame_equal(df, sem_retomada)


@responses.activate
@pytest.mark.parametrize("mudanca", [
    {"pesquisa": "horas extras"},
    {"tribunais": "TST"},
    {"tamanho_pagina": 5},
    {"ordenacao": "mais_recente"},
    {"paginas": [1, 2]},
    {"auto_chunk": False},
])
def test_outra_busca_e_recusada_antes_de_requisitar(falcao, tmp_path, mudanca):
    _register("acordaos", total=40)
    _interromper(falcao, tmp_path / "coleta", 3)
    busca = {"pesquisa": "dano moral", **mudanca}

    with pytest.raises(PastaRecusadaError, match="guarda outra busca"):
        falcao.listar_decisoes_download(retomada=tmp_path / "coleta", **busca)

    assert len(responses.calls) == 0


@responses.activate
def test_pasta_com_outros_arquivos_e_recusada_sem_apagar_nada(falcao, tmp_path):
    (tmp_path / "acordaos_0001.json").write_text("{}", encoding="utf-8")

    with pytest.raises(PastaRecusadaError, match="não é de uma retomada"):
        falcao.listar_decisoes("dano moral", retomada=tmp_path)

    assert len(responses.calls) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["acordaos_0001.json"]


@responses.activate
def test_manifesto_corrompido_e_recusado_antes_de_requisitar(falcao, tmp_path):
    (tmp_path / "manifest.json").write_text("{", encoding="utf-8")

    with pytest.raises(PastaRecusadaError, match="corrompido"):
        falcao.listar_decisoes("dano moral", retomada=tmp_path)

    assert len(responses.calls) == 0


@responses.activate
def test_total_que_muda_recomeca_a_coleta_com_aviso(falcao, tmp_path):
    """Sem divisão (``paginas`` explícitas), a retomada relê o total na menor página pedida; se mudou, recomeça.

    As páginas gravadas saem do resultado (os arquivos ficam), e as pedidas são baixadas de novo, como a janela
    interrompida cujo total mudou na divisão.
    """
    paginas = range(1, 5)
    _register("acordaos", total=40)
    _interromper(falcao, tmp_path / "coleta", 3, paginas=paginas)
    _register("acordaos", total=50)

    with pytest.warns(UserWarning, match=r"o total da busca mudou de 40 para 50 .*As 2 página\(s\) gravadas"):
        df = falcao.listar_decisoes("dano moral", paginas=paginas, retomada=tmp_path / "coleta")

    # A página 1 conta e é a primeira da nova tentativa; a 2, gravada antes, volta.
    assert _paginas_pedidas() == [1, 2, 3, 4]
    assert len(df) == 4 * TAMANHO_PADRAO


@responses.activate
@pytest.mark.filterwarnings("ignore:O parâmetro 'checkpoint_dir' está deprecado:DeprecationWarning")
def test_nome_antigo_e_nome_canonico_dao_a_mesma_pasta(falcao, tmp_path):
    """``checkpoint_dir`` vira ``retomada`` no ponto único de validação, antes da identidade da busca."""
    _register("acordaos", total=40)
    _bloquear_a_partir_da(3)
    with pytest.raises(ColetaParcialError):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=tmp_path / "coleta", tribunais=["TST", "TRT3"])
    responses.reset()
    _register("acordaos", total=40)

    df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", tribunais=["TRT3", "TST"])

    assert _paginas_pedidas() == [1, 3, 4]  # a 1 para contar de novo a janela incompleta
    assert len(df) == 4 * TAMANHO_PADRAO
    # A requisição segue a ordem passada; a pasta guarda a lista ordenada.
    assert "tribunais=TRT3%2CTST" in urls_enviadas()[0]


@responses.activate
def test_valor_unico_em_texto_e_em_lista_e_a_mesma_busca(falcao, tmp_path):
    _register("acordaos", total=40)
    _interromper(falcao, tmp_path / "coleta", 3, tribunais="TST")
    _register("acordaos", total=40)

    falcao.listar_decisoes_download("dano moral", retomada=tmp_path / "coleta", tribunais=["TST"])

    assert _paginas_pedidas() == [1, 3, 4]  # a 1 para contar de novo a janela incompleta


@responses.activate
def test_sem_divisao_avisa_do_alcance_com_a_saida_da_divisao(monkeypatch, tmp_path):
    reduzir_tetos(monkeypatch)
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _register("acordaos", total=20)

    # ``auto_chunk`` faz parte da busca: a saída da divisão é outra pasta.
    with pytest.warns(UserWarning, match="só entrega os 10 primeiros.*Com auto_chunk=True.*pasta de retomada nova"):
        df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", auto_chunk=False)

    assert _paginas_pedidas() == [1]
    assert len(df) == TAMANHO_PADRAO


@responses.activate
def test_aviso_de_alcance_convertido_em_erro_nao_perde_a_pagina_lida(monkeypatch, tmp_path):
    """O aviso convertido em erro sai depois de a página ir para a pasta: a retomada não a pede de novo."""
    reduzir_tetos(monkeypatch)
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _register("acordaos", total=20)

    with pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", auto_chunk=False)
    assert isinstance(captura.value.__cause__, UserWarning)
    assert len(captura.value.resultado) == TAMANHO_PADRAO
    responses.reset()
    _register("acordaos", total=20)

    df = falcao.listar_decisoes("dano moral", retomada=tmp_path / "coleta", auto_chunk=False)

    # A página 1, a única no alcance, ficou na pasta: a coleta está completa e volta sem requisição nem aviso.
    assert _paginas_pedidas() == []
    assert len(df) == TAMANHO_PADRAO


@responses.activate
def test_dia_unico_acima_do_alcance_que_falha_no_meio_aponta_a_pasta(monkeypatch, tmp_path):
    """O dia só acima do alcance não se divide: a falha diz a pasta a retomar, e não ``paginas=`` nem as datas."""
    reduzir_tetos(monkeypatch)
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    dia, pasta = "2024-01-03", tmp_path / "coleta"
    busca: dict[str, Any] = {"tamanho_pagina": _POR_PAGINA, "data_juntada_inicio": dia, "data_juntada_fim": dia}
    responder = _registrar({(dia, dia): _TETO})

    def falhar_na_segunda(request):
        return (404, {}, "") if _consulta(request.url)["page"] == "1" else responder(request)

    responses.reset()
    responses.add_callback(responses.GET, SEARCH_URL, callback=falhar_na_segunda)
    with (
        pytest.warns(UserWarning, match=f"em 1 dia, os resultados passam .*{dia}"),
        pytest.raises(ColetaParcialError) as captura,
    ):
        falcao.listar_decisoes("dano moral", retomada=pasta, **busca)

    mensagem = str(captura.value)
    assert str(pasta) in mensagem
    assert "mesma retomada=" in mensagem
    assert "paginas=" not in mensagem
    assert "data_juntada_inicio e data_juntada_fim" not in mensagem
    assert len(captura.value.resultado) == _POR_PAGINA

    responses.reset()
    _registrar({(dia, dia): _TETO})
    with pytest.warns(UserWarning, match=f"em 1 dia, os resultados passam .*{dia}"):
        df = falcao.listar_decisoes("dano moral", retomada=pasta, **busca)

    assert [int(_consulta(url)["page"]) + 1 for url in urls_enviadas()] == [1, 2]  # a 1 para contar de novo
    assert len(df) == 2 * _POR_PAGINA


# --- pasta antiga (JSON, até a 0.6.0) ---


def _gravar_pasta_antiga(falcao, pasta: Path, monkeypatch, **busca) -> None:
    """A pasta antiga, gravada pelo código antigo como a 0.6.0 a gravava (a pasta nova não vai mais a ele)."""
    with monkeypatch.context() as antigo:
        antigo.setattr(_checkpoint, "pasta_antiga", lambda _pasta: True)
        with pytest.warns(DeprecationWarning, match=AVISO_PASTA_ANTIGA):
            falcao.listar_decisoes_download("dano moral", retomada=pasta, **busca)


@responses.activate
def test_pasta_antiga_e_retomada_com_aviso_de_deprecacao(falcao, tmp_path, monkeypatch):
    pasta = tmp_path / "coleta"
    _register("acordaos", total=40)
    sem_retomada = falcao.listar_decisoes("dano moral")
    responses.reset()
    _register("acordaos", total=40)
    _bloquear_a_partir_da(3)
    with pytest.raises(requests.HTTPError):
        _gravar_pasta_antiga(falcao, pasta, monkeypatch)
    assert sorted(p.name for p in pasta.glob("acordaos_*.json")) == ["acordaos_0001.json", "acordaos_0002.json"]
    responses.reset()
    _register("acordaos", total=40)

    with pytest.warns(DeprecationWarning, match=AVISO_PASTA_ANTIGA):
        df = falcao.listar_decisoes("dano moral", retomada=pasta)

    assert _paginas_pedidas() == [3, 4]
    pd.testing.assert_frame_equal(df, sem_retomada)
    assert json.loads((pasta / "manifest.json").read_text(encoding="utf-8"))["version"] == 1
    assert not (pasta / "indice.jsonl").exists()


@responses.activate
def test_pasta_antiga_com_outra_busca_e_recusada_antes_de_requisitar(falcao, tmp_path, monkeypatch):
    pasta = tmp_path / "coleta"
    _register("acordaos", total=10)
    _gravar_pasta_antiga(falcao, pasta, monkeypatch)
    responses.reset()

    with pytest.warns(DeprecationWarning, match=AVISO_PASTA_ANTIGA), pytest.raises(
        PastaRecusadaError, match="guarda outra busca"
    ):
        falcao.listar_decisoes("horas extras", retomada=pasta)

    assert len(responses.calls) == 0


@responses.activate
def test_pasta_antiga_com_manifesto_ilegivel_e_lida_pelo_json_das_paginas(falcao, tmp_path, monkeypatch):
    pasta = tmp_path / "coleta"
    _register("acordaos", total=10)
    _gravar_pasta_antiga(falcao, pasta, monkeypatch)
    esperado = falcao.listar_decisoes_parse(pasta)
    (pasta / "manifest.json").write_text("{", encoding="utf-8")

    pd.testing.assert_frame_equal(falcao.listar_decisoes_parse(pasta), esperado)
    assert len(esperado) == TAMANHO_PADRAO


@responses.activate
def test_pasta_antiga_do_stf_nao_e_pasta_antiga_do_falcao(falcao, tmp_path):
    """O manifesto antigo do STF também tem ``version``: vai ao motor comum, que o recusa, sem o aviso do Falcao."""
    manifesto = {"version": 1, "identity": {}, "reference_time": "2026-01-01", "root": {}, "total": 3}
    (tmp_path / "manifest.json").write_text(json.dumps(manifesto), encoding="utf-8")

    with pytest.raises(PastaRecusadaError, match="corrompido"):
        falcao.listar_decisoes("dano moral", retomada=tmp_path)

    assert len(responses.calls) == 0
