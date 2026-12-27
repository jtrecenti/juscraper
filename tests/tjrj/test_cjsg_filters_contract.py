"""Filter-propagation contract for TJRJ cjsg.

The TJRJ ASPX backend exposes only year-level granularity (``cmbAnoInicio``
/ ``cmbAnoFim``); ``data_julgamento_*`` and ``data_publicacao_*`` are
**not** accepted — :class:`InputCJSGTJRJ` rejects them via
``extra="forbid"`` (refs #93, #143). Code that previously relied on the
silent ``warn_unsupported`` behaviour now receives a :class:`TypeError`.
"""
import re
import warnings

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjrj.download import FORM_URL
from tests._helpers import corpo_form_enviado, load_sample, trocar, urlencoded_body_subset_matcher
from tests.tjrj._cjsg import add_form_get, add_form_post, add_redirect_da_busca, add_xhr, form_html


@responses.activate
def test_cjsg_all_filters_land_in_form_body(mocker):
    """Every TJRJ public filter must reach the ASPX form body."""
    mocker.patch("time.sleep")
    add_form_get()
    add_form_post(
        "dano moral",
        ano_inicio="2023", ano_fim="2024",
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="13772;16602",
        orgao_codigo="12290",
    )
    add_xhr(0, "xhr_no_results.json")

    df = jus.scraper("tjrj").cjsg(
        "dano moral",
        paginas=1,
        ano_inicio=2023, ano_fim=2024,
        competencia="2", origem="1",
        tipo_acordao=False, tipo_monocratica=True,
        magistrado_codigo="13772;16602",
        orgao_codigo="12290",
    )

    assert isinstance(df, pd.DataFrame)
    # Com chkEmentario marcado, o servidor ignorava o chkAcordao desmarcado.
    busca = corpo_form_enviado(responses.calls[1].request)
    assert "ctl00$ContentPlaceHolder1$chkAcordao" not in busca
    assert "ctl00$ContentPlaceHolder1$chkEmentario" not in busca
    # Os campos dos filtros conferidos ao vivo (#1127), com os valores dos testes de integração.
    assert busca["ctl00$ContentPlaceHolder1$chkDecMon"] == "on"
    assert busca["ctl00$ContentPlaceHolder1$cmbCompetencia"] == "2"
    assert busca["ctl00$ContentPlaceHolder1$hfCodOrgs"] == "12290"


@responses.activate
def test_sem_acordaos_e_sem_monocraticas_levanta_antes_da_busca():
    """O portal ignora as duas caixas desmarcadas juntas e devolve os dois tipos (25/12/2026)."""
    with pytest.raises(ValidationError, match="tipo_acordao e tipo_monocratica"):
        jus.scraper("tjrj").cjsg("dano moral", paginas=1, tipo_acordao=False, tipo_monocratica=False)

    assert not responses.calls


def _buscar_com_codigo(mocker, amostra: str, retomada=None, **filtro: str) -> list[str]:
    """Os avisos da busca na 2ª instância, nas duas competências, cada uma com a página ``amostra``."""
    mocker.patch("time.sleep")
    add_form_get()
    for page_seq, competencia in enumerate(("1", "2")):
        add_form_post(
            "dano moral", page_seq, ano_inicio="2024", ano_fim="2024", competencia=competencia,
            **filtro,
        )
        add_xhr(0, amostra, page_seq)
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjrj").cjsg(
            "dano moral", paginas=1, ano_inicio=2024, ano_fim=2024, turmas_recursais=False, retomada=retomada, **filtro
        )
    return [str(aviso.message) for aviso in avisos if "não trouxe decisão" in str(aviso.message)]


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "codigos", "citado"),
    [
        ("orgao_codigo", "431;999999", "orgao_codigo 999999 não está no combo cmbOrgaoJulgador"),
        ("magistrado_codigo", "999999", "magistrado_codigo 999999 não está no combo cmbMagistrado"),
    ],
)
def test_busca_vazia_com_codigo_desconhecido_avisa(mocker, tmp_path, filtro, codigos, citado):
    """O portal devolve zero, sem erro, para o código que não existe (26/12/2026)."""
    (aviso,) = _buscar_com_codigo(mocker, "xhr_no_results.json", tmp_path / "coleta", **{filtro: codigos})

    assert citado in aviso
    assert ("criminal" in aviso) == (filtro == "orgao_codigo")
    pedidos = len(responses.calls)
    # A pasta completa não abre o formulário: volta sem pedido e sem o aviso.
    assert not _buscar_com_codigo(mocker, "xhr_no_results.json", tmp_path / "coleta", **{filtro: codigos})
    assert len(responses.calls) == pedidos


