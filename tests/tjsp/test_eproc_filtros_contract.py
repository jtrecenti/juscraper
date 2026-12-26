"""Os filtros do eproc pelo nome (``*_eproc``), o ``tipo_decisao`` do ``cjpg`` e ``listar_facetas_eproc``, sem rede.

O par real de respostas é o do dia 02/12/2026 no Colégio Recursal: a busca do
dia (``eproc_divisao_03.html``, 122 decisões) e a mesma busca filtrada por
órgão julgador (``eproc_divisao_05.html``, as 23 da 5ª Turma). A divisão com o
filtro está em ``test_eproc_coleta_contract.py``.
"""
from __future__ import annotations

import contextlib
from datetime import date
from typing import Any

import pytest
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.common.identidade import atualizar_busca_gravada
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.courts.tjsp.eproc.busca import URL, FiltroDeFacetas
from juscraper.courts.tjsp.eproc.filtros import conferir_filtro
from juscraper.utils.facetas import FacetaQueNaoFechaError
from tests._helpers import datas_da_fonte
from tests.tjsp._eproc import enviado as _enviado
from tests.tjsp._eproc import responder as _responder

DIA_2: dict[str, Any] = {"data_julgamento_inicio": "02/12/2026", "data_julgamento_fim": "02/12/2026"}
QUINTA_TURMA: dict[str, Any] = {
    "pesquisa": "dano moral", "fonte": "eproc", "segundo_grau": False,
    "orgao_julgador_eproc": "5ª turma recursal civel", **DIA_2,
}
NO_1G: dict[str, Any] = {
    "pesquisa": "usucapião", "fonte": "eproc",
    "data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "01/12/2026",
}


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=0)


# ---------- o nome vira o valor da faceta -----------------------------------


@responses.activate(registry=OrderedRegistry)
def test_nome_do_orgao_vira_o_valor_da_faceta(tjsp):
    _responder("cjsg/eproc_divisao_03.html", "cjsg/eproc_divisao_05.html")
    df = tjsp.cjsg(**QUINTA_TURMA)
    assert len(df) == 23
    assert set(df["orgao_julgador"]) == {"5ª Turma Recursal Cível"}
    assert "ckbFiltrodes_orgao[]" not in _enviado(0)
    assert _enviado(0)["selTamanhoPagina"] == ["10"]
    assert _enviado(1)["ckbFiltrodes_orgao[]"] == ["5ª Turma Recursal Cível"]
    for campo in ("txtPesquisa", "selOrigem[]", "selTipoDocumento[]", "dtDecisaoInicio", "dtDecisaoFim"):
        assert _enviado(0)[campo] == _enviado(1)[campo]


@responses.activate(registry=OrderedRegistry)
@pytest.mark.parametrize("coletar", [
    lambda tjsp: tjsp.cjsg(count_only=True, **QUINTA_TURMA),
    lambda tjsp: len(tjsp.cjsg(paginas=1, **QUINTA_TURMA)),
    lambda tjsp: len(tjsp.cjsg_parse(tjsp.cjsg_download(**QUINTA_TURMA))),
], ids=["count", "paginas", "download"])
def test_filtro_vale_em_todo_modo(tjsp, coletar):
    _responder("cjsg/eproc_divisao_03.html", "cjsg/eproc_divisao_05.html")
    assert coletar(tjsp) == 23
    assert "ckbFiltrodes_orgao[]" not in _enviado(0)
    assert _enviado(1)["ckbFiltrodes_orgao[]"] == ["5ª Turma Recursal Cível"]


@responses.activate(registry=OrderedRegistry)
def test_varios_assuntos_vao_no_mesmo_campo_com_a_grafia_do_portal(tjsp):
    _responder("cjpg/eproc_resultados.html", "cjpg/eproc_numero_sem_link.html")
    tjsp.cjpg(assunto_eproc=["usucapiao extraordinaria", "ESBULHO / TURBAÇÃO / AMEAÇA (DIREITO CIVIL)"], **NO_1G)
    assert _enviado(1)["ckbFiltroassunto_principal[]"] == [
        "Usucapião Extraordinária", "Esbulho / Turbação / Ameaça (Direito Civil)",
    ]


