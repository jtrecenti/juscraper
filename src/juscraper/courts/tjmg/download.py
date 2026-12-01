"""HTTP-level helpers for the TJMG jurisprudence search."""
from __future__ import annotations

import functools
import logging
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import requests

from juscraper.core.exceptions import CaptchaEsgotadoError, ColetaParcialError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_dividindo_por_data
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Paginas,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    descrever_paginas,
    exigir_pagina,
    menor_pagina,
    pagina_pedida,
)
from juscraper.utils.params import OPEN_ENDED_DATE_FLOOR_DATE, ler_data_usuario, to_br_date

from .parse import (
    INICIO_DO_ACORDAO,
    cjsg_parse,
    data_de_julgamento,
    id_do_acordao,
    levantar_se_muitos_resultados,
    levantar_se_sem_lista,
    listas_da_busca_categorizada,
    total_da_busca_categorizada,
    total_de_muitos_resultados,
)

logger = logging.getLogger("juscraper.tjmg")

BASE = "https://www5.tjmg.jus.br/jurisprudencia"
FORM_URL = f"{BASE}/formEspelhoAcordao.do"
SEARCH_URL = f"{BASE}/pesquisaPalavrasEspelhoAcordao.do"
CAPTCHA_IMG_URL = f"{BASE}/captcha.svl"
DWR_VALIDATE_URL = (
    f"{BASE}/dwr/call/plaincall/ValidacaoCaptchaAction.isCaptchaValid.dwr"
)

PERFIL_CJSG = "cjsg"
"""Perfil HTTP de todas as requisicoes do ``cjsg`` (formulario, captcha e busca)."""

RESULTS_PER_PAGE = 10

# A busca comum (não a categorizada) com mais resultados que isto não é
# listada: o portal responde "Sua pesquisa encontrou muitos resultados (N) e
# não pode ser exibida", só com a contagem. Medido em 30/11/2026, em "dano
# moral" na ementa: as janelas do início de 2025 com 3.694, 3.961, 4.812 e
# 4.927 resultados vieram listadas (a de 3.961 até a última página, a 397), e
# as com 5.023, 5.090 e 5.124, recusadas. O teto exato fica entre 4.927 e
# 5.023; uma janela recusada abaixo dele também é partida
# (``_contar_na_divisao``). O ``N`` é o total real (ver
# ``total_de_muitos_resultados``). A busca categorizada, que aparece abaixo do
# teto quando há acórdãos de repetitivos, lista cada categoria inteira: a de
# 4.140 acórdãos de março de 2025 respondeu na última página, a 414.
MAX_RESULTS = 5000
# Início das janelas quando a busca dividida por data não informa
# ``data_julgamento_inicio``: o piso da biblioteca (``OPEN_ENDED_DATE_FLOOR``).
# Medido em 30/11/2026: "dano moral" sem data tem 492.297 resultados, e de
# 01/01/1990 a 31/12/2005, 20.273.
PISO_DATA_JULGAMENTO = OPEN_ENDED_DATE_FLOOR_DATE

_TOTAL_RE = re.compile(r"totalLinhas=(\d+)")
# O aviso de nenhum resultado, no lugar da lista: "Nenhum Espelho do Acórdão foi encontrado".
_AVISO_VAZIO_RE = re.compile(r'<p class="aviso">\s*Nenhum Espelho do Ac', re.IGNORECASE)
# Posição de cada acórdão na busca, no link dele ("numeroRegistro=11").
_NUMERO_REGISTRO_RE = re.compile(r"numeroRegistro=(\d+)")

_FORMULARIO = PaginaEsperada(
    "TJMG",
    "formulário de busca",
    lambda resp: 'id="PalavrasEspelhoAcordaoForm"' in resp.text,
    "o formulário de busca de acórdãos",
    "a sessão aberta nele é a que valida o captcha",
)


def _n_acordaos(html: str) -> int | None:
    """Acórdãos da página: ``0`` no aviso de nenhum resultado, ``None`` se ela não é a lista."""
    n = html.count(INICIO_DO_ACORDAO)
    if n:
        return n
    return 0 if _AVISO_VAZIO_RE.search(html) else None