@responses.activate
@pytest.mark.parametrize(
    ("amostra", "codigo"),
    # 449, a Primeira Câmara Criminal, não está na lista do formulário aberto e tem decisões.
    [("xhr_no_results.json", "431"), ("xhr_single_page.json", "449")],
    ids=["conhecido-sem-decisao", "fora-da-lista-com-decisao"],
)
def test_codigo_conhecido_ou_com_decisao_nao_avisa(mocker, amostra, codigo):
    assert not _buscar_com_codigo(mocker, amostra, orgao_codigo=codigo)


_P = "ctl00$ContentPlaceHolder1$"
_CAMPO = {"magistrado_codigo": "hfCodMags", "orgao_codigo": "hfCodOrgs"}


def _posts_do_formulario() -> list[dict[str, str]]:
    return [
        corpo_form_enviado(c.request)
        for c in responses.calls
        if c.request.method == "POST" and c.request.url == FORM_URL
    ]


def _codigos_enviados(filtro: str) -> list[str]:
    """O campo dos códigos em cada ``POST`` do formulário, inclusive o postback de origem."""
    return [corpo[f"{_P}{_CAMPO[filtro]}"] for corpo in _posts_do_formulario()]


#: Órgãos que cada origem só mostra com a competência escolhida (27/12/2026).
_ORGAOS_DA_COMPETENCIA = {
    ("1", "2"): {"449": "PRIMEIRA CÂMARA CRIMINAL", "17902": "NONA CAMARA CRIMINAL"},
    ("4", "2"): {"682": "CAPITAL 1a. TURMA RECURSAL DOS JUI ESP CRIMINAIS"},
    ("4", "3"): {"6740": "Segunda Turma Recursal Fazendária"},
}


def _add_postbacks_de_competencia() -> None:
    """O formulário com a lista de órgãos de cada competência, na resposta ao postback de ``cmbCompetencia``."""
    for (origem, competencia), orgaos in _ORGAOS_DA_COMPETENCIA.items():
        opcoes = "".join(f'<option value="{codigo}">{nome}</option>' for codigo, nome in orgaos.items())
        html, trocas = re.subn(
            r'(<select[^>]*cmbOrgaoJulgador"[^>]*>).*?(</select>)', rf"\g<1>{opcoes}\g<2>", form_html(), flags=re.DOTALL
        )
        assert trocas == 1
        corpo = {
            "__EVENTTARGET": f"{_P}cmbCompetencia", f"{_P}cmbCompetencia": competencia, f"{_P}cmbOrigem": origem,
            f"{_P}hfCodOrgs": "",
        }
        responses.add(
            responses.POST, FORM_URL, body=html, content_type="text/html; charset=utf-8",
            match=[urlencoded_body_subset_matcher(corpo)],
        )


def _competencias_abertas() -> list[tuple[str, str]]:
    """A origem e a competência de cada postback de ``cmbCompetencia``, na ordem."""
    return [
        (corpo[f"{_P}cmbOrigem"], corpo[f"{_P}cmbCompetencia"])
        for corpo in _posts_do_formulario() if corpo["__EVENTTARGET"] == f"{_P}cmbCompetencia"
    ]


