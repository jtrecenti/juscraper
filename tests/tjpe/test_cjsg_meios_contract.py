"""Contrato da busca do TJPE sem ``meio_tramitacao``: a dos físicos e depois a dos eletrônicos.

A opção "Ambos" do portal nem sempre junta os dois meios (em 01/12/2026,
"dano moral" trazia só os físicos, também no navegador). Sem
``meio_tramitacao``, o raspador faz o fluxo inteiro da busca com
``"FISICO"`` e depois com ``"ELETRONICO"``: o backend JSF guarda uma busca
por sessão, e a paginação AJAX de uma não pode vir depois do POST da outra.
O ``OrderedRegistry`` fixa essa ordem, e o matcher de cada POST confere o
meio pedido.

As amostras dos físicos são as do cenário ``simples`` e ``monocraticas``; as
dos eletrônicos, ``eletronico_*`` e ``data_julgamento_resultado.html``,
gravadas por ``tests/fixtures/capture/tjpe.py`` com
``meio_tramitacao="ELETRONICO"``.
"""
from __future__ import annotations

import warnings

import pandas as pd
import pytest
import requests
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, causa_original
from juscraper.courts.tjpe.download import _levantar_parcial_dos_meios
from juscraper.utils.pagination import levantar_coleta_parcial
from tests._helpers import com_nota, load_sample, relogio_do_intervalo, urlencoded_body_subset_matcher
from tests.tjpe.test_cjsg_contract import (
    BOTAO_ACORDAOS,
    BOTAO_MONOCRATICAS,
    CONSULTA_URL,
    RESULTADO_URL,
    _add_get_consulta,
    _add_post_ajax,
    _add_post_escolha,
)
from tests.tjpe.test_cjsg_filters_contract import FORM, _add_post_consulta


def _add_busca(meio: str, resultado: str, *paginas_ajax: str, botao: str = BOTAO_ACORDAOS) -> None:
    """GET da consulta, busca do ``meio`` com a lista ``resultado`` (pela escolha do ``botao``) e uma AJAX por amostra.

    ``no_results.html`` responde à própria busca, sem escolha.
    """
    _add_get_consulta()
    do_meio = urlencoded_body_subset_matcher({f"{FORM}:selectMeioTramitacao": meio})
    if resultado == "no_results.html":
        _add_post_consulta(f"cjsg/{resultado}", match=[do_meio])
    else:
        _add_post_consulta("cjsg/escolha_janela.html", match=[do_meio])
        _add_post_escolha(f"cjsg/{resultado}", match=[urlencoded_body_subset_matcher({botao: botao})])
    for amostra in paginas_ajax:
        _add_post_ajax(f"cjsg/{amostra}")


@responses.activate(registry=OrderedRegistry)
def test_sem_meio_busca_os_fisicos_e_depois_os_eletronicos(mocker):
    """Duas buscas inteiras, uma depois da outra, com ``paginas`` valendo para cada meio."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
    _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3))

    assert len(responses.calls) == 8
    assert list(df["meio_tramitacao"]) == ["FISICO"] * 10 + ["ELETRONICO"] * 10
    assert df["processo"].nunique() == 20


@responses.activate(registry=OrderedRegistry)
def test_busca_dos_eletronicos_sai_a_sleep_time_do_fim_da_dos_fisicos(mocker):
    """Oito pedidos, sete pausas: o GET que abre a busca dos eletrônicos também espera ``sleep_time``.

    Cada meio faz quatro pedidos (GET, busca, escolha e página 2), com três
    pausas entre eles. A sétima é a do intervalo entre os meios, antes do GET
    que abre a sessão dos eletrônicos.
    """
    pausas = relogio_do_intervalo(mocker)
    _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
    _add_busca("ELETRONICO", "eletronico_resultado.html", "eletronico_pagina_02.xml")

    brutos = jus.scraper("tjpe", sleep_time=0.25).cjsg_download("dano moral", paginas=range(1, 3))

    assert len(brutos) == 4
    assert len(responses.calls) == 8
    assert pausas == [0.25] * 7


@pytest.mark.parametrize("meio", ["", "  "])
@responses.activate(registry=OrderedRegistry)
def test_meio_em_branco_tambem_busca_os_dois_meios(mocker, meio):
    """O meio em branco (o "Ambos" do formulário, que perde processos) faz as duas buscas, como ``None``."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html")
    _add_busca("ELETRONICO", "eletronico_resultado.html")

    df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, meio_tramitacao=meio)

    assert list(df["meio_tramitacao"]) == ["FISICO"] * 5 + ["ELETRONICO"] * 5


