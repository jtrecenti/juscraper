"""``fonte="eproc"`` e ``fonte="ambos"`` no ``cjpg`` e no ``cjsg`` do TJSP, sem rede.

Os samples ``eproc_*.html`` são respostas reais da busca de jurisprudência
do eproc, gravadas por ``tests/fixtures/capture/tjsp.py`` (``capture_eproc``),
com o texto das decisões omitido, menos nos dois ``eproc_texto_completo_*``. Os ``eproc_divisao_NN.html`` são a coleta
inteira de uma busca de dois dias no Colégio Recursal, na ordem dos pedidos: a
busca (200), o dia 01/12 (78), o dia 02/12 (122) e os dois lotes do órgão
julgador do dia 02/12 (99 e 23). A árvore da coleta está em
``test_eproc_coleta_contract.py``.
"""
from __future__ import annotations

import warnings
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from pydantic import ValidationError
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.common.contagem_previa import TotalDeResultados
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.core.http import USER_AGENT_DO_JUSCRAPER
from juscraper.courts._esaj.base import EsajSearchScraper
from juscraper.courts._esaj.cjpg import EsajCjpgScraper
from juscraper.courts._esaj.escolha_da_decisao import DecisaoDaLinha
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.eproc.busca import (
    ORIGEM_COLEGIO_RECURSAL,
    ORIGEM_PRIMEIRO_GRAU,
    ORIGEM_SEGUNDO_GRAU,
    TIPO_ACORDAO,
    URL,
    BuscaNoEproc,
    Periodo,
    corpo_da_busca,
)
from juscraper.courts.tjsp.eproc.parse import PaginaDoEprocInesperadaError, ler_pagina
from juscraper.utils.pagination.pasta import BANCO
from tests._helpers import corpo_enviado, datas_da_fonte, gravar_instancia_como_a_0_7_0, load_sample_bytes
from tests.tjsp._eproc import enviado as _corpo_enviado
from tests.tjsp._eproc import responder as _responder

