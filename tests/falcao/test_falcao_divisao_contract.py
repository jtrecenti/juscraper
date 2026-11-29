"""Contratos (offline) da divisão por data de juntada do Falcao (``auto_chunk``).

O backend para ``quantidadeTotal`` em 10000 e só entrega esses resultados.
Com ``paginas=None``, a busca cuja contagem chega lá é dividida por
``data_juntada`` (``juscraper.utils.divisao_por_data``). Os contratos reduzem
o teto para 20, com 5 documentos por página, para não pedir mil páginas.
"""
import json
import tempfile
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import responses

import juscraper as jus
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.divisao_por_data import RespostaInesperadaDaDivisaoError
from tests._helpers import urls_enviadas
from tests.falcao.test_falcao_contract import AVISO_DE_ORDEM, _sample

_TETO = 20
_POR_PAGINA = 5
_INICIO, _FIM = "2024-01-01", "2024-01-04"


@pytest.fixture
def falcao(monkeypatch):
    monkeypatch.setattr(falcao_client, "_MAX_RESULTADOS", _TETO)
    return jus.scraper("falcao", verbose=0, sleep_time=0)


@pytest.fixture
def temporarios(tmp_path, monkeypatch):
    """O temporário do sistema numa pasta do teste, onde ``listar_decisoes`` preserva a coleta que falhou."""
    pasta = tmp_path / "temporarios"
    pasta.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(pasta))
    return pasta


def _consulta(url: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def _registrar(totais: dict[tuple[str | None, str | None], int], data_fora: str | None = None) -> None:
    """Responde a cada janela de data com o total de ``totais`` e documentos juntados no primeiro dia dela.

    A chave é o par (``dataInicio``, ``dataFim``) enviado; ``(None, None)`` é a
    busca sem data, e a janela fora de ``totais`` responde 404. Os documentos de cada página são próprios dela (o
    ``idDocumentoAcordao`` muda), e a última página da janela traz o resto do
    total. ``data_fora`` troca a data dos documentos por ela, como faria o
    backend que ignora o filtro.
    """
    modelo = _sample("acordaos")["documentos"][0]

    def responder(request):
        consulta = _consulta(request.url)
        janela = (consulta.get("dataInicio"), consulta.get("dataFim"))
        pagina = int(consulta["page"]) + 1
        if janela not in totais:
            return 404, {}, ""
        total = totais[janela]
        n_docs = max(0, min(_POR_PAGINA, min(total, _TETO) - (pagina - 1) * _POR_PAGINA))
        dia = data_fora or janela[0] or _INICIO
        juntada = date.fromisoformat(dia).strftime("%d/%m/%Y")
        documentos = [
            {**modelo, "idDocumentoAcordao": f"{janela}-{pagina}-{i}", "dataJuntada": juntada}
            for i in range(n_docs)
        ]
        corpo = {"documentos": documentos, "quantidadeTotal": total, "temasTopFive": []}
        return 200, {"Content-Type": "application/json"}, json.dumps(corpo)

    responses.add_callback(responses.GET, SEARCH_URL, callback=responder)


def _metades() -> dict[tuple[str | None, str | None], int]:
    """A busca de 01 a 04/01/2024 no teto, e as duas metades com 10 documentos cada."""
    return {(_INICIO, _FIM): _TETO, ("2024-01-01", "2024-01-02"): 10, ("2024-01-03", "2024-01-04"): 10}


@responses.activate
def test_busca_no_teto_e_dividida_por_data_juntada_e_baixada_inteira(falcao):
    _registrar(_metades())
    with pytest.warns(UserWarning, match=r"pelo menos 20 resultados.*dividida por data_juntada") as avisos:
        df = falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
        )

    assert len(df) == 20
    assert df["idDocumentoAcordao"].is_unique
    # A mais recente primeiro, como em toda divisão por data.
    assert df["data_juntada"].iloc[0] == "03/01/2024"
    consultas = [_consulta(url) for url in urls_enviadas()]
    janelas = [(c["dataInicio"], c["dataFim"], int(c["page"]) + 1) for c in consultas]
    # A página 1 da busca, lida antes da divisão, não é pedida de novo.
    assert janelas == [
        (_INICIO, _FIM, 1),
        ("2024-01-03", "2024-01-04", 1), ("2024-01-03", "2024-01-04", 2),
        ("2024-01-01", "2024-01-02", 1), ("2024-01-01", "2024-01-02", 2),
    ]
    # Sem ``ordenacao``, a coleta pede a ordem estável, e não avisa da relevância.
    assert {c.get("ordenacao") for c in consultas} == {"menos_recente"}
    assert not [a for a in avisos if AVISO_DE_ORDEM in str(a.message)]


