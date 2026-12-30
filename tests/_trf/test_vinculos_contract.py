"""Contratos offline do ``vinculos`` do PJe em HTML (TRF5 e TJPE), pelo campo "Processo referência"."""
from __future__ import annotations

import re

import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.vinculos_parse import LIMITE_DA_BUSCA, derivados_da_busca
from juscraper.schemas import OutputVinculos
from tests._helpers import linhas_com_none, trocar, urls_enviadas, valores_das_linhas
from tests._trf._vinculos import DERIVADO, PRINCIPAL, URLS, campos_da_busca, pagina, registrar_portal
from tests.trf5 import _pje1x as pje1x

pytestmark = pytest.mark.usefixtures("pausas")

SIGLAS = ("trf5", "tjpe")
OUTRO = "0058457-31.2025.4.05.8000"
CLASSES = {"trf5": "EMBARGOS À EXECUÇÃO FISCAL", "tjpe": "EMBARGOS À EXECUÇÃO"}
CONTAGEM = "1 resultados encontrados"


def _ausente_no_1x(captcha, uf: str) -> None:
    """O PJe 1.x da seção ``uf``, onde o TRF5 procura o número que o 2.x não acha, também não o tem."""
    captcha.resposta = [pje1x.CODIGO]
    pje1x.formulario(uf)
    pje1x.buscas("busca_vazia", uf=uf)


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_principal_aponta_o_derivado_com_um_pedido_a_mais(sigla):
    registrar_portal(sigla)

    df = jus.scraper(sigla).vinculos(PRINCIPAL[sigla])

    assert list(df.columns) == list(OutputVinculos.model_fields)
    (linha,) = linhas_com_none(df)
    assert linha.pop("id_vinculado").isdigit()
    assert linha == {
        "id_cnj": PRINCIPAL[sigla], "tribunal": sigla.upper(), "fonte": "cpopg", "situacao": "vinculado",
        "sentido": "derivado", "tipo": "outro", "processo_vinculado": DERIVADO[sigla], "classe": CLASSES[sigla],
        "relacao": "Processo referência", "data": None, "motivo_falha": None,
    }
    buscas = [campos_da_busca(c.request) for c in responses.calls if c.request.method == "POST"]
    assert buscas == [(PRINCIPAL[sigla], ""), ("", PRINCIPAL[sigla])]
    assert len(responses.calls) == 4


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_derivado_volta_ao_principal(sigla):
    registrar_portal(sigla, detalhe="detail_derivado")

    df = jus.scraper(sigla).vinculos(DERIVADO[sigla])

    colunas = ["situacao", "sentido", "tipo", "processo_vinculado", "id_vinculado", "classe", "relacao"]
    assert valores_das_linhas(df, colunas) == [
        ["vinculado", "principal", "outro", PRINCIPAL[sigla], None, None, "Processo referência"]
    ]


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_sem_vinculo_a_mostrar_nao_vira_sem_vinculo(sigla):
    """Parte dos derivados não preenche o campo: a falta dele não declara que não há."""
    registrar_portal(sigla, com_derivados=frozenset())

    df = jus.scraper(sigla).vinculos(PRINCIPAL[sigla])

    assert valores_das_linhas(df, ["id_cnj", "situacao", "sentido", "motivo_falha"]) == [
        [PRINCIPAL[sigla], "nao_informado", None, None]
    ]


@responses.activate
def test_referencia_ao_proprio_numero_nao_e_vinculo():
    registrar_portal("trf5", detalhe="detail_derivado")

    df = jus.scraper("trf5").vinculos(PRINCIPAL["trf5"])

    assert valores_das_linhas(df, ["sentido", "processo_vinculado"]) == [["derivado", DERIVADO["trf5"]]]


@responses.activate
def test_numero_que_a_busca_nao_acha_ainda_mostra_os_derivados(txtcaptcha_falso):
    _ausente_no_1x(txtcaptcha_falso, "ce")
    registrar_portal("trf5", ausentes=frozenset({PRINCIPAL["trf5"]}))

    with pytest.warns(UserWarning, match=rf"{PRINCIPAL['trf5']}: nao_encontrado"):
        df = jus.scraper("trf5").vinculos(PRINCIPAL["trf5"])

    assert valores_das_linhas(df, ["sentido", "processo_vinculado", "motivo_falha"]) == [
        ["derivado", DERIVADO["trf5"], None], [None, None, "nao_encontrado"],
    ]
    assert URLS["trf5"][1] not in [url.split("?")[0] for url in urls_enviadas()]


