"""Conferência de cada resposta na família ``_trf`` (PJe ConsultaPública em JSF).

Regra de ``CONTRIBUTING.md`` > **Conferência de cada resposta**: a página de
erro com HTTP 200 não é lida como resultado, a contagem ausente levanta e a
página do paginador dentro do total traz linhas, não repete outra e é lida
como UTF-8. Os
samples são respostas reais de TRF1, TRF5, TJPE e do TRF3 de antes da API
(``tests/_trf/samples``); cada mudança feita em memória está no teste.
"""
from __future__ import annotations

import pytest
import responses

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.base import TRFConsultaScraper
from juscraper.courts._trf.download import (
    BUSCA,
    DETAIL_PATH,
    DETALHE,
    DOCUMENTOS,
    FORMULARIO,
    MOVIMENTACOES,
    SessaoExpiradaError,
    ca_da_busca,
    com_paginas_extras,
    conferir,
    fetch_movs_page,
    paginacao_da_tabela,
)
from juscraper.courts.tjpe.consulta_publica import TJPEConsultaPublicaScraper
from tests._helpers import load_sample_bytes

FAMILIA = ("trf1", "trf5", "tjpe")


class _TRF1JSF(TRFConsultaScraper):
    """O portal JSF do TRF1, de onde vêm os samples ``tests/trf1/samples/cpopg``."""

    BASE_URL = "https://pje1g-consultapublica.trf1.jus.br/consultapublica/"
    TRIBUNAL_NAME = "TRF1"


class _TRF5(TRFConsultaScraper):
    BASE_URL = "https://pje1g.trf5.jus.br/pjeconsulta/"
    TRIBUNAL_NAME = "TRF5"


# O raspador de cada tribunal da família, com o host dos samples.
RASPADORES: dict[str, type[TRFConsultaScraper]] = {
    "trf1": _TRF1JSF,
    "trf5": _TRF5,
    "tjpe": TJPEConsultaPublicaScraper,
}


def _detalhe(tribunal: str, nome: str) -> str:
    return load_sample_bytes(tribunal, f"cpopg/{nome}").decode("latin-1")


def _fragmento(tribunal: str, nome: str) -> str:
    return load_sample_bytes(tribunal, f"cpopg/{nome}").decode("utf-8")


# --- tipo da página -----------------------------------------------------------


@pytest.mark.parametrize("tribunal", FAMILIA)
def test_paginas_de_cada_etapa_sao_reconhecidas(tribunal: str) -> None:
    """Formulário, busca e detalhe reais de cada tribunal da família passam na conferência."""
    assert FORMULARIO.reconhece(_detalhe(tribunal, "form_initial.html"))
    for busca in ("search_one_result.html", "search_no_results.html"):
        assert BUSCA.reconhece(_fragmento(tribunal, busca))
    assert DETALHE.reconhece(_detalhe(tribunal, "detail_normal.html"))


# Os tribunais da família com as páginas de erro com HTTP 200 capturadas
# (o TRF1 não as tem).
COM_PAGINAS_DE_ERRO = ("trf5", "tjpe")
PAGINAS_DE_ERRO = [
    (tribunal, pagina)
    for tribunal in COM_PAGINAS_DE_ERRO
    for pagina in ("search_sessao_expirada.html", "movs_page_sessao_expirada.html", "detail_acesso_negado.html")
]


@pytest.mark.parametrize(("tribunal", "pagina"), PAGINAS_DE_ERRO)
def test_paginas_de_erro_com_http_200_nao_passam_por_nenhuma_etapa(tribunal: str, pagina: str) -> None:
    """O redirecionamento para o login e o "Acesso negado!" não são formulário, busca nem detalhe."""
    html = _detalhe(tribunal, pagina)
    assert not any(esperada.reconhece(html) for esperada in (FORMULARIO, BUSCA, DETALHE))


@pytest.mark.parametrize(
    ("tribunal", "pagina", "esperada"),
    [
        (tribunal, pagina, esperada)
        for tribunal in COM_PAGINAS_DE_ERRO
        for pagina, esperada in (
            ("search_sessao_expirada.html", BUSCA),
            ("movs_page_sessao_expirada.html", MOVIMENTACOES.pagina),
        )
    ],
)
def test_redirecionamento_ao_login_e_sessao_expirada(tribunal: str, pagina: str, esperada) -> None:
    """O redirecionamento Ajax para o login levanta ``SessaoExpiradaError``, que pede a renovação da sessão."""
    sigla = tribunal.upper()
    with pytest.raises(SessaoExpiradaError, match=rf"{sigla} .*redireciona para o login") as exc_info:
        conferir(_fragmento(tribunal, pagina), esperada, sigla, pagina=2)
    assert exc_info.value.tribunal == sigla
    assert exc_info.value.pagina == 2