def _add_busca(*, origem_4: bool = False) -> None:
    """O formulário e as buscas, sem conferir o corpo; com ``origem_4``, também o postback da Turma Recursal."""
    _add_postbacks_de_competencia()
    add_form_get()
    if origem_4:
        responses.add(
            responses.POST, FORM_URL, body=load_sample("tjrj", "cjsg/postback_origem_turma_recursal.html"),
            content_type="text/html; charset=utf-8",
            match=[urlencoded_body_subset_matcher({"__EVENTTARGET": "ctl00$ContentPlaceHolder1$cmbOrigem"})],
        )
    add_redirect_da_busca({"__EVENTTARGET": "ctl00$ContentPlaceHolder1$btnPesquisar"})
    add_xhr(0, "xhr_single_page.json")


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "nomes", "codigos"),
    [
        ("magistrado_codigo", "ana maria pereira de  oliveira", "13772"),
        ("magistrado_codigo", "Des(a). ANA MARIA PEREIRA DE OLIVEIRA; 16602", "16602;13772"),
        ("magistrado_codigo", "Daniel Vianna Vargas", "26190"),
        ("magistrado_codigo", "Desa. Ana Maria Pereira de Oliveira", "13772"),
        # O nome que o portal repete leva todos os códigos dele.
        ("magistrado_codigo", "Alvaro Henrique Teixeira de Almeida", "16081;41"),
        ("orgao_codigo", "primeira camara civel;Segunda Câmara Cível", "431;432"),
        ("orgao_codigo", "QUINTA CAMARA DE DIREITO PRIVADO (ANTIGA 24ª CÂMARA CÍVEL)", None),
    ],
)
def test_nome_vai_como_o_codigo_da_opcao_sem_pedido_a_mais(mocker, filtro, nomes, codigos):
    mocker.patch("time.sleep")
    _add_busca()

    jus.scraper("tjrj").cjsg(
        "dano moral", paginas=1, ano_inicio=2024, competencia=1, turmas_recursais=False, **{filtro: nomes}
    )

    [enviado] = _codigos_enviados(filtro)
    assert enviado.replace(";", "").isdigit()
    assert codigos is None or sorted(enviado.split(";")) == sorted(codigos.split(";"))
    assert [c.request.method for c in responses.calls] == ["GET", "POST", "GET", "POST"]


@responses.activate
def test_nome_so_da_turma_recursal_vale_nas_duas_instancias_sem_pedido_a_mais(mocker):
    """O formulário dela, que a pesquisa pediria depois, vem antes; o postback vai sem o nome, que daria HTTP 500."""
    mocker.patch("time.sleep")
    _add_busca(origem_4=True)

    jus.scraper("tjrj").cjsg(
        "dano moral", paginas=1, ano_inicio=2024, competencia=1,
        orgao_codigo="capital 1a. turma recursal dos jui esp civeis",
    )

    assert _codigos_enviados("orgao_codigo") == ["", "681", "681"]
    assert [c.request.method for c in responses.calls] == ["GET", "POST", "POST", "GET", "POST", "POST", "GET", "POST"]


@responses.activate
@pytest.mark.parametrize(
    ("nome", "codigos"),
    [
        ("Cintia Souto Machado de Andrade Guedes", {"40", "20080"}),  # da 2ª instância, onde dois códigos o têm
        ("Cintia Souto Machado de Andrade", {"20080"}),  # da Turma Recursal
    ],
)
def test_codigo_com_um_nome_em_cada_instancia_vale_pelos_dois(mocker, nome, codigos):
    mocker.patch("time.sleep")
    _add_busca(origem_4=True)

    jus.scraper("tjrj").cjsg("dano moral", paginas=1, ano_inicio=2024, competencia=1, magistrado_codigo=nome)

    enviados = [set(enviado.split(";")) for enviado in _codigos_enviados("magistrado_codigo") if enviado]
    assert enviados == [codigos, codigos]


