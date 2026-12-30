"""Contratos offline do ``cposg``, e do 2º grau do ``vinculos``, no TJAC, TJAL, TJAM, TJCE e TJMS.

As páginas são reais: as do TJAC e do TJAM saíram da captura do acórdão, e as dos outros, de
``tests/fixtures/capture/_esaj_cposg.py``. Juntas, cobrem o que varia na família: a busca que abre o processo, o
modal de incidentes e a listagem; as movimentações na própria página e à parte. O que é comum ao TJSP (novas
tentativas, páginas recusadas, pasta de download) está em ``tests/tjsp/``.
"""
from __future__ import annotations

from datetime import date

import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.courts._esaj.tentativas import TENTATIVAS
from juscraper.courts._esaj.vinculos_cposg import linhas_das_paginas_do_cposg
from tests._esaj._cpopg_familia_contract import registrar_busca, trocar_o_recaptcha
from tests._esaj._cposg_familia_contract import PROCESSOS, registrar_cposg, registrar_sem_cposg, url_cposg
from tests._helpers import linhas_com_none, load_sample, params_enviados, rotas_enviadas, trocar
from tests.fixtures.capture._esaj_cpopg import cnj_ficticio

pytestmark = pytest.mark.usefixtures("pausas")

TRIBUNAIS = pytest.mark.parametrize("sigla", sorted(PROCESSOS))
BUSCA = "Resultado da busca pelo número"
SECAO = "Incidentes, ações incidentais, recursos e execuções de sentenças"
AJAX = "carregarMovimentacoesAjax.do"

#: ``cd_processo``, ``processo``, ``classe`` e quantas movimentações tem cada linha do número pedido.
LINHAS: dict[str, list[tuple[str, str, str, int]]] = {
    "tjac": [
        ("P00001DDY0000", "1000687-53.2023.8.01.0000", "Agravo de Instrumento", 48),
        ("P00001DDY12KW", "1000687-53.2023.8.01.0000", "Agravo Regimental Cível", 20),
    ],
    "tjal": [
        ("P0000BOEZ0000", "0741201-23.2025.8.02.0001", "Apelação Cível", 42),
        ("P0000BOEZ12KW", "0741201-23.2025.8.02.0001", "Embargos de Declaração Cível", 28),
    ],
    "tjam": [
        ("P00008GJO0000", "0627605-27.2013.8.04.0001", "Apelação Cível", 74),
        ("P00009K2Y0000", "0003270-78.2022.8.04.0000", "Agravo Interno Cível", 37),
        ("P0000A5F40000", "0010407-14.2022.8.04.0000", "Embargos de Declaração Cível", 26),
    ],
    "tjce": [
        ("P000005R30000", "0000353-76.2005.8.06.0178", "Apelação Cível", 58),
        ("P0000BK350000", "0000353-76.2005.8.06.0178", "Apelação Cível", 128),
    ],
    "tjms": [("P0000AJIT0000", "0000070-70.2002.8.12.0023", "Apelação Cível", 29)],
}

#: Os pedidos da consulta: a página que já traz as movimentações dispensa os de ``AJAX``.
PEDIDOS = {
    "tjac": ["search.do", *["show.do"] * 2],
    "tjal": ["search.do", *["show.do"] * 2, *[AJAX] * 15],
    "tjam": ["search.do", *["show.do"] * 3],
    "tjce": ["search.do", *["show.do"] * 2],
    "tjms": ["search.do", *[AJAX] * 6],
}

