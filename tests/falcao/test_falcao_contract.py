"""Contract tests (offline) para o agregador Falcao.

Validam, sem tocar a rede (``responses``):

- schema do DataFrame devolvido por ``listar_decisoes`` (colunas canonicas garantidas);
- que a querystring enviada carrega as guardas obrigatorias do backend
  (``colecao``, ``sessionId``, ``page`` 0-based, ``size``) e todos os filtros;
- a paginacao (varias paginas, ``range`` com passo, pagina 1 fora do pedido);
- que kwargs desconhecidos viram ``TypeError`` e filtros invalidos viram
  ``ValidationError``/``ValueError`` — todos **antes** de qualquer request;
- que bloqueios definitivos do backend (WAF, 429 de horas) nao sao retentados.
"""
import itertools
import json
import logging
import shutil
import warnings
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest
import requests
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.aggregators.falcao import client as falcao_client
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from tests._helpers import (
    ALIASES_REMOVIDOS,
    assert_unknown_kwarg_raises,
    load_sample,
    params_enviados,
    query_param_subset_matcher,
    urls_enviadas,
)

AVISO_DE_ORDEM = "A ordem de relevância do Falcao"

# Para os contratos que pedem mais de uma página explícita sem ``ordenacao``, o que avisa.
# O aviso tem contratos próprios.
relevancia_avisa = pytest.mark.filterwarnings(f"ignore:{AVISO_DE_ORDEM}:UserWarning")


def _sample(colecao: str, cenario: str = "normal") -> dict:
    return cast(dict, json.loads(load_sample("falcao", f"pesquisa/{colecao}_{cenario}.json")))


def _documentos_da_pagina(documentos: list[dict], pagina: int, n: int | None = None) -> list[dict]:
    """Os documentos do sample, próprios da ``pagina`` (1-based), repetidos até ``n``.

    A conferência recusa a página que repete outra, e o mesmo sample servido
    em todas as páginas seria uma. A partir da página 2, o ``score`` (campo
    de todas as coleções, fora das colunas canônicas) muda; a página 1 é o
    sample sem mudança. Com ``n`` maior que o sample (capturado com 5 por
    página), os documentos se repetem, com ``score`` próprio, até ``n``.
    """
    n = len(documentos) if n is None else n
    return [
        doc if pagina == 1 and indice < len(documentos) else {**doc, "score": f"{doc.get('score')}-p{pagina}-{indice}"}
        for indice, doc in zip(range(n), itertools.cycle(documentos), strict=False)
    ]


#: O ``tamanho_pagina`` padrão do Falcao: o mock serve páginas cheias nele (o sample traz 5 documentos).
TAMANHO_PADRAO = 10

#: O corpo real do 403 com que o backend recusa a página além do 200º documento (captura de 05/12/2026).
RECUSA_ALEM_DO_ALCANCE = load_sample("falcao", "pesquisa/erro_403_alem_de_200_documentos.json")


def alcance_do_backend() -> int:
    """Quantos documentos o backend simulado entrega: o ``_ALCANCE`` do client, que os contratos podem reduzir."""
    return falcao_client._ALCANCE  # noqa: SLF001 - o mock segue o limite do client, lido a cada pedido


def _n_do_portal(total: object, tamanho: int, pagina: int) -> int | None:
    """Quantos documentos o portal serve na ``pagina``: cheia até a última, que leva o resto.

    A página 1 de uma busca de várias páginas tem de vir cheia
    (``exigir_pagina_cheia``). ``None`` (o sample como veio) além do total e
    com a contagem que não é inteiro.
    """
    if not isinstance(total, int) or total <= (pagina - 1) * tamanho:
        return None
    return min(tamanho, total - (pagina - 1) * tamanho)


def _register(amostra: str = "acordaos", cenario: str = "normal", *, total: int | None = None,
              pagina: int | None = None, **params):
    """Registra o endpoint devolvendo o sample da colecao ``amostra``.

    ``total`` sobrescreve ``quantidadeTotal`` para controlar quantas paginas
    o client enxerga (default: so os documentos do sample, uma pagina).
    ``pagina`` (1-based) e ``params`` viram matcher da querystring, para que
    cada pagina so responda a requisicao certa. Cada pagina requisitada
    recebe documentos proprios (:func:`_documentos_da_pagina`); a que começa
    depois do 200º documento recebe o 403 real do backend.
    """
    body = _sample(amostra, cenario)
    body["quantidadeTotal"] = len(body["documentos"]) if total is None else total
    esperado = {k: str(v) for k, v in params.items()}
    if pagina is not None:
        esperado["page"] = str(pagina - 1)
    matchers = [query_param_subset_matcher(esperado)] if esperado else []

    def responder(request):
        query = parse_qs(urlparse(request.url).query)
        pedida, tamanho = int(query["page"][0]) + 1, int(query["size"][0])
        if (pedida - 1) * tamanho >= alcance_do_backend():
            return 403, {"Content-Type": "application/json"}, RECUSA_ALEM_DO_ALCANCE
        n = _n_do_portal(body["quantidadeTotal"], tamanho, pedida)
        pagina_body = {**body, "documentos": _documentos_da_pagina(body["documentos"], pedida, n)}
        return 200, {"Content-Type": "application/json"}, json.dumps(pagina_body)

    responses.add_callback(responses.GET, SEARCH_URL, callback=responder, match=matchers)