@pytest.mark.parametrize("tribunal", COM_PAGINAS_DE_ERRO)
def test_acesso_negado_nao_e_sessao_expirada(tribunal: str) -> None:
    """O "Acesso negado!" do detalhe (token ``ca`` vencido) é página inesperada, sem renovação da sessão."""
    sigla = tribunal.upper()
    with pytest.raises(PaginaInesperadaError, match=f"{sigla} detalhe") as exc_info:
        conferir(_detalhe(tribunal, "detail_acesso_negado.html"), DETALHE, sigla)
    assert not isinstance(exc_info.value, SessaoExpiradaError)


# --- busca --------------------------------------------------------------------


@pytest.mark.parametrize("tribunal", FAMILIA)
def test_ca_da_busca_le_o_token_ou_none_sem_linhas(tribunal: str) -> None:
    assert ca_da_busca(_fragmento(tribunal, "search_one_result.html"), tribunal)
    assert ca_da_busca(_fragmento(tribunal, "search_no_results.html"), tribunal) is None


def test_ca_da_busca_linha_sem_o_link_do_detalhe_levanta() -> None:
    """Linha de processo sem o ``ca=`` (markup novo) não vira processo ausente."""
    html = _fragmento("trf5", "search_one_result.html").replace("?ca=", "?outro=")
    with pytest.raises(PaginaInesperadaError, match="linha sem o link do detalhe"):
        ca_da_busca(html, "TRF5")


# --- contagem das tabelas -----------------------------------------------------


@pytest.mark.parametrize(
    ("tribunal", "nome", "tabela", "n_pags", "n_resultados"),
    [
        ("_trf", "detail_paginated.html", MOVIMENTACOES, 11, 160),
        ("_trf", "detail_paginated.html", DOCUMENTOS, 2, 30),
        ("trf1", "detail_paginated.html", MOVIMENTACOES, 4, 55),
        ("trf1", "detail_paginated.html", DOCUMENTOS, 1, 5),
        ("trf5", "detail_paginated.html", MOVIMENTACOES, 2, 24),
        ("trf5", "detail_normal.html", MOVIMENTACOES, 1, 15),
        ("trf5", "detail_normal.html", DOCUMENTOS, 1, 1),
        ("tjpe", "detail_paginated.html", MOVIMENTACOES, 2, 16),
        ("tjpe", "detail_paginated.html", DOCUMENTOS, 1, 4),
        ("tjpe", "detail_normal.html", MOVIMENTACOES, 1, 7),
        ("tjpe", "detail_normal.html", DOCUMENTOS, 1, 2),
    ],
)
def test_paginacao_da_tabela_le_a_contagem_do_painel(tribunal, nome, tabela, n_pags, n_resultados) -> None:
    """A contagem ``N resultados encontrados`` de cada painel dá o total, que bate com o slider."""
    paginacao = paginacao_da_tabela(_detalhe(tribunal, nome), tabela, tribunal)
    assert paginacao is not None
    assert paginacao.n_pags == n_pags
    assert paginacao.conferencia.n_resultados == n_resultados
    assert (paginacao.paginador is None) == (n_pags == 1)


def test_paginacao_sem_paginador_com_mais_de_uma_pagina_levanta() -> None:
    """O detalhe do TRF1 com 106 movimentações e sem o slider não sai com as 15 da página 1.

    Antes, a falta do slider virava página única e o processo saía com 15
    das 106 movimentações, sem aviso.
    """
    detalhe = _detalhe("trf1", "detail_normal.html")
    assert "new Richfaces.Slider" not in detalhe
    with pytest.raises(PaginaInesperadaError, match=r"106 linhas, 8 páginas de 15, mas o paginador .* não aparece"):
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF1")


@pytest.mark.parametrize(
    ("tribunal", "tabela", "n_pags"),
    [
        ("_trf", MOVIMENTACOES, 11),
        ("_trf", DOCUMENTOS, 2),
        ("trf1", MOVIMENTACOES, 4),
        ("trf5", MOVIMENTACOES, 2),
        ("tjpe", MOVIMENTACOES, 2),
    ],
)
def test_paginacao_com_a_pagina_1_incompleta_levanta(tribunal, tabela, n_pags) -> None:
    """A página 1 de uma tabela de várias páginas sem as 15 linhas da conta: o tamanho de página mudou.

    O detalhe real perde a última linha da tabela; contagem e slider ficam
    como vieram. Antes, a conferência da página 1 só exigia uma linha.
    """
    detalhe = _detalhe(tribunal, "detail_paginated.html")
    inicio = tabela.tbody.search(detalhe).end()
    fim = detalhe.find("</tbody>", inicio)
    ultima = detalhe.rfind("<tr", inicio, fim)
    detalhe = detalhe[:ultima] + detalhe[fim:]
    with pytest.raises(PaginaInesperadaError, match=rf"{n_pags} páginas de 15, mas a primeira traz 14 linha"):
        paginacao_da_tabela(detalhe, tabela, tribunal)