@responses.activate(registry=OrderedRegistry)
def test_filtros_de_campos_diferentes_vao_juntos(tjsp):
    _responder("cjpg/eproc_resultados.html", "cjpg/eproc_numero_sem_link.html")
    tjsp.cjpg(
        assunto_eproc="Usucapião Extraordinária", classe_eproc="Usucapião", relator_eproc="Rodrigo Jae Hwa An",
        vara_eproc="1ª Vara de Registros Públicos - Foro Central Cível", **NO_1G,
    )
    enviado = {nome: valor for nome, valor in _enviado(1).items() if nome.startswith("ckbFiltro")}
    assert enviado == {
        "ckbFiltroassunto_principal[]": ["Usucapião Extraordinária"],
        "ckbFiltroclasse_processo_facet[]": ["USUCAPIÃO"],
        "ckbFiltrorelator[]": ["RODRIGO JAE HWA AN"],
        "ckbFiltrodes_orgao[]": ["1ª Vara de Registros Públicos - Foro Central Cível"],
    }


@responses.activate
@pytest.mark.parametrize("opcoes", [{}, {"count_only": True}, {"paginas": 1}], ids=["inteira", "count", "paginas"])
def test_nome_fora_da_faceta_levanta_com_os_parecidos(tjsp, opcoes):
    _responder("cjpg/eproc_resultados.html")
    with pytest.raises(ValueError, match=r"assunto_eproc 'Usucapião Extraordinario'.*'Usucapião Extraordinária'"):
        tjsp.cjpg(assunto_eproc=["Usucapião Extraordinario", "Usucapião Ordinária"], **opcoes, **NO_1G)
    assert len(responses.calls) == 1  # só o das facetas


@responses.activate
def test_busca_vazia_sem_o_filtro_continua_vazia(tjsp):
    _responder("cjpg/eproc_sem_resultados.html")
    assert tjsp.cjpg(assunto_eproc="Usucapião Extraordinária", **NO_1G).empty


@responses.activate
@pytest.mark.parametrize("opcoes", [{}, {"count_only": True}, {"paginas": 1}], ids=["inteira", "count", "paginas"])
def test_portal_que_ignora_o_filtro_levanta(tjsp, opcoes):
    _responder("cjpg/eproc_resultados.html")  # as 49 da busca sem o filtro, também no segundo pedido
    with pytest.raises(FacetaQueNaoFechaError, match="a faceta contou 12 decisões para assunto"):
        tjsp.cjpg(assunto_eproc="Usucapião Extraordinária", **opcoes, **NO_1G)


@responses.activate(registry=OrderedRegistry)
def test_filtro_que_volta_vazio_levanta_e_a_combinacao_vazia_nao(tjsp):
    _responder(*["cjpg/eproc_resultados.html", "cjpg/eproc_sem_resultados.html"] * 2)
    with pytest.raises(FacetaQueNaoFechaError, match="trouxe 0"):
        tjsp.cjpg(assunto_eproc="Usucapião Extraordinária", **NO_1G)
    assert tjsp.cjpg(assunto_eproc="Usucapião Extraordinária", classe_eproc="Imissão na posse", **NO_1G).empty


# ---------- retomada ---------------------------------------------------------


@responses.activate(registry=OrderedRegistry)
def test_retomada_guarda_o_filtro_e_o_poe_na_identidade(tjsp, tmp_path):
    pasta = str(tmp_path / "coleta")
    _responder("cjsg/eproc_divisao_03.html")
    responses.add(responses.POST, URL, status=404)
    with pytest.raises(Exception, match="404"):
        tjsp.cjsg(retomada=pasta, **QUINTA_TURMA)

    _responder("cjsg/eproc_divisao_03.html", "cjsg/eproc_divisao_05.html")
    assert len(tjsp.cjsg(retomada=pasta, **QUINTA_TURMA)) == 23
    assert len(responses.calls) == 4  # sem contagem na primeira sessão, o filtro é procurado de novo
    assert _enviado(3)["ckbFiltrodes_orgao[]"] == ["5ª Turma Recursal Cível"]

    assert len(tjsp.cjsg(retomada=pasta, **QUINTA_TURMA)) == 23
    with pytest.raises(ValueError, match="orgao_julgador_eproc"):
        tjsp.cjsg(retomada=pasta, **{**QUINTA_TURMA, "orgao_julgador_eproc": "2ª Turma Recursal Cível"})
    assert len(responses.calls) == 4


@responses.activate
@pytest.mark.parametrize("opcoes", [{}, {"paginas": 1}], ids=["inteira", "paginas"])
def test_retomada_da_chamada_que_o_portal_nao_filtrou_levanta_de_novo(tjsp, tmp_path, opcoes):
    _responder("cjpg/eproc_resultados.html")  # as 49 da busca sem o filtro, em todo pedido
    for _ in range(2):
        with pytest.raises(FacetaQueNaoFechaError):
            tjsp.cjpg(assunto_eproc="Usucapião Extraordinária", retomada=tmp_path / "coleta", **opcoes, **NO_1G)


