"""Shared helpers for eSAJ sample-capture scripts.

These scripts run against the live eSAJ platform and dump raw HTML/JSON to
``tests/<tribunal>/samples/<endpoint>/`` for use by offline contract tests.
They are NOT run during ``pytest`` — they are maintenance tools, invoked
manually whenever a tribunal changes its layout.

Usage (from repo root)::

    python -m tests.fixtures.capture.tjac
    python -m tests.fixtures.capture.tjsp
"""
from __future__ import annotations

import logging
import re
import tempfile
import warnings
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, NamedTuple, Protocol
from urllib.parse import parse_qs, urlparse

import requests
from bs4 import BeautifulSoup, Comment

import juscraper as jus
from juscraper.common.cnj import format_cnj
from juscraper.core.download import MARCA_DO_CAS, tem_cabecalho_pdf
from juscraper.core.exceptions import BuscaRecusadaError, PaginaInesperadaError
from juscraper.core.html import css_first, parse_html
from juscraper.courts._esaj.acordao import AcordaoIndisponivelError
from juscraper.courts._esaj.cjpg_parse import cjpg_n_results

# Mesmos headers que o raspador eSAJ manda, importados para que os samples
# capturados continuem batendo com o que ele recebe se o cliente mudar. Os do
# TJSP (UA de Chrome) são importados direto em ``tjsp.py``.
from juscraper.courts._esaj.download import HEADERS_DO_ESAJ as ESAJ_HEADERS
from juscraper.courts._esaj.parse import _total_declarado, cjsg_ler_paginas, cjsg_n_results
from juscraper.courts._trf.base import TRFConsultaScraper
from juscraper.courts._trf.download import (
    DETAIL_PATH,
    LISTVIEW_PATH,
    MOVIMENTACOES,
    MovsPagination,
    SessaoExpiradaError,
    TabelaPaginada,
    ca_da_busca,
    com_paginas_extras,
    conferir,
    extract_documento_urls,
    fetch_detail,
    fetch_documento,
    fetch_movs_page,
    paginacao_da_tabela,
    submit_search,
)
from tests._baixar_um import baixar_um
from tests._helpers import corpo_form_enviado
from tests.fixtures.capture._redigir import redigir

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]


def sessao_de_captura() -> requests.Session:
    """Sessão nova, sem cookies de outro cenário e com o User-Agent das capturas."""
    return build_session(headers={"User-Agent": "juscraper/0.1 (https://github.com/jtrecenti/juscraper)"})


# Onde o texto pode ser cortado: vírgula, ponto e vírgula, dois-pontos, quebra e o ponto que não é de inicial.
_PONTO_DE_CORTE = re.compile(r"[,;:\n]|(?<!\b\w)\.")


def encurtar(texto: str, limite: int) -> str:
    """Os primeiros ``limite`` caracteres de ``texto``, até a última pontuação antes do limite, e ``"..."``.

    O ponto da inicial ("ISABEL R. ROCHA") não é lugar de corte.
    """
    if len(texto) <= limite:
        return texto
    cortes = [corte.end() for corte in _PONTO_DE_CORTE.finditer(texto, 0, limite)]
    return texto[: cortes[-1] if cortes else limite] + "..."


def truncar_campos(item: dict, limites: dict[str, int]) -> None:
    """Encurta, por :func:`encurtar`, só os textos longos que o parser não precisa ler por inteiro."""
    for campo, limite in limites.items():
        valor = item.get(campo)
        if isinstance(valor, str):
            item[campo] = encurtar(valor, limite)


def serializar_recorte(soup: BeautifulSoup) -> str:
    """O HTML de um recorte, com cada nó de texto só de espaço trocado por uma quebra de linha.

    O JSP do eSAJ deixa espaço em branco aos montes entre as tags, e as tags
    tiradas pelo recorte deixam o delas. Só espaço ASCII: o ``&nbsp;``
    (U+00A0) dos ``<span class="ie">`` fica, e os comentários também.
    """
    for texto in soup.find_all(string=True):
        if not texto.strip(" \t\r\n") and not isinstance(texto, Comment):
            texto.replace_with("\n")
    return str(soup)


def samples_dir_for(tribunal: str, endpoint: str = "cjsg") -> Path:
    """Return ``tests/<tribunal>/samples/<endpoint>/`` (created if needed)."""
    dest = REPO_ROOT / "tests" / tribunal / "samples" / endpoint
    dest.mkdir(parents=True, exist_ok=True)
    return dest


def _selecao(tag: str, propriedade: str, codigos: tuple[str, ...], nome: str, ids: tuple[str, ...]) -> dict[str, str]:
    """O bloco de um campo de seleção múltipla do ``cjsg`` do eSAJ, um item indexado por id.

    Os nomes vêm escritos por extenso em quem chama, e não importados do
    raspador: o contrato confere o nome do campo contra o formulário do portal
    (``id``, ``property`` e ``bindings`` do ``spwInputSelect``). Os contadores
    dizem quantos itens foram escolhidos, como o navegador (``0`` sem item); as
    caixas de digitação, que o servidor ignora, vão vazias; cada item leva o id
    em todos os códigos (na pessoa, o do Tribunal e o do Colégio Recursal).
    """
    return {
        f"{tag}SelectedEntitiesList": "",
        f"contador{tag}": str(len(ids)),
        f"contadorMaior{tag}": str(len(ids)),
        **dict.fromkeys((*codigos, nome), ""),
        **{f"{propriedade}[{i}].{c}": id_ for i, id_ in enumerate(ids) for c in codigos},
    }


def _campos_de_comarca(comarca: tuple[str, ...]) -> dict[str, str]:
    """Campos de comarca no ``cjsg`` do eSAJ (#1098)."""
    return _selecao("comarca", "dados.comarcas", ("cdComarca",), "nmComarca", comarca)


