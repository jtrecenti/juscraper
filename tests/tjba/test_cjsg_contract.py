"""Offline contract tests for TJBA cjsg."""
import json
from typing import Any

import pandas as pd
import pytest
import responses
from responses.matchers import json_params_matcher

import juscraper as jus
from juscraper.courts.tjba.download import COLUNAS_DA_DECISAO, _chave_da_decisao
from juscraper.courts.tjba.exceptions import DecisoesNaoServidasWarning, DecisoesRepetidasWarning
from tests._helpers import load_sample
from tests.tjba._cjsg_contract import BASE, TAMANHO_DOS_SAMPLES, _payload


@pytest.mark.parametrize(
    "pagina", [{}, {"data": None}, {"data": {"filter": None}}, {"data": {"filter": {"decisoes": None}}}],
)
def test_parse_de_resposta_graphql_sem_decisoes(pagina):
    tabela = jus.scraper("tjba").cjsg_parse([pagina])
    assert isinstance(tabela, pd.DataFrame)
    assert tabela.empty


@responses.activate
def test_cjsg_avisa_da_decisao_repetida_entre_paginas(mocker):
    """A decisão que o portal devolve em duas páginas fica na tabela, com o aviso de que outra pode ter ficado de fora.

    Em 16/12/2026, o portal ordenou as decisões da mesma data de publicação de um jeito diferente a cada pedido, e a
    mesma decisão veio no fim de uma página e no começo da seguinte (ver ``docs/condutas-dos-sistemas.md``).
    """
    mocker.patch("time.sleep")
    primeira = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    segunda = json.loads(load_sample("tjba", "cjsg/results_normal_page_02.json"))
    segunda["data"]["filter"]["decisoes"][0] = primeira["data"]["filter"]["decisoes"][-1]
    for numero, pagina in enumerate((primeira, segunda)):
        responses.add(
            responses.POST, BASE, json=pagina,
            match=[json_params_matcher(_payload("dano moral", numero, tamanho_pagina=TAMANHO_DOS_SAMPLES))],
        )

    texto = "TJBA: 1 decisão veio repetida no resultado. 1 em outra página.* ter tomado o lugar de outra"
    with pytest.warns(DecisoesRepetidasWarning, match=texto) as avisos:
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES, paginas=range(1, 3))

    assert [aviso.category for aviso in avisos].count(DecisoesRepetidasWarning) == 1
    assert len(df) == 20
    assert df.duplicated(COLUNAS_DA_DECISAO).sum() == 1


def _portal_que_repete_na_primeira_passada(mocker, *, servir_a_decisao_que_falta: bool) -> list[int]:
    """Registra as 2 páginas reais; na 1ª passada, a página 2 repete a última decisão da 1 e perde a primeira dela."""
    mocker.patch("time.sleep")
    primeira = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    segunda = json.loads(load_sample("tjba", "cjsg/results_normal_page_02.json"))
    for pagina in (primeira, segunda):
        pagina["data"]["filter"].update(itemCount=20, pageCount=2)
    repetida = json.loads(json.dumps(segunda))
    repetida["data"]["filter"]["decisoes"][0] = primeira["data"]["filter"]["decisoes"][-1]
    pedidos: list[int] = []

    def responder(request):
        numero = json.loads(request.body)["variables"]["pageNumber"]
        pedidos.append(numero)
        if numero == 1 and (len(pedidos) == 2 or not servir_a_decisao_que_falta):
            return (200, {"Content-Type": "application/json"}, json.dumps(repetida))
        return (200, {"Content-Type": "application/json"}, json.dumps((primeira, segunda)[numero]))

    responses.add_callback(responses.POST, BASE, callback=responder, content_type="application/json")
    return pedidos


@responses.activate
def test_cjsg_completo_repassa_as_paginas_ate_somar_o_total(mocker):
    """A decisão que a ordem do portal trocou de página volta na segunda passada, e a tabela sai sem repetida."""
    pedidos = _portal_que_repete_na_primeira_passada(mocker, servir_a_decisao_que_falta=True)

    df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert pedidos == [0, 1, 0, 1]
    assert len(df) == 20
    assert not df.duplicated(COLUNAS_DA_DECISAO).any()


@responses.activate
def test_cjsg_completo_avisa_da_decisao_que_o_portal_nao_serve(mocker):
    """O portal que informa 20 e serve 19 ganha duas passadas sem decisão nova e um aviso do que ficou de fora."""
    pedidos = _portal_que_repete_na_primeira_passada(mocker, servir_a_decisao_que_falta=False)

    with pytest.warns(DecisoesNaoServidasWarning, match="3 passada.s. pelas páginas trouxeram 19 distintos"):
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert pedidos == [0, 1] * 3
    assert len(df) == 19
    assert not df.duplicated(COLUNAS_DA_DECISAO).any()


def _servir(mocker, pagina: dict[str, Any]) -> list[int]:
    """Registra o portal que responde a todo pedido com ``pagina``; devolve as páginas pedidas."""
    mocker.patch("time.sleep")
    pedidos: list[int] = []

    def responder(request):
        pedidos.append(json.loads(request.body)["variables"]["pageNumber"])
        return (200, {"Content-Type": "application/json"}, json.dumps(pagina))

    responses.add_callback(responses.POST, BASE, callback=responder, content_type="application/json")
    return pedidos


def _pagina_com_copias(mocker) -> list[int]:
    """Uma página só, como a do SAJ de 14/03/2018 (514 resultados, 257 decisões): 10 resultados, 5 em dobro."""
    pagina = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    decisoes = pagina["data"]["filter"]["decisoes"][:5]
    pagina["data"]["filter"].update(itemCount=10, pageCount=1, decisoes=[*decisoes, *decisoes])
    return _servir(mocker, pagina)