def _paginas_pedidas() -> list[int]:
    return [int(parse_qs(urlparse(url).query)["page"][0]) + 1 for url in urls_enviadas()]


def _ordenacoes_enviadas() -> list[str | None]:
    """A ``ordenacao`` de cada requisição, ``None`` quando ela não foi enviada."""
    return [parse_qs(urlparse(url).query).get("ordenacao", [None])[0] for url in urls_enviadas()]


@responses.activate
def test_listar_decisoes_schema_colunas_canonicas(falcao):
    _register("acordaos", size=10)
    df = falcao.listar_decisoes("dano moral", paginas=1)
    assert isinstance(df, pd.DataFrame)
    assert len(df) == len(_sample("acordaos")["documentos"])
    for coluna in ("processo", "colecao", "tribunal", "relator", "classe", "classe_sigla", "ementa"):
        assert coluna in df.columns
    assert (df["colecao"] == "acordaos").all()
    assert not [c for c in df.columns if c.startswith("highlight")]


@responses.activate
def test_listar_decisoes_querystring_guardas_obrigatorias(falcao):
    _register("acordaos", colecao="acordaos", texto="dano moral", page=0, size=5)
    falcao.listar_decisoes("dano moral", paginas=1, tamanho_pagina=5)
    assert len(responses.calls) == 1
    query = params_enviados(responses.calls[0].request)
    sid = falcao.session_id
    assert sid.startswith("_")
    assert len(sid) == 8
    assert sid[1:].isalnum()
    assert query["sessionId"] == sid
    assert not {"nomeRelator", "dataInicio", "temEmenta"}.intersection(query)


@responses.activate
@pytest.mark.parametrize(
    "colecao", ["sentencas", "decisoesmonocraticas", "precedentes", "recursorevista"]
)
def test_listar_decisoes_todas_colecoes_parseiam(falcao, colecao):
    _register(colecao, colecao=colecao)
    df = falcao.listar_decisoes("dano moral", paginas=1, colecao=colecao)
    assert len(df) == len(_sample(colecao)["documentos"])
    assert (df["colecao"] == colecao).all()
    assert df["processo"].notna().all()
    assert df["processo"].is_unique


@responses.activate
def test_listar_decisoes_resultado_vazio(falcao):
    _register("acordaos", "vazio")
    df = falcao.listar_decisoes("termosemresultado", paginas=1)
    assert isinstance(df, pd.DataFrame)
    assert df.empty


@relevancia_avisa
@responses.activate
@pytest.mark.parametrize("falha", ["cota", "conexao", "interrupcao"])
def test_listar_decisoes_preserva_paginas_apos_falha(raiz_temporaria, falha):
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _register("acordaos", total=20, pagina=1)
    tipo_erro: type[BaseException]
    if falha == "cota":
        responses.add(responses.GET, SEARCH_URL, status=429,
                      headers={"x-rate-limit-retry-after-seconds": "20880"})
        tipo_erro = requests.HTTPError
    else:
        tipo_erro = requests.ConnectionError if falha == "conexao" else KeyboardInterrupt

        def interromper(_requisicao):
            raise tipo_erro()

        responses.add_callback(responses.GET, SEARCH_URL, callback=interromper)
    with pytest.raises(tipo_erro) as captura:
        falcao.listar_decisoes("dano moral", paginas=2)
    arquivos = list(raiz_temporaria.rglob("*.json"))
    assert len(arquivos) == 1
    assert arquivos[0].name == "acordaos_0001.json"
    assert str(arquivos[0].parent.parent) in captura.value.__notes__[0]
    recuperado = falcao.listar_decisoes_parse(arquivos[0].parent.parent)
    assert len(recuperado) == TAMANHO_PADRAO


@responses.activate
def test_listar_decisoes_limpa_temporarios_apos_sucesso(tmp_path, raiz_temporaria):
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0, download_path=str(tmp_path / "downloads"))
    _register("acordaos")
    assert not falcao.listar_decisoes("dano moral", paginas=1).empty
    assert not list(raiz_temporaria.iterdir())


@responses.activate
def test_listar_decisoes_preserva_paginas_se_parser_falha(raiz_temporaria, monkeypatch):
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _register("acordaos")

    def falhar(_diretorio):
        raise ValueError("Falha de parsing")

    monkeypatch.setattr(falcao, "listar_decisoes_parse", falhar)
    with pytest.raises(ValueError, match="Falha de parsing") as captura:
        falcao.listar_decisoes("dano moral", paginas=1)
    arquivo, = raiz_temporaria.rglob("*.json")
    assert json.loads(arquivo.read_text(encoding="utf-8"))["documentos"] == _sample("acordaos")["documentos"]
    assert str(arquivo.parent.parent) in captura.value.__notes__[0]


@responses.activate
@pytest.mark.parametrize("total,tipo_erro", [("inválido", ValueError), (10000, UserWarning)])
def test_primeira_resposta_preservada_se_planejamento_falha(raiz_temporaria, total, tipo_erro):
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0)
    _register("acordaos", total=total)
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with pytest.raises(tipo_erro) as captura:
            # Sem a divisão, o aviso do teto vem logo depois da página 1 (a divisão: ``test_falcao_divisao_contract``).
            falcao.listar_decisoes("dano moral", auto_chunk=False)
    arquivo, = raiz_temporaria.rglob("*.json")
    assert len(responses.calls) == 1
    assert str(arquivo.parent.parent) in captura.value.__notes__[0]
    esperado = _n_do_portal(total, TAMANHO_PADRAO, 1) or len(_sample("acordaos")["documentos"])
    assert len(falcao.listar_decisoes_parse(arquivo.parent.parent)) == esperado


