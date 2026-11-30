"""Mesma política de falhas e novas tentativas no download ``cpopg`` e ``cposg`` do TJSP.

Guarda da definição de pronto em ``CONTRIBUTING.md`` > **Falhas HTTP, falhas
por linha e coleta parcial** > **Download cpopg e cposg do TJSP**: cada caso
roda nos dois graus, e uma diferença entre eles reprova aqui.
"""
import ast
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts.tjsp._falhas import ARQUIVO_FALHAS
from tests._helpers import chamadas_para, load_sample_bytes
from tests.tjsp.test_cposg_contract import CNJ, _registrar_busca, _registrar_movimentacoes

ESAJ = "https://esaj.tjsp.jus.br"
_HTML = "text/html; charset=utf-8"
SLEEP_TIME = 0.25


def _registrar_cpopg() -> None:
    responses.add(
        responses.GET,
        f"{ESAJ}/cpopg/search.do",
        body=load_sample_bytes("tjsp", "cpopg/search.html"),
        content_type=_HTML,
        match=[query_param_matcher({"dadosConsulta.valorConsultaNuUnificado": CNJ}, strict_match=False)],
    )


def _registrar_cposg() -> None:
    _registrar_busca()
    _registrar_movimentacoes()


class Grau(NamedTuple):
    nome: str
    registrar: Callable[[], None]
    # A página de erro do eSAJ com HTTP 200, gravada da busca de cada grau.
    pagina_de_erro: str
    # Função do grau, no módulo de download, que um erro do raspador pode atingir.
    alvo_do_erro: str


GRAUS = [
    Grau(
        "cpopg", _registrar_cpopg, "cpopg/search_mensagem_de_erro.html",
        "juscraper.courts.tjsp.cpopg_download._completar_documento",
    ),
    Grau(
        "cposg", _registrar_cposg, "cposg/show.html",
        "juscraper.courts.tjsp.cposg_download._incluir_movimentacoes",
    ),
]


@pytest.fixture(params=GRAUS, ids=[grau.nome for grau in GRAUS])
def grau(request: pytest.FixtureRequest) -> Grau:
    escolhido: Grau = request.param
    return escolhido


def _falhar_busca(grau: Grau, vezes: int, **resposta) -> None:
    """A busca de ``CNJ`` responde ``resposta`` nas ``vezes`` primeiras chamadas; depois, o sample gravado."""
    for _ in range(vezes):
        responses.add(responses.GET, f"{ESAJ}/{grau.nome}/search.do", **resposta)
    grau.registrar()


def _arquivos(grau: Grau, tmp_path: Path) -> list[Path]:
    return list((tmp_path / grau.nome).rglob("*.html"))


