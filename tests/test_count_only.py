"""Contrato do ``count_only=True`` de todo ``cjsg`` e ``cjpg``, com os samples reais.

Confere o total, o que ele vale (``limite``) e os pedidos que custa. As janelas do eSAJ ficam em ``tests/tjac``,
``tests/tjsp`` e ``tests/_esaj``; aqui ele entra no que é comum aos demais. ``jus.cjsg`` e ``jus.cjpg`` ficam no fim.
"""
from __future__ import annotations

import copy
import functools
import inspect
import json
import pickle
import re
import warnings
from collections.abc import Callable, Iterator
from typing import Any, cast

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.common.contagem_previa import TotalDeResultados, contar_antes, somar_totais
from juscraper.common.exceptions import BuscaIncompletaWarning, ContagemInexataWarning, EscoposDiferentesWarning
from juscraper.common.identidade import identidade_da_busca
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts.tjmt.schemas import InputCJSGTJMT
from juscraper.courts.tjpb.download import SEARCH_URL as TJPB_URL
from juscraper.courts.tjpe.download import SEARCH_URL as TJPE_URL
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjto.download import BASE_URL as TJTO_URL
from tests._cjsg_samples_contract import CENARIOS, PORTAIS
from tests._eproc.trf import adicionar_pagina
from tests._helpers import classe_da_sigla, load_sample, trocar_o_chrome_dos_tokens
from tests.stm import _cjsg as stm
from tests.tjes._cjsg_contract import TAMANHO_DOS_SAMPLES as TAMANHO_TJES
from tests.tjes._cjsg_contract import _add_page as pagina_tjes
from tests.tjgo import _helpers as tjgo
from tests.tjmg import _decisoes_contract as decisoes_tjmg
from tests.tjmg._helpers import add_busca, add_sessao
from tests.tjmt._cjsg_contract import _add_page as pagina_tjmt
from tests.tjpb._helpers import add_get_classes
from tests.tjpe import _helpers as tjpe
from tests.tjrr import _helpers as tjrr
from tests.tjrr._cjsg_contract import add_post_initial
from tests.trf3._cjsg_contract import SEMESTRE, _semestre
from tests.trf3._cjsg_mock import add_search

TERMO = "dano moral"

pytestmark = pytest.mark.usefixtures("txtcaptcha_falso")


@pytest.fixture(autouse=True)
def portal_falso(mocker) -> Iterator[None]:
    """Sem pausas, sem Chrome e sem leitor de captcha; só os pedidos registrados passam."""
    mocker.patch("time.sleep")
    trocar_o_chrome_dos_tokens(mocker)
    with responses.mock:
        yield


#: Os portais de página pesada, a que a contagem pede a menor: o campo do tamanho e o valor, como vai no pedido.
PAGINA_PEQUENA = {
    "stm": "rows=1&", "tjba": '"itemsPerPage": 1}', "tjdft": '"tamanho": 1,', "tjes": "per_page=1",
    "tjro": '"size": 1,', "tjsc": "selTamanhoPagina=10", "tjto": "rows=1&",
    "trf2": "selTamanhoPagina=10", "trf4": "selTamanhoPagina=10", "tse": '"tamanho": 1,',
}


def _contar(sigla: str, metodo: str = "cjsg", pesquisa: str = TERMO, **filtros: Any) -> TotalDeResultados:
    if sigla in PAGINA_PEQUENA:  # os samples são de página maior, e o registro deles confere o tamanho dela
        for registrada in responses.registered():
            registrada.match = ()
            if sigla == "tjes":  # o portal conta as páginas pelo tamanho pedido, e o raspador confere
                assert isinstance(registrada.body, str | bytes)
                corpo = json.loads(registrada.body)
                registrada.body = json.dumps(corpo | {"total_pages": corpo["total"]})
    total = getattr(jus.scraper(sigla), metodo)(pesquisa, count_only=True, **filtros)
    assert isinstance(total, TotalDeResultados)
    return total