@responses.activate
def test_pagina_alem_do_total_real_nao_entra_no_resultado(falcao):
    _register("acordaos", total=5, pagina=2)
    assert falcao.listar_decisoes("dano moral", paginas=[2]).empty


@responses.activate
def test_download_guarda_primeira_resposta_se_planejamento_falha(falcao, tmp_path):
    _register("acordaos", total=10000)
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with pytest.raises(UserWarning, match="só entrega os 200 primeiros"):
            falcao.listar_decisoes_download("dano moral", diretorio=str(tmp_path), auto_chunk=False)
    arquivo, = tmp_path.rglob("*.json")
    assert arquivo.name == "acordaos_0001.json"
    pagina_1 = _documentos_da_pagina(_sample("acordaos")["documentos"], 1, TAMANHO_PADRAO)
    assert json.loads(arquivo.read_text(encoding="utf-8"))["documentos"] == pagina_1


@responses.activate
def test_download_nao_guarda_pagina_alem_do_total_real(falcao, tmp_path):
    _register("acordaos", total=5, pagina=2)
    pasta = falcao.listar_decisoes_download("dano moral", paginas=[2], diretorio=tmp_path)
    assert not list(Path(pasta).iterdir())


@responses.activate
def test_listar_decisoes_falha_sem_paginas_nao_deixa_pasta_vazia(tmp_path, raiz_temporaria):
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0, download_path=str(tmp_path / "downloads"))
    responses.add(responses.GET, SEARCH_URL, status=429,
                  headers={"x-rate-limit-retry-after-seconds": "20880"})
    with pytest.raises(requests.HTTPError):
        falcao.listar_decisoes("dano moral", paginas=1)
    assert not list(raiz_temporaria.iterdir())


@responses.activate
def test_falha_ao_apagar_a_pasta_vazia_nao_troca_o_erro_da_coleta(tmp_path, monkeypatch):
    """O ``rmtree`` que falha no ``except`` não mascara o erro da coleta."""
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0, download_path=str(tmp_path / "downloads"))
    responses.add(responses.GET, SEARCH_URL, status=429,
                  headers={"x-rate-limit-retry-after-seconds": "20880"})
    rmtree = shutil.rmtree

    def rmtree_que_falha(caminho, *, ignore_errors=False, **kwargs):
        if not ignore_errors:
            raise PermissionError("pasta presa")
        rmtree(caminho, ignore_errors=True, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree_que_falha)
    with pytest.raises(requests.HTTPError):
        falcao.listar_decisoes("dano moral", paginas=1)


@relevancia_avisa
@responses.activate
def test_coleta_falhada_nao_entra_no_parse_do_download_path(tmp_path, raiz_temporaria):
    downloads = tmp_path / "downloads"
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0, download_path=str(downloads))
    _register("acordaos")
    falcao.listar_decisoes_download("dano moral", paginas=1)
    guardadas = len(falcao.listar_decisoes_parse(downloads))
    responses.reset()
    _register("acordaos", total=20, pagina=1)
    responses.add(responses.GET, SEARCH_URL, status=429,
                  headers={"x-rate-limit-retry-after-seconds": "20880"})
    with pytest.raises(requests.HTTPError):
        falcao.listar_decisoes("dano moral", paginas=2)
    # A página 1 da coleta falhada foi preservada, mas fora de download_path.
    assert list(raiz_temporaria.rglob("*.json"))
    assert len(falcao.listar_decisoes_parse(downloads)) == guardadas


@responses.activate
def test_listar_decisoes_todos_os_filtros_viram_querystring(falcao):
    _register(
        "acordaos",
        tribunais="TST,TRT3",
        nomeRelator="DULCE MARIA SOLER GOMES RIJO",
        orgaoJulgador="1ª Turma,2ª Turma",
        classeProcesso="ROT",
        faseProcessual="EX",
        prioridade="Acidente de Trabalho",
        temEmenta="S",
        pesquisaSomenteNasEmentas="false",
        ordenacao="mais_recente",
        dataInicio="2024-01-01",
        dataFim="2024-06-30",
        size=10,
        colecao="acordaos",
    )
    falcao.listar_decisoes(
        "dano moral",
        paginas=1,
        colecao="acordaos",
        tamanho_pagina=10,
        tribunais=["TST", "TRT3"],
        relator="DULCE MARIA SOLER GOMES RIJO",
        orgao_julgador=["1ª Turma", "2ª Turma"],
        classe=["ROT"],
        fase_processual="EX",
        prioridade=["Acidente de Trabalho"],
        tem_ementa=True,
        somente_ementa=False,
        ordenacao="mais_recente",
        data_juntada_inicio="01/01/2024",  # BR e ISO, ambas convertidas para ISO
        data_juntada_fim="2024-06-30",
    )
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize(
    ("filtros", "esperado"),
    [
        ({"tem_ementa": True}, {"temEmenta": "S"}),
        ({"tem_ementa": False}, {"temEmenta": "N"}),
        ({"somente_ementa": True}, {"temEmenta": "S", "pesquisaSomenteNasEmentas": "true"}),
    ],
    ids=["com-ementa", "sem-ementa", "so-nas-ementas"],
)
def test_filtros_de_ementa_vao_como_o_site_os_manda(falcao, filtros, esperado):
    """``temEmenta`` leva ``S``/``N``; com ``true``, e na busca só nas ementas sem ele, o backend dava 0."""
    _register("acordaos", **esperado)
    falcao.listar_decisoes("dano moral", paginas=1, **filtros)
    assert len(responses.calls) == 1