@responses.activate
def test_cjsg_completo_com_copias_na_mesma_pagina_nao_repassa_nem_avisa(mocker, recwarn):
    pedidos = _pagina_com_copias(mocker)

    df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert pedidos == [0]
    assert len(df) == 5
    assert not df.duplicated(COLUNAS_DA_DECISAO).any()
    assert not [a for a in recwarn if issubclass(a.category, (DecisoesNaoServidasWarning, DecisoesRepetidasWarning))]


@responses.activate
def test_cjsg_com_paginas_mantem_as_copias_e_nao_diz_que_falta_decisao(mocker):
    _pagina_com_copias(mocker)

    with pytest.warns(DecisoesRepetidasWarning, match="5 na mesma página que a outra") as avisos:
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES, paginas=1)

    assert len(df) == 10
    assert "outra página" not in str(avisos[0].message)


@responses.activate
def test_cjsg_da_pasta_nao_afirma_em_que_pagina_a_repetida_veio(mocker, tmp_path):
    """A tabela da pasta não guarda a página de cada linha: o aviso diz as duas causas."""
    _pagina_com_copias(mocker)

    with pytest.warns(DecisoesRepetidasWarning, match="5 em página que a pasta não informa"):
        jus.scraper("tjba").cjsg(
            "dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES, paginas=1, retomada=tmp_path / "coleta"
        )


def _pagina_com_duas_decisoes_sem_hash() -> dict[str, Any]:
    """A página 1 real, com 10 decisões e o total 10, em que as duas primeiras viram decisões distintas sem ``hash``.

    As duas são do mesmo processo, dia e órgão julgador e só diferem no texto: o caso de 3 das 11.361 linhas de
    "dano moral" de 01/01 a 20/02/2024 (medido em 16/11/2026).
    """
    pagina: dict[str, Any] = json.loads(load_sample("tjba", "cjsg/results_normal_page_01.json"))
    pagina["data"]["filter"].update(itemCount=10, pageCount=1)
    primeira, segunda = pagina["data"]["filter"]["decisoes"][:2]
    segunda.update({k: primeira[k] for k in ("numeroProcesso", "dataPublicacao", "orgaoJulgador")})
    for decisao, texto in ((primeira, "primeira"), (segunda, "segunda")):
        decisao.update(hash=None, ementa=f"Ementa {texto}", conteudo=f"<p>Voto {texto}</p>")
    return pagina


@pytest.mark.parametrize("codigo", [None, "abc"])
@pytest.mark.parametrize("campo", ["ementa", "conteudo"])
def test_chave_da_decisao_distingue_o_texto_com_e_sem_hash(codigo, campo):
    """O texto entra na chave pela impressão dele: a pasta de ``retomada`` não o guarda duas vezes."""
    decisao = {**_pagina_com_duas_decisoes_sem_hash()["data"]["filter"]["decisoes"][0], "hash": codigo}
    chave = _chave_da_decisao(decisao)

    assert _chave_da_decisao({**decisao, campo: "Outro texto"}) != chave
    assert _chave_da_decisao(dict(decisao)) == chave
    assert decisao[campo] not in chave


def _pagina_com_dois_textos_do_mesmo_hash() -> dict[str, Any]:
    """O caso do SAJ em 15/03/2016: dois textos em dobro, com ``hash``, processo, dia e órgão iguais."""
    pagina = _pagina_com_duas_decisoes_sem_hash()
    filtro = pagina["data"]["filter"]
    primeira, segunda = ({**d, "hash": "abc", "source": "SAJ"} for d in filtro["decisoes"][:2])
    filtro.update(decisoes=[primeira, segunda, dict(primeira), dict(segunda)], itemCount=4)
    return pagina


@responses.activate
def test_cjsg_completo_traz_os_dois_textos_do_mesmo_hash(mocker, recwarn):
    pedidos = _servir(mocker, _pagina_com_dois_textos_do_mesmo_hash())

    df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert pedidos == [0]
    assert df["ementa"].tolist() == ["Ementa primeira", "Ementa segunda"]
    assert not [a for a in recwarn if issubclass(a.category, (DecisoesNaoServidasWarning, DecisoesRepetidasWarning))]


@responses.activate
def test_cjsg_com_paginas_conta_so_as_copias_dos_dois_textos_do_mesmo_hash(mocker):
    _servir(mocker, _pagina_com_dois_textos_do_mesmo_hash())

    with pytest.warns(DecisoesRepetidasWarning, match="2 na mesma página que a outra"):
        df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES, paginas=1)

    assert len(df) == 4
    assert len(df.drop_duplicates(COLUNAS_DA_DECISAO)) == 2


@responses.activate
def test_cjsg_completo_nao_descarta_a_decisao_sem_hash_do_mesmo_processo_dia_e_orgao(mocker, recwarn):
    """Duas decisões sem ``hash`` que só diferem no texto contam como duas: sem repasse inútil nem aviso falso."""
    pedidos = _servir(mocker, _pagina_com_duas_decisoes_sem_hash())

    df = jus.scraper("tjba").cjsg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert pedidos == [0]  # as 10 chaves distintas somam o total, sem passada extra
    assert len(df) == 10
    assert df["ementa"].iloc[:2].tolist() == ["Ementa primeira", "Ementa segunda"]
    assert not [aviso for aviso in recwarn if issubclass(aviso.category, DecisoesNaoServidasWarning)]
