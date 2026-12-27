"""Contratos offline das buscas do TJMG fora dos acórdãos: ``cjsg(base=...)`` e ``cjpg``."""
from __future__ import annotations

import datetime
import re
from typing import Any

import pytest
import requests
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjmg.client import TJMGScraper
from juscraper.courts.tjmg.decisoes import _opcoes
from juscraper.courts.tjmg.decisoes_parse import decisoes_parse, sentencas_parse
from juscraper.courts.tjmg.schemas import InputCJPGTJMG, InputCJSGTJMG
from tests._helpers import load_sample, load_sample_bytes, params_enviados
from tests.tjmg._decisoes_contract import ID_PJE, ID_SENTENCA, add_pagina
from tests.tjmg._helpers import BASE, TAMANHO_DOS_SAMPLES, add_captcha, add_dwr, add_sessao

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso", "pausas")

COLUNAS = [
    "processo", "processo_interno", "relator", "data_julgamento", "data_publicacao",
    "ementa", "inteiro_teor", "tipo_documento", "id_acordao", "base", "instancia",
    "tipo_decisao",
]
TURMA_1, TURMA_2 = "cjsg/turmas_recursais_page_01.html", "cjsg/turmas_recursais_page_02.html"
TURMA_FIM = "cjsg/turmas_recursais_fim.html"
FORMULARIO = f"{BASE}/decisaoTurmaRecursal.do"
VARAS = f"{BASE}/dwr/call/plaincall/SentencaAction.obtemVaras.dwr"
PUBLICACAO: dict[str, Any] = {"data_publicacao_inicio": "01/06/2023", "data_publicacao_fim": "30/06/2023"}


def _tjmg() -> TJMGScraper:
    return jus.scraper("tjmg", sleep_time=0)


def _pagina(sample: str) -> str:
    return load_sample("tjmg", sample, encoding="iso-8859-1")


def _busca(indice: int = -1) -> dict:
    """Os parâmetros da última página de resultados pedida."""
    pedidos = [c.request for c in responses.calls if "palavrasConsulta=" in str(c.request.url)]
    return params_enviados(pedidos[indice])


def _add_formulario() -> None:
    responses.add(responses.GET, FORMULARIO, body=load_sample_bytes("tjmg", "cjsg/form_turmas_recursais.html"))


# --- leitura


def test_monocratica_traz_o_texto_inteiro_e_as_duas_datas():
    df = decisoes_parse([_pagina("cjsg/monocraticas.html")])

    assert list(df.columns) == COLUNAS
    primeira = df.iloc[0]
    assert primeira["processo"] == "0017003-18.2016.8.13.0697"
    assert primeira["processo_interno"] == "1.0000.23.036339-2/001"
    assert primeira["relator"] == "Des.(a) WAGNER WILSON"
    assert primeira["data_julgamento"] == datetime.date(2023, 4, 3)
    assert primeira["data_publicacao"] == datetime.date(2023, 4, 3)
    assert primeira["inteiro_teor"].startswith("APELAÇÃO CÍVEL Nº 1.0000.23.036339-2/001 - COMARCA DE TURMALINA")
    assert primeira["inteiro_teor"].endswith("DES. WAGNER WILSON FERREIRA\nRelator")
    assert set(df["base"]) == {"monocraticas"}
    assert df["id_acordao"].isna().all()


def test_vice_presidencia_so_tem_a_data_da_publicacao():
    df = decisoes_parse([_pagina("cjsg/vice_presidencia.html")])

    assert len(df) == 6
    assert set(df["base"]) == {"vice_presidencia"}
    assert set(df["relator"]) == {"Des.(a) ANA PAULA CAIXETA"}
    assert df["data_julgamento"].isna().all()
    assert df["data_publicacao"].notna().all()
    assert df["inteiro_teor"].str.contains("Terceira Vice-Presidente").all()


def test_turmas_do_pje_sem_o_documento_que_a_segunda_pagina_repete():
    paginas = [_pagina(f"cjsg/turmas_recursais_pje_page_{n:02d}.html") for n in (1, 2)]
    df = decisoes_parse(paginas)

    assert [len(decisoes_parse([pagina])) for pagina in paginas] == [10, 10]
    assert len(df) == 15
    assert df["id_acordao"].is_unique
    assert df["id_acordao"][0] == ID_PJE
    assert df["relator"].isna().any()  # o portal deixa o relator de parte dos documentos em branco
    assert set(df["tipo_documento"]) <= {"Acórdão", "Voto", "Ementa"}