def _acordaos(html: str) -> tuple[int, list[str]] | None:
    """Acórdãos da página (:func:`_n_acordaos`) e a posição na busca (``numeroRegistro``) de cada um."""
    n_itens = _n_acordaos(html)
    return None if n_itens is None else (n_itens, _NUMERO_REGISTRO_RE.findall(html))


_LISTA = PaginaEsperada(
    "TJMG",
    "cjsg",
    lambda html: _n_acordaos(html) is not None,
    "a lista de acórdãos",
    "não traz acórdãos nem o aviso de nenhum resultado. A validação do captcha pode ter "
    "expirado, ou o portal mudou de layout",
)


def _solve_captcha(
    request_fn: RequestFn,
    session: requests.Session,
    max_attempts: int = 3,
) -> bool:
    """Fetch a TJMG captcha image, decode it with txtcaptcha, validate via DWR.

    Returns True on success. The validation side-effect is stored in the
    server-side session, so subsequent search requests succeed. The local
    loop of up to ``max_attempts`` tries is a semantic retry (wrong OCR
    decoding) — distinct from the transport-level retry already centralized
    in ``request_fn`` (perfil ``"cjsg"``) for 403/429/500/502/503/504, timeouts and
    dropped connections.
    """
    try:
        import txtcaptcha  # noqa: PLC0415 - extra opcional
    except ImportError as exc:  # pragma: no cover - dependency check
        raise RuntimeError(
            "TJMG requires txtcaptcha to decode its image captcha. "
            "Install it with `pip install txtcaptcha`."
        ) from exc

    jsid = session.cookies.get("JSESSIONID", "")
    for attempt in range(1, max_attempts + 1):
        img_resp = request_fn(
            "GET", f"{CAPTCHA_IMG_URL}?{time.time()}", perfil=PERFIL_CJSG
        )
        img = img_resp.content
        with tempfile.NamedTemporaryFile(
            mode="wb", prefix="tjmg_captcha_", suffix=".png", delete=False
        ) as f:
            f.write(img)
            tmp = Path(f.name)
        try:
            codes = txtcaptcha.decrypt([str(tmp)], mask="[0-9]", length=5)
        finally:
            tmp.unlink(missing_ok=True)
        code = codes[0] if isinstance(codes, list) else codes
        body = (
            "callCount=1\n"
            "page=/jurisprudencia/captcha.do\n"
            f"httpSessionId={jsid}\n"
            "scriptSessionId=juscrapertjmgsession\n"
            "c0-scriptName=ValidacaoCaptchaAction\n"
            "c0-methodName=isCaptchaValid\n"
            "c0-id=0\n"
            f"c0-param0=string:{code}\n"
            "batchId=0\n"
        )
        resp = request_fn(
            "POST",
            DWR_VALIDATE_URL,
            data=body,
            headers={"Content-Type": "text/plain"},
            perfil=PERFIL_CJSG,
        )
        if "'0','0',true" in resp.text:
            return True
        logger.warning("TJMG captcha attempt %s failed (code=%s)", attempt, code)
    return False


def _build_params(
    pesquisa: str,
    pagina: int,
    total: int,
    pesquisar_por: str,
    order_by: str,
    data_julgamento_inicial: str,
    data_julgamento_final: str,
    data_publicacao_inicial: str,
    data_publicacao_final: str,
    linhas_por_pagina: int,
) -> dict:
    offset = (pagina - 1) * linhas_por_pagina + 1
    return {
        "numeroRegistro": str(offset),
        "totalLinhas": str(total),
        "paginaNumero": str(pagina),
        "palavras": pesquisa,
        "pesquisarPor": pesquisar_por,
        "orderByData": order_by,
        "codigoOrgaoJulgador": "",
        "codigoCompostoRelator": "",
        "classe": "",
        "codigoAssunto": "",
        "dataPublicacaoInicial": data_publicacao_inicial,
        "dataPublicacaoFinal": data_publicacao_final,
        "dataJulgamentoInicial": data_julgamento_inicial,
        "dataJulgamentoFinal": data_julgamento_final,
        "siglaLegislativa": "",
        "referenciaLegislativa": (
            "Clique na lupa para pesquisar as referências cadastradas..."
        ),
        "numeroRefLegislativa": "",
        "anoRefLegislativa": "",
        "legislacao": "",
        "norma": "",
        "descNorma": "",
        "complemento_1": "",
        "listaPesquisa": "",
        "descricaoTextosLegais": "",
        "observacoes": "",
        "linhasPorPagina": str(linhas_por_pagina),
        "pesquisaPalavras": "Pesquisar",
    }