def test_somente_ementa_nao_combina_com_tem_ementa_false(falcao):
    with pytest.raises(ValidationError, match="somente_ementa=True"):
        falcao.listar_decisoes("dano moral", paginas=1, somente_ementa=True, tem_ementa=False)


@responses.activate
def test_listar_decisoes_pagina_varias_paginas(falcao, tmp_path):
    # 25 resultados em paginas de 10: tres paginas, a ultima parcial.
    for pagina in (1, 2, 3):
        _register("acordaos", total=25, pagina=pagina)
    pasta = Path(falcao.listar_decisoes_download("dano moral", paginas=None, diretorio=str(tmp_path)))
    assert _paginas_pedidas() == [1, 2, 3]
    assert sorted(p.name for p in pasta.iterdir()) == [
        "acordaos_0001.json", "acordaos_0002.json", "acordaos_0003.json",
    ]


@responses.activate
@pytest.mark.parametrize("metodo", ["listar_decisoes", "listar_decisoes_download"])
def test_coleta_integral_sem_ordenacao_vai_por_data(falcao, tmp_path, metodo):
    """A ordem de relevância varia entre chamadas; quem pede todas as páginas recebe ordem estável."""
    falcao.download_path = str(tmp_path)
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina, ordenacao="menos_recente")

    getattr(falcao, metodo)("dano moral")  # filterwarnings=error: aviso viraria falha

    assert _paginas_pedidas() == [1, 2]
    assert set(_ordenacoes_enviadas()) == {"menos_recente"}


@responses.activate
@pytest.mark.parametrize("coleta", [{}, {"retomada": "coleta"}])
def test_precedentes_sem_ordenacao_segue_a_relevancia_e_avisa(falcao, tmp_path, coleta):
    """``precedentes`` não tem data de juntada, e a ordem por data não foi medida nessa coleção."""
    falcao.download_path = str(tmp_path)
    coleta = {chave: tmp_path / valor for chave, valor in coleta.items()}
    for pagina in (1, 2):
        _register("precedentes", total=20, pagina=pagina)

    with pytest.warns(UserWarning, match=AVISO_DE_ORDEM):
        falcao.listar_decisoes_download("dano moral", colecao="precedentes", **coleta)

    assert _ordenacoes_enviadas() == [None, None]


@responses.activate
def test_paginas_explicitas_sem_ordenacao_seguem_a_relevancia_do_backend(falcao):
    _register("acordaos", total=20)

    falcao.listar_decisoes("dano moral", paginas=1)

    assert _ordenacoes_enviadas() == [None]


@responses.activate
@pytest.mark.parametrize("coleta", [
    {"paginas": [1, 2]},
    {"ordenacao": "mais_relevante"},
    {"paginas": [1, 2], "ordenacao": "mais_relevante"},
])
@pytest.mark.parametrize("metodo", ["listar_decisoes", "listar_decisoes_download"])
def test_mais_de_uma_pagina_por_relevancia_avisa_que_ela_varia(falcao, tmp_path, metodo, coleta):
    """Medido ao vivo: a mesma página veio em três versões em três minutos.

    As páginas de uma coleta saem de chamadas diferentes e podem repetir ou
    omitir documentos; o aviso não muda o que é requisitado.
    """
    falcao.download_path = str(tmp_path)
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina)

    with pytest.warns(UserWarning, match=f"{AVISO_DE_ORDEM}.*menos_recente") as avisos:
        getattr(falcao, metodo)("dano moral", **coleta)

    assert len(avisos) == 1
    assert _paginas_pedidas() == [1, 2]
    assert set(_ordenacoes_enviadas()) == {coleta.get("ordenacao")}


@responses.activate
def test_aviso_de_ordem_convertido_em_erro_preserva_so_as_paginas_pedidas(falcao, raiz_temporaria):
    """A página 1, requisitada para ler o total, sobra no resultado parcial; a 9, além dele, nem é requisitada."""
    _register("acordaos", total=20, pagina=1)
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        with pytest.raises(UserWarning, match=AVISO_DE_ORDEM):
            falcao.listar_decisoes("dano moral", paginas=[9, 2, 1])

    assert _paginas_pedidas() == [1]
    assert [a.name for a in raiz_temporaria.rglob("*.json")] == ["acordaos_0001.json"]


@responses.activate
@pytest.mark.parametrize(("coleta", "total", "paginas"), [
    ({"paginas": 1}, 20, [1]),
    ({"paginas": [2]}, 20, [2]),
    ({"paginas": [2, 2]}, 20, [2]),  # a mesma página duas vezes é uma página
    ({"paginas": [1, 2]}, 10, [1]),  # o total cabe numa página
    ({"paginas": [2, 9]}, 20, [2]),  # a 9 fica além do total e não é requisitada
])
def test_uma_pagina_por_relevancia_nao_avisa(falcao, coleta, total, paginas):
    _register("acordaos", total=total)

    falcao.listar_decisoes("dano moral", **coleta)  # filterwarnings=error: aviso viraria falha

    assert _paginas_pedidas() == paginas