# --- o total de cada portal, com os pedidos que custa

#: Total da página 1 do sample, o que ele vale e os pedidos, os do cenário de ``tests/_cjsg_samples_contract.py``.
DOS_CENARIOS = {
    "tjac": (13929, "exato", 2),
    "tjal": (136804, "exato", 2),
    "tjam": (54334, "exato", 2),
    "tjce": (100860, "exato", 2),
    "tjms": (149670, "exato", 2),
    "tjsp": (2571077, "exato", 2),
    "tjba": (1217852, "maximo", 1),
    "tjdft": (178855, "exato", 1),
    "tjes": (95344, "exato", 1),
    "tjmg": (1905, "exato", 3),
    "tjpa": (10000, "minimo", 1),
    "tjpb": (43955, "exato", 2),
    "tjpi": (137865, "exato", 1),
    "tjpr": (410614, "maximo", 2),
    "tjrj": (78523, "maximo", 4),
    "tjrn": (69440, "exato", 1),
    "tjro": (116350, "exato", 1),
    "tjrs": (632722, "exato", 1),
    "tjsc": (231089, "exato", 1),
    "tjto": (70242, "exato", 1),
}


def _contar_cenario(sigla: str, cenario: str) -> TotalDeResultados:
    portal, (pesquisa, samples, _) = PORTAIS[sigla], CENARIOS[cenario]
    portal.inicio(pesquisa)
    portal.pagina(pesquisa, 1, f"cjsg/{samples[0]}.{portal.extensao}")
    return _contar(sigla, pesquisa=pesquisa or "", **portal.argumentos)


@pytest.mark.parametrize("sigla", PORTAIS)
def test_total_da_pagina_1_e_so_ela(sigla):
    """Nem a página 2 nem a ementa completa do TJPR são pedidas: o ``responses`` recusaria."""
    esperado, limite, pedidos = DOS_CENARIOS[sigla]

    total = _contar_cenario(sigla, "paginado")

    assert (int(total), total.limite, len(responses.calls)) == (esperado, limite, pedidos)
    assert bool(total.ressalva) == (limite != "exato")


def _corpo_e_endereco(pedido: Any) -> str:
    corpo = pedido.body or ""
    return f"{pedido.url}&{corpo.decode() if isinstance(corpo, bytes) else corpo}&"


@pytest.mark.parametrize("sigla", PAGINA_PEQUENA)
def test_a_contagem_pede_a_menor_pagina_do_portal(sigla):
    """A página cheia desses portais tem de 1,6 a 18,5 MB, para ler um número."""
    if sigla in PORTAIS:
        _contar_cenario(sigla, "paginado")
    else:
        OUTROS[sigla][2]()
        _contar(sigla)

    assert PAGINA_PEQUENA[sigla] in _corpo_e_endereco(responses.calls[-1].request)


@pytest.mark.parametrize("sigla", PORTAIS)
def test_busca_vazia_conta_zero_exato(sigla):
    with warnings.catch_warnings():
        warnings.simplefilter("error", ContagemInexataWarning)
        total = _contar_cenario(sigla, "vazio")

    assert (int(total), total.limite, total.ressalva) == (0, "exato", "")


def _tjrr() -> None:
    tjrr.add_get_initial()
    add_post_initial("cjsg/step_02_search.html")
    # 1.383 páginas de acórdãos e 330 de monocráticas; a última de cada uma vem com as 10 linhas do sample.
    tjrr.add_post_ajax("cjsg/step_03_pagina_02.xml", "13820", tjrr.get_datatable_id())
    monocraticas = tjrr.get_datatable_id("dataTablePesquisa2")
    tjrr.add_post_ajax("cjsg/step_04_pagina_02_monocraticas.xml", "3290", monocraticas)


def _trf3() -> None:
    add_search(_semestre(TERMO), "results_normal_page_01.html")


def _acordaos_do_tjmg(sample: str) -> Callable[[], None]:
    def registrar() -> None:
        add_sessao()
        add_busca(sample)

    return registrar