@responses.activate
def test_numero_que_so_o_1x_tem_mostra_so_os_derivados_do_2x(txtcaptcha_falso):
    txtcaptcha_falso.resposta = [pje1x.CODIGO]
    pje1x.formulario()
    pje1x.buscas("busca")
    registrar_portal(
        "trf5", ausentes=frozenset({pje1x.PROCESSO}), com_derivados=frozenset({pje1x.PROCESSO})
    )

    df = jus.scraper("trf5").vinculos(pje1x.PROCESSO)

    assert valores_das_linhas(df, ["situacao", "processo_vinculado", "motivo_falha"]) == [
        ["vinculado", DERIVADO["trf5"], None]
    ]


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_numero_que_a_consulta_nao_tem_sai_nao_encontrado(sigla, txtcaptcha_falso):
    _ausente_no_1x(txtcaptcha_falso, "al")
    registrar_portal(sigla, ausentes=frozenset({OUTRO}))

    with pytest.warns(UserWarning, match=rf"^{sigla.upper()}Scraper\.vinculos: .*{OUTRO}: nao_encontrado.*segredo"):
        df = jus.scraper(sigla).vinculos(OUTRO)

    assert valores_das_linhas(df, ["situacao", "motivo_falha"]) == [["nao_informado", "nao_encontrado"]]


@responses.activate
def test_busca_que_conta_mais_do_que_mostra_avisa_e_diz_que_falta():
    numero = "0000360-74.1998.4.05.8100"
    registrar_portal(
        "trf5", derivados=pagina("trf5", "search_derivados_incompletos"), com_derivados=frozenset({numero})
    )

    with pytest.warns(UserWarning, match=rf"^TRF5Scraper\.vinculos: .*não mostrou todos.*{numero}"):
        df = jus.scraper("trf5").vinculos(numero)

    assert valores_das_linhas(df, ["situacao", "processo_vinculado", "classe", "tipo", "motivo_falha"]) == [
        ["vinculado", "0021304-46.2025.4.05.8102", "CUMPRIMENTO DE SENTENÇA DE AÇÕES COLETIVAS", "cumprimento", None],
        ["nao_informado", None, None, None, None],
    ]


@responses.activate
def test_busca_dividida_por_data_traz_os_que_a_pagina_nao_mostra():
    """O TRF5 conta dois e mostra um; o período recente mostra o outro, e a conta dispensa a busca do antigo."""
    numero = "0801032-05.2019.4.05.8103"
    inteira = trocar(pagina("trf5", "search_derivados").decode(), CONTAGEM, "2 resultados encontrados").encode()
    outro = trocar(
        pagina("trf5", "search_derivados_incompletos").decode(), "30 resultados encontrados", CONTAGEM
    ).encode()
    periodos = []

    def derivados(de: str | None, ate: str | None) -> bytes:
        periodos.append((de, ate))
        return outro if de else inteira

    registrar_portal("trf5", derivados=derivados)

    df = jus.scraper("trf5").vinculos(numero)

    assert valores_das_linhas(df, ["situacao", "processo_vinculado", "motivo_falha"]) == [
        ["vinculado", DERIVADO["trf5"], None], ["vinculado", "0021304-46.2025.4.05.8102", None],
    ]
    assert periodos[0] == (None, None)
    assert len(periodos) == 2
    de, ate = periodos[1]
    assert re.fullmatch(r"\d\d/\d\d/\d{4}", de or "")
    assert ate is None


@responses.activate
def test_falha_no_meio_da_divisao_mantem_o_que_veio_e_nao_culpa_a_data():
    numero = PRINCIPAL["trf5"]
    inteira = trocar(pagina("trf5", "search_derivados").decode(), CONTAGEM, "2 resultados encontrados").encode()
    quebrada = pagina("trf5", "search_derivados").replace(CONTAGEM.encode(), b"")
    registrar_portal("trf5", derivados=lambda de, _ate: quebrada if de else inteira)

    with pytest.warns(UserWarning, match=rf"{numero}: resposta_inesperada") as avisos:
        df = jus.scraper("trf5").vinculos(numero)

    assert valores_das_linhas(df, ["processo_vinculado", "motivo_falha"]) == [
        [DERIVADO["trf5"], None], [None, "resposta_inesperada"],
    ]
    assert len(avisos) == 1


@responses.activate
def test_busca_que_conta_e_nao_mostra_nada_tambem_avisa():
    """A única linha da busca é a do próprio pedido, que não é vínculo."""
    numero = "0021304-46.2025.4.05.8102"
    registrar_portal(
        "trf5", derivados=pagina("trf5", "search_derivados_incompletos"), com_derivados=frozenset({numero})
    )

    with pytest.warns(UserWarning, match=rf"não mostrou todos.*{numero}"):
        df = jus.scraper("trf5").vinculos(numero)

    assert valores_das_linhas(df, ["situacao", "motivo_falha"]) == [["nao_informado", None]]


@responses.activate
def test_falha_do_detalhe_mantem_os_derivados():
    registrar_portal("trf5", detalhe="detail_acesso_negado")

    with pytest.warns(UserWarning, match=rf"^TRF5Scraper\.vinculos: .*{PRINCIPAL['trf5']}: "):
        df = jus.scraper("trf5").vinculos(PRINCIPAL["trf5"])

    assert valores_das_linhas(df, ["situacao", "processo_vinculado"]) == [
        ["vinculado", DERIVADO["trf5"]], ["nao_informado", None],
    ]
    assert df["motivo_falha"].iloc[1]


