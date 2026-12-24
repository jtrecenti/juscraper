"""Helpers compartilhados pelos contratos cjsg do TJRR.

Funções aqui são reusadas entre ``test_cjsg_contract.py`` e
``test_cjsg_filters_contract.py`` para evitar duplicação. Mantemos como
módulo importável (e não como ``conftest.py``) porque são funções
utilitárias, não fixtures pytest.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import responses

from tests._helpers import corpo_enviado, load_sample, urlencoded_body_subset_matcher

INDEX_URL = "https://jurisprudencia.tjrr.jus.br/index.xhtml"


def add_get_initial() -> None:
    """Registra o GET inicial em ``/index.xhtml``.

    Primeira leg de toda chamada ``cjsg``. O conteúdo capturado contém o
    ``ViewState`` e os IDs JSF dinâmicos (``menuinicial:j_idtNNN``) que o
    scraper precisa para montar o body.
    """
    responses.add(
        responses.GET,
        INDEX_URL,
        body=load_sample("tjrr", "cjsg/step_01_consulta.html"),
        status=200,
        content_type="text/html; charset=UTF-8",
    )


def get_pesquisa_field_name() -> str:
    """Lê do sample o nome JSF dinâmico do campo de busca.

    Retorna algo como ``menuinicial:j_idt28`` — o número JSF muda se o
    sample for re-capturado contra um deploy diferente do TJRR. Usar
    esta função desacopla os asserts do número específico hoje.
    """
    sample = load_sample("tjrr", "cjsg/step_01_consulta.html")
    match = re.search(
        r'name="(menuinicial:j_idt\d+)"[^>]*id="consultaAtual"',
        sample,
    )
    if not match:
        raise RuntimeError(
            "campo de pesquisa (id=consultaAtual) não encontrado em "
            "tests/tjrr/samples/cjsg/step_01_consulta.html"
        )
    return match.group(1)


def get_datatable_id(nome: str = "dataTablePesquisa") -> str:
    r"""Lê do sample (página de resultados) o id JSF do datatable de acórdãos.

    Retorna algo como ``formPesquisa:j_idt158:dataTablePesquisa``. O número
    JSF deriva entre deploys do TJRR (drift ``j_idt159 -> j_idt158``
    observado em 2026-06), então os contratos derivam o id do sample em vez
    de hardcodá-lo — espelha ``_achar_datatable_id`` do scraper. O
    lookahead ``(?!\w)`` evita casar ``dataTablePesquisa2`` (a segunda
    tabela, de decisões) e o ``_data`` (tbody).

    ``nome="dataTablePesquisa2"`` devolve o id da tabela de decisões
    monocráticas (#319), lido do sample da mesma forma.
    """
    sample = load_sample("tjrr", "cjsg/step_02_search.html")
    match = re.search(
        rf'id="(formPesquisa:j_idt\d+:{nome})(?!\w)',
        sample,
    )
    if not match:
        raise RuntimeError(
            f"datatable de resultados ({nome}) não encontrado em "
            "tests/tjrr/samples/cjsg/step_02_search.html"
        )
    return match.group(1)


def add_post_ajax(sample_path: str, first_offset: str, dtid: str) -> None:
    """Registra o POST AJAX de paginação (``javax.faces.partial.ajax=true``).

    Fixa a correção da camada 2 da #287: o body precisa levar o contexto
    completo do form de resultados (``consultaAtual``, o termo de busca), o
    evento ``page`` do PrimeFaces e o offset absoluto ``_first``; o payload
    mínimo era ignorado pelo backend, que devolvia sempre a página 1.
    ``dtid`` escolhe a tabela paginada: acórdãos ou monocráticas (#319).
    """
    responses.add(
        responses.POST,
        INDEX_URL,
        body=load_sample("tjrr", sample_path),
        status=200,
        content_type="application/xml; charset=UTF-8",
        match=[urlencoded_body_subset_matcher({
            "javax.faces.partial.ajax": "true",
            "javax.faces.behavior.event": "page",
            "formPesquisa:consultaAtual": "dano moral",
            "javax.faces.source": dtid,
            f"{dtid}_first": first_offset,
        })],
    )


def add_page_2_ajax() -> None:
    """Registra a página 2 das duas tabelas: acórdãos, depois monocráticas."""
    add_post_ajax("cjsg/step_03_pagina_02.xml", "10", get_datatable_id())
    add_post_ajax(
        "cjsg/step_04_pagina_02_monocraticas.xml",
        "10",
        get_datatable_id("dataTablePesquisa2"),
    )


# O portal com os PDFs das monocráticas (``diretorio``): a busca de step_02, a
# página 2 das duas tabelas, o ``tabChange`` do acordeão de cada monocrática,
# com a URL do sample trocada por uma por linha, e o PDF de cada uma.
DOCUMENTO_URL = "https://jurisprudencia.tjrr.jus.br/documento"
_TOKEN_DO_SAMPLE = "53baaa45d0f74a348c48b3d3f09eecc6"
_LINHA_DO_ACORDEAO = re.compile(r":dataTablePesquisa2:(\d+):")


def processos_das_monocraticas() -> dict[str, str]:
    """O processo (só os dígitos) de cada monocrática de step_02 e step_04, pelo índice da linha."""
    from juscraper.courts.tjrr.download import _extract_cdata, _monocraticas  # noqa: PLC0415 - só nos testes de PDF

    pagina_2 = _extract_cdata(
        load_sample("tjrr", "cjsg/step_04_pagina_02_monocraticas.xml"), get_datatable_id("dataTablePesquisa2")
    )
    return {
        m.indice: m.processo for html in (load_sample("tjrr", "cjsg/step_02_search.html"), pagina_2)
        for m in _monocraticas(html)
    }


def pdf_da_linha(indice: str) -> bytes:
    """O PDF falso da monocrática ``indice``, distinto por linha."""
    return b"%PDF-1.4\n% monocratica " + indice.encode() + b"\n"


def tabchange(indice: str) -> str:
    """A resposta ao ``tabChange`` do sample, com a URL do PDF da linha ``indice``."""
    return load_sample("tjrr", "cjsg/pdf_monocratica_tabchange.xml").replace(_TOKEN_DO_SAMPLE, f"linha{indice}")


def registrar_portal_com_pdfs(
    processo_no_pdf: Callable[[str], str] | None = None, busca: str | None = None
) -> None:
    """Registra o portal inteiro da busca "dano moral" de duas páginas, com os PDFs das monocráticas.

    ``processo_no_pdf`` dá o processo do ``Content-Disposition`` de cada linha;
    sem ele, o da própria linha. ``busca`` troca a página 1 de step_02.
    """
    processos = processos_das_monocraticas()
    add_get_initial()

    def post(request) -> tuple[int, dict, str]:
        corpo = parse_qs(corpo_enviado(request))
        evento = corpo.get("javax.faces.behavior.event", [None])[0]
        if evento == "tabChange":
            match = _LINHA_DO_ACORDEAO.search(corpo["javax.faces.source"][0])
            assert match is not None
            return 200, {"Content-Type": "text/xml; charset=UTF-8"}, tabchange(match.group(1))
        if evento == "page":
            monocraticas = corpo["javax.faces.source"][0].endswith("dataTablePesquisa2")
            sample = "step_04_pagina_02_monocraticas.xml" if monocraticas else "step_03_pagina_02.xml"
            return 200, {"Content-Type": "text/xml; charset=UTF-8"}, load_sample("tjrr", f"cjsg/{sample}")
        pagina_1 = load_sample("tjrr", "cjsg/step_02_search.html") if busca is None else busca
        return 200, {"Content-Type": "text/html; charset=UTF-8"}, pagina_1

    def pdf(request) -> tuple[int, dict, bytes]:
        indice = parse_qs(urlsplit(request.url).query)["t"][0].removeprefix("linha")
        processo = processo_no_pdf(indice) if processo_no_pdf else processos[indice]
        cabecalhos = {
            "Content-Type": "application/pdf",
            "Content-Disposition": f'inline; filename="InteiroTeor-{processo}.pdf"',
        }
        return 200, cabecalhos, pdf_da_linha(indice)

    responses.add_callback(responses.POST, INDEX_URL, callback=post)
    responses.add_callback(responses.GET, DOCUMENTO_URL, callback=pdf)
