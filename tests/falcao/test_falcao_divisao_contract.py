"""Contratos (offline) da divisão por data de juntada do Falcao (``auto_chunk``).

O backend só entrega ao usuário não autenticado os 200 primeiros documentos
de uma busca (a página seguinte recebe o 403 de
``samples/pesquisa/erro_403_alem_de_200_documentos.json``) e para
``quantidadeTotal`` em 10000. Com ``paginas=None``, a busca que passa de 200
é dividida por ``data_juntada`` (``juscraper.utils.divisao_por_data``). Os
contratos reduzem a entrega para 10 e a contagem para 20, com 5 documentos
por página (:func:`reduzir_tetos`), salvo os que usam os números do backend.
"""
from datetime import date, timedelta

import pytest
import responses

import juscraper as jus
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.aggregators.falcao.parse import data_juntada
from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import urls_enviadas
from tests.falcao._falcao_contract import AVISO_DE_ORDEM, _sample
from tests.falcao._falcao_divisao_contract import (
    _ALCANCE,
    _FIM,
    _INICIO,
    _JANELA,
    _POR_PAGINA,
    _TETO,
    _consulta,
    _metades,
    _registrar,
    _registrar_dia_que_falha_na_pagina_2,
    reduzir_tetos,
)


@pytest.fixture
def falcao(monkeypatch):
    reduzir_tetos(monkeypatch)
    return jus.scraper("falcao", verbose=0, sleep_time=0)


@responses.activate
def test_busca_no_teto_e_dividida_por_data_juntada_e_baixada_inteira(falcao):
    _registrar(_metades())
    with pytest.warns(UserWarning, match=r"pelo menos 20 resultados.*dividida por data_juntada") as avisos:
        df = falcao.listar_decisoes(
            "dano moral", **_JANELA,
        )

    assert len(df) == 20
    assert df["idDocumentoAcordao"].is_unique
    # A mais recente primeiro, como em toda divisão por data.
    assert df["data_juntada"].iloc[0] == "03/01/2024"
    consultas = [_consulta(url) for url in urls_enviadas()]
    janelas = [(c["dataInicio"], c["dataFim"], int(c["page"]) + 1, c.get("ordenacao")) for c in consultas]
    # Sem ``ordenacao``, a busca e as janelas pedem a ordem estável, e a página 1 da busca,
    # que diz que ela passa do teto, é a primeira da divisão: não é pedida de novo.
    assert janelas == [
        (_INICIO, _FIM, 1, "menos_recente"),
        ("2024-01-03", "2024-01-04", 1, "menos_recente"), ("2024-01-03", "2024-01-04", 2, "menos_recente"),
        ("2024-01-01", "2024-01-02", 1, "menos_recente"), ("2024-01-01", "2024-01-02", 2, "menos_recente"),
    ]
    assert not [a for a in avisos if AVISO_DE_ORDEM in str(a.message)]


@responses.activate
def test_busca_sem_data_divide_a_partir_do_piso(falcao, monkeypatch):
    """Sem data, as janelas vão de 01/01/1900, o ``dataInicio`` da busca só com o fim, até hoje."""
    hoje = date(2024, 1, 4)
    monkeypatch.setattr("juscraper.utils.divisao_por_data.hoje", lambda: hoje)
    meio = date(1900, 1, 1) + (hoje - date(1900, 1, 1)) // 2
    antiga = ("1900-01-01", meio.isoformat())
    recente = ((meio + timedelta(days=1)).isoformat(), hoje.isoformat())
    _registrar({(None, None): _TETO, antiga: 0, recente: 5})

    with (
        pytest.warns(UserWarning, match="dividida por data_juntada"),
        pytest.warns(UserWarning, match="as janelas de data_juntada somaram 5"),
    ):
        df = falcao.listar_decisoes("dano moral", tamanho_pagina=_POR_PAGINA)

    assert len(df) == 5
    enviadas = [(c.get("dataInicio"), c.get("dataFim")) for c in map(_consulta, urls_enviadas())]
    assert enviadas == [(None, None), recente, antiga]