@responses.activate
@pytest.mark.parametrize("ordenacao", ["menos_recente", "mais_recente"])
def test_mais_de_uma_pagina_na_ordem_por_data_nao_avisa(falcao, ordenacao):
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina, ordenacao=ordenacao)

    falcao.listar_decisoes("dano moral", ordenacao=ordenacao)  # filterwarnings=error: aviso viraria falha

    assert _paginas_pedidas() == [1, 2]


@relevancia_avisa
@responses.activate
def test_listar_decisoes_range_com_passo_respeita_o_passo(falcao):
    for pagina in (1, 3, 5):
        _register("acordaos", total=100, pagina=pagina)
    falcao.listar_decisoes("dano moral", paginas=range(1, 6, 2))
    assert _paginas_pedidas() == [1, 3, 5]


@relevancia_avisa
@responses.activate
@pytest.mark.parametrize("com_checkpoint", [False, True])
def test_pagina_repetida_uma_vez_e_fora_do_total_num_aviso_so(falcao, tmp_path, caplog, com_checkpoint):
    """Repetida sai uma vez; a além do total real (9) vai para o log uma vez, sem requisição."""
    fora, ultima = 9, 4
    for pagina in (2, 3):
        _register("acordaos", total=40, pagina=pagina)
    destino = {"retomada": tmp_path / "coleta"} if com_checkpoint else {"diretorio": str(tmp_path)}

    with caplog.at_level(logging.WARNING, logger="juscraper.falcao"):
        falcao.listar_decisoes_download("dano moral", paginas=[2, 3, 3, fora], **destino)

    assert _paginas_pedidas() == [2, 3]
    assert [r.getMessage() for r in caplog.records] == [f"Falcao: página {fora} fora do intervalo 1-{ultima}"]


@relevancia_avisa
@responses.activate
def test_pagina_alem_do_total_no_inicio_da_lista_nao_e_requisitada(falcao, caplog):
    """A menor página pedida sai primeiro, para ler o total: a 9, além dele, não gasta requisição."""
    for pagina in (2, 3):
        _register("acordaos", total=40, pagina=pagina)

    with caplog.at_level(logging.WARNING, logger="juscraper.falcao"):
        falcao.listar_decisoes("dano moral", paginas=[9, 3, 2])

    assert _paginas_pedidas() == [2, 3]
    assert "Falcao: página 9 fora do intervalo 1-4" in caplog.text


@relevancia_avisa
@responses.activate
def test_listar_decisoes_sem_pagina_1_nao_a_requisita(falcao):
    for pagina in (2, 3):
        _register("acordaos", total=100, pagina=pagina)
    df = falcao.listar_decisoes("dano moral", paginas=[2, 3])
    assert _paginas_pedidas() == [2, 3]
    assert len(df) == 2 * TAMANHO_PADRAO


@responses.activate
@pytest.mark.parametrize("tamanho_pagina,ultima", [(5, 40), (10, 20)])
def test_pagina_alem_do_200o_documento_levanta_antes_de_requisitar(falcao, tmp_path, tamanho_pagina, ultima):
    """Como no TJBA, TJMT, TJPB e TJRO: a página além do que o backend entrega é erro, e nada é requisitado nem gravado.

    É a página que o backend recusa com o 403 de ``erro_403_alem_de_200_documentos.json``.
    """
    with pytest.raises(ValueError, match=f"Falcao: o portal só entrega as {ultima} primeiras páginas.*{ultima + 1}"):
        falcao.listar_decisoes_download(
            "dano moral", paginas=[ultima + 1, ultima, 1], tamanho_pagina=tamanho_pagina, diretorio=str(tmp_path),
        )
    assert not responses.calls
    assert not list(tmp_path.iterdir())


@responses.activate
@pytest.mark.parametrize("paginas", [[21, 22], range(21, 10**9)])
def test_selecao_inteira_fora_do_teto_levanta(falcao, tmp_path, paginas):
    with pytest.raises(ValueError, match="Falcao: o portal só entrega as 20 primeiras páginas"):
        falcao.listar_decisoes("dano moral", paginas=paginas, retomada=tmp_path / "coleta")
    assert not responses.calls
    assert not (tmp_path / "coleta").exists()


@relevancia_avisa
@responses.activate
@pytest.mark.parametrize("paginas", [[1.0, 2.0], ["1", "2"]])
def test_listar_decisoes_paginas_coagidas_pelo_schema(falcao, paginas):
    for pagina in (1, 2):
        _register("acordaos", total=100, pagina=pagina)
    df = falcao.listar_decisoes("dano moral", paginas=paginas)
    assert _paginas_pedidas() == [1, 2]
    assert len(df) == 2 * TAMANHO_PADRAO


_AVISO_DE_ALCANCE = (
    "Falcao: a busca tem 528 resultados, e o backend só entrega os 200 primeiros ao usuário não autenticado; "
    "a coleta para na página 20, e os demais não foram baixados. "
)