def _fetch_page(request_fn: RequestFn, params: dict) -> str:
    resp = request_fn("GET", SEARCH_URL, params=params, perfil=PERFIL_CJSG)
    resp.encoding = "iso-8859-1"
    return resp.text


def _validate_session(
    request_fn: RequestFn,
    session: requests.Session,
    max_attempts: int = 3,
) -> None:
    """Open the search form and validate the captcha in the current session.

    Usado na abertura do ``cjsg`` e de novo quando a validacao expira no meio
    da paginacao (HTTP 401), para que as duas entradas repitam a mesma
    sequencia (formulario, captcha, DWR) e a mesma mensagem de erro.

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha nas ``max_attempts``
            tentativas (motivo ``captcha_esgotado``).
    """
    exigir_pagina(request_fn("GET", FORM_URL, perfil=PERFIL_CJSG), _FORMULARIO, url=FORM_URL)
    if not _solve_captcha(request_fn, session, max_attempts=max_attempts):
        raise CaptchaEsgotadoError(
            f"TJMG captcha validation failed after {max_attempts} attempts."
        )


def _fetch_page_revalidating(
    request_fn: RequestFn,
    session: requests.Session,
    params: dict,
    max_revalidations: int = 2,
) -> str:
    """Fetch a result page, re-solving the captcha when the session expires.

    A validacao do captcha expira no meio da paginacao (observado em torno
    da 15a pagina): o backend passa a responder HTTP 401. Nesse caso,
    revalidamos o captcha na mesma sessao e repetimos a pagina.
    """
    for attempt in range(max_revalidations + 1):
        try:
            return _fetch_page(request_fn, params)
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            if status != 401 or attempt == max_revalidations:
                raise
            logger.info("TJMG: sessao do captcha expirou (HTTP 401); revalidando.")
            _validate_session(request_fn, session)
    raise AssertionError("unreachable")  # pragma: no cover


def _extract_total(html: str) -> int | None:
    muitos = total_de_muitos_resultados(html)
    if muitos is not None:
        return muitos
    m = _TOTAL_RE.search(html)
    if m:
        return int(m.group(1))
    return None


def _contagem(primeira: str, linhas_por_pagina: int) -> Contagem[int]:
    """Os totais de acórdãos e de páginas de uma lista, lidos na página 1 dela.

    Raises:
        PaginaInesperadaError: A página não é a lista (:data:`_LISTA`), traz
            acórdãos sem o total (``totalLinhas``) ou mais acórdãos que ele.
    """
    exigir_pagina(primeira, _LISTA, pagina=1, url=SEARCH_URL)
    n_linhas = _n_acordaos(primeira)
    total = _extract_total(primeira)
    if total is None and not n_linhas:
        total = 0  # o aviso de nenhum resultado
    return contagem_pelos_resultados(
        total, resultados_por_pagina=linhas_por_pagina, tribunal="TJMG", n_linhas=n_linhas
    )