def _campos_de_pessoa(relator: tuple[str, ...], juiz_prolator: tuple[str, ...]) -> dict[str, str]:
    """Campos de relator e juiz prolator no ``cjsg`` do eSAJ."""
    return {
        **_selecao("agente", "dados.agentes", ("codigoCr", "codigoTr"), "nmAgente", relator),
        **_selecao(
            "juizProlator", "dados.juizesProlatores", ("codigoJuizCr", "codigoJuizTr"), "nmJuiz", juiz_prolator,
        ),
    }


def make_esaj_body(  # noqa: PLR0913 - um parâmetro por filtro do portal
    pesquisa: str,
    *,
    tipo_decisao: str = "acordao",
    origens: tuple[str, ...] = ("T", "R"),
    ementa: str = "",
    numero_recurso: str = "",
    classe: str = "",
    assunto: str = "",
    comarca: tuple[str, ...] = (),
    orgao_julgador: str = "",
    relator: tuple[str, ...] = (),
    juiz_prolator: tuple[str, ...] = (),
    data_julgamento_inicio: str = "",
    data_julgamento_fim: str = "",
    data_publicacao_inicio: str = "",
    data_publicacao_fim: str = "",
) -> dict:
    """Build the form body expected by ``cjsg/resultadoCompleta.do`` (eSAJ-puros).

    Mirrors the body built by the 5 eSAJ-puros scrapers
    (TJAC/TJAL/TJAM/TJCE/TJMS) byte-for-byte. All filter parameters are
    optional and default to the same empty-string values the scraper
    sends when the caller doesn't supply them. TJSP has a different
    body shape — use :func:`make_tjsp_cjsg_body` there.
    """
    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    return {
        "conversationId": "",
        "dados.buscaInteiroTeor": pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": ementa,
        "dados.nuProcOrigem": numero_recurso,
        "dados.nuRegistro": "",
        **_campos_de_pessoa(relator, juiz_prolator),
        "classesTreeSelection.values": classe,
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": assunto,
        "assuntosTreeSelection.text": "",
        **_campos_de_comarca(comarca),
        "secoesTreeSelection.values": orgao_julgador,
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": data_julgamento_inicio,
        "dados.dtJulgamentoFim": data_julgamento_fim,
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
        "dados.dtPublicacaoInicio": data_publicacao_inicio,
        "dados.dtPublicacaoFim": data_publicacao_fim,
        "dados.origensSelecionadas": list(origens),
        "tipoDecisaoSelecionados": tipo_param,
        "dados.ordenacao": "dtPublicacao",
    }


def make_tjsp_cjsg_body(  # noqa: PLR0913 - um parâmetro por filtro do portal
    pesquisa: str,
    *,
    tipo_decisao: str = "acordao",
    origens: tuple[str, ...] = ("T", "R"),
    ementa: str = "",
    numero_recurso: str = "",
    classe: str = "",
    assunto: str = "",
    comarca: tuple[str, ...] = (),
    orgao_julgador: str = "",
    relator: tuple[str, ...] = (),
    juiz_prolator: tuple[str, ...] = (),
    data_inicio: str = "",
    data_fim: str = "",
) -> dict:
    """Build the form body sent by the TJSP cjsg scraper.

    Mirrors ``src/juscraper/courts/tjsp/client.py::TJSPScraper._build_cjsg_body`` so
    contract matchers can assert payload equality. Differences from the
    eSAJ-puros body: no ``conversationId``/``dtPublicacao*``; the
    ``*TreeSelection`` fields carry filter values rather than empty strings.
    """
    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    return {
        "dados.buscaInteiroTeor": pesquisa,
        "dados.pesquisarComSinonimos": "S",
        "dados.buscaEmenta": ementa,
        "dados.nuProcOrigem": numero_recurso,
        "dados.nuRegistro": "",
        **_campos_de_pessoa(relator, juiz_prolator),
        "classesTreeSelection.values": classe,
        "classesTreeSelection.text": "",
        "assuntosTreeSelection.values": assunto,
        "assuntosTreeSelection.text": "",
        **_campos_de_comarca(comarca),
        "secoesTreeSelection.values": orgao_julgador,
        "secoesTreeSelection.text": "",
        "dados.dtJulgamentoInicio": data_inicio,
        "dados.dtJulgamentoFim": data_fim,
        "dados.dtRegistroInicio": "",
        "dados.dtRegistroFim": "",
        "dados.ordenacao": "dtPublicacao",
        "dados.origensSelecionadas": list(origens),
        "tipoDecisaoSelecionados": tipo_param,
    }


def make_tjsp_cjpg_params(  # noqa: PLR0913 - um parâmetro por filtro do portal
    pesquisa: str,
    *,
    id_processo: str = "",
    classes: list[str] | None = None,
    assuntos: list[str] | None = None,
    varas: list[str] | None = None,
    data_inicio: str = "",
    data_fim: str = "",
) -> dict:
    """Build the query params sent to ``cjpg/pesquisar.do`` on TJSP.

    Mirrors ``src/juscraper/courts/_esaj/cjpg_download.py::cjpg_download``.
    ``id_processo`` is assumed already normalized (via ``clean_cnj``) — this
    helper does not normalize, to keep contract tests close to real HTTP.
    """
    classes_str = ",".join(classes) if classes else None
    assuntos_str = ",".join(assuntos) if assuntos else None
    varas_str = ",".join(varas) if varas else None
    return {
        "conversationId": "",
        "dadosConsulta.pesquisaLivre": pesquisa,
        "tipoNumero": "UNIFICADO",
        "numeroDigitoAnoUnificado": id_processo[:15],
        "foroNumeroUnificado": id_processo[-4:] if id_processo else "",
        "dadosConsulta.nuProcesso": id_processo,
        "classeTreeSelection.values": classes_str,
        "assuntoTreeSelection.values": assuntos_str,
        "dadosConsulta.dtInicio": data_inicio or None,
        "dadosConsulta.dtFim": data_fim or None,
        "varasTreeSelection.values": varas_str,
        "dadosConsulta.ordenacao": "DESC",
    }