#: ``sentido``, ``processo_vinculado``, ``id_vinculado`` e ``relacao`` de cada vínculo que o 2º grau traz. O recurso
#: dentro do recurso sai da seção da página, que tem a data dele, e só com o código, como no TJSP.
VINCULOS: dict[str, list[tuple[str, str | None, str | None, str]]] = {
    "tjac": [
        ("principal", "0700186-57.2023.8.01.0006", None, "Números de 1ª Instância"),
        ("derivado", None, "P00001DDY12KW", SECAO),
    ],
    "tjal": [
        ("derivado", "0741201-23.2025.8.02.0001", "P0000BOEZ0000", BUSCA),
        ("derivado", None, "P0000BOEZ12KW", SECAO),
    ],
    # Aqui os recursos dentro do recurso têm número próprio, que a seção põe entre parênteses.
    "tjam": [
        ("derivado", "0627605-27.2013.8.04.0001", "P00008GJO0000", BUSCA),
        ("derivado", "0003270-78.2022.8.04.0000", "P00009K2Y0000", SECAO),
        ("relacionado", "0010407-14.2022.8.04.0000", "P0000A5F40000", BUSCA),
    ],
    # A busca lista só as duas apelações; os embargos e o agravo interno, só a seção da segunda.
    "tjce": [
        ("derivado", "0000353-76.2005.8.06.0178", "P000005R30000", BUSCA),
        ("derivado", "0000353-76.2005.8.06.0178", "P0000BK350000", BUSCA),
        ("derivado", None, "P0000BK3512KW", SECAO),
        ("derivado", None, "P0000BK3512KX", SECAO),
    ],
    # A página cita também o número antigo do próprio processo (023020000700), que não é vínculo.
    "tjms": [("derivado", "0000070-70.2002.8.12.0023", "P0000AJIT0000", BUSCA)],
}


def _fora_do_tribunal(sigla: str) -> str:
    """Um número que ``sigla`` não tem."""
    return cnj_ficticio(9999999, 2024, PROCESSOS[sigla].cnj.split(".")[3], "0001")


@TRIBUNAIS
@responses.activate
def test_cposg_le_cada_processo_da_busca(sigla, tmp_path):
    cnj = registrar_cposg(sigla)

    tabela = jus.scraper(sigla, download_path=str(tmp_path)).cposg(cnj)

    assert [
        (linha["cd_processo"], linha["processo"], linha["classe"], len(linha["movimentacoes"]))
        for linha in tabela.to_dict("records")
    ] == LINHAS[sigla]
    assert set(tabela["id_cnj"]) == {cnj}
    assert tabela["motivo_falha"].tolist() == [None] * len(tabela)
    assert tabela[["relator", "orgao_julgador", "origem"]].notna().all(axis=None)
    assert all(isinstance(mov["data"], date) for movs in tabela["movimentacoes"] for mov in movs)
    assert sorted(rotas_enviadas()) == sorted(PEDIDOS[sigla])
    assert not list(tmp_path.rglob("*.html"))


@TRIBUNAIS
@pytest.mark.parametrize("com_retomada", [False, True])
@responses.activate
def test_numero_que_nao_existe_e_consulta_que_falha_saem_diferentes(sigla, com_retomada, tmp_path):
    """O portal que diz não ter o número dá ``nao_encontrado``; o que não respondeu, ``conexao``."""
    cnj, ausente = registrar_cposg(sigla), _fora_do_tribunal(sigla)
    registrar_sem_cposg(sigla, ausente)
    sem_resposta = cnj_ficticio(1, 2024, cnj.split(".")[3], "0001")
    # Registrada por último, sem conferir o número: só o que as outras não casam cai nela.
    responses.add(responses.GET, f"{url_cposg(sigla)}search.do", body=requests.ConnectionError("recusada"))
    raspador = jus.scraper(sigla, download_path=str(tmp_path / "download"))

    with pytest.warns(UserWarning, match=rf"^{sigla.upper()}Scraper\.cposg: 2 consulta"):
        tabela = raspador.cposg(
            [cnj, ausente, sem_resposta], retomada=tmp_path / "pasta" if com_retomada else None,
        )

    lidas = [(cnj, None)] * len(LINHAS[sigla])
    assert [(linha["id_cnj"], linha["motivo_falha"]) for linha in linhas_com_none(tabela)] == [
        *lidas, (ausente, "nao_encontrado"), (sem_resposta, "conexao"),
    ]


def _registrar_com_falha(sigla: str, rota: str, params: dict[str, str], vezes: int) -> str:
    """O número de ``sigla``, com HTTP 503 nas ``vezes`` primeiras respostas de ``rota`` a ``params``."""
    for _ in range(vezes):
        # Das respostas que casam com o pedido, o ``responses`` gasta a primeira registrada.
        responses.add(
            responses.GET, f"{url_cposg(sigla)}{rota}", status=503,
            match=[query_param_matcher(params, strict_match=False)],
        )
    return registrar_cposg(sigla)