@responses.activate
@pytest.mark.parametrize(("colecao", "filtros", "saida"), [
    ("acordaos", {"auto_chunk": False},
     "Com auto_chunk=True (o default), a busca é dividida por data de juntada e baixada inteira."),
    # ``precedentes`` não se divide por data; com a ordem explícita, sem o aviso da relevância.
    ("precedentes", {"ordenacao": "menos_recente"},
     "A coleção precedentes não tem data de juntada: restrinja a busca por outro filtro para alcançá-los."),
])
def test_coleta_integral_sem_divisao_para_no_200o_documento_e_avisa(falcao, colecao, filtros, saida):
    """Antes, a coleta pedia a página 21, que o backend recusa com o 403, e levantava ``BuscaRecusadaError``."""
    _register(colecao, total=528)
    with pytest.warns(UserWarning, match="só entrega os 200 primeiros") as avisos:
        df = falcao.listar_decisoes("dano moral", colecao=colecao, **filtros)
    assert [str(a.message) for a in avisos] == [_AVISO_DE_ALCANCE + saida]
    assert _paginas_pedidas() == list(range(1, 21))
    assert len(df) == 200
    assert not any("dataInicio" in url for url in urls_enviadas())


@responses.activate
def test_contagem_no_teto_sem_divisao_diz_pelo_menos(falcao):
    _register("acordaos", total=10000)
    with pytest.warns(UserWarning, match=r"^Falcao: a busca tem pelo menos 10000 resultados, e o backend só entrega"):
        falcao.listar_decisoes("dano moral", auto_chunk=False)
    assert _paginas_pedidas() == list(range(1, 21))


@responses.activate
def test_listar_decisoes_nao_avisa_com_paginas_explicitas(falcao):
    _register("acordaos", total=10000, pagina=1)
    falcao.listar_decisoes("dano moral", paginas=1)  # filterwarnings=error: warning viraria falha


@relevancia_avisa
@responses.activate
def test_downloads_no_mesmo_diretorio_nao_se_misturam(falcao, tmp_path):
    # Mesma colecao, segunda busca menor que a primeira: com pasta fixa, a
    # pagina 1 da segunda sobrescrevia so o _0001.json e o parse devolvia
    # tambem a pagina 2 da primeira.
    por_pagina = TAMANHO_PADRAO
    for pagina in (1, 2):
        _register("acordaos", total=100, pagina=pagina, texto="dano moral")
    _register("acordaos", total=100, pagina=1, texto="assedio")
    pasta_a = falcao.listar_decisoes_download("dano moral", paginas=2, diretorio=str(tmp_path))
    pasta_b = falcao.listar_decisoes_download("assedio", paginas=1, diretorio=str(tmp_path))
    assert pasta_a != pasta_b
    assert Path(pasta_a).parent == Path(pasta_b).parent == tmp_path
    assert len(falcao.listar_decisoes_parse(pasta_a)) == 2 * por_pagina
    assert len(falcao.listar_decisoes_parse(pasta_b)) == por_pagina
    # A pasta-mae junta as duas buscas (leitura recursiva).
    assert len(falcao.listar_decisoes_parse(tmp_path)) == 3 * por_pagina


@responses.activate
def test_listar_decisoes_download_sem_diretorio_usa_download_path(tmp_path):
    scraper = jus.scraper("falcao", verbose=0, sleep_time=0, download_path=str(tmp_path))
    _register("acordaos")
    pasta = scraper.listar_decisoes_download("dano moral", paginas=1)
    assert Path(pasta).parent == tmp_path


@responses.activate
def test_download_cria_diretorio_e_pais_ausentes(falcao, tmp_path):
    destino = tmp_path / "nova" / "coleta"
    _register("acordaos")
    pasta = Path(falcao.listar_decisoes_download("dano moral", paginas=1, diretorio=str(destino)))
    assert pasta.parent == destino
    assert (pasta / "acordaos_0001.json").is_file()
    assert len(falcao.listar_decisoes_parse(pasta)) == len(_sample("acordaos")["documentos"])


def test_listar_decisoes_rejeita_diretorio(falcao):
    with pytest.raises(TypeError, match=r"'diretorio'.*listar_decisoes_download"):
        falcao.listar_decisoes("dano moral", paginas=1, diretorio="out")


def test_listar_decisoes_rejeita_diretorio_com_texto_canonico(falcao):
    """Mensagem completa: prefixo canônico de kwarg desconhecido mais a dica."""
    with pytest.raises(TypeError) as excinfo:
        falcao.listar_decisoes("dano moral", paginas=1, diretorio="out")
    assert str(excinfo.value) == (
        "FalcaoScraper.listar_decisoes() got unexpected keyword argument(s): 'diretorio'. "
        "Para gravar o JSON bruto num diretorio, use listar_decisoes_download()."
    )


@responses.activate
@pytest.mark.parametrize("metodo", ["listar_decisoes", "listar_decisoes_download"])
def test_aliases_removidos_levantam_typeerror(falcao, tmp_path, metodo):
    """Os aliases de ``pesquisa`` e das datas saíram na 0.7.0: os nomes antigos levantam ``TypeError``."""
    extra: dict[str, Any] = {"diretorio": str(tmp_path)} if metodo == "listar_decisoes_download" else {}
    assert_unknown_kwarg_raises(
        getattr(falcao, metodo),
        ALIASES_REMOVIDOS,
        "dano moral",
        valor="2024-01-01",
        paginas=1,
        rotulo=f"FalcaoScraper.{metodo}()",
        **extra,
    )
    assert not responses.calls