def _decisoes_do_tjmg(base: str, sample: str) -> Callable[[], None]:
    def registrar() -> None:
        add_sessao()
        decisoes_tjmg.add_pagina(base, 1, sample)

    return registrar


def _tse(total: int | None = None) -> None:
    pagina = json.loads(load_sample("tse", "cjsg/results_normal_page_01.json"))
    if total is not None:
        pagina["totalRegistros"] = total
    responses.post(re.compile(r"https://sjur-pesquisa-api\.tse\.jus\.br/tse/.*/pesquisa$"), json=pagina)


def _eproc_dos_trfs(sigla: str, sample: str = "cjsg/results_normal_page_01.html") -> Callable[[], None]:
    return lambda: adicionar_pagina(sigla, TERMO, 1, sample)


def _cjpg_do_tjto() -> None:
    responses.post(TJTO_URL, body=load_sample("tjto", "cjpg/results_normal_page_01.html"), content_type="text/html")


#: Os que não têm cenário comum e os de contagem própria: método, registro, filtros e o esperado, como acima.
OUTROS: dict[str, tuple[str, str, Callable[[], None], dict[str, Any], tuple[int, str, int]]] = {
    "stm": ("stm", "cjsg", lambda: stm.add_page(TERMO, 1, "results_normal_page_01.html"), {}, (205, "exato", 1)),
    "tjgo": ("tjgo", "cjsg", lambda: tjgo.responder("results_normal_page_01.html"),
             {"tamanho_pagina": tjgo.TAMANHO_DOS_SAMPLES}, (37442, "maximo", 1)),
    "tjmt": ("tjmt", "cjsg",
             lambda: pagina_tjmt(TERMO, 1, "cjsg/results_normal_page_01.json", tamanho_pagina=1),
             {"tamanho_pagina": 1}, (176931, "exato", 1)),
    "tjpe": ("tjpe", "cjsg", lambda: tjpe.registrar_busca(tjpe.sample("results_normal_page_01")),
             tjpe.JANELA, (130, "exato", 1)),
    "tjrr, a última página de cada tabela": ("tjrr", "cjsg", _tjrr, {}, (17130, "exato", 4)),
    "trf3": ("trf3", "cjsg", _trf3, SEMESTRE, (591, "exato", 3)),
    "trf2": ("trf2", "cjsg", _eproc_dos_trfs("trf2"), {}, (59788, "exato", 1)),
    "trf4": ("trf4", "cjsg", _eproc_dos_trfs("trf4"), {}, (200021, "exato", 1)),
    "trf4 cjpg": ("trf4", "cjpg", _eproc_dos_trfs("trf4", "cjpg/sentencas.html"), {}, (32, "exato", 1)),
    "tse": ("tse", "cjsg", _tse, {}, (68, "exato", 1)),
    "tse acima do teto": ("tse", "cjsg", lambda: _tse(50_000), {}, (50_000, "maximo", 1)),
    "tjmt acima do teto, sem divisão": (
        "tjmt", "cjsg", lambda: pagina_tjmt(TERMO, 1, "cjsg/results_normal_page_01.json", tamanho_pagina=1),
        {"tamanho_pagina": 1, "auto_chunk": False}, (176931, "maximo", 1)),
    "tjmg acima do teto, só a contagem": (
        "tjmg", "cjsg", _acordaos_do_tjmg("muitos_resultados.html"), {}, (11170, "exato", 3)),
    "tjmg categorizada, sem as listas": (
        "tjmg", "cjsg", _acordaos_do_tjmg("categorizada.html"), {}, (2523, "exato", 3)),
    "tjmg turmas recursais": (
        "tjmg", "cjsg", _decisoes_do_tjmg("turmas_recursais", "cjsg/turmas_recursais_page_01.html"),
        {"base": "turmas_recursais"}, (2, "aproximado", 3)),
    "tjmg cjpg": (
        "tjmg", "cjpg", _decisoes_do_tjmg("sentencas", "cjpg/sentencas_page_01.html"), {}, (17, "exato", 3)),
    "tjes monocráticas": (
        "tjes", "cjsg",
        lambda: pagina_tjes(TERMO, 1, "cjsg/results_pje2g_mono_page_01.json", core="pje2g_mono"),
        {"core": "pje2g_mono", "tamanho_pagina": TAMANHO_TJES}, (16206, "maximo", 1)),
    "tjes cjpg": (
        "tjes", "cjpg", lambda: pagina_tjes(TERMO, 1, "cjpg/results_normal_page_01.json", core="pje1g"),
        {"tamanho_pagina": TAMANHO_TJES}, (600606, "maximo", 1)),
    "tjto cjpg": ("tjto", "cjpg", _cjpg_do_tjto, {}, (61261, "maximo", 1)),
}