def build_session(
    adapters: dict | None = None,
    headers: Mapping[str, str] | None = None,
) -> requests.Session:
    """Build a ``requests.Session`` with eSAJ headers preset.

    ``adapters`` lets TJCE attach its ``SECLEVEL=1`` adapter without this
    helper importing scraper-internal modules. ``headers`` overrides the
    default UA (e.g., TJSP uses Chrome flavour).
    """
    session = requests.Session()
    session.headers.update(headers or ESAJ_HEADERS)
    if adapters:
        for prefix, adapter in adapters.items():
            session.mount(prefix, adapter)
    return session


def fetch_cjpg_page1(session: requests.Session, base_url: str, pesquisa: str, **filtros: Any) -> requests.Response:
    """Primeira página do cjpg do eSAJ (TJSP e TJMS) para ``pesquisa`` e ``filtros`` (de ``make_tjsp_cjpg_params``).

    Passa antes por ``cjpg/open.do``, que grava o JSESSIONID e os cookies
    que o servidor passou a exigir de consultas anônimas. O raspador não faz
    isso, mas o navegador faz.
    """
    session.get(f"{base_url}cjpg/open.do", timeout=60)
    params = make_tjsp_cjpg_params(pesquisa, **filtros)
    resposta = session.get(f"{base_url}cjpg/pesquisar.do", params=params, timeout=60)
    resposta.raise_for_status()
    return resposta


def capture_cjpg_sem_campo(tribunal: str, session: requests.Session, base_url: str) -> None:
    """Grava ``cjpg/sem_campo.html``: a recusa do eSAJ à busca do cjpg sem nenhum campo preenchido.

    O formulário volta com "Preencha ao menos um campo de pesquisa." em
    ``#mensagemRetorno`` (TJSP e TJMS, 30/11/2026). A página é conferida como
    no raspador, por ``cjpg_n_results``, antes de ser gravada. Se a busca vier
    com a contagem, o eSAJ passou a aceitá-la: avisa e o sample gravado fica
    como está.

    Raises:
        RuntimeError: A resposta não é a recusa nem a página de resultados;
            nada é gravado.
    """
    conteudo = fetch_cjpg_page1(session, base_url, "").content
    try:
        cjpg_n_results(conteudo, tribunal=tribunal.upper())
    except BuscaRecusadaError as recusa:
        dump(samples_dir_for(tribunal, "cjpg") / "sem_campo.html", conteudo)
        logger.info("[%s] cjpg sem_campo (%r) → saved", tribunal, recusa.mensagem_do_portal)
        return
    except PaginaInesperadaError as erro:
        raise RuntimeError(
            f"[{tribunal}] cjpg sem campo: nem a recusa nem a contagem ({erro}); nada foi gravado"
        ) from erro
    logger.warning("[%s] o cjpg aceitou a busca sem campo; sem_campo.html fica como está", tribunal)


class PaginaNoLugarDoPdf(NamedTuple):
    """Uma página que ``cjsg/getArquivo.do`` serve no lugar do PDF, para :func:`capture_getarquivo_nao_pdf`."""

    nome: str
    """Nome do sample em ``tests/<tribunal>/samples/acordao/``."""
    marcador: bytes
    """Trecho do corpo que identifica a página: a marca de ``PAGINAS_NO_LUGAR_DO_PDF``, quando o raspador a conhece."""


# Sem ``casChecked=true`` a rota manda ao CAS: uma página que carrega
# ``sajcas/verificarLogin.js`` e redireciona por JavaScript para a mesma URL com
# ``casChecked=true``, que serve o PDF (``baixar_acordaos``). TJSP desde 2026-11 e
# TJMS desde 2026-12; o 302 para ``cjsg/jsp/verificarLoginArquivo.jsp`` termina
# em HTTP 200.
SEM_CASCHECKED = PaginaNoLugarDoPdf("getarquivo_sem_caschecked.html", MARCA_DO_CAS)


def capture_getarquivo_nao_pdf(
    tribunal: str, session: requests.Session, base_url: str, cd_acordao: str, pagina: PaginaNoLugarDoPdf
) -> None:
    """Grava ``acordao/<pagina.nome>``: a página que ``cjsg/getArquivo.do`` serve no lugar do PDF.

    O pedido vai sem ``casChecked``. Se vier o PDF, avisa e o sample gravado
    fica como está.

    Args:
        tribunal: Sigla do tribunal, minúscula.
        session: Sessão nova, sem login.
        base_url: Raiz do eSAJ do tribunal, terminada em ``/``.
        cd_acordao: Código do acórdão pedido.
        pagina: Nome do sample e marcador que a página tem de trazer.

    Raises:
        RuntimeError: Status diferente de 200, ou HTTP 200 que não é o PDF
            nem traz ``pagina.marcador``; nada é gravado.
    """
    r = session.get(f"{base_url}cjsg/getArquivo.do", params={"cdAcordao": cd_acordao, "cdForo": "0"}, timeout=60)
    if r.status_code == 200 and tem_cabecalho_pdf(r.content):
        logger.warning("[%s] getArquivo.do serviu o PDF; %s fica como está", tribunal, pagina.nome)
        return
    if r.status_code != 200 or pagina.marcador not in r.content:
        raise RuntimeError(
            f"[{tribunal}] esperava em getArquivo.do a página de {pagina.nome} ({pagina.marcador.decode()!r}), "
            f"veio HTTP {r.status_code} ({r.headers.get('Content-Type')!r}) sem ela; nada foi gravado"
        )
    dump(samples_dir_for(tribunal, "acordao") / pagina.nome, r.content)
    logger.info("[%s] acordao: getArquivo.do → %s saved", tribunal, pagina.nome)