def cjsg_download(
    pesquisa: str,
    paginas: Paginas | None,
    pesquisar_por: str,
    order_by: str,
    data_julgamento_inicial: str,
    data_julgamento_final: str,
    data_publicacao_inicial: str,
    data_publicacao_final: str,
    linhas_por_pagina: int,
    sleep_time: float,
    *,
    request_fn: RequestFn,
    session: requests.Session,
    auto_chunk: bool = True,
) -> list:
    """Executa a busca de acórdãos no TJMG e devolve o HTML bruto de cada página.

    Args:
        pesquisa: Termo de busca livre.
        paginas: Páginas a baixar (1-based), em
            cada lista da busca; ``None`` baixa todas.
        pesquisar_por: Campo em que buscar: ``"ementa"`` ou ``"acordao"``.
        order_by: Ordem, como o portal a recebe (``"2"``, ``"1"`` ou ``"0"``).
        data_julgamento_inicial: Início do intervalo de julgamento
            (``DD/MM/AAAA``).
        data_julgamento_final: Fim do intervalo de julgamento (``DD/MM/AAAA``).
        data_publicacao_inicial: Início do intervalo de publicação
            (``DD/MM/AAAA``).
        data_publicacao_final: Fim do intervalo de publicação (``DD/MM/AAAA``).
        linhas_por_pagina: Resultados por página.
        sleep_time: Pausa, em segundos, entre as páginas.
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``; em
            uso normal, ``TJMGScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), chamada com o perfil
            :data:`PERFIL_CJSG`, que centraliza o backoff exponencial para
            403/429/500/502/503/504, timeout e conexão derrubada.
        session: Compartilhada com ``request_fn`` (mesma session do
            :class:`HTTPScraper`). Precisamos do handle direto para ler o
            ``JSESSIONID`` do cookie jar e montá-lo no body DWR do captcha.
        auto_chunk: Com ``paginas=None``, a busca que o portal recusa por
            passar de :data:`MAX_RESULTS` ("muitos resultados") é dividida por
            data de julgamento (:func:`_baixar_dividindo`). Sem ele, ou com
            ``paginas`` explícito, ela levanta ``ValueError``.

    Returns:
        HTML bruto de cada página baixada.
    """
    _validate_session(request_fn, session)

    def params(pagina: int, total: int, extra: dict[str, str]) -> dict:
        base = _build_params(
            pesquisa=pesquisa,
            pagina=pagina,
            total=total,
            pesquisar_por=pesquisar_por,
            order_by=order_by,
            data_julgamento_inicial=data_julgamento_inicial,
            data_julgamento_final=data_julgamento_final,
            data_publicacao_inicial=data_publicacao_inicial,
            data_publicacao_final=data_publicacao_final,
            linhas_por_pagina=linhas_por_pagina,
        )
        return {**base, **extra}

    base = params(1, 1, {})
    first_html = _fetch_page(request_fn, base)
    if paginas is None and auto_chunk and _passa_do_teto(first_html):
        return _baixar_dividindo(
            first_html,
            lambda pagina, total, extra: _fetch_page_revalidating(request_fn, session, params(pagina, total, extra)),
            data_julgamento_inicial,
            data_julgamento_final,
            linhas_por_pagina,
            sleep_time,
            base,
        )
    levantar_se_muitos_resultados(first_html)
    listas = _listas(first_html, base)
    results: list = []
    for posicao, (nome, extra) in enumerate(listas):
        lista = _Lista(nome, [s for s, _ in listas[posicao + 1:]], first_html if nome is None else None)
        _baixar_lista(
            results,
            functools.partial(_buscar_pagina, request_fn, session, functools.partial(params, extra=extra)),
            lista,
            paginas,
            linhas_por_pagina,
            sleep_time,
        )
    return results


def _listas(first_html: str, base: dict) -> list[tuple[str | None, dict[str, str]]]:
    """As listas a baixar: ``[(None, {})]`` na busca comum, uma por categoria na categorizada.

    Na categorizada, cada lista leva os parâmetros que o link dela acrescenta
    à busca (``excluirRepetitivos=true``, ``listaClasse=600``). A página com o
    erro do banco (``ORA-20000``) levanta :class:`TJMGBuscaSemListaError`.
    """
    listas: list[tuple[str | None, dict[str, str]]] = [
        (nome, {chave: valor for chave, valor in link.items() if chave not in base})
        for nome, link in listas_da_busca_categorizada(first_html)
    ]
    if listas and all(extra for _, extra in listas):
        return listas
    levantar_se_sem_lista(first_html)
    return [(None, {})]