@pytest.mark.parametrize("caso", OUTROS)
def test_total_dos_demais_e_dos_que_contam_a_sua_maneira(caso):
    sigla, metodo, registrar, filtros, esperado = OUTROS[caso]
    registrar()

    total = _contar(sigla, metodo, **filtros)

    assert (int(total), total.limite, len(responses.calls)) == esperado


def test_tjrr_sem_resultado_conta_zero_sem_pedir_outra_pagina():
    """A busca vazia também traz "(1 of 1)" nas duas tabelas."""
    tjrr.add_get_initial()
    add_post_initial("cjsg/no_results.html")

    assert _contar("tjrr") == 0
    assert len(responses.calls) == 2


def test_tjrr_ultima_pagina_vazia_levanta():
    tjrr.add_get_initial()
    add_post_initial("cjsg/step_02_search.html")
    dtid = tjrr.get_datatable_id()
    responses.post(tjrr.INDEX_URL, body=f'<update id="{dtid}"><![CDATA[<tr></tr>]]></update>')

    with pytest.raises(PaginaInesperadaError, match="página 1383"):
        _contar("tjrr")


def test_tjpr_com_a_corte_idh_e_exato():
    """O total soma os precedentes da Corte IDH, que ``incluir_corte_idh=True`` deixa na tabela."""
    portal = PORTAIS["tjpr"]
    portal.inicio(TERMO)
    portal.pagina(TERMO, 1, "cjsg/results_normal_page_01.html")

    assert _contar("tjpr", incluir_corte_idh=True).limite == "exato"


# --- a opção


def _com_o_metodo() -> list[tuple[str, str]]:
    return [
        (sigla, metodo) for sigla in _SCRAPERS for metodo in ("cjsg", "cjpg")
        if callable(getattr(classe_da_sigla(sigla), metodo, None))
    ]


@pytest.mark.parametrize(("sigla", "metodo"), _com_o_metodo())
def test_todo_raspador_tem_a_opcao_e_o_download_a_recusa(sigla, metodo):
    """Raspador novo com ``cjsg`` ou ``cjpg`` já nasce com a contagem; o ``*_download`` não conta."""
    classe = classe_da_sigla(sigla)
    campo = getattr(classe, f"INPUT_{metodo.upper()}").model_fields["count_only"]
    assert campo.default is False
    modulo = inspect.getmodule(inspect.unwrap(getattr(classe, metodo)))
    assert modulo is not None
    assert "count_only: Literal[True]" in inspect.getsource(modulo)

    with pytest.raises(TypeError, match=rf"{metodo}_download\(\) não aceita count_only=True"):
        getattr(classe(), f"{metodo}_download")(TERMO, count_only=True)

    assert not responses.calls


@pytest.mark.parametrize("fonte", ["eproc", "ambos"])
@pytest.mark.parametrize("metodo", ["cjsg", "cjpg"])
def test_download_do_tjsp_recusa_a_opcao_tambem_com_o_eproc(metodo, fonte):
    with pytest.raises(TypeError, match=rf"{metodo}_download\(\) não aceita count_only=True"):
        getattr(jus.scraper("tjsp"), f"{metodo}_download")(TERMO, fonte=fonte, count_only=True)

    assert not responses.calls