def fetch_cjsg_pages(  # noqa: PLR0913 - sessão, consulta e as opções de cada tribunal
    session: requests.Session,
    base_url: str,
    pesquisa: str,
    paginas: Iterable[int] = (1,),
    *,
    tipo_decisao: str = "acordao",
    timeout: int = 60,
    body_builder=None,
) -> tuple[requests.Response, list[requests.Response]]:
    """Submit a cjsg query and fetch the requested pages.

    Mirrors the eSAJ scrapers' two-step flow (POST form, then GETs). Caller
    decides which responses to save — this helper is agnostic. Override
    ``body_builder`` to use ``make_tjsp_cjsg_body`` instead of the default.
    """
    tipo_param = "A" if tipo_decisao == "acordao" else "D"
    post_url = f"{base_url}cjsg/resultadoCompleta.do"
    builder = body_builder or make_esaj_body
    body = builder(pesquisa, tipo_decisao=tipo_decisao)

    post_resp = session.post(post_url, data=body, timeout=timeout, allow_redirects=True)
    post_resp.raise_for_status()

    get_responses: list[requests.Response] = []
    get_url = f"{base_url}cjsg/trocaDePagina.do"
    for pag in paginas:
        r = session.get(
            get_url,
            params={"tipoDeDecisao": tipo_param, "pagina": str(pag)},
            headers={"Accept": "text/html; charset=latin1;", "Referer": post_url},
            timeout=timeout,
        )
        r.encoding = "latin1"
        r.raise_for_status()
        get_responses.append(r)

    return post_resp, get_responses


@dataclass
class _Bloco:
    """O que ``dump`` gravaria dentro de um :func:`gravacao_conjunta`, e os samples antigos que saem com isso."""

    arquivos: dict[Path, bytes] = field(default_factory=dict)
    apagar: list[Path] = field(default_factory=list)


_BLOCOS: list[_Bloco] = []


@contextmanager
def gravacao_conjunta() -> Generator[None, None, None]:
    """Grava ao sair, e só se nada falhar, o que ``dump`` gravaria no bloco. Serve também de decorador.

    O script que captura vários arquivos de um cenário não deixa a pasta pela metade quando um pedido falha.
    """
    bloco = _Bloco()
    _BLOCOS.append(bloco)
    try:
        yield
    finally:
        _BLOCOS.pop()
    _entregar(bloco.arquivos, bloco.apagar)