@responses.activate
@pytest.mark.parametrize("alias", ["query", "termo"])
def test_alias_de_pesquisa_sem_pesquisa_nao_vira_o_termo(falcao, alias):
    """Sem ``pesquisa``, ``query``/``termo`` não viram o termo: o schema recusa os dois erros juntos."""
    with pytest.raises(ValidationError) as excinfo:
        falcao.listar_decisoes(paginas=1, **{alias: "dano moral"})
    erros = {(e["loc"][0], e["type"]) for e in excinfo.value.errors()}
    assert erros == {("pesquisa", "string_type"), (alias, "extra_forbidden")}
    assert not responses.calls


def test_kwarg_desconhecido_vira_typeerror(falcao):
    # Nao precisa de mock: raise_on_extra_kwargs dispara antes de qualquer request.
    assert_unknown_kwarg_raises(falcao.listar_decisoes, "parametro_bobo", "dano moral", paginas=1)


def test_kwarg_desconhecido_no_download_cita_o_metodo_certo(falcao, tmp_path):
    with pytest.raises(TypeError, match=r"listar_decisoes_download\(\)"):
        falcao.listar_decisoes_download("dano moral", paginas=1, diretorio=str(tmp_path), parametro_bobo=1)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"colecao": "inexistente"},
        {"tamanho_pagina": 20},
        {"ordenacao": "aleatorio"},
    ],
)
def test_filtro_invalido_vira_validationerror(falcao, kwargs):
    with pytest.raises(ValidationError):
        falcao.listar_decisoes("dano moral", paginas=1, **kwargs)


@pytest.mark.parametrize("tamanho", [0, -5, 20])
def test_tamanho_pagina_fora_dos_aceitos_lista_os_aceitos(falcao, tamanho):
    # ``0`` caía no "≥ 1" genérico de ``TamanhoPagina``, sem dizer que só 5 e 10 valem.
    with pytest.raises(ValidationError, match=r"so aceita \(5, 10\)"):
        falcao.listar_decisoes("dano moral", paginas=1, tamanho_pagina=tamanho)


@responses.activate  # sem endpoint registrado: qualquer request falharia com ConnectionError
@pytest.mark.parametrize("campo", ["data_juntada_inicio", "data_juntada_fim"])
@pytest.mark.parametrize("valor", ["abc", "", "31/02/2024"])
def test_data_invalida_isolada_vira_valueerror(falcao, campo, valor):
    with pytest.raises(ValueError, match=campo):
        falcao.listar_decisoes("dano moral", paginas=1, **{campo: valor})
    assert not responses.calls


def test_intervalo_invertido_vira_valueerror(falcao):
    with pytest.raises(ValueError, match="posterior"):
        falcao.listar_decisoes("dano moral", paginas=1, data_juntada_inicio="2024-02-01", data_juntada_fim="2024-01-01")


@responses.activate
def test_data_isolada_valida_vai_para_o_backend(falcao):
    _register("acordaos", dataInicio="2024-01-31")
    falcao.listar_decisoes("dano moral", paginas=1, data_juntada_inicio="31/01/2024")
    assert len(responses.calls) == 1
    assert "dataFim" not in params_enviados(responses.calls[0].request)


@responses.activate
def test_data_fim_isolada_vai_com_piso_de_inicio(falcao):
    _register("acordaos", dataInicio="1900-01-01", dataFim="2020-12-31")
    df = falcao.listar_decisoes("dano moral", paginas=1, data_juntada_fim="31/12/2020")
    assert len(responses.calls) == 1
    assert len(df) > 0


@responses.activate
@pytest.mark.parametrize("fim", ["1899-12-31", "31/12/1850"])
def test_data_fim_isolada_anterior_ao_piso_falha_antes_de_requisitar(falcao, fim):
    """Sem início, a busca enviaria ``dataInicio=1900-01-01`` depois do fim."""
    with pytest.raises(ValidationError, match=r"data_juntada_fim.*anterior a 1900-01-01"):
        falcao.listar_decisoes("dano moral", paginas=1, data_juntada_fim=fim)
    assert len(responses.calls) == 0


@responses.activate
def test_data_fim_isolada_igual_ao_piso_e_aceita(falcao):
    _register("acordaos", dataInicio="1900-01-01", dataFim="1900-01-01")
    falcao.listar_decisoes("dano moral", paginas=1, data_juntada_fim="1900-01-01")


@responses.activate
def test_waf_cloudfront_nao_e_retentado(falcao):
    responses.add(
        responses.GET, SEARCH_URL, status=403, content_type="text/html",
        body="<HTML><TITLE>ERROR: The request could not be satisfied</TITLE></HTML>",
        headers={"Server": "CloudFront"},
    )
    with pytest.raises(BotChallengeBlockedError):
        falcao.listar_decisoes("dano moral", paginas=1)
    assert len(responses.calls) == 1


@responses.activate
def test_429_de_horas_nao_e_retentado(falcao):
    responses.add(
        responses.GET, SEARCH_URL, status=429, json={"userMessage": "Too Many Requests"},
        headers={"x-rate-limit-retry-after-seconds": "20880"},
    )
    with pytest.raises(requests.HTTPError, match=r"requisições \(HTTP 429\)\. Liberação em 5h48min"):
        falcao.listar_decisoes("dano moral", paginas=1)
    assert len(responses.calls) == 1