def _baixar(grau: Grau, tmp_path: Path, ids: str | list[str] = CNJ) -> dict[str, str]:
    """``cpopg_download`` ou ``cposg_download`` de ``ids``, com ``SLEEP_TIME``."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=SLEEP_TIME)
    falhas: dict[str, str] = getattr(scraper, f"{grau.nome}_download")(ids)
    return falhas


@pytest.fixture(autouse=True)
def pausa(mocker):
    return mocker.patch("time.sleep")


# (resposta da busca, motivo quando a falha persiste).
FALHAS_PASSAGEIRAS = pytest.mark.parametrize(
    ("resposta", "motivo"),
    [
        ({"body": requests.ConnectionError("recusada")}, "conexao"),
        ({"body": requests.ReadTimeout("prazo")}, "timeout"),
        ({"status": 503, "body": ""}, "http_503"),
        ({"status": 403, "body": ""}, "http_403"),
    ],
    ids=["conexao", "timeout", "http_503", "http_403"],
)


@FALHAS_PASSAGEIRAS
@responses.activate
def test_falha_passageira_refaz_a_busca(grau, tmp_path, resposta, motivo):  # noqa: ARG001 - do parametrize
    """Rede, prazo e status retentável (403 do WAF, 5xx) passam com a busca refeita, nos dois graus."""
    _falhar_busca(grau, 1, **resposta)

    assert _baixar(grau, tmp_path) == {}
    assert len(chamadas_para("search.do")) == 2
    assert _arquivos(grau, tmp_path)


@FALHAS_PASSAGEIRAS
@responses.activate
def test_falha_passageira_persistente_esgota_cinco_tentativas(grau, tmp_path, pausa, resposta, motivo):
    """Cinco buscas, com ``sleep_time`` entre elas, e o motivo do último erro."""
    _falhar_busca(grau, 5, **resposta)

    with pytest.warns(UserWarning, match=f"{CNJ}: {motivo}"):
        falhas = _baixar(grau, tmp_path)

    assert falhas == {CNJ: motivo}
    assert len(chamadas_para("search.do")) == 5
    # Quatro esperas entre as tentativas, mais a pausa de cada grau antes ou depois do processo.
    assert [c.args for c in pausa.call_args_list] == [(SLEEP_TIME,)] * 5
    assert not _arquivos(grau, tmp_path)


@pytest.mark.parametrize(
    ("resposta", "motivo"),
    [
        ({"status": 404, "body": ""}, "http_404"),
        ({"body": requests.TooManyRedirects("laço")}, "resposta_inesperada"),
    ],
    ids=["http_404", "redirecionamentos"],
)
@responses.activate
def test_falha_que_nao_passa_sai_na_primeira_busca(grau, tmp_path, resposta, motivo):
    """404 e ``TooManyRedirects`` dariam o mesmo resultado a cada busca: uma só, nos dois graus.

    Antes, o cpopg repetia todo ``RequestException`` cinco vezes, e o cposg
    não repetia nenhum.
    """
    _falhar_busca(grau, 1, **resposta)

    with pytest.warns(UserWarning, match=f"{CNJ}: {motivo}"):
        falhas = _baixar(grau, tmp_path)

    assert falhas == {CNJ: motivo}
    assert len(chamadas_para("search.do")) == 1


@responses.activate
def test_pagina_de_erro_do_esaj_na_busca_refaz_a_busca(grau, tmp_path):
    """A página de erro do eSAJ com HTTP 200 na busca passa com a busca refeita, como no ``show.do``.

    Antes, no cpopg, ela virava ``RuntimeError("Nenhum link encontrado")`` sem
    nova tentativa; no cposg, nenhuma falha repetia.
    """
    _falhar_busca(grau, 1, body=load_sample_bytes("tjsp", grau.pagina_de_erro), content_type=_HTML)

    assert _baixar(grau, tmp_path) == {}
    assert len(chamadas_para("search.do")) == 2
    assert _arquivos(grau, tmp_path)


@responses.activate
def test_pagina_de_erro_persistente_sai_resposta_inesperada_com_a_mensagem(grau, tmp_path, caplog):
    """Cinco páginas de erro: ``resposta_inesperada``, com a mensagem do eSAJ no log."""
    _falhar_busca(grau, 5, body=load_sample_bytes("tjsp", grau.pagina_de_erro), content_type=_HTML)

    with pytest.warns(UserWarning, match=f"{CNJ}: resposta_inesperada"):
        falhas = _baixar(grau, tmp_path)

    assert falhas == {CNJ: "resposta_inesperada"}
    assert len(chamadas_para("search.do")) == 5
    assert "o eSAJ respondeu à busca" in caplog.text
    assert not _arquivos(grau, tmp_path)


@responses.activate
def test_bloqueio_por_consultas_simultaneas_recua_e_sai_limite_de_requisicoes(grau, tmp_path, pausa):
    """O aviso de consultas simultâneas recua 1, 2, 4 e 8 s nos dois graus e sai ``limite_de_requisicoes``.

    Antes, o cposg não reconhecia o aviso, e o cpopg o registrava como ``resposta_inesperada``.
    """
    aviso = load_sample_bytes("tjsp", "cpopg/search_consultas_simultaneas.html")
    _falhar_busca(grau, 5, body=aviso, content_type=_HTML)

    with pytest.warns(UserWarning, match=f"{CNJ}: limite_de_requisicoes"):
        falhas = _baixar(grau, tmp_path)

    assert falhas == {CNJ: "limite_de_requisicoes"}
    assert len(chamadas_para("search.do")) == 5
    assert [c.args[0] for c in pausa.call_args_list if c.args[0] != SLEEP_TIME] == [1, 2, 4, 8]


@pytest.mark.parametrize("erro", [AttributeError("atributo"), KeyError("chave"), TypeError("tipo")])
@responses.activate
def test_erro_do_raspador_propaga_depois_de_registrar_as_falhas(grau, tmp_path, mocker, erro):
    """Erro de programação encerra o lote nos dois graus, sem nova busca, e as falhas anteriores ficam no registro.

    Antes, o ``AttributeError`` virava ``resposta_inesperada`` e o ``KeyError``
    e o ``TypeError`` encerravam o lote sem gravar as falhas dos CNJs já tentados.
    """
    grau.registrar()
    mocker.patch(grau.alvo_do_erro, side_effect=erro)

    with pytest.raises(type(erro)):
        _baixar(grau, tmp_path, ["123", CNJ, "456"])

    assert len(chamadas_para("search.do")) == 1
    registro = json.loads((tmp_path / grau.nome / ARQUIVO_FALHAS).read_text(encoding="utf-8"))
    assert registro == {"123": "entrada_invalida"}


@responses.activate
def test_erro_de_disco_no_segundo_incidente_nao_deixa_o_primeiro(tmp_path, mocker):
    """No cposg, como no cpopg, os incidentes são gravados juntos: o erro de disco não deixa parte do processo.

    Antes, o cposg gravava cada incidente direto no ``.html``; o primeiro
    ficava na pasta e era lido como o processo inteiro, sem linha de falha.
    """
    paginas = [("CD1", "<html>primeiro</html>"), ("CD2", "<html>segundo</html>")]
    mocker.patch("juscraper.courts.tjsp.cposg_download.processos_da_busca", return_value=paginas)
    mocker.patch("juscraper.courts.tjsp.cposg_download._incluir_movimentacoes", side_effect=lambda html, *_: html)
    responses.add(responses.GET, f"{ESAJ}/cposg/open.do", body="")
    gravar = Path.write_text

    def gravar_falhando_no_segundo(caminho: Path, *args: Any, **kwargs: Any) -> int:
        if "CD2" in caminho.name:
            raise OSError(28, "No space left on device")
        return gravar(caminho, *args, **kwargs)

    mocker.patch.object(Path, "write_text", gravar_falhando_no_segundo)
    with pytest.warns(UserWarning, match=f"{CNJ}: erro_de_gravacao"):
        falhas = _baixar(GRAUS[1], tmp_path)

    assert falhas == {CNJ: "erro_de_gravacao"}
    assert not list((tmp_path / "cposg").rglob("*.html"))
    assert not list((tmp_path / "cposg").rglob("*.tmp"))


_MODULOS_DO_LOTE = [
    "cpopg_download.py", "cposg_download.py", "cpopg_parse.py", "cposg_parse.py", "_falhas.py", "_tentativas.py",
]


@pytest.mark.parametrize("modulo", _MODULOS_DO_LOTE)
def test_except_do_lote_usa_constante_e_nao_tupla_escrita_a_mao(modulo):
    """O ``except`` do download e da leitura nos dois graus nomeia uma constante, como ``FALHAS_DO_PROCESSO``.

    A tupla escrita à mão em cada grau já divergiu (o ``AttributeError`` de um,
    o ``RuntimeError`` de outro); a constante de ``_falhas.py`` é a fonte única.
    """
    caminho = Path(jus.__file__).parent / "courts" / "tjsp" / modulo
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    tuplas = [
        f"{modulo}:{no.lineno}" for no in ast.walk(arvore)
        if isinstance(no, ast.ExceptHandler) and isinstance(no.type, ast.Tuple)
    ]
    assert tuplas == []