@pytest.mark.parametrize("tribunal", FAMILIA)
def test_detalhe_sem_o_painel_de_documentos_nao_tem_o_que_paginar(tribunal: str) -> None:
    """Sem o painel da tabela, o detalhe (já conferido como detalhe) sai como veio, sem pedido nem erro."""
    detalhe = _detalhe(tribunal, "detail_normal.html").replace(DOCUMENTOS.painel, "outroPainel")
    assert paginacao_da_tabela(detalhe, DOCUMENTOS, tribunal) is None


def test_paginacao_sem_a_contagem_levanta() -> None:
    """Painel sem ``N resultados encontrados`` (markup novo) levanta em vez de virar página única."""
    detalhe = _detalhe("trf5", "detail_normal.html").replace(">15 resultados encontrados<", "><")
    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")


def test_paginacao_com_mais_linhas_que_a_contagem_levanta() -> None:
    """A contagem menor que as linhas do detalhe não é a desta tabela."""
    detalhe = _detalhe("trf5", "detail_normal.html").replace(">15 resultados", ">3 resultados")
    with pytest.raises(PaginaInesperadaError, match="contagem não é a desta página"):
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")


def test_paginador_sem_as_coordenadas_do_post_levanta() -> None:
    """Slider sem ``containerId`` (markup novo) levanta; antes virava ``None`` e a tabela saía com uma página."""
    detalhe = _detalhe("trf5", "detail_paginated.html").replace("containerId", "outroId")
    with pytest.raises(PaginaInesperadaError, match="coordenadas do POST"):
        paginacao_da_tabela(detalhe, MOVIMENTACOES, "TRF5")


# --- páginas 2..N -------------------------------------------------------------


@responses.activate
def test_pagina_que_repete_a_anterior_levanta() -> None:
    """O paginador que devolve a página 2 também como página 3 não duplica linhas sem erro."""
    scraper = _TRF1JSF(sleep_time=0)
    pagina_2 = load_sample_bytes("trf1", "cpopg/movs_page_2.html")
    for _ in range(2):
        responses.add(responses.POST, scraper.BASE_URL + DETAIL_PATH, body=pagina_2, content_type="text/xml")

    with pytest.raises(PaginaInesperadaError, match=r"página 3 .* repete os itens da página 2"):
        com_paginas_extras(scraper, _detalhe("trf1", "detail_paginated.html"), MOVIMENTACOES, "ca")


@pytest.mark.parametrize("tribunal", FAMILIA)
@responses.activate
def test_pagina_2_e_lida_como_utf8_com_o_paginador_do_detalhe(tribunal: str) -> None:
    """O fragmento Ajax da página 2 é UTF-8: ``fetch_movs_page`` não o lê como latin-1.

    Regressão do bug em que ``petição`` virava ``petiÃ§Ã£o``. O paginador vem
    do ``detail_paginated.html`` da mesma captura, lido como o raspador lê; a
    página 2 redesenha o slider dele.
    """
    paginacao = paginacao_da_tabela(_detalhe(tribunal, "detail_paginated.html"), MOVIMENTACOES, tribunal.upper())
    assert paginacao is not None
    info = paginacao.paginador
    assert info is not None
    scraper = RASPADORES[tribunal](sleep_time=0)
    responses.add(
        responses.POST,
        scraper.BASE_URL + DETAIL_PATH,
        body=load_sample_bytes(tribunal, "cpopg/movs_page_2.html"),
        content_type="text/xml; charset=UTF-8",
    )

    fragmento = fetch_movs_page(scraper, scraper.BASE_URL, info, 2, "ca")

    assert info.slider_input_name in fragmento, "o slider do detalhe não aparece na página 2"
    assert "ç" in fragmento
    assert "Ã§" not in fragmento
    assert "Ã£" not in fragmento


@pytest.mark.parametrize("tribunal", FAMILIA)
@responses.activate
def test_pagina_sem_linhas_dentro_do_total_levanta(tribunal: str) -> None:
    """A página 2 com a tabela vazia, dentro do total de páginas, não vira detalhe menor."""
    scraper = RASPADORES[tribunal](sleep_time=0)
    pagina_2 = _fragmento(tribunal, "movs_page_2.html")
    inicio = pagina_2.index("<tr", pagina_2.index(":processoEvento:tb"))
    vazia = pagina_2[:inicio] + pagina_2[pagina_2.index("</tbody>", inicio) :]
    responses.add(responses.POST, scraper.BASE_URL + DETAIL_PATH, body=vazia.encode(), content_type="text/xml")

    with pytest.raises(PaginaInesperadaError, match="página 2 da busca veio sem movimentações"):
        com_paginas_extras(scraper, _detalhe(tribunal, "detail_paginated.html"), MOVIMENTACOES, "ca")