def _pedidos_por_processo() -> list[tuple[str, str | list[str] | None]]:
    """``(rota, cdProcesso)`` de cada pedido, na ordem de envio; a busca não tem código."""
    consultas = [params_enviados(chamada.request) for chamada in responses.calls]
    codigos = [c.get("processo.codigo") or c.get("cdProcesso") for c in consultas]
    return list(zip(rotas_enviadas(), codigos, strict=True))


_BUSCA = ("search.do", None)


@pytest.mark.parametrize("vezes", [1, TENTATIVAS], ids=["passageira", "persistente"])
@responses.activate
def test_nova_tentativa_nao_reabre_a_pagina_que_ja_traz_as_movimentacoes(vezes, tmp_path):
    """O ``show.do`` que falha não faz pedir de novo os que vieram antes dele."""
    primeiro, segundo, ultimo = (("show.do", linha[0]) for linha in LINHAS["tjam"])
    cnj = _registrar_com_falha("tjam", "show.do", {"processo.codigo": ultimo[1]}, vezes)
    raspador = jus.scraper("tjam", download_path=str(tmp_path))

    if vezes < TENTATIVAS:
        raspador.cposg_download(cnj)
    else:
        with pytest.warns(UserWarning, match=f"{cnj}: "):
            raspador.cposg_download(cnj)

    novas = min(vezes, TENTATIVAS - 1)
    assert _pedidos_por_processo() == [_BUSCA, primeiro, segundo, ultimo, *[_BUSCA, ultimo] * novas]
    # Com um processo faltando, os outros não vão para a pasta.
    assert len(list(tmp_path.rglob("*.html"))) == (3 if vezes < TENTATIVAS else 0)


@responses.activate
def test_nova_tentativa_reabre_so_o_processo_sem_as_movimentacoes(tmp_path):
    """No TJAL, o processo que falhou nas movimentações passa de novo pelo ``show.do``, que elas exigem."""
    primeiro, segundo = (linha[0] for linha in LINHAS["tjal"])
    cnj = _registrar_com_falha("tjal", AJAX, {"cdProcesso": segundo}, 1)

    tabela = jus.scraper("tjal", download_path=str(tmp_path)).cposg(cnj)

    assert _pedidos_por_processo() == [
        _BUSCA, ("show.do", primeiro), ("show.do", segundo), *[(AJAX, primeiro)] * 9, (AJAX, segundo),
        _BUSCA, ("show.do", segundo), *[(AJAX, segundo)] * 6,
    ]
    assert [(linha["cd_processo"], len(linha["movimentacoes"])) for linha in tabela.to_dict("records")] == [
        (cd, movimentacoes) for cd, _, _, movimentacoes in LINHAS["tjal"]
    ]


@responses.activate
def test_nova_tentativa_do_vinculos_nao_reabre_pagina_nenhuma(tmp_path, mocker):
    """Sem as movimentações, a página do TJAL está completa ao sair do ``show.do``."""
    trocar_o_recaptcha(mocker)
    primeiro, segundo = (("show.do", linha[0]) for linha in LINHAS["tjal"])
    cnj = _registrar_com_falha("tjal", "show.do", {"processo.codigo": segundo[1]}, 1)
    registrar_busca("tjal", cnj, "cpopg/search_sem_informacoes.html")

    tabela = jus.scraper("tjal", download_path=str(tmp_path)).vinculos(cnj)

    do_segundo_grau = [
        pedido for pedido, chamada in zip(_pedidos_por_processo(), responses.calls, strict=True)
        if str(chamada.request.url).startswith(url_cposg("tjal"))
    ]
    assert do_segundo_grau == [_BUSCA, primeiro, segundo, _BUSCA, segundo]
    assert (tabela["fonte"] == "cposg").sum() == len(VINCULOS["tjal"])