@responses.activate
@pytest.mark.parametrize("opcoes", [{}, {"paginas": 1}], ids=["inteira", "paginas"])
def test_pasta_completa_da_busca_vazia_volta_sem_pedido(tjsp, tmp_path, opcoes):
    _responder("cjpg/eproc_sem_resultados.html")
    for _ in range(2):
        assert tjsp.cjpg(assunto_eproc="Seguro", retomada=tmp_path / "coleta", **opcoes, **NO_1G).empty
        assert len(responses.calls) == 2


@pytest.mark.parametrize(("valores", "esperado", "total", "fecha"), [
    ({"assunto_principal": ("S",)}, 999, 1000, True),  # uma decisão entrou entre os dois pedidos
    ({"assunto_principal": ("S",)}, 10, 13, False),
    ({"assunto_principal": ("S",), "classe_processo_facet": ("C",)}, 10, 400, False),  # só a classe foi aplicada
    ({"assunto_principal": ("S",), "classe_processo_facet": ("C",)}, 10, 0, True),
], ids=["cresceu", "ignorado", "um-de-dois", "combinacao-vazia"])
def test_conferir_filtro(valores, esperado, total, fecha):
    filtro = FiltroDeFacetas(valores, esperado)
    with contextlib.nullcontext() if fecha else pytest.raises(FacetaQueNaoFechaError):
        conferir_filtro(filtro, total)


@responses.activate(registry=OrderedRegistry)
def test_pasta_que_parou_antes_da_contagem_nao_empresta_o_filtro_a_outra_busca(tjsp, tmp_path):
    pasta = str(tmp_path / "coleta")
    _responder("cjsg/eproc_divisao_03.html")
    responses.add(responses.POST, URL, status=404)
    with pytest.raises(Exception, match="404"):
        tjsp.cjsg(retomada=pasta, **{**QUINTA_TURMA, "orgao_julgador_eproc": "2ª Turma Recursal Cível"})
    _responder("cjsg/eproc_divisao_03.html", "cjsg/eproc_divisao_05.html")
    assert len(tjsp.cjsg(retomada=pasta, **QUINTA_TURMA)) == 23
    assert _enviado(3)["ckbFiltrodes_orgao[]"] == ["5ª Turma Recursal Cível"]


@pytest.mark.parametrize("metodo", ["cjpg", "cjpg_eproc", "cjsg", "cjsg_eproc"])
def test_pasta_gravada_antes_dos_filtros_continua_a_mesma_busca(metodo):
    gravada = {"tribunal": "TJSP", "metodo": metodo, "busca": {"pesquisa": "x"}}
    busca = atualizar_busca_gravada(gravada)["busca"]
    assert busca["pesquisa"] == "x"
    assert {nome: valor for nome, valor in busca.items() if nome.endswith("_eproc")} == dict.fromkeys(
        ["assunto_eproc", "classe_eproc", "relator_eproc",
         "vara_eproc" if metodo.startswith("cjpg") else "orgao_julgador_eproc"],
    )


# ---------- tipo_decisao e recusas antes da rede -----------------------------


@responses.activate
@pytest.mark.parametrize(("tipo", "enviado"), [("sentenca", ["5"]), ("monocratica", ["2"]), (None, None)])
def test_tipo_decisao_do_cjpg(tjsp, tipo, enviado):
    _responder("cjpg/eproc_resultados.html")
    tjsp.cjpg(tipo_decisao=tipo, **NO_1G)
    assert _enviado(0).get("selTipoDocumento[]") == enviado


@responses.activate
@pytest.mark.parametrize("fonte", ["esaj", "ambos"])
@pytest.mark.parametrize(("metodo", "filtro"), [
    ("cjpg", {"assunto_eproc": "Seguro"}), ("cjpg", {"classe_eproc": "Seguro"}), ("cjpg", {"vara_eproc": "X"}),
    ("cjpg", {"relator_eproc": "X"}), ("cjpg", {"tipo_decisao": "sentenca"}),
    ("cjsg", {"assunto_eproc": "Seguro"}), ("cjsg", {"classe_eproc": "Seguro"}),
    ("cjsg", {"orgao_julgador_eproc": "X"}), ("cjsg", {"relator_eproc": "X"}),
])
# O aviso das decisões no eproc tem teste próprio (test_cobertura_eproc_contract.py).
@pytest.mark.filterwarnings("ignore::juscraper.courts.tjsp.exceptions.DecisoesNoEprocWarning")
def test_filtro_so_do_eproc_e_recusado_fora_dele(tjsp, metodo, filtro, fonte):
    with pytest.raises(ValueError, match="só o eproc entende"):
        getattr(tjsp, metodo)("dano moral", fonte=fonte, **filtro, **datas_da_fonte(metodo, fonte, DIA_2))
    assert len(responses.calls) == 0