@pytest.mark.parametrize(("n_defeituosas", "pedidos"), [(0, 1), (1, 4)])
def test_tjpe_conta_sem_remontar_a_pagina(n_defeituosas, pedidos):
    """A decisão que a API não serve custa a posição seguinte (e as 3 tentativas dela), e não a página inteira."""
    defeituosas = {item["chave"] for item in tjpe.decisoes()[:n_defeituosas]}
    responses.add_callback(
        responses.GET, TJPE_URL, callback=functools.partial(tjpe.api_por_data, defeituosas=defeituosas)
    )

    assert _contar("tjpe", **tjpe.JANELA) == 130
    assert len(responses.calls) == pedidos


def test_tjsp_dos_dois_sistemas_avisa_do_total_somado_e_nao_le_a_pasta(mocker, tmp_path):
    mocker.patch.object(TJSPScraper, "_cjsg_count_only", return_value=5)
    mocker.patch.object(TJSPScraper, "_contar_no_eproc", return_value=TotalDeResultados(1000))
    fins = mocker.patch("juscraper.courts.tjsp.eproc.raspador.fins_da_chamada", return_value={})

    with pytest.warns(UserWarning, match="retomada é ignorado") as avisos:
        total = _contar(
            "tjsp", fonte="ambos", retomada=tmp_path,
            data_julgamento_inicio="01/01/2023", data_julgamento_fim="31/12/2024",
        )

    assert (total, total.limite) == (1010, "maximo")
    inexatos = [str(a.message) for a in avisos if a.category is ContagemInexataWarning]
    assert len(inexatos) == 1
    assert "o total de 1010 não é exato" in inexatos[0]
    fins.assert_called_once_with(None)


def test_count_only_false_baixa_como_antes():
    portal = PORTAIS["tjpi"]
    portal.pagina(TERMO, 1, "cjsg/results_normal_page_01.html")

    assert isinstance(jus.scraper("tjpi").cjsg(TERMO, paginas=1, count_only=False), pd.DataFrame)


def test_valor_que_nao_e_bool_e_recusado_antes_da_rede():
    with pytest.raises(ValueError, match="count_only"):
        jus.scraper("tjpi").cjsg(TERMO, count_only="talvez")

    assert not responses.calls


@pytest.mark.parametrize("sigla", ["tjpi", "tjac"])
def test_count_only_em_texto_e_recusado(sigla, tmp_path):
    """O ``"false"`` de um arquivo de configuração perderia ``paginas`` e ``retomada`` e baixaria a busca inteira."""
    with pytest.warns(UserWarning, match="ignorados"), pytest.raises(ValueError, match="count_only"):
        jus.scraper(sigla).cjsg(TERMO, paginas=1, retomada=tmp_path, count_only="false")
    with pytest.raises(TypeError, match="count_only"):
        jus.cjsg([sigla], TERMO, count_only=cast(bool, "false"))

    assert not responses.calls


def test_tjmg_recusada_abaixo_do_teto_e_maximo_sem_divisao(mocker):
    """O teto do TJMG é um valor medido: a página "muitos resultados" sem divisão não dá linha, com o ``N`` que for."""
    mocker.patch("juscraper.courts.tjmg.download.total_de_muitos_resultados", return_value=4950)
    _acordaos_do_tjmg("muitos_resultados.html")()

    sem_divisao, dividida = _contar("tjmg", auto_chunk=False), _contar("tjmg")

    assert (sem_divisao, sem_divisao.limite) == (4950, "maximo")
    assert (dividida, dividida.limite) == (4950, "exato")


def test_total_menor_que_as_linhas_da_pagina_levanta_como_na_coleta():
    pagina = json.loads(load_sample("tjpb", "cjsg/results_normal_page_01.json"))
    pagina["total"] = 0
    add_get_classes()
    responses.post(TJPB_URL, json=pagina)

    with pytest.raises(PaginaInesperadaError, match="a contagem não é a desta página"):
        jus.scraper("tjpb").cjsg(TERMO, count_only=True)