@TRIBUNAIS
@responses.activate
def test_vinculos_traz_os_recursos_do_segundo_grau(sigla, tmp_path, mocker):
    trocar_o_recaptcha(mocker)
    cnj = registrar_cposg(sigla)
    registrar_busca(sigla, cnj, "cpopg/search_sem_informacoes.html")

    tabela = jus.scraper(sigla, download_path=str(tmp_path)).vinculos(cnj)

    linhas = linhas_com_none(tabela)
    assert [(linha["fonte"], linha["motivo_falha"]) for linha in linhas] == [
        ("cpopg", "nao_encontrado"), *[("cposg", None)] * len(VINCULOS[sigla]),
    ]
    colunas = ("sentido", "processo_vinculado", "id_vinculado", "relacao")
    assert [tuple(linha[coluna] for coluna in colunas) for linha in linhas[1:]] == VINCULOS[sigla]
    assert all(linha["tipo"] == "recurso" for linha in linhas if linha["sentido"] == "derivado")
    assert all(isinstance(linha["data"], date) for linha in linhas if linha["relacao"] == SECAO)
    assert AJAX not in rotas_enviadas()


def test_sem_vinculo_no_segundo_grau_fora_do_tjsp(tmp_path):
    """Os outros cinco dizem que não há recursos numa seção de outro título e com outra frase."""
    pagina = trocar(load_sample("tjsp", "cposg/vinculos_sem_nenhum.html"), "Subprocessos e Recursos", SECAO)
    pagina = trocar(
        pagina, "Não há subprocessos ou recursos vinculados",
        "Não há incidentes, ações incidentais, recursos ou execuções de sentenças vinculados",
    )
    arquivo = tmp_path / "pagina.html"
    arquivo.write_text(pagina, encoding="utf-8")

    linhas = linhas_das_paginas_do_cposg([arquivo], {"id_cnj": "2293941-83.2023.8.26.0000"})

    assert [linha["situacao"] for linha in linhas] == ["sem_vinculo"]


@responses.activate
def test_julgamento_gravado_em_rtf_sai_em_texto(tmp_path):
    """O TJMS mostra o código RTF no lugar da decisão."""
    assert r"{\rtf1" in load_sample("tjms", "cposg/search.html")

    tabela = jus.scraper("tjms", download_path=str(tmp_path)).cposg(registrar_cposg("tjms"))

    assert tabela.loc[0, "decisoes"] == [{
        "data": date(2008, 9, 30), "situacao": "Julgado",
        "decisao": "Por unanimidade negaram provimento ao recurso, nos termos do voto do Relator.",
    }]


_ABERTURA = '<div id="containerMovimentacoesAjax">'


def _registrar_busca(sigla: str, corpo: str) -> None:
    responses.add(
        responses.GET, f"{url_cposg(sigla)}search.do", body=corpo, content_type="text/html;charset=UTF-8",
        match=[query_param_matcher({"dePesquisaNuUnificado": PROCESSOS[sigla].cnj}, strict_match=False)],
    )


def _registrar_tjms_com(antes: str, depois: str) -> str:
    """O número do TJMS, com ``antes`` trocado por ``depois`` na página do processo que a busca abre."""
    _registrar_busca("tjms", trocar(load_sample("tjms", "cposg/search.html"), antes, depois))
    # A busca registrada antes ganha da gravada.
    return registrar_cposg("tjms")


@pytest.mark.parametrize(
    "abertura",
    [
        '<div class="x" id="containerMovimentacoesAjax">',
        "<div id='containerMovimentacoesAjax'>",
        f"{_ABERTURA}<span>Carregando...</span>",
        f'<table><tbody id="tabelaTodasMovimentacoes"></tbody></table>{_ABERTURA}',
        f'{_ABERTURA}<table><tbody id="tabelaMovimentacoesAjax"></tbody></table>',
        f'<!-- {_ABERTURA}</div> --><div class="x" id="containerMovimentacoesAjax">',
    ],
    ids=[
        "outro_atributo_antes", "aspas_simples", "texto_de_carregamento", "tabela_sem_linhas_ao_lado",
        "tabela_sem_linhas_dentro", "comentario_antes",
    ],
)
@responses.activate
def test_container_com_outra_marcacao_recebe_as_movimentacoes(abertura, tmp_path):
    """Antes, o processo saía sem movimentações e sem ``motivo_falha``."""
    cnj = _registrar_tjms_com(_ABERTURA, abertura)

    [linha] = jus.scraper("tjms", download_path=str(tmp_path)).cposg(cnj).to_dict("records")

    assert linha["motivo_falha"] is None
    assert len(linha["movimentacoes"]) == LINHAS["tjms"][0][3]
    assert rotas_enviadas() == PEDIDOS["tjms"]