@responses.activate
def test_download_numera_em_sequencia_as_paginas_de_todas_as_janelas(falcao, tmp_path):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"):
        pasta = falcao.listar_decisoes_download(
            "dano moral", diretorio=str(tmp_path), tamanho_pagina=_POR_PAGINA,
            data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
        )
    nomes = sorted(p.name for p in tmp_path.joinpath(pasta).iterdir())
    assert nomes == [f"acordaos_{n:04d}.json" for n in range(1, 5)]
    assert len(falcao.listar_decisoes_parse(pasta)) == 20


@responses.activate
def test_auto_chunk_false_para_no_alcance_e_avisa(falcao):
    _registrar(_metades())
    aviso = r"pelo menos 20 resultados, e o backend só entrega os 10 primeiros.*auto_chunk=True"
    with pytest.warns(UserWarning, match=aviso):
        df = falcao.listar_decisoes(
            "dano moral", **_JANELA,
            ordenacao="menos_recente", auto_chunk=False,
        )
    assert len(df) == 10
    assert [(c["dataInicio"], c["dataFim"], c["page"]) for c in map(_consulta, urls_enviadas())] == [
        (_INICIO, _FIM, "0"), (_INICIO, _FIM, "1"),
    ]


@responses.activate
def test_busca_dentro_do_alcance_nao_divide(falcao):
    _registrar({(_INICIO, _FIM): _ALCANCE})
    # filterwarnings=error: o aviso da divisão ou o da relevância viraria falha.
    df = falcao.listar_decisoes("dano moral", **_JANELA)
    assert len(df) == 10
    assert [_consulta(url).get("ordenacao") for url in urls_enviadas()] == ["menos_recente", "menos_recente"]


@responses.activate
def test_janela_com_documento_de_fora_interrompe_a_coleta(falcao):
    """O backend que ignora o filtro de data levaria a divisão até cada dia do intervalo."""
    _registrar(_metades(), data_fora="2023-06-01")
    with (
        pytest.warns(UserWarning, match="dividida por data_juntada"),
        pytest.raises(RespostaInesperadaDaDivisaoError, match="2023-06-01"),
    ):
        falcao.listar_decisoes(
            "dano moral", **_JANELA,
        )


@responses.activate
def test_falha_depois_da_divisao_preserva_as_paginas_baixadas(falcao, raiz_temporaria):
    # A janela mais antiga falha na primeira página: a mais recente já foi baixada.
    _registrar({k: v for k, v in _metades().items() if k != ("2024-01-01", "2024-01-02")})

    with pytest.warns(UserWarning, match="dividida por data_juntada"), pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes(
            "dano moral", **_JANELA,
        )

    assert len(captura.value.resultado) == 10
    assert "Falta o intervalo de 2024-01-01 a 2024-01-02" in str(captura.value)
    assert len(list(raiz_temporaria.rglob("*.json"))) == 2
    assert any("preservadas" in nota for nota in captura.value.__notes__)


@responses.activate
def test_interrupcao_na_divisao_preserva_as_paginas_recebidas(falcao, raiz_temporaria):
    """A cota gasta não se perde: cada página vai para o disco ao chegar, como no laço comum."""
    responder = _registrar(_metades())
    contagem = {"pedidas": 0}

    def interromper_na_quarta(request):
        contagem["pedidas"] += 1
        if contagem["pedidas"] == 4:
            raise KeyboardInterrupt
        return responder(request)

    responses.reset()
    responses.add_callback(responses.GET, SEARCH_URL, callback=interromper_na_quarta)
    with pytest.warns(UserWarning, match="dividida por data_juntada"), pytest.raises(KeyboardInterrupt) as captura:
        falcao.listar_decisoes(
            "dano moral", **_JANELA,
        )

    # A página 1 da busca inteira e as duas da janela mais recente.
    pasta, = {arquivo.parent for arquivo in raiz_temporaria.rglob("*.json")}
    assert len(list(pasta.glob("*.json"))) == 3
    assert any("preservadas" in nota for nota in captura.value.__notes__)
    assert len(falcao.listar_decisoes_parse(pasta)) == 15