@pytest.mark.parametrize(("ano_inicio", "corta"), [(2023, False), (2024, True)])
def test_tjrj_so_fala_do_teto_na_busca_de_um_ano(mocker, ano_inicio, corta):
    """A coleta completa divide por ano a competência acima do teto, e só o ano sozinho é cortado."""
    mocker.patch("juscraper.courts.tjrj.download.TETO_PAGINAS", 5)
    portal = PORTAIS["tjrj"]
    portal.inicio(TERMO)
    portal.pagina(TERMO, 1, "cjsg/results_normal_page_01.json")
    for registrada in responses.registered():  # o registro confere o ano do cenário comum
        registrada.match = ()

    total = _contar("tjrj", **portal.argumentos | {"ano_inicio": ano_inicio, "ano_fim": 2024})

    assert ("só entrega" in total.ressalva) is corta


def test_filtro_desconhecido_cita_o_metodo_chamado():
    with pytest.raises(TypeError, match=r"TJPIScraper\.cjsg\(\).*filtro_que_nao_existe"):
        jus.scraper("tjpi").cjsg(TERMO, count_only=True, filtro_que_nao_existe=1)


@pytest.mark.parametrize("sigla", ["tjpi", "tjac"])
def test_paginas_e_retomada_sao_ignoradas_com_aviso(sigla, tmp_path):
    portal = PORTAIS[sigla]
    portal.inicio(TERMO)
    portal.pagina(TERMO, 1, "cjsg/results_normal_page_01.html")
    pasta = tmp_path / "coleta"

    with pytest.warns(UserWarning, match="paginas e retomada são ignorados com count_only=True"):
        total = jus.scraper(sigla).cjsg(TERMO, paginas=[3], retomada=pasta, count_only=True)

    assert total == DOS_CENARIOS[sigla][0]
    assert not pasta.exists()


def test_count_only_fica_fora_da_identidade_da_pasta():
    """A pasta de ``retomada`` começada antes de a opção existir continua valendo."""
    identidade = identidade_da_busca(InputCJSGTJMT(pesquisa=TERMO), tribunal="TJMT", metodo="cjsg")

    assert "count_only" not in identidade["busca"]


def test_a_falha_na_pagina_1_sobe_como_veio():
    responses.post(TJTO_URL, status=404)

    with pytest.raises(Exception, match="404") as erro:
        _contar("tjto", "cjpg")

    assert not isinstance(erro.value, ColetaParcialError)


# --- o número


def test_o_aviso_diz_o_sentido_e_o_motivo():
    mensagem = r"TJPAScraper\.cjsg\(count_only=True\).*ao menos isso.*10000"
    with pytest.warns(ContagemInexataWarning, match=mensagem) as avisos:
        total = _contar_cenario("tjpa", "paginado")

    assert total.ressalva in str(next(a.message for a in avisos if a.category is ContagemInexataWarning))


def test_total_e_um_int_que_se_copia_com_a_ressalva():
    total = TotalDeResultados(5, "minimo", "Porque sim.")

    assert total == 5
    assert f"{total:,}" == str(total) == "5"
    for copia in (copy.deepcopy(total), pickle.loads(pickle.dumps(total))):
        assert (copia, copia.limite, copia.ressalva) == (5, "minimo", "Porque sim.")


@pytest.mark.parametrize(
    ("parcelas", "limite", "ressalva"),
    [
        ([TotalDeResultados(1), TotalDeResultados(2)], "exato", ""),
        ([TotalDeResultados(1, "maximo", "A."), TotalDeResultados(2)], "maximo", "A."),
        ([TotalDeResultados(1, "maximo", "A."), TotalDeResultados(2, "maximo", "A.")], "maximo", "A."),
        ([TotalDeResultados(1, "maximo", "A."), TotalDeResultados(2, "minimo", "B.")], "aproximado", "A. B."),
    ],
)
def test_soma_guarda_as_ressalvas(parcelas, limite, ressalva):
    soma = somar_totais(parcelas)

    assert (int(soma), soma.limite, soma.ressalva) == (3, limite, ressalva)