def _buscar_pagina(
    request_fn: RequestFn, session: requests.Session, params: Callable[[int, int], dict], pagina: int, total: int
) -> str:
    return _fetch_page_revalidating(request_fn, session, params(pagina, total))


class _Lista(NamedTuple):
    """Uma lista da busca: o nome na busca categorizada (``None`` na comum), as seguintes e a página 1 já baixada."""

    nome: str | None
    seguintes: list[str | None]
    primeira: str | None


def _baixar_lista(
    results: list,
    buscar: Callable[[int, int], str],
    lista: _Lista,
    paginas: Paginas | None,
    linhas_por_pagina: int,
    sleep_time: float,
) -> None:
    """Acrescenta a ``results`` as ``paginas`` de uma lista, a partir da página 1.

    ``buscar(pagina, total)`` baixa uma página da lista. A página 1 sai antes
    das demais, porque elas mandam o total lido nela. A página que falha com
    outra já em ``results`` (inclusive de uma lista anterior) levanta
    :class:`ColetaParcialError`.
    """
    primeira = _primeira_da_lista(results, buscar, lista, sleep_time)
    pagina = 1
    try:
        contagem = _contagem(primeira, linhas_por_pagina)
        total = contagem.n_resultados
        if total == 0:
            logger.info("TJMG: nenhum resultado para a pesquisa.")
            if pagina_pedida(paginas, 1):
                results.append(primeira)
            return
        # Sem página desta lista baixada, a que falha é a primeira requisição do laço, a menor pedida.
        pagina = menor_pagina(paginas)
        results.extend(baixar_paginas_pedidas(
            paginas,
            lambda pagina: buscar(pagina, total),
            contagem,
            tribunal="TJMG",
            sleep_time=sleep_time,
            pagina_1=primeira,
            ler_parcial=lambda baixadas: cjsg_parse([*results, *baixadas]),
            # Na busca comum, o texto padrão; na categorizada, o que nomeia as listas.
            mensagem_parcial=None if lista.nome is None else lambda faltando, n_baixadas, exc: _mensagem_parcial(
                lista, faltando[0], faltando, len(results) + n_baixadas, exc
            ),
            itens_da_pagina=_acordaos,
            itens="acórdãos",
        ))
    except ColetaParcialError:
        raise
    except Exception as exc:
        if not results:
            raise
        raise _falha_da_lista(results, lista, pagina, exc) from exc


def _primeira_da_lista(results: list, buscar: Callable[[int, int], str], lista: _Lista, sleep_time: float) -> str:
    """A página 1 da lista: a já baixada na busca comum, ou a baixada aqui na categorizada."""
    if lista.primeira is not None:
        return lista.primeira
    time.sleep(sleep_time)
    try:
        primeira = buscar(1, 1)
    except Exception as exc:  # vai para ColetaParcialError se uma lista anterior já trouxe páginas
        if not results:
            raise
        raise _falha_da_lista(results, lista, 1, exc) from exc
    levantar_se_sem_lista(primeira)
    return primeira


def _falha_da_lista(results: list, lista: _Lista, pagina: int, exc: Exception) -> ColetaParcialError:
    """O ``ColetaParcialError`` da lista de que nada entrou: falta a lista inteira, como foi pedida."""
    mensagem = _mensagem_parcial(lista, pagina, None, len(results), exc)
    return ColetaParcialError(mensagem, resultado=cjsg_parse(results), falhas=[(None, None, exc)])