@responses.activate
def test_falha_da_busca_dos_derivados_mantem_o_principal():
    registrar_portal(
        "trf5", detalhe="detail_derivado", com_derivados=frozenset({DERIVADO["trf5"]}),
        derivados=pagina("trf5", "search_derivados").replace(CONTAGEM.encode(), b""),
    )

    with pytest.warns(UserWarning, match="resposta_inesperada"):
        df = jus.scraper("trf5").vinculos(DERIVADO["trf5"])

    assert valores_das_linhas(df, ["sentido", "processo_vinculado", "motivo_falha"]) == [
        ["principal", PRINCIPAL["trf5"], None], [None, None, "resposta_inesperada"],
    ]


@pytest.mark.parametrize(("linhas", "total"), [(LIMITE_DA_BUSCA - 1, LIMITE_DA_BUSCA - 1), (LIMITE_DA_BUSCA, None)])
def test_busca_cheia_esconde_o_total(linhas, total):
    """No TJPE, em 25/12/2026, as duas buscas com mais derivados deram 30 linhas e a contagem de 30."""
    html = pagina("tjpe", "search_derivados").decode()
    inicio = html.index('<tr class="rich-table-row')
    linha = html[inicio:html.index("</tr>", inicio) + len("</tr>")]
    codigo = linha.partition("processosTable:")[2].partition(":")[0]
    repetidas = "".join(linha.replace(f":{codigo}:", f":{n}:") for n in range(1, linhas + 1))
    html = trocar(trocar(html, linha, repetidas), CONTAGEM, f"{linhas} resultados encontrados")

    lida = derivados_da_busca(html, "TJPE")

    assert (len(lida.derivados), lida.total) == (linhas, total)


@pytest.mark.parametrize(("antes", "depois"), [(CONTAGEM, ""), (DERIVADO["tjpe"], "")], ids=["contagem", "numero"])
def test_busca_que_mudou_de_forma_e_recusada(antes, depois):
    html = pagina("tjpe", "search_derivados").decode().replace(antes, depois)

    with pytest.raises(PaginaInesperadaError, match="processo referência"):
        derivados_da_busca(html, "TJPE")


@pytest.mark.parametrize("sigla", SIGLAS)
@responses.activate
def test_lote_e_retomada_trazem_todo_numero_pedido_na_ordem(sigla, tmp_path):
    registrar_portal(sigla)
    pedidos: list = ["123", OUTRO, PRINCIPAL[sigla].replace("-", "").replace(".", ""), OUTRO]
    raspador = jus.scraper(sigla)

    with pytest.warns(UserWarning, match=rf"^{sigla.upper()}Scraper\.vinculos: .*123: entrada_invalida"):
        df = raspador.vinculos(pedidos)
    pedidos_do_lote = len(responses.calls)
    with pytest.warns(UserWarning, match=r"entrada_invalida"):
        retomado = raspador.vinculos(pedidos, retomada=tmp_path / "pasta")

    assert valores_das_linhas(df, ["id_cnj", "situacao", "motivo_falha"]) == [
        ["123", "nao_informado", "entrada_invalida"],
        [OUTRO, "nao_informado", None],
        [PRINCIPAL[sigla], "vinculado", None],
    ]
    assert valores_das_linhas(retomado, list(df.columns)) == valores_das_linhas(df, list(df.columns))
    assert pedidos_do_lote == 1 + 2 * 3  # o formulário, e busca, detalhe e busca de cada número


@responses.activate
def test_pagina_que_mudou_sai_com_o_motivo_e_a_retomada_a_pede_de_novo(tmp_path):
    numero = PRINCIPAL["trf5"]
    quebrada = pagina("trf5", "search_derivados").replace(CONTAGEM.encode(), b"")
    registrar_portal("trf5", derivados=quebrada)
    trf5 = jus.scraper("trf5")

    with pytest.warns(UserWarning, match=rf"^TRF5Scraper\.vinculos: .*{numero}: resposta_inesperada"):
        df = trf5.vinculos(numero, retomada=tmp_path)
    assert valores_das_linhas(df, ["situacao", "motivo_falha"]) == [["nao_informado", "resposta_inesperada"]]

    responses.reset()
    registrar_portal("trf5")
    assert trf5.vinculos(numero, retomada=tmp_path)["situacao"].tolist() == ["vinculado"]


@responses.activate
def test_sessao_expirada_e_renovada_no_meio_do_lote():
    lista = URLS["trf5"][0]
    responses.add(
        responses.POST, lista, body=pagina("trf5", "search_sessao_expirada"), content_type="text/xml;charset=UTF-8"
    )
    registrar_portal("trf5")

    df = jus.scraper("trf5").vinculos(PRINCIPAL["trf5"])

    assert df["situacao"].tolist() == ["vinculado"]
    assert [c.request.method for c in responses.calls if c.request.url == lista].count("GET") == 2