@pytest.mark.parametrize("atributos", [
    'title="a > b" id="containerMovimentacoesAjax"', 'id="containerMovimentacoesAjax" title="a > b"',
])
@responses.activate
def test_container_que_nao_se_acha_no_html_sai_resposta_inesperada(atributos, tmp_path):
    """O container está na página, mas não há onde pôr a lista: uma busca só, e nenhum pedido dela."""
    cnj = _registrar_tjms_com(_ABERTURA, f"<div {atributos}>")

    with pytest.warns(UserWarning, match=f"{cnj}: resposta_inesperada"):
        tabela = jus.scraper("tjms", download_path=str(tmp_path)).cposg(cnj)

    assert tabela["motivo_falha"].tolist() == ["resposta_inesperada"]
    assert rotas_enviadas() == ["search.do"]


@responses.activate
def test_pagina_com_a_lista_e_o_container_vazio_nao_pede_as_movimentacoes(tmp_path):
    """A lista que já vem na página é a que vale, com ou sem o container ao lado."""
    lista = (
        '<table><tbody id="tabelaTodasMovimentacoes"><tr class="movimentacaoProcesso">'
        "<td>01/02/2024</td><td></td><td>Baixa</td></tr></tbody></table>"
    )
    cnj = _registrar_tjms_com(_ABERTURA, f"{lista}{_ABERTURA}")

    [linha] = jus.scraper("tjms", download_path=str(tmp_path)).cposg(cnj).to_dict("records")

    assert [mov["movimento"] for mov in linha["movimentacoes"]] == ["Baixa"]
    assert rotas_enviadas() == ["search.do"]


def _registrar_nova_busca_do_tjam(nova_busca: str, vezes: int) -> str:
    """O último ``show.do`` falha uma vez, e as ``vezes`` buscas seguintes à primeira respondem outra página."""
    corpo = load_sample("tjam", f"{PROCESSOS['tjam'].pasta}/search.html")
    entrada = next(
        linha for linha in corpo.splitlines() if "processoSelecionado" in linha and LINHAS["tjam"][0][0] in linha
    )
    _registrar_busca("tjam", corpo)
    for _ in range(vezes):
        if nova_busca == "sem_o_primeiro":
            _registrar_busca("tjam", trocar(corpo, entrada, ""))
        else:
            registrar_sem_cposg("tjam", PROCESSOS["tjam"].cnj)
    return _registrar_com_falha("tjam", "show.do", {"processo.codigo": LINHAS["tjam"][-1][0]}, 1)


@pytest.mark.parametrize("nova_busca", ["sem_informacoes", "sem_o_primeiro"])
@pytest.mark.parametrize("vezes", [1, TENTATIVAS - 1], ids=["passageira", "persistente"])
@responses.activate
def test_nova_busca_sem_um_processo_ja_listado_nao_o_descarta(nova_busca, vezes, tmp_path):
    """O processo que a primeira busca listou não some da tabela, nem o número sai ``nao_encontrado``."""
    cnj = _registrar_nova_busca_do_tjam(nova_busca, vezes)
    raspador = jus.scraper("tjam", download_path=str(tmp_path))

    if vezes == 1:
        assert raspador.cposg(cnj)["cd_processo"].tolist() == [linha[0] for linha in LINHAS["tjam"]]
    else:
        with pytest.warns(UserWarning, match=f"{cnj}: resposta_inesperada"):
            assert raspador.cposg(cnj)["motivo_falha"].tolist() == ["resposta_inesperada"]