CJSG_DO_ESAJ = "https://esaj.tjsp.jus.br/cjsg"
DIA = date(2026, 12, 1)
DATAS_DO_DIA: dict[str, Any] = {"data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "01/12/2026"}
COLEGIO: dict[str, Any] = {
    "pesquisa": "plano de saúde", "segundo_grau": False,
    "data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "05/12/2026",
}
DIVISAO: dict[str, Any] = {
    "pesquisa": "dano moral", "segundo_grau": False,
    "data_julgamento_inicio": "01/12/2026", "data_julgamento_fim": "02/12/2026",
}
COLUNAS_CJSG = {
    "id_jurisprudencia", "processo", "classe", "tipo_documento", "orgao_julgador", "relator",
    "relator_para_acordao", "data_julgamento", "data_publicacao", "ementa", "decisao", "fonte", "instancia",
}
COLUNAS_CJPG = {
    "id_jurisprudencia", "processo", "classe", "tipo_documento", "orgao_julgador", "relator",
    "data_julgamento", "data_publicacao", "inteiro_teor", "fonte",
}


def _sample(caminho: str) -> bytes:
    return load_sample_bytes("tjsp", caminho)


def _responder_divisao() -> None:
    for numero in range(1, 6):
        _responder(f"cjsg/eproc_divisao_{numero:02d}.html")


@pytest.fixture
def tjsp(tmp_path, mocker):
    mocker.patch("time.sleep")
    return jus.scraper("tjsp", download_path=str(tmp_path), sleep_time=0)


# ---------- leitura da página ----------------------------------------------


def test_le_a_pagina_do_segundo_grau():
    pagina = ler_pagina(_sample("cjsg/eproc_segundo_grau.html"))
    assert pagina.total == len(pagina.linhas) == len(set(pagina.ids)) == 34
    primeira = pagina.linhas[0]
    assert primeira["processo"] == "4002460-93.2025.8.26.0266"
    assert primeira["classe"] == "Apelação"
    assert primeira["tipo_documento"] == "Acórdão"
    assert primeira["orgao_julgador"] == "37ª Câmara de Direito Privado"
    assert primeira["data_julgamento"] == "01/12/2026"
    assert primeira["relator_para_acordao"] is not None
    assert all(linha["ementa"] for linha in pagina.linhas)
    assert sum(pagina.facetas["des_orgao"].values()) == 34


def test_le_o_numero_do_processo_sem_link():
    (linha,) = ler_pagina(_sample("cjpg/eproc_numero_sem_link.html")).linhas
    assert linha["processo"] == "6100002-17.2026.8.26.0404"
    assert linha["classe"] == "Procedimento do Juizado Especial da Fazenda Pública"
    assert linha["tipo_documento"] == "Sentença"


def test_le_a_busca_vazia():
    pagina = ler_pagina(_sample("cjpg/eproc_sem_resultados.html"))
    assert (pagina.total, pagina.linhas, pagina.facetas) == (0, [], {})


def test_decisao_do_acordao_e_so_o_resultado():
    """No acórdão do 2º grau, ``DECISÃO`` traz só a proclamação do resultado, que remete ao voto (#1324)."""
    (linha,) = ler_pagina(_sample("cjsg/eproc_texto_completo_acordao.html")).linhas
    assert linha["tipo_documento"] == "Acórdão"
    assert linha["decisao"] == (
        "Vistos e relatados estes autos em que são partes as acima indicadas, a Egrégia 37ª Câmara de Direito Privado "
        "do Tribunal de Justiça do Estado de São Paulo decidiu, por maioria, negar provimento ao recurso, vencido o "
        "relator, nos termos do relatório, votos e notas de julgamento que ficam fazendo parte integrante do presente "
        "julgado."
    )
    assert (linha["ementa"] or "").startswith("DIREITO CIVIL - COISAS - IMÓVEL - POSSESSÓRIAS")
    assert (linha["ementa"] or "").endswith("OBSERVADA JUSTIÇA GRATUITA E O CPC, ART. 98, § 3º.")


def test_decisao_da_monocratica_vai_do_comeco_ao_fim():
    """Na monocrática do 2º grau, ``DECISÃO`` traz a decisão inteira, e não há ementa (#1324)."""
    (linha,) = ler_pagina(_sample("cjsg/eproc_texto_completo_monocratica.html")).linhas
    assert linha["tipo_documento"] == "Decisão monocrática"
    assert linha["ementa"] is None
    texto = linha["decisao"] or ""
    assert texto.startswith("Vistos.\n \n1. Recurso tempestivo e preparado. Processe-se o agravo de instrumento.")
    assert texto.endswith("(artigo 98, § 4º, do CPC).\nInt.")
    assert len(texto) == 784


def test_campo_desconhecido_levanta():
    html = _sample("cjsg/eproc_segundo_grau.html").replace(b">EMENTA<", b">RESUMO<", 1)
    with pytest.raises(PaginaDoEprocInesperadaError, match="'RESUMO', que o juscraper não conhece"):
        ler_pagina(html)


def test_total_que_nao_bate_com_o_titulo_levanta():
    html = _sample("cjsg/eproc_segundo_grau.html").replace(b"34 documentos encontrados", b"35 documentos encontrados")
    with pytest.raises(PaginaDoEprocInesperadaError, match="não bate com o título"):
        ler_pagina(html)


# ---------- cjsg e cjpg com fonte="eproc" ----------------------------------


@responses.activate
def test_cjsg_no_colegio_recursal(tjsp):
    busca = BuscaNoEproc((ORIGEM_COLEGIO_RECURSAL,), "plano de saúde", tipo_documento=TIPO_ACORDAO)
    _responder("cjsg/eproc_colegio_recursal.html", corpo=corpo_da_busca(busca, Periodo(DIA, date(2026, 12, 5))))
    df = tjsp.cjsg(fonte="eproc", **COLEGIO)
    assert len(responses.calls) == 1
    assert len(df) == df["id_jurisprudencia"].nunique() == 38
    assert set(df.columns) >= COLUNAS_CJSG
    assert set(df["fonte"]) == {"eproc"}
    assert set(df["instancia"]) == {"turma_recursal"}
    # As datas saem em ``date``, como as do eSAJ (#1272).
    assert {type(d) for d in df["data_julgamento"]} == {date}
    assert {type(d) for d in df["data_publicacao"]} == {date}


@responses.activate
def test_cjsg_no_segundo_grau_com_monocraticas(tjsp):
    busca = BuscaNoEproc((ORIGEM_SEGUNDO_GRAU,), "usucapião", tipo_documento="2")
    _responder("cjsg/eproc_segundo_grau.html", corpo=corpo_da_busca(busca, Periodo(DIA, DIA)))
    df = tjsp.cjsg("usucapião", fonte="eproc", tipo_decisao="monocratica", turmas_recursais=False, **DATAS_DO_DIA)
    assert len(df) == 34
    assert set(df["instancia"]) == {"segundo_grau"}


@responses.activate
def test_cjsg_no_padrao_pede_as_duas_origens_e_diz_de_qual_e_cada_linha(tjsp):
    busca = BuscaNoEproc((ORIGEM_SEGUNDO_GRAU, ORIGEM_COLEGIO_RECURSAL), "overbooking", tipo_documento=TIPO_ACORDAO)
    _responder("cjsg/eproc_duas_instancias.html", corpo=corpo_da_busca(busca, Periodo(DIA, date(2026, 12, 5))))
    df = tjsp.cjsg(
        "overbooking", fonte="eproc", data_julgamento_inicio="01/12/2026", data_julgamento_fim="05/12/2026",
    )
    assert _corpo_enviado(0)["selOrigem[]"] == [ORIGEM_SEGUNDO_GRAU, ORIGEM_COLEGIO_RECURSAL]
    assert set(df["instancia"]) == {"segundo_grau", "turma_recursal"}
    da_turma = df["orgao_julgador"].str.contains("Turma Recursal")
    assert (df["instancia"] == "turma_recursal").tolist() == da_turma.tolist()


def _com_sufixo(sufixo: bytes) -> None:
    pagina = _sample("cjsg/eproc_duas_instancias.html").replace(b"/SP", sufixo)
    responses.add(responses.POST, URL, body=pagina, content_type="text/html; charset=iso-8859-1")


@responses.activate
def test_o_sufixo_das_turmas_da_fazenda_e_do_colegio_recursal(tjsp):
    _com_sufixo(b"/EF")
    df = tjsp.cjsg("overbooking", fonte="eproc", paginas=1, **DATAS_DO_DIA)
    assert df["instancia"].value_counts().to_dict() == {"turma_recursal": 6, "segundo_grau": 5}


@responses.activate
def test_sufixo_desconhecido_deixa_a_instancia_vazia_com_aviso(tjsp):
    _com_sufixo(b"/XX")
    with pytest.warns(UserWarning, match="6 de 11 decisões saem com 'instancia' vazia"):
        df = tjsp.cjsg("overbooking", fonte="eproc", paginas=1, **DATAS_DO_DIA)
    assert df["instancia"].isna().sum() == 6


@responses.activate
def test_cjpg_usa_os_nomes_do_esaj(tjsp):
    busca = BuscaNoEproc((ORIGEM_PRIMEIRO_GRAU,), "usucapião")
    _responder("cjpg/eproc_resultados.html", corpo=corpo_da_busca(busca, Periodo(DIA, DIA)))
    df = tjsp.cjpg("usucapião", fonte="eproc", **DATAS_DO_DIA)
    assert len(df) == 49
    assert set(df.columns) >= COLUNAS_CJPG
    assert not {"vara", "ementa", "relator_para_acordao", "instancia"} & set(df.columns)
    assert df["orgao_julgador"].iloc[0] == "2ª Vara da Comarca de Itapecerica da Serra"
    assert {type(d) for d in df["data_julgamento"]} == {date}


@responses.activate
def test_cjpg_pelo_numero_do_processo(tjsp):
    busca = BuscaNoEproc((ORIGEM_PRIMEIRO_GRAU,), processo="6100002-17.2026.8.26.0404")
    _responder("cjpg/eproc_numero_sem_link.html", corpo=corpo_da_busca(busca, Periodo(DIA, DIA)))
    df = tjsp.cjpg(fonte="eproc", id_processo=" 6100002-17.2026.8.26.0404 ", **DATAS_DO_DIA)
    assert df["processo"].tolist() == ["6100002-17.2026.8.26.0404"]


@responses.activate
def test_busca_vazia_traz_as_colunas(tjsp):
    _responder("cjpg/eproc_sem_resultados.html")
    df = tjsp.cjpg("xyzzyqwertyuiop", fonte="eproc", **DATAS_DO_DIA)
    assert df.empty
    assert set(df.columns) >= COLUNAS_CJPG


@responses.activate
def test_inicio_antes_do_eproc_vai_ao_primeiro_dia_dele(tjsp):
    _responder("cjpg/eproc_sem_resultados.html")
    tjsp.cjpg("xyzzyqwertyuiop", fonte="eproc", data_julgamento_inicio="01/01/2020", data_julgamento_fim="01/12/2026")
    assert _corpo_enviado(0)["dtDecisaoInicio"] == ["01/01/2025"]


@responses.activate(registry=OrderedRegistry)
def test_busca_acima_de_100_parte_por_data_e_por_orgao(tjsp):
    _responder_divisao()
    df = tjsp.cjsg(fonte="eproc", **DIVISAO)
    assert len(df) == df["id_jurisprudencia"].nunique() == 200
    assert [(_corpo_enviado(i)["dtDecisaoInicio"], _corpo_enviado(i)["dtDecisaoFim"]) for i in range(3)] == [
        (["01/12/2026"], ["02/12/2026"]), (["01/12/2026"], ["01/12/2026"]), (["02/12/2026"], ["02/12/2026"]),
    ]
    orgaos = ler_pagina(_sample("cjsg/eproc_divisao_03.html")).facetas["des_orgao"]
    lotes = [_corpo_enviado(i)["ckbFiltrodes_orgao[]"] for i in (3, 4)]
    assert sorted(valor for lote in lotes for valor in lote) == sorted(orgaos)
    assert [sum(orgaos[valor] for valor in lote) for lote in lotes] == [99, 23]


@responses.activate(registry=OrderedRegistry)
def test_retomada_nao_pede_de_novo_o_que_concluiu(tjsp, tmp_path):
    _responder_divisao()
    pasta = tmp_path / "coleta"
    primeira = tjsp.cjsg(fonte="eproc", retomada=str(pasta), **DIVISAO)
    assert len(responses.calls) == 5
    assert (pasta / "eproc" / BANCO).is_file()
    segunda = tjsp.cjsg(fonte="eproc", retomada=str(pasta), **DIVISAO)
    assert len(responses.calls) == 5
    assert sorted(segunda["id_jurisprudencia"]) == sorted(primeira["id_jurisprudencia"])


def _no_dia(mocker, dia: datetime) -> None:
    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ARG003 - assinatura de datetime.now
            return dia

    mocker.patch("juscraper.utils.params.datetime", _Relogio)


@responses.activate
def test_retomada_sem_fim_em_outro_dia_repete_a_mesma_busca(tjsp, mocker, tmp_path):
    pasta = str(tmp_path / "coleta")
    busca: dict[str, Any] = {
        "pesquisa": "plano de saúde", "segundo_grau": False, "data_julgamento_inicio": "01/12/2026",
    }
    _no_dia(mocker, datetime(2026, 12, 5, 12, tzinfo=UTC))
    _responder("cjsg/eproc_colegio_recursal.html")
    with pytest.warns(UserWarning, match="05/12/2026"):
        primeira = tjsp.cjsg(fonte="eproc", retomada=pasta, **busca)
    assert _corpo_enviado(0)["dtDecisaoFim"] == ["05/12/2026"]
    _no_dia(mocker, datetime(2026, 12, 6, 12, tzinfo=UTC))
    with pytest.warns(UserWarning, match="primeira sessão desta retomada"):
        segunda = tjsp.cjsg(fonte="eproc", retomada=pasta, **busca)
    assert len(responses.calls) == 1
    assert len(segunda) == len(primeira) == 38


@responses.activate
def test_pasta_de_retomada_so_do_esaj_e_recusada(tjsp, tmp_path):
    pasta = tmp_path / "coleta"
    pasta.mkdir()
    (pasta / BANCO).touch()
    with pytest.raises(PastaRecusadaError, match="fonte='esaj'"):
        tjsp.cjsg(fonte="eproc", retomada=str(pasta), **COLEGIO)
    assert len(responses.calls) == 0


@responses.activate
def test_pasta_da_0_7_0_continua_o_colegio_e_recusa_o_padrao_novo(tjsp, tmp_path):
    """A 0.7.0 gravava ``baixar_sg``, com uma instância por busca."""
    pasta = tmp_path / "coleta"
    _responder("cjsg/eproc_colegio_recursal.html")
    antes = tjsp.cjsg(fonte="eproc", retomada=str(pasta), **COLEGIO)
    gravar_instancia_como_a_0_7_0(pasta / "eproc", nome="baixar_sg", valor=False)

    with pytest.raises(PastaRecusadaError, match=r"diferem: segundo_grau \(False na pasta, True agora\)"):
        tjsp.cjsg(fonte="eproc", retomada=str(pasta), **{**COLEGIO, "segundo_grau": True})
    depois = tjsp.cjsg(fonte="eproc", retomada=str(pasta), **COLEGIO)

    assert len(responses.calls) == 1
    assert len(depois) == len(antes) == 38


@responses.activate
@pytest.mark.parametrize("fonte", ["eproc", "ambos"])
def test_baixar_sg_nas_duas_fontes_avisa_uma_vez_e_faz_a_mesma_busca(tjsp, mocker, fonte):
    esaj = mocker.patch.object(EsajSearchScraper, "_executar_busca", return_value=TotalDeResultados(5))
    _responder("cjsg/eproc_colegio_recursal.html")
    antiga = {**{k: v for k, v in COLEGIO.items() if k != "segundo_grau"}, "baixar_sg": False}
    with pytest.warns(DeprecationWarning, match=r"use segundo_grau=False") as avisos:
        total = tjsp.cjsg(fonte=fonte, count_only=True, **antiga)
    assert total == (38 if fonte == "eproc" else 43)
    assert _corpo_enviado(0)["selOrigem[]"] == [ORIGEM_COLEGIO_RECURSAL]
    assert esaj.call_count == (fonte == "ambos")
    assert [a.filename for a in avisos if a.category is DeprecationWarning] == [__file__]


@responses.activate
def test_as_duas_instancias_desligadas_sao_recusadas_antes_do_pedido(tjsp):
    with pytest.raises(ValidationError, match="não podem ser False ao mesmo tempo"):
        tjsp.cjsg(fonte="eproc", **{**COLEGIO, "turmas_recursais": False})
    assert len(responses.calls) == 0


@responses.activate
def test_paginas_1_traz_as_100_primeiras(tjsp):
    _responder("cjsg/eproc_divisao_01.html")
    df = tjsp.cjsg(fonte="eproc", paginas=1, **DIVISAO)
    assert len(responses.calls) == 1
    assert len(df) == 100


@responses.activate
def test_sem_divisao_traz_as_100_primeiras_com_aviso(tjsp):
    _responder("cjsg/eproc_divisao_01.html")
    with pytest.warns(UserWarning, match="TJSP eproc"):
        df = tjsp.cjsg(fonte="eproc", auto_chunk=False, **DIVISAO)
    assert len(df) == 100


@responses.activate
def test_paginas_alem_da_primeira_e_recusada_antes_do_pedido(tjsp):
    with pytest.raises(ValueError, match="TJSP eproc: o portal só entrega a primeira página"):
        tjsp.cjsg(fonte="eproc", paginas=2, **DIVISAO)
    assert len(responses.calls) == 0


@responses.activate
def test_ambos_com_paginas_alem_da_primeira_e_recusado_antes_do_esaj(tjsp, mocker):
    esaj = mocker.patch.object(EsajSearchScraper, "_executar_busca")
    with pytest.raises(ValueError, match="TJSP eproc"):
        tjsp.cjsg(fonte="ambos", paginas=2, **DIVISAO)
    esaj.assert_not_called()
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize("paginas", [1, None])
def test_fim_antes_do_eproc_nao_pede(tjsp, paginas):
    df = tjsp.cjpg(
        "usucapião", fonte="eproc", paginas=paginas,
        data_julgamento_inicio="01/01/2020", data_julgamento_fim="31/12/2024",
    )
    assert df.empty
    assert len(responses.calls) == 0


@responses.activate
def test_count_only_e_um_pedido_de_10(tjsp):
    _responder("cjsg/eproc_colegio_recursal.html")
    assert tjsp.cjsg(fonte="eproc", count_only=True, **COLEGIO) == 38
    assert _corpo_enviado(0)["selTamanhoPagina"] == ["10"]


# ---------- recusas antes da rede --------------------------------------------


@responses.activate
@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_fonte_invalida_e_recusada(tjsp, metodo):
    with pytest.raises(ValueError, match="fonte"):
        getattr(tjsp, metodo)("dano moral", fonte="pje", **DATAS_DO_DIA)
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize("fonte", ["eproc", "ambos"])
@pytest.mark.parametrize(("metodo", "filtro"), [
    ("cjpg", {"classe": "8501"}), ("cjpg", {"assunto": "10433"}), ("cjpg", {"vara": "1-1"}),
    ("cjsg", {"classe": "1231"}), ("cjsg", {"assunto": "10433"}), ("cjsg", {"comarca": "100"}),
    ("cjsg", {"orgao_julgador": "0-1"}), ("cjsg", {"ementa": "dano"}),
    ("cjsg", {"relator": "14563"}), ("cjsg", {"juiz_prolator": "16575"}), ("cjpg", {"relator": "49342"}),
])
def test_filtro_so_do_esaj_e_recusado(tjsp, metodo, filtro, fonte):
    with pytest.raises(ValueError, match="só o eSAJ entende"):
        getattr(tjsp, metodo)("dano moral", fonte=fonte, **filtro, **datas_da_fonte(metodo, fonte, DATAS_DO_DIA))
    assert len(responses.calls) == 0


@responses.activate
@pytest.mark.parametrize(("metodo", "numero"), [("cjpg", "id_processo"), ("cjsg", "numero_recurso")])
def test_busca_no_eproc_sem_criterio_e_recusada_antes_do_pedido(tjsp, metodo, numero):
    for argumentos in ({}, {numero: "-"}):
        with pytest.raises(ValueError, match=rf"informe ao menos um de: pesquisa, {numero}.*desde 01/01/2025"):
            getattr(tjsp, metodo)("", fonte="eproc", **argumentos)
    assert len(responses.calls) == 0


@responses.activate
def test_lote_sobre_tabela_do_esaj_sem_coluna_continua_recusado(tjsp):
    tabela = pd.DataFrame({"processo": ["1"], "cd_acordao": ["1"], "fonte": ["esaj"]})
    with pytest.raises(ValueError, match="cd_foro"):
        tjsp.baixar_acordaos(tabela)
    assert len(responses.calls) == 0


@responses.activate
def test_cjsg_do_esaj_nao_poe_o_user_agent_de_chrome_na_sessao(tjsp):
    """O ``User-Agent`` de Chrome do ``cjsg`` do eSAJ vai só aos pedidos dele; a sessão do raspador não muda."""
    esaj = "https://esaj.tjsp.jus.br/cjsg"
    responses.add(responses.POST, f"{esaj}/resultadoCompleta.do", body=_sample("cjsg/post_initial.html"))
    responses.add(responses.GET, f"{esaj}/trocaDePagina.do", body=_sample("cjsg/results_normal_page_01.html"))
    _responder("cjsg/eproc_divisao_01.html")
    sessao = dict(tjsp.session.headers)

    tjsp.cjsg("dano moral", paginas=1)
    tjsp.cjsg(fonte="eproc", paginas=1, **DIVISAO)

    agentes = [chamada.request.headers["User-Agent"] for chamada in responses.calls]
    assert ["Chrome/" in agente for agente in agentes] == [True, True, False]
    assert agentes[2] == USER_AGENT_DO_JUSCRAPER
    assert dict(tjsp.session.headers) == sessao


@responses.activate
def test_eproc_manda_o_user_agent_do_juscraper_qualquer_que_seja_o_da_sessao(tjsp):
    """O ``User-Agent`` de navegador posto na sessão por quem usa não chega ao eproc, que fecharia a conexão."""
    _responder("cjsg/eproc_divisao_01.html")
    tjsp.session.headers["User-Agent"] = "Mozilla/5.0 Chrome/143.0.0.0"
    tjsp.cjsg(fonte="eproc", paginas=1, **DIVISAO)
    assert responses.calls[0].request.headers["User-Agent"] == USER_AGENT_DO_JUSCRAPER


# ---------- fonte="ambos" ----------------------------------------------------


@responses.activate
def test_ambos_junta_as_duas_fontes_sem_tirar_repetidas(tjsp, mocker):
    do_esaj = pd.DataFrame({"processo": ["1000000-00.2026.8.26.0100"], "cd_acordao": ["1"]})
    mocker.patch.object(EsajSearchScraper, "_executar_busca", return_value=do_esaj)
    _responder("cjsg/eproc_colegio_recursal.html")
    df = tjsp.cjsg(fonte="ambos", **COLEGIO)
    assert len(df) == 39
    assert df["fonte"].value_counts().to_dict() == {"eproc": 38, "esaj": 1}
    assert {"cd_acordao", "id_jurisprudencia"} <= set(df.columns)


@responses.activate
def test_ambos_soma_as_contagens(tjsp, mocker):
    mocker.patch.object(EsajSearchScraper, "_executar_busca", return_value=TotalDeResultados(5))
    _responder("cjsg/eproc_colegio_recursal.html")
    assert tjsp.cjsg(fonte="ambos", count_only=True, **COLEGIO) == 43


@responses.activate
def test_ambos_com_retomada_usa_as_subpastas(tjsp, mocker, tmp_path):
    esaj = mocker.patch.object(
        EsajSearchScraper, "_executar_busca", return_value=pd.DataFrame({"cd_acordao": ["1"]}),
    )
    _responder("cjsg/eproc_colegio_recursal.html")
    pasta = tmp_path / "coleta"
    tjsp.cjsg(fonte="ambos", retomada=str(pasta), **COLEGIO)
    assert esaj.call_args.args[1].retomada == pasta / "esaj"
    assert (pasta / "eproc" / BANCO).is_file()


def _responder_ao_esaj(get: str | None, *, status: int = 200) -> None:
    """O ``POST`` da busca do cjsg do eSAJ e o ``GET`` da página 1 (``get=None``: corpo vazio)."""
    responses.add(
        responses.POST, f"{CJSG_DO_ESAJ}/resultadoCompleta.do",
        body=_sample("cjsg/post_initial.html"), content_type="text/html; charset=latin-1",
    )
    responses.add(
        responses.GET, f"{CJSG_DO_ESAJ}/trocaDePagina.do", body=b"" if get is None else _sample(get),
        status=status, content_type="text/html; charset=latin-1",
    )


@responses.activate
def test_ambos_com_retomada_em_outro_dia_cobre_o_mesmo_intervalo_nas_duas_fontes(tjsp, mocker, tmp_path):
    """O fim aberto é um só: o da subpasta ``esaj``, também na parte do eproc que a primeira sessão não alcançou."""
    pasta = tmp_path / "coleta"
    busca: dict[str, Any] = {
        "pesquisa": "plano de saúde", "segundo_grau": False, "data_julgamento_inicio": "01/11/2026",
    }
    _no_dia(mocker, datetime(2026, 12, 1, 12, tzinfo=UTC))
    _responder_ao_esaj(None, status=404)
    with pytest.warns(UserWarning, match="01/12/2026"), pytest.raises(Exception):  # noqa: B017, PT011 - a falha do eSAJ sobe como veio
        tjsp.cjsg(fonte="ambos", retomada=str(pasta), **busca)
    assert (pasta / "esaj" / BANCO).is_file()
    assert not (pasta / "eproc").exists()  # o eproc não começou: a parte do eSAJ parou antes
    responses.reset()

    _no_dia(mocker, datetime(2026, 12, 2, 12, tzinfo=UTC))
    _responder_ao_esaj("cjsg/numero_recurso.html")
    _responder("cjsg/eproc_colegio_recursal.html")
    with (
        pytest.warns(UserWarning, match="fora do intervalo pedido"),  # o da data mostrada fora do intervalo, do sample
        pytest.warns(UserWarning, match="primeira sessão desta retomada"),
    ):
        df = tjsp.cjsg(fonte="ambos", retomada=str(pasta), **busca)

    no_esaj = [
        corpo_enviado(call.request) for call in responses.calls
        if call.request.method == "POST" and str(call.request.url).startswith(CJSG_DO_ESAJ)
    ]
    no_eproc = [call for call in responses.calls if call.request.url == URL]
    assert no_esaj
    assert all("01%2F12%2F2026" in corpo for corpo in no_esaj)
    assert parse_qs(str(no_eproc[0].request.body), keep_blank_values=True)["dtDecisaoFim"] == ["01/12/2026"]
    assert set(df["fonte"]) == {"esaj", "eproc"}


def _ambos_desde_novembro(metodo: str) -> dict[str, Any]:
    return datas_da_fonte(metodo, "ambos", {"data_julgamento_inicio": "01/11/2026"})


@pytest.mark.parametrize("busca", [("cjpg", "cd_documento"), ("cjsg", "cd_acordao")], ids=["cjpg", "cjsg"])
@pytest.mark.parametrize("com_retomada", [False, True], ids=["sem-retomada", "com-retomada"])
def test_ambos_sem_data_fim_emite_aviso_do_fim_aberto_uma_vez(tjsp, mocker, tmp_path, busca, com_retomada):
    """TJSP ``fonte="ambos"`` sem ``data_julgamento_fim`` valida uma vez e emite um único aviso do fim aberto."""
    metodo, chave = busca
    _no_dia(mocker, datetime(2026, 12, 1, 12, tzinfo=UTC))
    mocker.patch.object(TJSPScraper, f"_{metodo}_baixar", return_value=str(tmp_path / "esaj"))
    mocker.patch.object(TJSPScraper, f"_{metodo}_parse", return_value=pd.DataFrame({chave: ["0"]}))
    mocker.patch.object(TJSPScraper, "_buscar_no_eproc", return_value=pd.DataFrame({"id_jurisprudencia": ["y"]}))
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")
    extras: dict[str, Any] = {"retomada": str(tmp_path / "coleta")} if com_retomada else {}

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        getattr(tjsp, metodo)("plano de saúde", fonte="ambos", **_ambos_desde_novembro(metodo), **extras)

    abertos = [str(aviso.message) for aviso in avisos if "data_julgamento_fim" in str(aviso.message)]
    assert len(abertos) == 1
    assert "01/12/2026" in abertos[0]


@pytest.mark.parametrize("metodo", ["cjpg", "cjsg"])
def test_ambos_count_only_e_download_sem_data_fim_avisam_uma_vez(tjsp, mocker, tmp_path, metodo):
    """``count_only=True`` e ``*_download`` com ``fonte="ambos"`` sem fim também validam e avisam uma única vez."""
    _no_dia(mocker, datetime(2026, 12, 1, 12, tzinfo=UTC))
    mocker.patch.object(TJSPScraper, f"_{metodo}_count_only", return_value=2)
    mocker.patch.object(TJSPScraper, "_contar_no_eproc", return_value=TotalDeResultados(3))
    mocker.patch.object(TJSPScraper, f"_{metodo}_baixar", return_value=str(tmp_path / "esaj"))
    mocker.patch.object(TJSPScraper, "_baixar_no_eproc", return_value=[])

    with warnings.catch_warnings(record=True) as avisos_count:
        warnings.simplefilter("always")
        total = getattr(tjsp, metodo)(
            "plano de saúde", fonte="ambos", paginas=1, count_only=True, **_ambos_desde_novembro(metodo),
        )
    assert total == 5
    abertos_count = [str(a.message) for a in avisos_count if "data_julgamento_fim" in str(a.message)]
    assert len(abertos_count) == 1
    assert sum("paginas é ignorado" in str(a.message) for a in avisos_count) == 1

    with warnings.catch_warnings(record=True) as avisos_dl:
        warnings.simplefilter("always")
        getattr(tjsp, f"{metodo}_download")(
            "plano de saúde", fonte="ambos", diretorio=tmp_path, **_ambos_desde_novembro(metodo),
        )
    abertos_dl = [str(a.message) for a in avisos_dl if "data_julgamento_fim" in str(a.message)]
    assert len(abertos_dl) == 1


@pytest.mark.parametrize("fonte", ["esaj", "ambos"])
def test_auto_chunk_nao_muda_a_identidade_da_pasta_do_esaj(tjsp, mocker, tmp_path, fonte):
    """A mesma busca, com e sem ``auto_chunk=False``, retoma a mesma pasta: o eSAJ tira o flag antes do schema."""
    baixar = mocker.patch.object(TJSPScraper, "_cjpg_baixar", return_value=str(tmp_path / "esaj"))
    mocker.patch.object(TJSPScraper, "_cjpg_parse", return_value=pd.DataFrame({"cd_documento": ["0"]}))
    mocker.patch.object(TJSPScraper, "_buscar_no_eproc", return_value=pd.DataFrame({"id_jurisprudencia": ["y"]}))
    pasta = str(tmp_path / "coleta")
    datas = datas_da_fonte("cjpg", fonte, DATAS_DO_DIA)

    tjsp.cjpg("usucapião", fonte=fonte, retomada=pasta, auto_chunk=False, **datas)
    tjsp.cjpg("usucapião", fonte=fonte, retomada=pasta, **datas)  # sem PastaRecusadaError

    assert [chamada.args[0].auto_chunk for chamada in baixar.call_args_list] == [True, True]


def test_ambos_preserva_max_passadas_e_recusa_janela_longa_sem_auto_chunk(tjsp, mocker, tmp_path):
    """``_entrada_do_esaj`` preserva campos ``exclude=True`` e o limite de 1 ano sem ``auto_chunk`` segue valendo."""
    baixar = mocker.patch.object(TJSPScraper, "_cjpg_baixar", return_value=str(tmp_path / "esaj"))
    mocker.patch.object(TJSPScraper, "_cjpg_parse", return_value=pd.DataFrame({"cd_documento": ["0"]}))
    mocker.patch.object(TJSPScraper, "_buscar_no_eproc", return_value=pd.DataFrame({"id_jurisprudencia": ["y"]}))
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")

    datas = datas_da_fonte("cjpg", "ambos", DATAS_DO_DIA)
    tjsp.cjpg("usucapião", fonte="ambos", max_passadas=5, tentativas_no_zero=2, **datas)
    inp = baixar.call_args.args[0]
    assert inp.max_passadas == 5
    assert inp.tentativas_no_zero == 2

    with pytest.raises(ValueError, match="no máximo 1 ano"):
        tjsp.cjsg(
            "dano moral",
            fonte="ambos",
            auto_chunk=False,
            data_julgamento_inicio="01/01/2022",
            data_julgamento_fim="31/12/2024",
        )
    with pytest.raises(ValueError, match="no máximo 1 ano"):
        tjsp.cjsg_download(
            "dano moral",
            fonte="ambos",
            diretorio=tmp_path,
            data_julgamento_inicio="01/01/2022",
            data_julgamento_fim="31/12/2024",
        )


@pytest.mark.parametrize(("metodo", "chave"), [("cjpg", "cd_documento"), ("cjsg", "cd_acordao")])
@pytest.mark.parametrize("fonte", ["esaj", "ambos"])
def test_parte_do_esaj_nao_volta_ao_fonte(tjsp, mocker, metodo, chave, fonte):
    """As janelas, o download e a leitura do eSAJ vão aos ganchos privados da família, e não ao ``fonte`` do TJSP."""
    baixar = mocker.patch.object(TJSPScraper, f"_{metodo}_baixar", return_value="/fake/path")
    mocker.patch.object(
        TJSPScraper, f"_{metodo}_parse", side_effect=[pd.DataFrame({chave: [codigo]}) for codigo in ("0", "1")],
    )
    eproc = pd.DataFrame({"id_jurisprudencia": ["y"], "fonte": ["eproc"]})
    mocker.patch.object(TJSPScraper, "_buscar_no_eproc", return_value=eproc)
    despacho = mocker.spy(TJSPScraper, "_buscar_por_fonte")
    publicos = [mocker.spy(TJSPScraper, f"{metodo}_{passo}") for passo in ("download", "parse")]

    df = getattr(tjsp, metodo)(
        "dano moral",
        fonte=fonte,
        **datas_da_fonte(metodo, fonte, {"data_julgamento_inicio": "01/01/2023", "data_julgamento_fim": "30/06/2024"}),
    )

    assert baixar.call_count == 2  # uma por janela
    assert despacho.call_count == 1
    assert [publico.call_count for publico in publicos] == [0, 0]
    assert df["fonte"].value_counts().to_dict() == ({"esaj": 2} if fonte == "esaj" else {"esaj": 2, "eproc": 1})


# ---------- download em lote --------------------------------------------------


@pytest.mark.parametrize(("metodo", "busca", "sample", "n"), [
    ("baixar_acordaos_por_processo", "cjsg", "cjsg/eproc_colegio_recursal.html", 38),
    ("baixar_sentencas", "cjpg", "cjpg/eproc_resultados.html", 49),
])
@responses.activate
def test_lote_sobre_a_tabela_do_eproc_marca_cada_linha(tjsp, metodo, busca, sample, n):
    _responder(sample)
    tabela = getattr(tjsp, busca)("x", fonte="eproc", **DATAS_DO_DIA)
    with pytest.warns(UserWarning, match=f"{n} download"):
        lote = getattr(tjsp, metodo)(tabela)
    assert lote["motivo_falha"].tolist() == ["entrada_invalida"] * n
    assert len(responses.calls) == 1


@responses.activate
def test_acordaos_por_processo_de_ambos_baixa_so_a_linha_do_esaj(tjsp, mocker):
    """A linha do eproc tem ``processo`` e ``data_julgamento``, mas não vai à consulta do eSAJ."""
    baixar = mocker.patch.object(TJSPScraper, "_baixar_acordao_por_processo", return_value="acordao.pdf")
    tabela = pd.DataFrame({
        "processo": ["1000000-00.2024.8.26.0100", "4007440-32.2025.8.26.0477"],
        "data_julgamento": ["10/12/2026", "10/12/2026"],
        "fonte": ["esaj", "eproc"],
    })
    with pytest.warns(UserWarning, match="4007440-32.2025.8.26.0477: entrada_invalida"):
        lote = tjsp.baixar_acordaos_por_processo(tabela)
    assert lote["caminho_acordao"].tolist() == ["acordao.pdf", None]
    assert lote["motivo_falha"].tolist() == [None, "entrada_invalida"]
    baixar.assert_called_once_with(
        DecisaoDaLinha("1000000-00.2024.8.26.0100", date(2026, 12, 10)), None, {}
    )
    assert len(responses.calls) == 0


# ---------- download e parse --------------------------------------------------


@responses.activate
def test_download_e_parse_do_eproc(tjsp, tmp_path):
    _responder("cjsg/eproc_colegio_recursal.html")
    pasta = Path(tjsp.cjsg_download(fonte="eproc", diretorio=tmp_path, **COLEGIO))
    assert [arquivo.parent.name for arquivo in pasta.rglob("*.html")] == ["eproc"]
    df = tjsp.cjsg_parse(pasta)
    assert len(df) == 38
    assert set(df["fonte"]) == {"eproc"}


@responses.activate
def test_download_e_parse_de_ambos(tjsp, mocker, tmp_path):
    def baixar_no_esaj(_self, _inp, _retomada, diretorio=None):
        Path(diretorio).mkdir(parents=True)
        return str(diretorio)

    mocker.patch.object(EsajCjpgScraper, "_cjpg_baixar", autospec=True, side_effect=baixar_no_esaj)
    mocker.patch.object(EsajCjpgScraper, "_cjpg_parse", return_value=pd.DataFrame({"processo": ["x"]}))
    _responder("cjpg/eproc_resultados.html")
    datas = datas_da_fonte("cjpg", "ambos", DATAS_DO_DIA)
    pasta = Path(tjsp.cjpg_download("usucapião", fonte="ambos", diretorio=tmp_path, **datas))
    assert sorted(p.name for p in pasta.iterdir()) == ["eproc", "esaj"]
    df = tjsp.cjpg_parse(pasta)
    assert df["fonte"].value_counts().to_dict() == {"eproc": 49, "esaj": 1}


@responses.activate
def test_parse_da_subpasta_do_eproc_passada_direto(tjsp, tmp_path):
    _responder("cjsg/eproc_colegio_recursal.html")
    pasta = Path(tjsp.cjsg_download(fonte="eproc", diretorio=tmp_path, **COLEGIO))
    assert len(tjsp.cjsg_parse(pasta / "eproc")) == 38
    renomeada = (pasta / "eproc").rename(tmp_path / "respostas")
    assert len(tjsp.cjsg_parse(renomeada)) == 38
    retomada = tmp_path / "coleta"
    tjsp.cjsg(fonte="eproc", retomada=str(retomada), **COLEGIO)
    assert len(tjsp.cjsg_parse((retomada / "eproc").rename(tmp_path / "outra"))) == 38


def test_parse_da_pasta_do_esaj_continua_como_antes(tjsp, mocker, tmp_path):
    mocker.patch.object(EsajCjpgScraper, "_cjpg_parse", return_value=pd.DataFrame({"processo": ["x"]}))
    df = tjsp.cjpg_parse(tmp_path)
    assert df.to_dict("records") == [{"processo": "x", "fonte": "esaj"}]