def test_processo_sem_mascara_e_sem_o_zero_da_esquerda_sai_no_formato_cnj():
    pagina = _pagina("cjsg/turmas_recursais_pje_page_01.html")

    assert re.search(r">\s*444417920198130352\s*<", pagina)
    assert decisoes_parse([pagina])["processo"][0] == "0044441-79.2019.8.13.0352"


def test_sentenca_traz_o_arquivo_e_nenhum_texto():
    df = sentencas_parse([_pagina("cjpg/sentencas_page_01.html"), _pagina("cjpg/sentencas_page_02.html")])

    assert len(df) == 17
    primeira = df.iloc[0]
    assert primeira["processo"] == "0015228-50.2017.8.13.0141"
    assert primeira["processo_interno"] == "0141170015228"
    assert primeira["relator"] == "AFONSO CARLOS PEREIRA DA SILVA"
    assert primeira["data_publicacao"] == datetime.date(2023, 3, 31)
    assert (primeira["id_sentenca"], primeira["tipo_documento"]) == (ID_SENTENCA, "Sentença")
    vazias = ["data_julgamento", "classe", "assunto", "orgao_julgador", "inteiro_teor"]
    assert df[vazias].isna().all(axis=None)


def test_resultado_com_voto_e_ata_vira_uma_linha_por_arquivo():
    """Nas turmas recursais, em 25/12/2026, 48 dos 50 resultados de março a maio de 2012 tinham os dois arquivos."""
    pagina = _pagina("cjsg/turmas_recursais_2012.html")
    df = decisoes_parse([pagina])

    assert len(df) > pagina.count('<div class="caixa_processo"')
    assert df["id_acordao"].is_unique
    assert {"Voto de Sessão", "Ata de Sessão"} <= set(df["tipo_documento"])
    par = df[df["processo"] == df["processo"][0]]
    assert par["relator"].nunique() == 1


def test_paginas_de_bases_diferentes_nao_se_leem_juntas():
    with pytest.raises(ValueError, match="leia cada busca à parte"):
        _tjmg().cjsg_parse([_pagina("cjsg/results_normal_page_01.html"), _pagina("cjsg/monocraticas.html")])


# --- busca


@responses.activate
def test_monocraticas_manda_os_filtros_e_abre_uma_sessao_so():
    add_sessao()
    add_pagina("monocraticas", 1, "cjsg/monocraticas.html")

    df = _tjmg().cjsg("conflito de competência", base="monocraticas", modo_busca="frase", **PUBLICACAO)

    assert len(df) == 2
    enviados = _busca()
    assert "palavrasConsulta=conflito+de+compet%EAncia" in str(responses.calls[-1].request.url)
    assert {chave: valor for chave, valor in enviados.items() if chave != "palavrasConsulta"} == {
        "tipoFiltro": "phrase", "dataInicial": "01/06/2023", "dataFinal": "30/06/2023",
        "resultPagina": "50", "pesquisar": "Pesquisar", "pg": "0",
    }
    assert len(responses.calls) == 3  # captcha, validação e a página


@responses.activate
def test_busca_sem_resultado_sai_com_as_colunas_da_base():
    add_sessao()
    add_pagina("monocraticas", 1, "cjsg/decisoes_vazia.html")

    df = _tjmg().cjsg("xyz", base="monocraticas")

    assert df.empty
    assert list(df.columns) == COLUNAS