@responses.activate
def test_ordem_de_relevancia_explicita_divide_e_avisa(falcao):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"), pytest.warns(
        UserWarning, match=AVISO_DE_ORDEM,
    ) as avisos:
        falcao.listar_decisoes(
            "dano moral", **_JANELA,
            ordenacao="mais_relevante",
        )
    assert len([a for a in avisos if AVISO_DE_ORDEM in str(a.message)]) == 1
    assert {c["ordenacao"] for c in map(_consulta, urls_enviadas())} == {"mais_relevante"}


@responses.activate
def test_precedentes_nao_divide(falcao):
    """``precedentes`` não tem data de juntada."""
    _registrar(_metades())
    with pytest.warns(UserWarning, match="só entrega os 10 primeiros.*precedentes não tem data de juntada"):
        # Com a ordem explícita: sem ela, ``precedentes`` segue na relevância, que avisaria.
        falcao.listar_decisoes("dano moral", **_JANELA, colecao="precedentes", ordenacao="menos_recente")
    assert {(c["dataInicio"], c["dataFim"]) for c in map(_consulta, urls_enviadas())} == {(_INICIO, _FIM)}


@responses.activate
def test_busca_acima_de_200_documentos_e_dividida_com_os_limites_do_backend():
    """A contagem real abaixo de 10000 também divide: antes, a página 21 recebia o 403 e a coleta parava."""
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _registrar(
        {(_INICIO, _FIM): 210, ("2024-01-01", "2024-01-02"): 105, ("2024-01-03", "2024-01-04"): 105},
    )
    with pytest.warns(UserWarning, match="dividida por data_juntada") as avisos:
        df = falcao.listar_decisoes("dano moral", data_juntada_inicio=_INICIO, data_juntada_fim=_FIM)

    assert len(df) == 210
    assert df["idDocumentoAcordao"].is_unique
    aviso, = (str(a.message) for a in avisos)
    # A contagem é o total real: o número de requisições é aproximado, e não o mínimo.
    assert "a busca tem 210 resultados, e o portal só entrega os 200 primeiros" in aviso
    assert "em cerca de 21 requisições" in aviso
    assert "bloqueia o IP por horas" in aviso
    assert "Com retomada=<pasta>, a coleta interrompida continua" in aviso
    assert "A contagem parou" not in aviso
    paginas = [int(c["page"]) + 1 for c in map(_consulta, urls_enviadas())]
    assert paginas == [1, *range(1, 12), *range(1, 12)]


@pytest.mark.parametrize("colecao", ["acordaos", "sentencas", "decisoesmonocraticas", "recursorevista"])
def test_data_juntada_le_o_formato_dos_samples(colecao):
    """A trava contra o filtro ignorado depende de ler a data real; sem ela, a conferência não vale."""
    documentos = _sample(colecao)["documentos"]
    assert all(isinstance(data_juntada(doc), date) for doc in documentos)


def test_precedentes_nao_tem_data_juntada():
    assert {data_juntada(doc) for doc in _sample("precedentes")["documentos"]} == {None}


@responses.activate
def test_falha_no_dia_unico_acima_do_alcance_que_nao_se_divide_guarda_as_paginas_baixadas(falcao, raiz_temporaria):
    """O dia só acima do alcance não se divide: a falha segue a regra do laço comum, e antes subia crua.

    É o único caso em que a divisão do Falcao não divide a busca: ela só
    começa acima do alcance, e a busca de mais de um dia é partida.
    """
    dia = "2024-01-03"
    _registrar_dia_que_falha_na_pagina_2(dia)
    with (
        pytest.warns(UserWarning, match=f"em 1 dia, os resultados passam .*{dia} \\(pelo menos 20\\)"),
        pytest.raises(ColetaParcialError, match=r"^Falcao: a página 2 falhou") as captura,
    ):
        falcao.listar_decisoes("dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=dia, data_juntada_fim=dia)

    assert "faltam as páginas [2], que podem ser pedidas de novo com paginas=." in str(captura.value)
    assert len(captura.value.resultado) == _POR_PAGINA
    assert len(list(raiz_temporaria.rglob("*.json"))) == 1