@responses.activate
def test_filtro_do_eproc_nao_dispensa_o_termo_ou_a_data(tjsp):
    with pytest.raises(ValueError, match="informe ao menos um de"):
        tjsp.cjpg(fonte="eproc", assunto_eproc="Seguro")
    assert len(responses.calls) == 0


# ---------- listar_facetas_eproc ---------------------------------------------


@responses.activate
def test_listar_facetas_do_primeiro_grau(tjsp):
    _responder("cjpg/eproc_resultados.html")
    df = tjsp.listar_facetas_eproc(
        "usucapião", data_julgamento_inicio=date(2026, 12, 1), data_julgamento_fim="01/12/2026"
    )
    assert df.columns.tolist() == ["filtro", "valor", "n"]
    assert df["filtro"].value_counts().to_dict() == {
        "assunto_eproc": 20, "classe_eproc": 12, "vara_eproc": 41, "relator_eproc": 43,
    }
    assert df.iloc[0].tolist() == ["assunto_eproc", "Usucapião Extraordinária", 12]
    assert set(df.groupby("filtro")["n"].sum()) == {49}
    assert len(responses.calls) == 1


@responses.activate
def test_listar_facetas_do_colegio_recursal_e_da_busca_vazia(tjsp):
    _responder("cjsg/eproc_colegio_recursal.html")
    df = tjsp.listar_facetas_eproc("plano de saúde", grau="2", segundo_grau=False, **DIA_2)
    assert "orgao_julgador_eproc" in set(df["filtro"])
    assert _enviado(0)["selOrigem[]"] == ["3"]
    responses.reset()
    _responder("cjpg/eproc_sem_resultados.html")
    vazia = tjsp.listar_facetas_eproc("xyzzyqwertyuiop", **DIA_2)
    assert vazia.empty
    assert vazia.columns.tolist() == ["filtro", "valor", "n"]


@responses.activate
def test_listar_facetas_antes_do_eproc_nao_pede(tjsp):
    datas = {"data_julgamento_inicio": "01/01/2020", "data_julgamento_fim": "31/12/2024"}
    assert tjsp.listar_facetas_eproc("usucapião", **datas).empty
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize(("argumentos", "erro", "trecho"), [
    ({"grau": "3"}, ValueError, "grau deve ser"),
    ({"count_only": True}, TypeError, "não aceita count_only"),
    ({"inventado": 1}, TypeError, "inventado"),
    ({"baixar_sg": True}, TypeError, "baixar_sg"),
])
def test_listar_facetas_recusa_antes_da_rede(tjsp, argumentos, erro, trecho):
    with pytest.raises(erro, match=trecho):
        tjsp.listar_facetas_eproc("usucapião", **argumentos, **DIA_2)
    assert len(responses.calls) == 0


# ---------- bloqueio do portal -----------------------------------------------


@responses.activate
def test_403_do_balanceador_diz_o_que_fazer(tjsp):
    # Corpo sintético: do bloqueio de 23/12/2026 ficou só o status e o nome na página, sem sample.
    responses.add(responses.POST, URL, status=403, body="<html><title>Avi Vantage</title></html>")
    orientacao = r"recusou duas vezes.*dia seguinte.*sleep_time maior.*retomada="
    with pytest.raises(BotChallengeBlockedError, match=orientacao) as erro:
        tjsp.cjpg(**NO_1G)
    assert erro.value.bot_manager == "Avi Vantage"
    assert len(responses.calls) == 2


@responses.activate(registry=OrderedRegistry)
def test_403_isolado_se_repete_uma_vez_depois_de_cinco_minutos(tmp_path, pausas):
    responses.add(responses.POST, URL, status=403, body="<html><title>Avi Vantage</title></html>")
    _responder("cjpg/eproc_resultados.html")
    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(**NO_1G)
    assert len(df) == 49
    assert _enviado(0) == _enviado(1)
    assert pausas == [300]


@responses.activate
def test_403_de_outro_corpo_segue_erro_http(tjsp):
    responses.add(responses.POST, URL, status=403, body="Forbidden")
    with pytest.raises(Exception, match="403") as erro:
        tjsp.cjpg(**NO_1G)
    assert not isinstance(erro.value, BotChallengeBlockedError)


@pytest.mark.parametrize(("sleep_time", "espera"), [(0, 3.0), (0.5, 3.0), (8, 8)])
@responses.activate(registry=OrderedRegistry)
def test_intervalo_minimo_do_eproc(tmp_path, pausas, sleep_time, espera):
    _responder("cjsg/eproc_divisao_03.html", "cjsg/eproc_divisao_05.html")
    jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=sleep_time).cjsg(count_only=True, **QUINTA_TURMA)
    assert pausas == [espera]