@responses.activate
def test_busca_sem_data_divide_a_partir_do_piso(falcao, monkeypatch):
    """Sem data, as janelas vão de 01/01/1900, o ``dataInicio`` da busca só com o fim, até hoje."""
    hoje = date(2024, 1, 4)
    monkeypatch.setattr("juscraper.utils.divisao_por_data._hoje", lambda: hoje)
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
def test_auto_chunk_false_para_no_teto_e_avisa(falcao):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="teto de 20 resultados"):
        df = falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
            ordenacao="menos_recente", auto_chunk=False,
        )
    assert len(df) == 20
    assert {(c["dataInicio"], c["dataFim"]) for c in map(_consulta, urls_enviadas())} == {(_INICIO, _FIM)}


@responses.activate
def test_busca_abaixo_do_teto_nao_divide(falcao):
    _registrar({(_INICIO, _FIM): 10})
    df = falcao.listar_decisoes(  # filterwarnings=error: aviso de divisão ou de ordem viraria falha
        "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
    )
    assert len(df) == 10
    assert len(responses.calls) == 2


@responses.activate
def test_janela_com_documento_de_fora_interrompe_a_coleta(falcao):
    """O backend que ignora o filtro de data levaria a divisão até cada dia do intervalo."""
    _registrar(_metades(), data_fora="2023-06-01")
    with (
        pytest.warns(UserWarning, match="dividida por data_juntada"),
        pytest.raises(RespostaInesperadaDaDivisaoError, match="2023-06-01"),
    ):
        falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
        )


@responses.activate
def test_falha_depois_da_divisao_preserva_as_paginas_baixadas(falcao, temporarios):
    # A janela mais antiga falha na primeira página: a mais recente já foi baixada.
    _registrar({k: v for k, v in _metades().items() if k != ("2024-01-01", "2024-01-02")})

    with pytest.warns(UserWarning, match="dividida por data_juntada"), pytest.raises(ColetaParcialError) as captura:
        falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
        )

    assert len(captura.value.resultado) == 10
    assert "Falta o intervalo de 2024-01-01 a 2024-01-02" in str(captura.value)
    assert len(list(temporarios.rglob("*.json"))) == 2
    assert any("preservadas" in nota for nota in captura.value.__notes__)


@responses.activate
def test_ordem_de_relevancia_explicita_divide_e_avisa(falcao):
    _registrar(_metades())
    with pytest.warns(UserWarning, match="dividida por data_juntada"), pytest.warns(
        UserWarning, match=AVISO_DE_ORDEM,
    ) as avisos:
        falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM,
            ordenacao="mais_relevante",
        )
    assert len([a for a in avisos if AVISO_DE_ORDEM in str(a.message)]) == 1
    assert {c["ordenacao"] for c in map(_consulta, urls_enviadas())} == {"mais_relevante"}


@responses.activate
@pytest.mark.parametrize("extra", [{"colecao": "precedentes"}, {"checkpoint_dir": "coleta"}])
def test_precedentes_e_checkpoint_nao_dividem(falcao, tmp_path, extra):
    """``precedentes`` não tem data de juntada; o checkpoint segue o próprio laço, que para no teto."""
    extra = {**extra, "ordenacao": "menos_recente"}  # a relevância avisaria da ordem
    if "checkpoint_dir" in extra:
        extra["checkpoint_dir"] = tmp_path / "coleta"
    _registrar(_metades())
    with pytest.warns(UserWarning, match="teto de 20 resultados"):
        falcao.listar_decisoes(
            "dano moral", tamanho_pagina=_POR_PAGINA, data_juntada_inicio=_INICIO, data_juntada_fim=_FIM, **extra,
        )
    assert {(c["dataInicio"], c["dataFim"]) for c in map(_consulta, urls_enviadas())} == {(_INICIO, _FIM)}