@responses.activate
@pytest.mark.parametrize(
    ("filtro", "nomes", "mensagem"),
    [
        ("magistrado_codigo", "13772;Ana Maria Pereira", r"'Ana Maria Pereira' não está.*'13772: ANA MARIA PEREIRA DE"),
        ("magistrado_codigo", "Fulano Xpto;Beltrano Xpto", r"\['Fulano Xpto', 'Beltrano Xpto'\] não estão"),
    ],
)
def test_nome_inexistente_levanta_antes_da_busca(mocker, filtro, nomes, mensagem):
    mocker.patch("time.sleep")
    _add_busca(origem_4=True)

    with pytest.raises(ValueError, match=mensagem):
        jus.scraper("tjrj").cjsg("dano moral", paginas=1, ano_inicio=2024, **{filtro: nomes})

    assert len(responses.calls) == 2  # os formulários das duas instâncias


@responses.activate
@pytest.mark.parametrize(
    ("nome", "busca", "codigo", "abertas"),
    [
        ("primeira camara criminal", {"turmas_recursais": False}, "449", [("1", "2")]),
        ("Nona Câmara Criminal;431;Segunda Câmara Cível", {"turmas_recursais": False}, "431;17902;432", [("1", "2")]),
        ("Primeira Câmara Criminal", {"competencia": 2}, "449", [("1", "2")]),
        ("segunda turma recursal fazendaria", {"competencia": 3, "segundo_grau": False}, "6740", [("4", "3")]),
        ("Segunda Turma Recursal Fazendária", {}, "6740", [("1", "2"), ("4", "2"), ("4", "3")]),
    ],
)
def test_orgao_de_outra_competencia_pelo_nome_le_a_lista_dela_uma_vez_por_raspador(
    mocker, nome, busca, codigo, abertas
):
    mocker.patch("time.sleep")
    _add_busca(origem_4=True)
    tjrj = jus.scraper("tjrj")

    for _ in range(2):
        tjrj.cjsg("dano moral", paginas=1, ano_inicio=2024, orgao_codigo=nome, **busca)

    enviados = {frozenset(enviado.split(";")) for enviado in _codigos_enviados("orgao_codigo") if enviado}
    assert enviados == {frozenset(codigo.split(";"))}
    assert _competencias_abertas() == abertas


@responses.activate
@pytest.mark.parametrize(
    ("busca", "abertas"),
    [
        ({"competencia": 1}, []),  # só se procura nas competências da busca
        ({"turmas_recursais": False}, [("1", "2")]),
        ({}, [("1", "2"), ("4", "2"), ("4", "3")]),
    ],
)
def test_orgao_inexistente_levanta_depois_das_listas_das_competencias_da_busca(mocker, busca, abertas):
    mocker.patch("time.sleep")
    _add_busca(origem_4=True)

    with pytest.raises(ValueError, match=r"mais parecidos: \['.*instâncias e das competências da busca"):
        jus.scraper("tjrj").cjsg(
            "dano moral", paginas=1, ano_inicio=2024, orgao_codigo="Vigésima Câmara Criminal", **busca
        )

    assert _competencias_abertas() == abertas
    assert not any("ProcessarConsJuris" in str(c.request.url) for c in responses.calls)


@responses.activate
def test_as_listas_e_a_busca_respeitam_a_pausa(pausas):
    _add_busca(origem_4=True)

    with pytest.raises(ValueError, match="não está"):
        jus.scraper("tjrj", sleep_time=7).cjsg("dano moral", paginas=1, orgao_codigo="Vigésima Câmara Criminal")
    assert pausas == [7] * (len(responses.calls) - 1) == [7] * 4  # as duas origens e as três listas

    pausas.clear()
    jus.scraper("tjrj", sleep_time=7).cjsg(
        "dano moral", paginas=1, ano_inicio=2024, competencia=2, turmas_recursais=False,
        orgao_codigo="Primeira Câmara Criminal",
    )
    assert pausas == [7, 7]  # a lista e a busca


@responses.activate
def test_combo_sem_opcoes_nao_vira_nome_que_nao_existe():
    add_form_get(trocar(form_html(), 'name="ctl00$ContentPlaceHolder1$cmbMagistrado"', 'name="outro"'))

    with pytest.raises(PaginaInesperadaError, match="sem as opções do combo cmbMagistrado"):
        jus.scraper("tjrj").cjsg("dano moral", paginas=1, turmas_recursais=False, magistrado_codigo="Fulano")