def test_download_que_nao_le_total_levanta():
    with pytest.raises(RuntimeError, match="sem ler o total"):
        contar_antes("X.cjsg(count_only=True)", list)


# --- jus.cjsg e jus.cjpg


def _falso(mocker, sigla: str, resposta: object, metodo: str = "cjsg") -> Any:
    efeito = {"side_effect": resposta} if isinstance(resposta, Exception) else {"return_value": resposta}
    return mocker.patch.object(classe_da_sigla(sigla), metodo, autospec=True, **efeito)


def test_jus_cjsg_poe_as_contagens_lado_a_lado_com_a_ressalva():
    for sigla in ("tjpa", "tjpi"):
        portal = PORTAIS[sigla]
        portal.pagina(TERMO, 1, f"cjsg/results_normal_page_01.{portal.extensao}")

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        tabela = jus.cjsg(["tjpa", "tjpi"], TERMO, count_only=True)

    assert list(tabela.columns) == ["tribunal", "total", "limite", "ressalva"]
    assert tabela["tribunal"].tolist() == ["TJPA", "TJPI"]
    assert tabela["total"].tolist() == [10000, 137865]
    assert tabela["limite"].tolist() == ["minimo", "exato"]
    assert "para de contar em 10000" in tabela["ressalva"][0]
    assert tabela["ressalva"][1] is None
    # As contagens não são comparáveis (#1464); a ressalva de cada uma já está na tabela, e não sai em aviso.
    # O TJPI avisa do período em que a busca dele parou.
    assert [aviso.category for aviso in avisos] == [EscoposDiferentesWarning, BuscaIncompletaWarning]
    assert "não são comparáveis" in str(avisos[0].message)


def test_jus_ignora_paginas_e_retomada_num_aviso_so(mocker, tmp_path):
    falsos = [_falso(mocker, sigla, TotalDeResultados(3)) for sigla in ("tjsp", "tjpr")]

    with pytest.warns(UserWarning, match="paginas e retomada são ignorados") as avisos:
        jus.cjsg(
            ["tjsp", "tjpr"], TERMO,
            paginas=2, retomada=tmp_path, data_julgamento_inicio="2025-01-01", count_only=True,
        )

    assert sum("ignorados" in str(aviso.message) for aviso in avisos) == 1
    for falso in falsos:
        assert falso.call_args.kwargs == {"count_only": True, "data_julgamento_inicio": "2025-01-01"}


def test_jus_cjpg_leva_o_periodo_a_data_de_cada_portal(mocker):
    tjsp = _falso(mocker, "tjsp", TotalDeResultados(2), "cjpg")
    tjes = _falso(mocker, "tjes", TotalDeResultados(4, "maximo", "Cópias."), "cjpg")

    tabela = jus.cjpg(["tjsp", "tjes"], TERMO, data_inicio="2025-01-01", count_only=True)

    assert tabela.to_dict("list") == {
        "tribunal": ["TJSP", "TJES"], "total": [2, 4], "limite": ["exato", "maximo"], "ressalva": [None, "Cópias."],
    }
    assert "data_disponibilizacao_inicio" in tjsp.call_args.kwargs
    assert "data_juntada_inicio" in tjes.call_args.kwargs


def test_jus_falha_de_um_tribunal_traz_a_contagem_dos_outros(mocker):
    _falso(mocker, "tjsp", RuntimeError("fora do ar"))
    _falso(mocker, "tjpr", TotalDeResultados(7))

    with pytest.raises(ColetaParcialError, match=r"jus\.cjsg\(count_only=True\): falhou TJSP") as erro:
        jus.cjsg(["tjsp", "tjpr"], TERMO, count_only=True)

    assert erro.value.resultado["total"].tolist() == [7]