def escrever(caminho: Path, conteudo: bytes) -> None:
    """Grava o arquivo (os testes da captura trocam esta função)."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(conteudo)


def apagar_ao_gravar(antigos: Iterable[Path]) -> None:
    """Apaga os samples ``antigos`` só quando os arquivos dos blocos abertos forem gravados.

    O script que regrava um cenário inteiro tira os arquivos que o portal deixou de servir; dentro de blocos, eles
    ficam até o bloco mais de fora gravar, e ficam de vez se algo falhar.
    """
    if _BLOCOS:
        _BLOCOS[-1].apagar.extend(antigos)
        return
    for antigo in antigos:
        antigo.unlink(missing_ok=True)


def _entregar(prontos: dict[Path, bytes], apagar: Iterable[Path] = ()) -> None:
    """Passa os arquivos ao bloco de fora, se houver, ou apaga os antigos e os grava."""
    apagar_ao_gravar(apagar)
    if _BLOCOS:
        _BLOCOS[-1].arquivos.update(prontos)
        return
    for caminho, conteudo in prontos.items():
        escrever(caminho, conteudo)


def dump(path: Path, data: bytes) -> None:
    """Grava o sample em ``path`` sem CPF, OAB e e-mail (:func:`~tests.fixtures.capture._redigir.redigir`).

    Dentro de um :func:`gravacao_conjunta`, o arquivo espera o fim do bloco.
    """
    _entregar({path: redigir(path, data)})


def dump_juntos(dest: Path, arquivos: dict[str, bytes]) -> None:
    """Grava ``arquivos`` em ``dest``, todos ou nenhum."""
    with gravacao_conjunta():
        for nome, conteudo in arquivos.items():
            dump(dest / nome, conteudo)
            logger.info("%s (%d bytes)", dest / nome, len(conteudo))


def capture_cjsg_samples(  # noqa: PLR0913 - consultas e ajustes de cada tribunal
    tribunal: str,
    base_url: str,
    *,
    adapters: dict | None = None,
    headers: Mapping[str, str] | None = None,
    body_builder=None,
    typical_query: str = "dano moral",
    single_page_query: str = "usucapiao extraordinario predio rural familia",
    no_results_query: str = "juscraper_probe_zero_hits_xyzqwe",
    typical_pages: tuple[int, ...] = (1, 2),
    monocratica_query: str | None = None,
) -> None:
    """Run the canonical cjsg queries and dump raw HTML.

    Writes to ``tests/<tribunal>/samples/cjsg/``:

    - ``post_initial.html`` — POST response (reused across scenarios)
    - ``results_normal_page_NN.html`` — typical multi-page
    - ``single_page.html`` — query whose hits fit in one page (n_pags == 1)
    - ``no_results.html`` — zero-hit page
    - ``monocratica_single_page.html`` — se ``monocratica_query`` for dada,
      ver :func:`capture_cjsg_monocratica_sample`

    Defaults are hand-picked to yield ≤20 hits across the five eSAJ courts
    in scope (TJAC/TJAL/TJAM/TJCE/TJMS). Override per-script if a layout
    refresh breaks the default. TJSP passes ``body_builder=make_tjsp_cjsg_body``
    and its Chrome-UA ``headers`` (see ``tjsp.py``) because its scraper sends a different
    body/UA.
    """
    dest = samples_dir_for(tribunal, "cjsg")
    session = build_session(adapters=adapters, headers=headers)

    post_resp, get_resps = fetch_cjsg_pages(
        session, base_url, typical_query, paginas=typical_pages, body_builder=body_builder
    )
    dump(dest / "post_initial.html", post_resp.content)
    for pag, resp in zip(typical_pages, get_resps, strict=False):
        dump(dest / f"results_normal_page_{pag:02d}.html", resp.content)
    logger.info("[%s] typical (%r) → %s page(s)", tribunal, typical_query, len(get_resps))

    _, single_resps = fetch_cjsg_pages(
        session, base_url, single_page_query, paginas=(1,), body_builder=body_builder
    )
    dump(dest / "single_page.html", single_resps[0].content)
    logger.info("[%s] single_page (%r) → saved", tribunal, single_page_query)

    _, none_resps = fetch_cjsg_pages(
        session, base_url, no_results_query, paginas=(1,), body_builder=body_builder
    )
    dump(dest / "no_results.html", none_resps[0].content)
    logger.info("[%s] no_results (%r) → saved", tribunal, no_results_query)

    if monocratica_query is not None:
        capture_cjsg_monocratica_sample(session, tribunal, base_url, monocratica_query, body_builder=body_builder)

    logger.info("[%s] ALL samples written to %s", tribunal, dest)


def capture_cjsg_duas_instancias(
    tribunal: str,
    base_url: str,
    pesquisa: str,
    *,
    headers: Mapping[str, str] | None = None,
    body_builder=None,
    **filtros: Any,
) -> None:
    """Grava ``cjsg/duas_instancias.html``: uma busca com decisões do tribunal e das turmas recursais numa página só.

    A busca que não cabe numa página ou não traz as duas não é gravada.
    """
    _, resps = fetch_cjsg_pages(
        build_session(headers=headers), base_url, pesquisa,
        body_builder=lambda termo, **kw: (body_builder or make_esaj_body)(termo, **filtros, **kw),
    )
    total, tabela = cjsg_n_results(resps[0].text), cjsg_ler_paginas([resps[0].text])
    contagem = tabela["instancia"].value_counts().to_dict()
    if len(contagem) < 2 or total != len(tabela):
        logger.warning(
            "[%s] cjsg duas_instancias (%r): %s resultados, %s na página; nada gravado",
            tribunal, pesquisa, total, contagem,
        )
        return
    dump(samples_dir_for(tribunal, "cjsg") / "duas_instancias.html", resps[0].content)
    logger.info("[%s] cjsg duas_instancias (%r, %s) → saved", tribunal, pesquisa, contagem)


def capture_cjsg_monocratica_sample(
    session: requests.Session,
    tribunal: str,
    base_url: str,
    pesquisa: str,
    *,
    body_builder=None,
) -> None:
    """Capture the 1st cjsg page of a monocratic-decision search.

    Grava ``tests/<tribunal>/samples/cjsg/monocratica_single_page.html``. A
    página de decisões monocráticas traz o total no input
    ``totalResultadoAbaRetornoFiltro-D``, e não no ``-A`` dos acórdãos.
    ``pesquisa`` precisa dar de 1 a 20 resultados (uma página); fora disso,
    ou sem o input ``-D``, nada é gravado.
    """
    _, resps = fetch_cjsg_pages(session, base_url, pesquisa, tipo_decisao="monocratica", body_builder=body_builder)
    doc = parse_html(resps[0].text)
    # Mesma leitura de ``cjsg_n_results``: só o input ``-D``, sem a cascata.
    n_results = _total_declarado(doc) if css_first(doc, "input#totalResultadoAbaRetornoFiltro-D") is not None else None
    if n_results is None or not 1 <= n_results <= 20:
        logger.warning(
            "[%s] cjsg monocratica_single_page (%r): sem o input -D com 1 a 20 resultados (lido: %s); nada gravado",
            tribunal,
            pesquisa,
            n_results,
        )
        return
    dump(samples_dir_for(tribunal, "cjsg") / "monocratica_single_page.html", resps[0].content)
    logger.info("[%s] cjsg monocratica_single_page (%r, %s resultados) → saved", tribunal, pesquisa, n_results)


class CasoDeAcordao(NamedTuple):
    """Um caso de :func:`capture_acordao_samples`.

    ``data_publicacao`` e ``tipo_decisao`` são as colunas do cjsg que
    ``baixar_acordaos_por_processo`` recebe; sem elas, vai só a data de julgamento.
    """

    cenario: str
    cnj: str
    data_julgamento: str
    data_publicacao: str | None = None
    tipo_decisao: Literal["acordao", "monocratica"] | None = None


def capture_acordao_samples(
    tribunal: str,
    casos: Iterable[tuple[str, str, str] | CasoDeAcordao],
) -> None:
    """Capture the movimentação route of ``baixar_acordaos_por_processo`` for each case.

    Runs the real ``jus.scraper(tribunal).baixar_acordaos_por_processo`` with a response
    hook that dumps every page to ``tests/<tribunal>/samples/acordao/<cenario>/``
    under a deterministic name, so the contract tests can register the same
    URLs offline. ``casos`` is ``(cenario, cnj, data_julgamento)`` or a
    :class:`CasoDeAcordao`. The PDF itself is not saved: the tests only need a
    body starting with ``%PDF``. Expected failures (``AcordaoIndisponivelError``)
    are printed, since some cases exist to capture the error pages. Each
    scenario folder is emptied once every case is captured,
    right before the outermost block writes the new files
    (``apagar_ao_gravar``): a document or page the portal renumbered would
    otherwise stay registered in the contracts next to the new capture.
    """
    lista = [CasoDeAcordao(*caso) for caso in casos]
    # As páginas de cada caso só são gravadas se todos passarem;
    # até lá, os samples antigos ficam.
    with gravacao_conjunta():
        for caso in lista:
            _capturar_caso_de_acordao(tribunal, caso)
        for cenario in dict.fromkeys(caso.cenario for caso in lista):
            apagar_ao_gravar(samples_dir_for(tribunal, f"acordao/{cenario}").glob("*.html"))


def _capturar_caso_de_acordao(tribunal: str, caso: CasoDeAcordao) -> None:
    """Um caso de :func:`capture_acordao_samples`."""
    cenario, cnj, data_julgamento = caso[:3]
    dest = samples_dir_for(tribunal, f"acordao/{cenario}")
    paginas: dict[str, int] = {}
    ultimo_documento: list[str] = []

    def _gravar(resposta: requests.Response, *_args: object, **_kwargs: object) -> None:
        url = urlparse(resposta.request.url or "")
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        rota = url.path.rsplit("/", 1)[-1]
        if rota == "search.do":
            nome = "search.html"
        elif rota == "show.do":
            nome = f"show_{query['processo.codigo']}.html"
        elif rota == "carregarMovimentacoesAjax.do":
            cd = query["cdProcesso"]
            indice = paginas[cd] = paginas.get(cd, -1) + 1
            nome = f"movimentacoes_{cd}_{indice}.html"
        elif rota == "verificarAcessoMovimentacao.do":
            ultimo_documento[:] = [query["cdDocumento"]]
            nome = f"verificar_acesso_{query['cdProcesso']}_{query['cdDocumento']}.html"
        elif rota == "abrirDocumentoEdt.do":
            nome = f"pasta_{query['cdProcesso']}_{ultimo_documento[0]}.html"
        else:
            return
        dump(dest / nome, resposta.content)

    # O PDF baixado não vira sample: vai para uma pasta temporária, apagada no fim.
    with tempfile.TemporaryDirectory() as pasta:
        scraper = jus.scraper(tribunal, download_path=pasta)
        scraper.session.hooks["response"].append(_gravar)
        try:
            caminho = baixar_um(
                scraper.baixar_acordaos_por_processo,
                processo=cnj,
                data_julgamento=data_julgamento,
                data_publicacao=caso.data_publicacao,
                tipo_decisao=caso.tipo_decisao,
            )
            logger.info("[%s] acordao/%s: %s %s -> %s", tribunal, cenario, cnj, data_julgamento, caminho)
        except AcordaoIndisponivelError as erro:
            logger.info(
                "[%s] acordao/%s: %s %s -> %s: %s",
                tribunal, cenario, cnj, data_julgamento, type(erro).__name__, erro,
            )


class _ComCpopg(Protocol):
    """Raspador com sessão ``requests`` e ``cpopg_download`` (PJe dos TRFs e do TJPE, eproc do TRF6)."""

    session: requests.Session

    def cpopg_download(self, id_cnj: str, /) -> list[str | None] | str:
        """HTML do detalhe de cada CNJ (a pasta só com ``retomada``)."""


def request_fn_da_sessao(session: requests.Session, timeout: float = 60) -> Callable[..., requests.Response]:
    """``request_fn`` que manda o pedido direto pela ``session``, para as funções de download do raspador.

    Descarta o ``perfil=`` da política do raspador: a captura pede sem retry e
    levanta no status de erro, como o ``raise_for_status`` do ``request_fn`` dele.
    """

    def request_fn(method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.pop("perfil", None)
        resposta = session.request(method, url, timeout=timeout, **kwargs)
        resposta.raise_for_status()
        return resposta

    return request_fn


@contextmanager
def respostas_da_sessao(session: requests.Session) -> Generator[list[requests.Response], None, None]:
    """Guarda, por um hook na sessão, cada resposta que ela receber dentro do bloco."""
    respostas: list[requests.Response] = []

    def guardar(resp: requests.Response, *_args: object, **_kwargs: object) -> None:
        respostas.append(resp)

    session.hooks["response"].append(guardar)
    try:
        yield respostas
    finally:
        session.hooks["response"].remove(guardar)


def respostas_do_cpopg(
    scraper: _ComCpopg,
    cnj: str,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> tuple[str | None, list[requests.Response]]:
    """Roda o ``cpopg_download`` de um raspador e devolve o detalhe e as respostas que ele usou.

    As respostas vêm de um hook na sessão. Ficam de fora os erros que o retry
    repetiu, os saltos de redirecionamento e o que ``descartar`` apontar (o
    desafio do WAF, no TJPE): sobra a resposta final de cada requisição.
    """
    with respostas_da_sessao(scraper.session) as respostas, warnings.catch_warnings():
        # Falha da consulta vira ``UserWarning`` no raspador; aqui ela interrompe a captura.
        warnings.filterwarnings("error", category=UserWarning)
        brutos = scraper.cpopg_download(cnj)
        assert isinstance(brutos, list)
        (html,) = brutos
    return html, [r for r in respostas if r.ok and not r.is_redirect and not descartar(r)]


def resposta_recusada(
    session: requests.Session,
    rotulo: str,
    chamar: Callable[[], object],
    erro: type[Exception] = PaginaInesperadaError,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> bytes:
    """Os bytes da resposta HTTP 200 que ``chamar`` recebe na ``session``, que o raspador precisa recusar com ``erro``.

    ``rotulo`` (``"[trf5] busca sem sessão"``) abre a mensagem quando o
    raspador aceita a resposta ou quando ela não é uma só com HTTP 200; o que
    ``descartar`` apontar (o desafio do WAF, no TJPE) fica de fora da conta.
    """
    with respostas_da_sessao(session) as respostas:
        try:
            chamar()
        except erro:
            pass
        else:
            raise RuntimeError(f"{rotulo}: o raspador aceitou a resposta, que devia ser recusada")
    respostas = [r for r in respostas if not descartar(r)]
    if len(respostas) != 1 or respostas[0].status_code != 200:
        raise RuntimeError(f"{rotulo}: esperava uma resposta HTTP 200, veio {[r.status_code for r in respostas]}")
    return respostas[0].content


def rotas(respostas: list[requests.Response]) -> list[str]:
    """``MÉTODO url`` de cada resposta, sem a query string."""
    return [f"{r.request.method} {(r.request.url or '').split('?')[0]}" for r in respostas]


# Token ``ca`` no formato dos verdadeiros (48 dígitos hexadecimais) que não
# vem de nenhuma busca: o detalhe do PJe responde "Acesso negado!", como com o
# token vencido.
CA_INEXISTENTE = "0" * 48
# ``idProcessoDoc`` que não é de peça nenhuma: com um ``ca`` válido, o PJe
# redireciona para ``error.seam`` (visto no TRF5 e no TJPE em 09/12/2026).
ID_PECA_INEXISTENTE = "999999999"


def capturar_busca_sem_resultado(
    scraper: TRFConsultaScraper,
    cnj: str,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> tuple[bytes, dict[str, str]]:
    """``search_no_results.html`` de um CNJ do PJe que não existe, e o formulário que a busca enviou.

    O ``scraper`` precisa já ter feito uma consulta, que deixa o formulário na
    sessão: sem token ``ca``, o ``cpopg_download`` faz então só o POST da
    busca. O formulário devolvido serve para repetir a mesma busca numa sessão
    sem o cookie dele, sem consultar o portal de novo.
    """
    listview = scraper.BASE_URL + LISTVIEW_PATH
    _, respostas = respostas_do_cpopg(scraper, cnj, descartar)
    obtidas = rotas(respostas)
    if obtidas != [f"POST {listview}"]:
        raise RuntimeError(
            f"[{scraper.TRIBUNAL_NAME.lower()}] {cnj}: esperava só o POST de uma busca sem resultado, "
            f"numa sessão que já tem o formulário; veio {obtidas}"
        )
    return respostas[0].content, corpo_form_enviado(respostas[0].request)


def capturar_quadro_de_pessoas(
    scraper: TRFConsultaScraper,
    cnj: str,
    tabela: TabelaPaginada,
    nomes: tuple[str, ...],
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> dict[str, bytes]:
    """O detalhe de ``cnj`` e as páginas 2..N só de ``tabela``, com os ``nomes`` dos arquivos nessa ordem.

    Para nesse quadro: as outras tabelas de um processo com tanta gente seriam dezenas de pedidos.
    """
    rotulo = f"[{scraper.TRIBUNAL_NAME.lower()}] {cnj}"
    busca = scraper._buscar(numero=format_cnj(cnj))  # noqa: SLF001 - a busca de produção, sem o lote
    ca = ca_da_busca(busca, scraper.TRIBUNAL_NAME)
    if ca is None:
        raise RuntimeError(f"{rotulo}: a busca não achou o processo")
    with respostas_da_sessao(scraper.session) as todas:
        detalhe = fetch_detail(scraper, scraper.BASE_URL, ca)
        scraper.intervalo_entre_pedidos.marcar_pedido()
        com_paginas_extras(scraper, detalhe, tabela, ca)
    respostas = [r for r in todas if not descartar(r)]
    if len(respostas) != len(nomes):
        raise RuntimeError(f"{rotulo}: esperava {tabela.itens} em {len(nomes)} respostas, veio {len(respostas)}")
    return {nome: r.content for nome, r in zip(nomes, respostas, strict=True)}


def capturar_paginado(
    scraper: TRFConsultaScraper,
    cnj: str,
    contagens: Iterable[tuple[TabelaPaginada, int]],
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> tuple[dict[str, bytes], MovsPagination]:
    """``detail_paginated.html`` e ``movs_page_2.html`` de um CNJ do PJe, e o paginador das movimentações.

    O CNJ precisa de uma página extra de movimentações e documentos numa
    página só: o ``cpopg_download`` faz busca, detalhe e um POST do paginador
    do Richfaces. ``contagens`` traz o total de cada tabela com que os
    contratos contam; o processo que mudou levanta antes de gravar.
    """
    rotulo = f"[{scraper.TRIBUNAL_NAME.lower()}] {cnj}"
    listview, detalhe = scraper.BASE_URL + LISTVIEW_PATH, scraper.BASE_URL + DETAIL_PATH
    _, respostas = respostas_do_cpopg(scraper, cnj, descartar)
    obtidas = rotas(respostas)
    if obtidas != [f"POST {listview}", f"GET {detalhe}", f"POST {detalhe}"]:
        raise RuntimeError(
            f"{rotulo}: esperava busca, detalhe e uma página extra de movimentações, "
            f"veio {obtidas} (o processo ganhou movimentações ou documentos?)"
        )
    html = respostas[1].content.decode("latin-1")
    for tabela, esperado in contagens:
        paginacao = paginacao_da_tabela(html, tabela, scraper.TRIBUNAL_NAME)
        obtido = paginacao.conferencia.n_resultados if paginacao else 0
        if obtido != esperado:
            raise RuntimeError(
                f"{rotulo}: esperava {esperado} {tabela.itens}, veio {obtido} (os contratos contam com o número antigo)"
            )
    paginacao = paginacao_da_tabela(html, MOVIMENTACOES, scraper.TRIBUNAL_NAME)
    if paginacao is None or not isinstance(paginacao.paginador, MovsPagination):
        raise RuntimeError(f"{rotulo}: o detalhe veio sem o paginador das movimentações")
    arquivos = {"detail_paginated.html": respostas[1].content, "movs_page_2.html": respostas[2].content}
    return arquivos, paginacao.paginador


def pagina_2_sem_sessao(
    sem_sessao: TRFConsultaScraper,
    paginador: MovsPagination,
    ca: str,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> bytes:
    """A página 2 das movimentações pedida numa sessão sem o cookie do formulário: o redirecionamento para o login."""
    sigla = sem_sessao.TRIBUNAL_NAME
    return resposta_recusada(
        sem_sessao.session,
        f"[{sigla.lower()}] página 2 sem sessão",
        lambda: conferir(
            fetch_movs_page(sem_sessao, sem_sessao.BASE_URL, paginador, 2, ca), MOVIMENTACOES.pagina, sigla
        ),
        SessaoExpiradaError,
        descartar,
    )


def _primeira_peca(detalhe: str, rotulo: str) -> tuple[str, str]:
    """O ``(ca, idProcessoDoc)`` da primeira peça de ``detalhe``; levanta se ele não tem peça."""
    pecas = extract_documento_urls(detalhe)
    if not pecas:
        raise RuntimeError(f"{rotulo} o detalhe veio sem peças")
    return pecas[0]


def capturar_pecas(
    scraper: TRFConsultaScraper,
    detalhe: str,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> dict[str, bytes]:
    """A primeira peça de ``detalhe`` pelo visualizador e a página de erro do PJe para a peça que não existe.

    ``scraper`` tem de ser o raspador que acabou de baixar ``detalhe``: o
    token ``ca`` da peça vale só na sessão dele. ``peca.html`` sai de
    :func:`fetch_documento`, o fluxo de produção, que confere o visualizador
    (``PECA``). ``peca_erro.html`` é o mesmo ``ca`` com um ``idProcessoDoc``
    que não existe: o PJe redireciona para ``error.seam``, e o arquivo guarda
    a página final, que o raspador tem de recusar mesmo servida no endereço
    da peça. O que ``descartar`` apontar (o desafio do WAF, no TJPE) e os
    saltos dos redirecionamentos ficam de fora da página de erro.
    """
    rotulo = f"[{scraper.TRIBUNAL_NAME.lower()}]"
    ca, id_peca = _primeira_peca(detalhe, rotulo)

    def pedir_peca_inexistente() -> None:
        try:
            fetch_documento(scraper, scraper.BASE_URL, ca, ID_PECA_INEXISTENTE)
        except SessaoExpiradaError as exc:
            # A página gravada seria o formulário ou o login, e não a de erro do PJe.
            raise RuntimeError(f"{rotulo} peça inexistente: a sessão expirou durante a captura") from exc

    return {
        "peca.html": fetch_documento(scraper, scraper.BASE_URL, ca, id_peca),
        "peca_erro.html": resposta_recusada(
            scraper.session,
            f"{rotulo} peça inexistente",
            pedir_peca_inexistente,
            descartar=lambda resp: resp.is_redirect or descartar(resp),
        ),
    }


def capturar_paginas_de_erro(
    com_sessao: TRFConsultaScraper,
    busca: dict[str, str],
    detalhe: str,
    paginador: MovsPagination,
    descartar: Callable[[requests.Response], bool] = lambda _resp: False,
) -> dict[str, bytes]:
    """O que o PJe responde com HTTP 200 no lugar da busca, do detalhe, da página 2 das movimentações e da peça.

    ``com_sessao`` é o raspador da consulta, e ``busca``, o formulário que na
    sessão dele volta sem resultado (de :func:`capturar_busca_sem_resultado`)
    e aqui é repetido sem a sessão. A peça pedida é a primeira de ``detalhe``,
    e a página 2, a de ``paginador``. O que ``descartar`` apontar (o desafio
    do WAF, no TJPE) fica de fora de cada resposta.
    """
    rotulo = f"[{com_sessao.TRIBUNAL_NAME.lower()}]"
    # Uma sessão que não pediu o formulário é, para o PJe, uma sessão expirada.
    sem_sessao = type(com_sessao)(sleep_time=0.5)
    id_peca = _primeira_peca(detalhe, rotulo)[1]
    return {
        "search_sessao_expirada.html": resposta_recusada(
            sem_sessao.session,
            f"{rotulo} busca sem sessão",
            lambda: submit_search(sem_sessao, sem_sessao.BASE_URL, busca),
            SessaoExpiradaError,
            descartar,
        ),
        "detail_acesso_negado.html": resposta_recusada(
            com_sessao.session,
            f"{rotulo} detalhe com ca inexistente",
            lambda: fetch_detail(com_sessao, com_sessao.BASE_URL, CA_INEXISTENTE),
            descartar=descartar,
        ),
        "movs_page_sessao_expirada.html": pagina_2_sem_sessao(sem_sessao, paginador, CA_INEXISTENTE, descartar),
        # A peça segue os redirecionamentos HTTP (documentoSemLoginHTML.seam →
        # login.seam?cid=... → listView.seam); grava-se a página final.
        "peca_sessao_expirada.html": resposta_recusada(
            sem_sessao.session,
            f"{rotulo} peça sem sessão",
            lambda: fetch_documento(sem_sessao, sem_sessao.BASE_URL, CA_INEXISTENTE, id_peca),
            SessaoExpiradaError,
            descartar=lambda resp: resp.is_redirect or descartar(resp),
        ),
    }