def _mensagem_parcial(lista: _Lista, pagina: int, faltando: list[int] | None, n_baixadas: int, exc: Exception) -> str:
    """Texto do ``ColetaParcialError`` da busca categorizada quando ``pagina`` falha com ``n_baixadas`` já baixadas.

    A pagina que falha encerra a paginacao, ao contrario do auto-chunk do
    eSAJ, que tenta as janelas seguintes: depois das tentativas do perfil
    ``"cjsg"``, o portal costuma seguir fora do ar, e as paginas seguintes
    custariam as mesmas tentativas. A mensagem nomeia a lista da pagina
    (``faltando`` ``None`` quando nada dela foi baixado) e as listas
    seguintes, nao baixadas; ``paginas=`` vale para todas as listas, entao a
    mensagem nao sugere pedir de novo so as que faltam. A busca comum usa o
    texto padrão de :func:`~juscraper.utils.pagination.mensagem_de_coleta_parcial`.
    """
    faltam = "a lista inteira" if faltando is None else f"as páginas {descrever_paginas(faltando)}"
    mensagem = (
        f"TJMG cjsg: a página {pagina} da lista {lista.nome!r} falhou ({exc!r}), e a busca parou. "
        f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
        f"da lista {lista.nome!r}, faltam {faltam}"
    )
    return mensagem + (f", e as listas seguintes, {lista.seguintes}, não foram baixadas." if lista.seguintes else ".")


def _total_da_pagina(html: str) -> int | None:
    """O total da página 1 de uma busca: o das categorias, o de "muitos resultados" ou ``totalLinhas``.

    ``0`` no aviso de nenhum resultado; ``None`` quando a página não traz contagem nenhuma.
    """
    for total in (total_da_busca_categorizada(html), _extract_total(html)):
        if total is not None:
            return total
    return 0 if _AVISO_VAZIO_RE.search(html) else None


@dataclass
class _PaginaDaDivisao:
    """Uma página da busca dividida por data: o HTML e os acórdãos dele.

    A divisão retira de ``acordaos``, no lugar, o acórdão que já veio numa
    janela anterior, e :meth:`texto` remonta o HTML com os que ficaram.
    ``extra`` é o que a consulta da página acrescenta à busca: as datas da
    janela e, numa lista da busca categorizada, o parâmetro dela.
    """

    html: str
    extra: dict[str, str]
    acordaos: list[str] | None = field(init=False)

    def __post_init__(self) -> None:
        """``acordaos`` é ``None`` quando a página não é a lista nem o aviso de nenhum resultado."""
        self.acordaos = None if _n_acordaos(self.html) is None else self.html.split(INICIO_DO_ACORDAO)[1:]

    def texto(self) -> str:
        """O HTML da página com os acórdãos que ficaram, que :func:`cjsg_parse` lê."""
        if self.acordaos is None:
            return self.html
        cabecalho = self.html.split(INICIO_DO_ACORDAO, 1)[0]
        return cabecalho + "".join(INICIO_DO_ACORDAO + acordao for acordao in self.acordaos)


def _passa_do_teto(primeira: str) -> bool:
    """Se a página 1 da busca pede a divisão: "muitos resultados", ou um total acima de :data:`MAX_RESULTS`."""
    total = _contar_na_divisao(_PaginaDaDivisao(primeira, {}))
    return total is not None and total > MAX_RESULTS


def _acordaos_da_divisao(pagina: _PaginaDaDivisao) -> list[str] | None:
    """Os acórdãos da página, que a divisão confere e de que retira os repetidos; ``None`` fora da lista."""
    return pagina.acordaos


def _contar_na_divisao(pagina: _PaginaDaDivisao) -> int | None:
    """O total da página na divisão: a de "muitos resultados" passa sempre do teto.

    Ela não tem lista, e a janela é partida mesmo que o ``N`` não passe de
    :data:`MAX_RESULTS`, que é um valor medido entre os dois lados do teto.
    """
    muitos = total_de_muitos_resultados(pagina.html)
    if muitos is not None:
        return max(muitos, MAX_RESULTS + 1)
    return _total_da_pagina(pagina.html)


def _datas_da_janela(inicio: str | None, fim: str | None) -> dict[str, str]:
    """Os parâmetros de data de julgamento de uma janela da divisão, que chega em ``AAAA-MM-DD``."""
    return {"dataJulgamentoInicial": to_br_date(inicio) or "", "dataJulgamentoFinal": to_br_date(fim) or ""}