@responses.activate(registry=OrderedRegistry)
def test_cjsg_download_sem_meio_devolve_as_paginas_dos_dois_meios_em_ordem(mocker):
    """``paginas=1`` traz a página 1 dos físicos e a dos eletrônicos."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html")
    _add_busca("ELETRONICO", "eletronico_resultado.html")

    brutos = jus.scraper("tjpe").cjsg_download("dano moral", paginas=1)

    assert brutos == [
        load_sample("tjpe", "cjsg/simples_resultado.html"),
        load_sample("tjpe", "cjsg/eletronico_resultado.html"),
    ]


@pytest.mark.parametrize(
    ("tipo_decisao", "fisico", "eletronico", "meio_com_documentos"),
    [
        pytest.param(
            "monocraticas", "monocraticas_resultado.html", "no_results.html", "FISICO", id="monocraticas_eletronicas"
        ),
        pytest.param("acordaos", "no_results.html", "eletronico_resultado.html", "ELETRONICO", id="sem_fisicos"),
    ],
)
@responses.activate(registry=OrderedRegistry)
def test_um_meio_vazio_nao_avisa(mocker, tipo_decisao, fisico, eletronico, meio_com_documentos):
    """Um meio sem documentos é esperado (as monocráticas eletrônicas, os físicos julgados em 2025): sem aviso."""
    mocker.patch("time.sleep")
    botao = BOTAO_MONOCRATICAS if tipo_decisao == "monocraticas" else BOTAO_ACORDAOS
    _add_busca("FISICO", fisico, botao=botao)
    _add_busca("ELETRONICO", eletronico, botao=botao)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjpe").cjsg("dano moral", paginas=1, tipo_decisao=tipo_decisao)

    assert len(df) == 5
    assert set(df["meio_tramitacao"]) == {meio_com_documentos}


@responses.activate(registry=OrderedRegistry)
def test_os_dois_meios_vazios_avisam_uma_vez(mocker):
    """O aviso de "Nenhum documento encontrado" sai uma vez só, depois das duas buscas."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "no_results.html")
    _add_busca("ELETRONICO", "no_results.html")

    with pytest.warns(UserWarning, match="Nenhum documento encontrado") as avisos:
        df = jus.scraper("tjpe").cjsg("juscraperprobeztzeroxyz", paginas=1)

    assert df.empty
    vazios = [aviso for aviso in avisos if "Nenhum documento encontrado" in str(aviso.message)]
    assert len(vazios) == 1
    assert "nos dois meios de tramitação" in str(vazios[0].message)


@responses.activate(registry=OrderedRegistry)
def test_paginas_alem_do_total_nos_dois_meios_nao_avisam_busca_vazia(mocker):
    """Os dois meios sem a página pedida (198 e 6 páginas) não são "Nenhum documento encontrado": sem esse aviso."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html")
    _add_busca("ELETRONICO", "data_julgamento_resultado.html")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        brutos = jus.scraper("tjpe").cjsg_download("dano moral", paginas=[199])

    assert brutos == []


@responses.activate(registry=OrderedRegistry)
def test_falha_da_busca_eletronica_guarda_os_fisicos(mocker):
    """A busca dos eletrônicos que falha depois da dos físicos vira ``ColetaParcialError`` com os físicos."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html")
    responses.add(responses.GET, CONSULTA_URL, status=404)

    with pytest.raises(ColetaParcialError, match="meio_tramitacao='ELETRONICO' falhou") as erro:
        jus.scraper("tjpe").cjsg("dano moral", paginas=1)

    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 5
    assert isinstance(erro.value.__cause__, requests.HTTPError)
    assert erro.value.falhas == [(None, None, erro.value.__cause__)]