@responses.activate
@pytest.mark.parametrize("espera", [0, 30, 60])
def test_429_curto_respeita_espera_do_falcao(falcao, mocker, espera):
    dormir = mocker.patch("juscraper.core.http.time.sleep")
    responses.add(
        responses.GET, SEARCH_URL, status=429, json={"userMessage": "Too Many Requests"},
        headers={"x-rate-limit-retry-after-seconds": str(espera)},
    )
    _register("acordaos")
    df = falcao.listar_decisoes("dano moral", paginas=1)
    dormir.assert_called_once_with(float(espera))
    assert len(responses.calls) == 2
    assert len(df) == len(_sample("acordaos")["documentos"])


# --- Conferência de cada resposta (docs/_dev/contagem-e-conferencia.md) ---

# Corpo JSON do próprio backend, o mesmo do 403 de ``sessionId`` ausente (ver ``verificar_resposta``).
_ENVELOPE_DE_ERRO = {"userMessage": "Tentativa inválida de acesso ao sistema"}


@responses.activate
def test_envelope_sem_documentos_levanta(falcao, raiz_temporaria):
    """O 200 sem a lista ``documentos`` não vira busca vazia nem página gravada."""
    responses.add(responses.GET, SEARCH_URL, json=_ENVELOPE_DE_ERRO, status=200)

    with pytest.raises(PaginaInesperadaError, match="não é uma página da busca") as captura:
        falcao.listar_decisoes("dano moral")

    assert captura.value.pagina == 1
    assert not list(raiz_temporaria.rglob("*.json"))


@responses.activate
def test_contagem_ausente_levanta_e_preserva_a_resposta(raiz_temporaria):
    """Sem ``quantidadeTotal``, o total não é estimado; a resposta recebida continua preservada."""
    body = _sample("acordaos")
    del body["quantidadeTotal"]
    responses.add(responses.GET, SEARCH_URL, json=body, status=200)

    with pytest.raises(PaginaInesperadaError, match="não traz a contagem") as captura:
        jus.scraper("falcao", verbose=0, sleep_time=0).listar_decisoes("dano moral")

    arquivo, = raiz_temporaria.rglob("*.json")
    assert str(arquivo.parent.parent) in captura.value.__notes__[0]


@responses.activate
def test_pagina_1_sem_documentos_com_total_levanta(falcao, raiz_temporaria):
    """A página 1 vazia (sample real) numa busca com resultados não é busca vazia."""
    _register("acordaos", "vazio", total=25, pagina=1)

    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos"):
        falcao.listar_decisoes("dano moral", paginas=[1])

    assert not list(raiz_temporaria.rglob("*.json"))


@relevancia_avisa
@responses.activate
def test_pagina_vazia_dentro_do_total_levanta(falcao, tmp_path):
    """25 resultados em páginas de 10: a página 2 vazia (sample real) é falha, e não é gravada."""
    _register("acordaos", total=25, pagina=1)
    _register("acordaos", "vazio", total=25, pagina=2)

    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos") as captura:
        falcao.listar_decisoes_download("dano moral", paginas=[1, 2, 3], diretorio=str(tmp_path))

    assert captura.value.pagina == 2
    assert sorted(p.name for p in tmp_path.rglob("*.json")) == ["acordaos_0001.json"]


@relevancia_avisa
@responses.activate
def test_pagina_que_repete_outra_levanta(falcao, tmp_path):
    """O backend que ignora ``page`` e devolve a página 1 de novo não duplica documentos."""
    body = _sample("acordaos")
    body["quantidadeTotal"] = 25
    body["documentos"] = _documentos_da_pagina(body["documentos"], 1, TAMANHO_PADRAO)
    for pagina in (1, 2):
        responses.add(responses.GET, SEARCH_URL, json=body, status=200,
                      match=[query_param_subset_matcher({"page": str(pagina - 1)})])

    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        falcao.listar_decisoes_download("dano moral", paginas=[1, 2], diretorio=str(tmp_path))

    assert sorted(p.name for p in tmp_path.rglob("*.json")) == ["acordaos_0001.json"]


@responses.activate
def test_corpo_que_nao_e_json_sem_expect_json_levanta_com_pagina_e_url():
    """Com a retentativa de ``expect_json`` desligada, o 200 em HTML não sobe como ``JSONDecodeError`` cru."""
    responses.add(
        responses.GET, SEARCH_URL, status=200, content_type="text/html",
        body="<HTML><TITLE>ERROR: The request could not be satisfied</TITLE></HTML>",
        headers={"Server": "CloudFront"},
    )
    falcao = jus.scraper("falcao", verbose=0, sleep_time=0, politica={"listagem": {"expect_json": False}})

    with pytest.raises(PaginaInesperadaError, match="não é JSON") as erro:
        falcao.listar_decisoes("dano moral", paginas=1)

    assert erro.value.pagina == 1
    assert erro.value.url is not None
    assert erro.value.url.startswith(SEARCH_URL)


@responses.activate
def test_lista_de_relatores_e_tribunal_unico(falcao):
    _register(nomeRelator="A,B", tribunais="TST")
    falcao.listar_decisoes("dano moral", paginas=1, relator=["A", "B"], tribunais="TST")