def _iso(data_br: str) -> str | None:
    data = ler_data_usuario(data_br)
    return data.isoformat() if data else None


def _baixar_dividindo(
    primeira: str,
    pedir: Callable[[int, int, dict[str, str]], str],
    data_julgamento_inicial: str,
    data_julgamento_final: str,
    linhas_por_pagina: int,
    sleep_time: float,
    base: dict,
) -> list[str]:
    """Baixa a busca que o portal recusou ("muitos resultados"), dividida por data de julgamento.

    Usa :func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`:
    a janela que passa de :data:`MAX_RESULTS` é partida ao meio até caber. O
    portal não lista nada acima do teto, só a contagem
    (``lista_acima_do_teto=False``), e a janela que cabe nele pode vir como a
    busca categorizada, baixada lista a lista (``listas_da_janela``).
    ``primeira`` é a página 1 da busca, já baixada, e não é pedida de novo.

    Args:
        primeira: A página 1 da busca, com "muitos resultados".
        pedir: ``pedir(pagina, total, extra)`` baixa uma página da busca,
            com ``extra`` sobre os parâmetros dela; ``total`` é o
            ``totalLinhas`` que a página 1 da lista informou.
        data_julgamento_inicial: Início pedido, em ``DD/MM/AAAA`` ou vazio.
        data_julgamento_final: Fim pedido, em ``DD/MM/AAAA`` ou vazio.
        linhas_por_pagina: Resultados por página.
        sleep_time: Pausa, em segundos, entre as requisições.
        base: Os parâmetros da página 1 da busca, para separar os de cada
            lista da busca categorizada.

    Returns:
        O HTML de cada página baixada, sem os acórdãos repetidos entre janelas.
    """
    inicio, fim = _iso(data_julgamento_inicial), _iso(data_julgamento_final)
    guardadas = {(inicio, fim): primeira}
    totais: dict[tuple[tuple[str, str], ...], int] = {}

    def pedir_pagina(extra: dict[str, str], pagina: int) -> _PaginaDaDivisao:
        lista = tuple(sorted(extra.items()))
        # As páginas seguintes mandam o total lido na página 1 da lista, que a divisão pede antes delas.
        html = pedir(pagina, totais[lista] if pagina > 1 else 1, extra)
        if pagina == 1 and (total := _total_da_pagina(html)) is not None:
            totais[lista] = total
        if total_da_busca_categorizada(html) is None:
            levantar_se_sem_lista(html)  # o erro do banco (ORA-20000), no lugar da lista
        return _PaginaDaDivisao(html, extra)

    def buscar(janela_inicio: str | None, janela_fim: str | None, pagina: int) -> _PaginaDaDivisao:
        extra = _datas_da_janela(janela_inicio, janela_fim)
        if pagina == 1 and (html := guardadas.pop((janela_inicio, janela_fim), None)) is not None:
            return _PaginaDaDivisao(html, extra)
        return pedir_pagina(extra, pagina)

    def listas_da_janela(pagina: _PaginaDaDivisao) -> list[Callable[[int], _PaginaDaDivisao]]:
        if total_da_busca_categorizada(pagina.html) is None:
            return []
        return [
            functools.partial(pedir_pagina, {**pagina.extra, **extra})
            for _, extra in _listas(pagina.html, {**base, **pagina.extra})
        ]

    busca: BuscaComTeto[_PaginaDaDivisao] = BuscaComTeto(
        tribunal="TJMG",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=linhas_por_pagina,
        piso=PISO_DATA_JULGAMENTO,
        buscar=buscar,
        contar_resultados=_contar_na_divisao,
        itens=_acordaos_da_divisao,
        chave=id_do_acordao,
        parse=lambda paginas: cjsg_parse([pagina.texto() for pagina in paginas]),
        sleep_time=sleep_time,
        data_do_item=data_de_julgamento,
        nome_dos_itens="acórdãos",
        lista_acima_do_teto=False,
        listas_da_janela=listas_da_janela,
    )
    return [pagina.texto() for pagina in baixar_dividindo_por_data(busca, inicio, fim)]