@responses.activate
def test_turmas_vao_ate_a_pagina_vazia_e_tiram_os_repetidos(tmp_path):
    """O total da página 1 diz 2 resultados, e o portal ainda responde páginas com os mesmos documentos."""
    add_sessao()
    for numero, sample in enumerate((TURMA_1, TURMA_2, TURMA_FIM), 1):
        add_pagina("turmas_recursais", numero, sample)

    with pytest.warns(UserWarning, match="a coleta pode não trazer todas as decisões"):
        em_memoria = _tjmg().cjsg("dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES)
    with pytest.warns(UserWarning, match="a coleta pode não trazer todas as decisões"):
        na_pasta = _tjmg().cjsg(
            "dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES, retomada=tmp_path / "p"
        )

    assert len(em_memoria) == 2
    assert em_memoria["id_acordao"].tolist() == na_pasta["id_acordao"].tolist()
    antes = len(responses.calls)
    with pytest.warns(UserWarning, match="a coleta pode não trazer todas as decisões"):
        de_novo = _tjmg().cjsg(
            "dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES, retomada=tmp_path / "p"
        )
    assert len(de_novo) == 2
    assert len(responses.calls) == antes


@responses.activate
def test_turmas_so_pedem_as_paginas_da_selecao(recwarn):
    add_sessao()
    add_pagina("turmas_recursais", 2, TURMA_2)

    assert len(_tjmg().cjsg("dano moral", [2], base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES)) == 2
    assert _busca()["pg"] == "1"
    assert not [aviso for aviso in recwarn if "TJMG" in str(aviso.message)]


@responses.activate
def test_turmas_levantam_se_o_portal_ignora_o_pedido_de_pagina():
    add_sessao()
    add_pagina("turmas_recursais", 1, TURMA_1)
    add_pagina("turmas_recursais", 2, TURMA_1)

    with pytest.raises(ColetaParcialError, match="página 2") as erro:
        _tjmg().cjsg("dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert isinstance(erro.value.__cause__, PaginaInesperadaError)
    assert len(erro.value.resultado) == 2


@responses.activate
def test_turmas_continuam_da_pagina_que_falhou(tmp_path):
    add_sessao()
    add_pagina("turmas_recursais", 1, TURMA_1)
    pasta = tmp_path / "p"
    for _ in range(TJMGScraper.perfis_http["cjsg"].max_retries):
        add_pagina("turmas_recursais", 2, TURMA_2, status=503)

    with pytest.raises(ColetaParcialError) as erro:
        _tjmg().cjsg("dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES, retomada=pasta)
    assert len(erro.value.resultado) == 2
    add_pagina("turmas_recursais", 2, TURMA_2)
    add_pagina("turmas_recursais", 3, TURMA_FIM)
    responses.calls.reset()
    with pytest.warns(UserWarning, match="pode não trazer todas"):
        df = _tjmg().cjsg("dano moral", base="turmas_recursais", tamanho_pagina=TAMANHO_DOS_SAMPLES, retomada=pasta)

    assert len(df) == 2
    assert _busca(0)["pg"] == "1"


@responses.activate
def test_pje_manda_o_dia_seguinte_ao_fim():
    """A busca do PJe deixa de fora o dia final (25/12/2026)."""
    add_sessao()
    add_pagina("turmas_recursais_pje", 1, "cjsg/turmas_recursais_pje_page_01.html")

    _tjmg().cjsg("dano moral", 1, base="turmas_recursais_pje", data_publicacao_inicio="01/12/2023",
                 data_publicacao_fim="31/12/2023")

    assert (_busca()["dataInicial"], _busca()["dataFinal"]) == ("01/12/2023", "01/01/2024")


@responses.activate
def test_captcha_que_expira_no_meio_e_validado_de_novo():
    add_sessao()
    add_pagina("sentencas", 1, "cjpg/sentencas_page_01.html")
    add_pagina("sentencas", 2, "", status=401)
    add_pagina("sentencas", 2, "cjpg/sentencas_page_02.html")

    assert len(_tjmg().cjpg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)) == 17
    assert sum("isCaptchaValid" in str(c.request.url) for c in responses.calls) == 2


@responses.activate
def test_cjpg_manda_a_data_de_publicacao():
    add_sessao()
    add_pagina("sentencas", 1, "cjpg/sentencas_page_01.html")

    _tjmg().cjpg("dano moral", 1, data_publicacao_inicio="2023-03-01", data_publicacao_fim="2023-06-30")

    assert (_busca()["dataInicial"], _busca()["dataFinal"]) == ("01/03/2023", "30/06/2023")


@responses.activate
def test_recusa_do_formulario_levanta_com_a_mensagem_do_portal():
    add_sessao()
    add_pagina("monocraticas", 1, "cjsg/sem_palavras.html")

    with pytest.raises(BuscaRecusadaError, match="Informe o"):
        _tjmg().cjsg("a", 1, base="monocraticas")


@responses.activate
def test_falha_de_rede_na_segunda_pagina_guarda_a_primeira():
    add_sessao()
    add_pagina("sentencas", 1, "cjpg/sentencas_page_01.html")
    for _ in range(TJMGScraper.perfis_http["cjsg"].max_retries):
        responses.add(responses.GET, f"{BASE}/sentenca.do", body=requests.ConnectionError("reset"))

    with pytest.raises(ColetaParcialError) as erro:
        _tjmg().cjpg("dano moral", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(erro.value.resultado) == 10


# --- filtros pelo nome


@responses.activate
def test_nome_de_juiz_com_dois_codigos_levanta_com_os_dois_antes_do_captcha():
    _add_formulario()

    with pytest.raises(ValueError, match=r"ABILIO LEITE BARBOSA FILHO \(20887596\)") as erro:
        _tjmg().cjsg("dano moral", 1, base="turmas_recursais", relator="abilio leite barbosa filho")

    assert "ABILIO LEITE BARBOSA FILHO (2887596)" in str(erro.value)
    assert not [c for c in responses.calls if "captcha.svl" in str(c.request.url)]


@responses.activate
def test_relator_e_comarca_viram_os_codigos_do_formulario():
    _add_formulario()
    add_captcha()
    add_dwr()
    responses.add(responses.GET, FORMULARIO, body=load_sample_bytes("tjmg", TURMA_1))

    _tjmg().cjsg("dano moral", 1, base="turmas_recursais", comarca="uberlandia",
                 relator="ABILIO LEITE BARBOSA FILHO (2887596)")

    assert (_busca()["codigoComarca"], _busca()["codigoCompostoRelator"]) == ("702", "2887596")


@responses.activate
def test_orgao_sai_da_lista_da_comarca(pausas):
    """O formulário, a lista de órgãos e o captcha, com o ``sleep_time`` entre eles."""
    add_captcha()
    add_dwr()
    formulario = load_sample_bytes("tjmg", "cjsg/form_turmas_recursais.html")  # as mesmas caixas das sentenças
    responses.add(responses.GET, f"{BASE}/sentenca.do", body=formulario)
    responses.add(responses.POST, VARAS, body=load_sample_bytes("tjmg", "cjpg/dwr_varas.txt"))
    responses.add(responses.GET, f"{BASE}/sentenca.do", body=load_sample_bytes("tjmg", "cjpg/sentencas_page_01.html"))

    jus.scraper("tjmg", sleep_time=7).cjpg(
        "dano moral", 1, comarca="Uberlândia", orgao_julgador="1ª vara cível"
    )

    assert _busca()["codigoOrgaoJulgador"].startswith("702-")
    assert pausas == [7, 7]
    [varas] = [c.request for c in responses.calls if c.request.url == VARAS]
    assert "c0-e1=string:702\n" in str(varas.body)


@responses.activate
def test_parcial_da_pasta_sai_sem_o_documento_repetido(tmp_path):
    add_sessao()
    add_pagina("turmas_recursais", 1, TURMA_1)
    add_pagina("turmas_recursais", 2, TURMA_2)
    for _ in range(TJMGScraper.perfis_http["cjsg"].max_retries):
        add_pagina("turmas_recursais", 3, TURMA_FIM, status=503)

    with pytest.raises(ColetaParcialError) as erro:
        _tjmg().cjsg("dano moral", base="turmas_recursais", retomada=tmp_path / "p")

    assert len(erro.value.resultado) == 2


def test_nome_com_e_sem_o_sufixo_do_juiz_convocado_e_ambiguo():
    """O filtro aceita um código só: o nome sozinho traria parte das decisões."""
    opcoes = _opcoes([("JOAO X", "1"), ("JOAO X (JD Convocado)", "2"), ("ANA Y (JD 2G)", "3")], "relator", "r", "o")

    with pytest.raises(ValueError, match="mais de uma opção"):
        opcoes.valor("JOAO X")
    assert [opcoes.valor(n) for n in ("Joao X (1)", "joao x (jd convocado)", "Ana Y")] == ["1", "2", "3"]


@responses.activate
def test_lista_de_orgaos_vazia_e_falha_do_portal():
    responses.add(
        responses.GET, f"{BASE}/sentenca.do", body=load_sample_bytes("tjmg", "cjsg/form_turmas_recursais.html")
    )
    responses.add(responses.POST, VARAS, body=b"dwr.engine._remoteHandleException('0','0',{});")

    with pytest.raises(PaginaInesperadaError, match="lista de órgãos"):
        _tjmg().cjpg("dano moral", 1, comarca="Uberlândia", orgao_julgador="1ª vara cível")


@responses.activate
def test_formulario_sem_a_lista_de_relatores_levanta():
    responses.add(responses.GET, f"{BASE}/decisao.do", body=b"<html>em manuten\xe7\xe3o</html>")

    with pytest.raises(PaginaInesperadaError, match="sem a lista de relator"):
        _tjmg().cjsg("dano moral", 1, base="monocraticas", relator="Fulano")


@responses.activate
def test_pagina_no_lugar_da_imagem_do_captcha_levanta():
    """O portal em manutenção: a página não vai ao leitor de captcha."""
    responses.add(responses.GET, f"{BASE}/captcha.svl", body=b"\r\n<html>em manuten\xe7\xe3o</html>")

    with pytest.raises(PaginaInesperadaError, match="não é a imagem do captcha"):
        _tjmg().cjsg("dano moral", 1, base="monocraticas")


# --- entrada


@pytest.mark.parametrize(
    ("filtros", "mensagem"),
    [
        ({"comarca": "Uberaba"}, "não existem na busca de acórdãos"),
        ({"modo_busca": "frase"}, "não existem na busca de acórdãos"),
        ({"base": "monocraticas", "comarca": "Uberaba"}, "não tem comarca"),
        ({"base": "vice_presidencia", "orgao_julgador": "1ª Vara"}, "não tem orgao_julgador"),
        ({"base": "monocraticas", "data_julgamento_inicio": "01/01/2024"}, "use data_publicacao_"),
        ({"base": "monocraticas", "classe": "Apelação Cível"}, "não tem classe"),
        ({"base": "monocraticas", "pesquisar_por": "acordao"}, "não tem pesquisar_por"),
        ({"base": "monocraticas", "order_by": 1}, "não tem order_by"),
        ({"base": "turmas_recursais", "auto_chunk": False}, "não tem auto_chunk"),
        ({"base": "monocraticas", "relator": ["A", "B"]}, "um nome só em relator"),
        ({"base": "turmas_recursais", "orgao_julgador": "1ª Turma"}, "exige comarca"),
        ({"base": "turmas_recursais_pje", "modo_busca": "qualquer"}, "não tem modo_busca='qualquer'"),
        ({"base": "sumulas"}, "base"),
    ],
)
def test_filtro_que_a_base_nao_tem_e_recusado(filtros, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        InputCJSGTJMG.model_validate({"pesquisa": "dano moral", **filtros})


@pytest.mark.parametrize(
    "base", ["acordaos", "monocraticas", "vice_presidencia", "turmas_recursais", "turmas_recursais_pje"]
)
def test_tamanho_da_pagina_padrao_e_o_mesmo_em_todas_as_bases(base):
    """O máximo do portal; nas turmas recursais, traz os mesmos processos que a página de 10 (26/12/2026)."""
    assert InputCJSGTJMG(pesquisa="x", base=base).tamanho_pagina == 50
    assert InputCJSGTJMG(pesquisa="x", base=base, tamanho_pagina=20).tamanho_pagina == 20


def test_tamanho_da_pagina_padrao_do_cjpg():
    assert InputCJPGTJMG(pesquisa="x").tamanho_pagina == 50


@pytest.mark.parametrize("order_by", [2, "2"])
def test_valor_padrao_dos_filtros_dos_acordaos_passa_nas_outras_bases(order_by):
    assert InputCJSGTJMG(pesquisa="x", base="monocraticas", order_by=order_by, pesquisar_por="ementa")


@pytest.mark.parametrize("base", ["monocraticas", "vice_presidencia", "turmas_recursais", "turmas_recursais_pje"])
def test_fora_dos_acordaos_o_relator_nao_basta_sem_termo(base):
    with pytest.raises(ValidationError, match="informe pesquisa"):
        InputCJSGTJMG.model_validate({"pesquisa": " ", "base": base, "relator": "Fulano"})


def test_nome_em_branco_vale_como_ausente():
    inp = InputCJPGTJMG.model_validate({"pesquisa": "x", "comarca": " ", "orgao_julgador": "  ", "relator": ""})
    assert (inp.comarca, inp.orgao_julgador, inp.relator) == (None, None, None)


@pytest.mark.parametrize(
    ("filtros", "mensagem"),
    [
        ({"orgao_julgador": "1ª VARA CÍVEL"}, "exige comarca"),
        ({"data_julgamento_inicio": "01/01/2024"}, "data_julgamento_inicio"),
    ],
)
def test_cjpg_recusa_o_filtro_que_o_portal_nao_aceita(filtros, mensagem):
    with pytest.raises(ValidationError, match=mensagem):
        InputCJPGTJMG.model_validate({"pesquisa": "dano moral", **filtros})