@responses.activate(registry=OrderedRegistry)
def test_falha_na_paginacao_eletronica_soma_os_dois_meios(mocker):
    """A página eletrônica que falha depois de outra traz no ``resultado`` os físicos e os eletrônicos já lidos."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html", "simples_pagina_02.xml")
    _add_busca("ELETRONICO", "eletronico_resultado.html")
    responses.add(responses.POST, RESULTADO_URL, status=404)

    with pytest.raises(ColetaParcialError, match="a página 2 falhou") as erro:
        jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3))

    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 10 + ["ELETRONICO"] * 5
    assert "meio_tramitacao='ELETRONICO'" in str(erro.value)
    # O da paginação do meio na cadeia, e a falha da página abaixo dele.
    assert isinstance(erro.value.__cause__, ColetaParcialError)
    assert isinstance(erro.value.__cause__.__cause__, requests.HTTPError)
    assert causa_original(erro.value) is erro.value.__cause__.__cause__


@responses.activate(registry=OrderedRegistry)
def test_falha_na_paginacao_fisica_para_antes_dos_eletronicos(mocker):
    """A coleta parcial dos físicos sobe sem buscar os eletrônicos, e a mensagem diz isso."""
    mocker.patch("time.sleep")
    _add_busca("FISICO", "simples_resultado.html")
    responses.add(responses.POST, RESULTADO_URL, status=404)

    with pytest.raises(ColetaParcialError, match="meio_tramitacao='ELETRONICO' não foi feita") as erro:
        jus.scraper("tjpe").cjsg("dano moral", paginas=range(1, 3))

    assert list(erro.value.resultado["meio_tramitacao"]) == ["FISICO"] * 5
    assert len(responses.calls) == 4


def test_nota_da_falha_do_meio_entra_na_mensagem(mocker):
    """A nota do erro da busca do meio sai na mensagem, que o ``{exc!r}`` não mostrava."""
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", return_value=pd.DataFrame({"n": [1]}))
    exc = com_nota(ConnectionError("portal caiu"), "Antes do 401, 2 download(s) falharam.")

    with pytest.raises(ColetaParcialError, match=r"falhou \(ConnectionError\('portal caiu'\) Antes do 401, 2 "):
        _levantar_parcial_dos_meios(exc, ["<html/>"], "ELETRONICO", None, "acordaos")


def test_nota_do_erro_de_leitura_do_meio_anterior_entra_na_nota_da_falha(mocker):
    leitura = com_nota(TypeError("item inesperado"), "cjsg_parse: é o item 1 da lista de páginas brutas.")
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", side_effect=leitura)
    exc = ConnectionError("portal caiu")

    _levantar_parcial_dos_meios(exc, ["<html/>"], "ELETRONICO", None, "acordaos")

    assert "(TypeError('item inesperado') cjsg_parse: é o item 1 da lista" in exc.__notes__[0]
    assert exc.__notes__[0].endswith("; essas 1 página(s) não entram no resultado.")


def test_nota_das_paginas_nao_lidas_nao_contradiz_o_resultado_dos_meios(mocker):
    """A falha do meio cujas páginas anteriores não puderam ser lidas sobe com as do meio anterior em ``.resultado``.

    A nota do laço vai para a mensagem e dizia "o resultado parcial se perdeu",
    ao lado de um ``.resultado`` com as páginas do meio anterior (#980). Ela
    diz agora só que aquelas páginas não entram no resultado.
    """

    def ler_quebrado(_paginas: list[str]) -> pd.DataFrame:
        raise TypeError("item inesperado")

    exc = ConnectionError("portal caiu")
    levantar_coleta_parcial(ler_quebrado, ["<pagina eletronica/>"], exc, lambda: "não chega a ser levantada")
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", return_value=pd.DataFrame({"n": [1]}))

    with pytest.raises(ColetaParcialError) as erro:
        _levantar_parcial_dos_meios(exc, ["<pagina fisica/>"], "ELETRONICO", None, "acordaos")

    assert erro.value.resultado["n"].tolist() == [1]
    mensagem = str(erro.value)
    assert "não puderam ser lidas (TypeError('item inesperado')); essas 1 página(s) não entram no resultado" in mensagem
    assert "se perdeu" not in mensagem


def test_coleta_parcial_do_meio_entra_na_cadeia_com_as_falhas_dela(mocker):
    """O ``ColetaParcialError`` do meio vira o ``__cause__`` do da busca, que leva as ``.falhas`` dele.

    O ``__cause__`` do de dentro continua a falha da página, e
    ``causa_original`` chega a ela; antes, o de fora apontava direto para a
    falha, e o de dentro sumia da cadeia.
    """
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", return_value=pd.DataFrame({"n": [1]}))
    causa = requests.HTTPError("404 na página 2")
    parcial = ColetaParcialError(
        "TJPE: a página 2 falhou.", resultado=pd.DataFrame({"n": [2]}), falhas=[(None, None, causa)]
    )
    parcial.__cause__ = causa

    with pytest.raises(ColetaParcialError, match=r"^TJPE: a página 2 falhou\.") as erro:
        _levantar_parcial_dos_meios(parcial, ["<html/>"], "ELETRONICO", None, "acordaos")

    assert erro.value.__cause__ is parcial
    assert parcial.__cause__ is causa
    assert causa_original(erro.value) is causa
    assert erro.value.falhas == [(None, None, causa)]


@pytest.mark.parametrize("com_falha", [True, False], ids=["causa-da-1a-falha", "sem-falhas"])
def test_coleta_parcial_do_meio_sem_causa_nao_apaga_a_cadeia(mocker, com_falha):
    """O ``ColetaParcialError`` do meio sem ``__cause__`` entra na cadeia, que não vira ``from None``.

    ``causa_original`` segue dele para a exceção da primeira falha; sem
    falhas, para nele.
    """
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", return_value=pd.DataFrame({"n": [1]}))
    causa = requests.HTTPError("404 na página 2")
    falhas: list[tuple[str | None, str | None, Exception]] = [(None, None, causa)] if com_falha else []
    parcial = ColetaParcialError("TJPE: a página 2 falhou.", resultado=pd.DataFrame({"n": [2]}), falhas=falhas)

    with pytest.raises(ColetaParcialError) as erro:
        _levantar_parcial_dos_meios(parcial, ["<html/>"], "ELETRONICO", None, "acordaos")

    assert erro.value.__cause__ is parcial
    assert causa_original(erro.value) is (causa if com_falha else parcial)


def test_nota_da_coleta_parcial_do_meio_entra_na_mensagem(mocker):
    """O ``ColetaParcialError`` da paginação do meio leva as notas dele para a mensagem final."""
    mocker.patch("juscraper.courts.tjpe.download.cjsg_parse", return_value=pd.DataFrame({"n": [1]}))
    parcial = com_nota(
        ColetaParcialError("TJPE: a página 2 falhou.", resultado=pd.DataFrame({"n": [2]}), falhas=[]),
        "Os arquivos baixados ficaram em /tmp/x.",
    )

    esperado = r"^TJPE: a página 2 falhou\. Os arquivos baixados ficaram em /tmp/x\. Essa é a busca"
    with pytest.raises(ColetaParcialError, match=esperado):
        _levantar_parcial_dos_meios(parcial, ["<html/>"], "ELETRONICO", None, "acordaos")
