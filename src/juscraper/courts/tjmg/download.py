"""HTTP-level helpers for the TJMG jurisprudence search."""
from __future__ import annotations

import difflib
import functools
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlparse

import requests

from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.utils.divisao_por_data import (
    BuscaComTeto,
    JanelaDaColeta,
    ListaDoIndice,
    ListasDaJanela,
    baixar_com_teto,
)
from juscraper.utils.pagination import (
    PaginaEsperada,
    exigir_pagina,
)
from juscraper.utils.params import OPEN_ENDED_DATE_FLOOR_DATE, data_usuario_iso, to_br_date
from juscraper.utils.texto import chave_de_comparacao

if TYPE_CHECKING:
    from juscraper.utils.pagination import Retomada

from .captcha import PortalCaptcha, exigir_captcha, repetir_revalidando
from .parse import (
    INICIO_DO_ACORDAO,
    TJMGBuscaSemListaError,
    cjsg_parse,
    data_de_julgamento,
    id_do_acordao,
    levantar_se_muitos_resultados,
    levantar_se_sem_lista,
    listas_da_busca_categorizada,
    total_da_busca_categorizada,
    total_de_muitos_resultados,
)
from .schemas import InputCJSGTJMG

BASE = "https://www5.tjmg.jus.br/jurisprudencia"
FORM_URL = f"{BASE}/formEspelhoAcordao.do"
SEARCH_URL = f"{BASE}/pesquisaPalavrasEspelhoAcordao.do"
_DOMINIO = urlparse(BASE).hostname

Parametro = str | list[str]
"""Valor de um parâmetro da busca: as listas de seleção vão com um valor por opção."""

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


_LISTA = PaginaEsperada(
    "TJMG",
    "cjsg",
    lambda html: _n_acordaos(html) is not None,
    "a lista de acórdãos",
    "não traz acórdãos nem o aviso de nenhum resultado. A validação do captcha pode ter "
    "expirado, ou o portal mudou de layout",
)


def _corpo_dwr_cjsg(code: str, jsessionid: str) -> str:
    """Corpo DWR 2 da validação do captcha na jurisprudência (``httpSessionId`` obrigatório)."""
    return (
        "callCount=1\n"
        "page=/jurisprudencia/captcha.do\n"
        f"httpSessionId={jsessionid}\n"
        "scriptSessionId=juscrapertjmgsession\n"
        "c0-scriptName=ValidacaoCaptchaAction\n"
        "c0-methodName=isCaptchaValid\n"
        "c0-id=0\n"
        f"c0-param0=string:{code}\n"
        "batchId=0\n"
    )


CAPTCHA_CJSG = PortalCaptcha(BASE, _corpo_dwr_cjsg, PERFIL_CJSG)
"""Captcha da jurisprudência (``www5``), validado por DWR 2."""


def _jsessionid(session: requests.Session) -> str:
    """``JSESSIONID`` da jurisprudência, que o DWR 2 do ``www5`` exige no corpo.

    Lido pelo domínio: depois de um ``cposg``, a sessão guarda também o
    ``JSESSIONID`` do ``www4``, e a leitura só pelo nome levantaria
    ``CookieConflictError``.
    """
    return session.cookies.get("JSESSIONID", domain=_DOMINIO) or ""


# Filtro de seleção -> (lista que o formulário envia, caixa de onde a opção sai).
# O formulário escolhe a opção na caixa e a copia para a lista, que vai na busca
# com um código por opção; as caixas (``codigoOrgaoJulgador``, ``classe`` etc.)
# vão vazias, como no navegador, e o servidor as ignora: em 18/12/2026, "dano
# moral" de 01 a 15/03/2024 trazia 2.226 acórdãos com e sem cada uma delas.
_LISTAS_DO_FORMULARIO = {
    "orgao_julgador": ("listaOrgaoJulgador", "codigoOrgaoJulgador"),
    "relator": ("listaRelator", "codigoCompostoRelator"),
    "classe": ("listaClasse", "classe"),
    "assunto": ("listaAssunto", "assunto"),
}
# O prefixo com que a coluna ``relator`` traz o nome ("Des.(a) Newton Teixeira Carvalho").
_PREFIXO_DO_RELATOR = re.compile(r"^\s*des\.?\s*\(a\)\s*", re.IGNORECASE)


Opcoes = dict[str, list[tuple[str, str]]]
"""As opções de uma caixa do formulário pela chave de comparação do nome: ``[(nome, código)]``."""


def _opcoes(form: HtmlElement, caixa: str) -> Opcoes:
    """As opções de ``caixa`` no formulário, pela chave de comparação do nome: ``[(nome, código)]``.

    Dois códigos com o mesmo nome, a menos de caixa e acento (a classe "Arg
    Inconstitucionalidade", sete caminhos de assunto), ficam juntos: a busca
    leva os dois, como o nome que o usuário vê.
    """
    opcoes: Opcoes = {}
    for opt in css_select(form, f'select[name="{caixa}"] option'):
        nome, codigo = " ".join(element_text(opt, " ").split()), opt.get("value") or ""
        if codigo and nome:
            opcoes.setdefault(chave_de_comparacao(nome), []).append((nome, codigo))
    return opcoes


def _por_folha(opcoes: Opcoes) -> Opcoes:
    """Os assuntos pelo último nível do caminho ("Indenização por Dano Moral"), para quem não digita o caminho."""
    folhas: Opcoes = {}
    for candidatos in opcoes.values():
        for nome, codigo in candidatos:
            folhas.setdefault(chave_de_comparacao(nome.rsplit(">", 1)[-1]), []).append((nome, codigo))
    return folhas


def _opcao(filtro: str, nome: str, chave: str, opcoes: Opcoes, folhas: Opcoes) -> list[tuple[str, str]]:
    """As opções que ``nome`` (com a ``chave`` de comparação) escolhe: as do nome inteiro ou as do último nível.

    ``folhas`` são as opções pelo último nível do caminho (:func:`_por_folha`),
    vazias fora do assunto.

    Raises:
        ValueError: Nome que não está no formulário, com os mais parecidos, ou
            último nível de assunto que aparece em mais de um caminho, com os
            caminhos.
    """
    candidatos = opcoes.get(chave) or folhas.get(chave, [])
    if not candidatos:
        # No assunto, o nome digitado costuma ser o último nível; os caminhos inteiros, longos, quase não casam.
        sugeridas = folhas or opcoes
        parecidas = difflib.get_close_matches(chave, list(sugeridas), n=5, cutoff=0.6)
        nomes = [candidato for c in parecidas for candidato, _ in sugeridas[c]][:5]
        raise ValueError(
            f"TJMG: {filtro} {nome!r} não está no formulário ({len(opcoes)} opções). "
            f"Os nomes mais parecidos: {nomes or '(nenhum)'}."
        )
    # Grafias do mesmo caminho ("Responsabilidade Fiscal" e "Responsabilidade fiscal") vão juntas.
    caminhos = {chave_de_comparacao(candidato): candidato for candidato, _ in candidatos}
    if len(caminhos) > 1:
        raise ValueError(
            f"TJMG: {filtro} {nome!r} aparece em mais de um caminho do formulário: "
            f"{sorted(caminhos.values())}. Passe o caminho inteiro."
        )
    return candidatos


def _codigos(filtro: str, nomes: list[str], opcoes: Opcoes) -> list[str]:
    """Os códigos das opções de ``nomes`` (:func:`_opcao`), sem diferença de acento, caixa e espaços.

    No ``relator``, o ``"Des.(a)"`` da coluna sai do nome. No ``assunto``, vale
    o caminho inteiro ("CIVIL > Responsabilidade Civil > ...") ou só o último
    nível, quando ele não se repete em outro caminho; o mapa do último nível
    só é montado quando algum nome não é um caminho inteiro.
    """
    if filtro == "relator":
        nomes = [_PREFIXO_DO_RELATOR.sub("", nome) for nome in nomes]
    chaves = [chave_de_comparacao(nome) for nome in nomes]
    folhas = _por_folha(opcoes) if filtro == "assunto" and any(c not in opcoes for c in chaves) else {}
    return [
        codigo
        for nome, chave in zip(nomes, chaves, strict=True)
        for _, codigo in _opcao(filtro, nome, chave, opcoes, folhas)
    ]


def _selecoes_dos_filtros(inp: InputCJSGTJMG, form: str) -> dict[str, list[str]]:
    """As listas de seleção da busca, com os códigos dos nomes de ``inp`` lidos no formulário."""
    if not any(getattr(inp, filtro) for filtro in _LISTAS_DO_FORMULARIO):
        return {}
    arvore = parse_html(form)
    return {
        lista: _codigos(filtro, nomes, _opcoes(arvore, caixa))
        for filtro, (lista, caixa) in _LISTAS_DO_FORMULARIO.items()
        if (nomes := getattr(inp, filtro))
    }


def _build_params(
    inp: InputCJSGTJMG, pagina: int, total: int, selecoes: dict[str, list[str]] | None = None
) -> dict:
    """Os parâmetros da página ``pagina`` da busca, com os filtros de ``inp`` (datas em ``DD/MM/AAAA``).

    ``total`` é o ``totalLinhas`` que a página 1 informou (``1`` na própria
    página 1). Filtro ausente vai como ``""``: o backend exige as chaves.
    ``selecoes`` são as listas de seleção (:func:`_selecoes_dos_filtros`),
    cada uma com um código por opção, como o formulário as envia.
    """
    linhas_por_pagina = inp.tamanho_pagina
    offset = (pagina - 1) * linhas_por_pagina + 1
    return {
        "numeroRegistro": str(offset),
        "totalLinhas": str(total),
        "paginaNumero": str(pagina),
        "palavras": inp.pesquisa or "",
        "pesquisarPor": inp.pesquisar_por,
        "orderByData": str(inp.order_by),
        "codigoOrgaoJulgador": "",
        "codigoCompostoRelator": "",
        "classe": "",
        "codigoAssunto": "",
        "dataPublicacaoInicial": inp.data_publicacao_inicio or "",
        "dataPublicacaoFinal": inp.data_publicacao_fim or "",
        "dataJulgamentoInicial": inp.data_julgamento_inicio or "",
        "dataJulgamentoFinal": inp.data_julgamento_fim or "",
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
        **(selecoes or {}),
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

    Usado quando a validacao expira no meio da paginacao (HTTP 401). A
    abertura do ``cjsg`` faz os mesmos dois passos (:func:`_abrir_formulario`
    e :func:`_validar_captcha`), com os nomes dos filtros resolvidos entre eles.
    """
    _abrir_formulario(request_fn)
    _validar_captcha(request_fn, session, max_attempts=max_attempts)


def _validar_captcha(request_fn: RequestFn, session: requests.Session, max_attempts: int = 3) -> None:
    """Valida o captcha na sessão aberta pelo formulário.

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha nas ``max_attempts``
            tentativas (motivo ``captcha_esgotado``).
    """
    exigir_captcha(request_fn, CAPTCHA_CJSG, jsessionid=_jsessionid(session), max_attempts=max_attempts)


def _abrir_formulario(request_fn: RequestFn) -> str:
    """Abre o formulário de busca, que abre a sessão do captcha, e devolve o HTML dele."""
    resp = exigir_pagina(request_fn("GET", FORM_URL, perfil=PERFIL_CJSG), _FORMULARIO, url=FORM_URL)
    resp.encoding = "iso-8859-1"
    return resp.text


def _fetch_page_revalidating(
    request_fn: RequestFn,
    session: requests.Session,
    params: dict,
) -> str:
    """Fetch a result page, re-solving the captcha when the session expires.

    A validacao do captcha expira no meio da paginacao (observado em torno
    da 15a pagina): o backend passa a responder HTTP 401. Nesse caso,
    revalidamos o captcha na mesma sessao e repetimos a pagina.
    """
    return repetir_revalidando(
        lambda: _fetch_page(request_fn, params),
        lambda: _validate_session(request_fn, session),
    )


def _extract_total(html: str) -> int | None:
    muitos = total_de_muitos_resultados(html)
    if muitos is not None:
        return muitos
    m = _TOTAL_RE.search(html)
    if m:
        return int(m.group(1))
    return None


def cjsg_download(
    inp: InputCJSGTJMG,
    *,
    sleep_time: float,
    request_fn: RequestFn,
    session: requests.Session,
    retomada: Retomada | None = None,
) -> list:
    """Executa a busca de acórdãos no TJMG e devolve o HTML bruto de cada página.

    Args:
        inp: Entrada validada de ``cjsg``, com as datas já em
            ``DD/MM/AAAA``. ``inp.paginas_normalizadas`` são as páginas a
            baixar (1-based) em cada lista da busca (``None`` baixa todas), e
            ``inp.tamanho_pagina``, os resultados por página.
            ``inp.auto_chunk``: com ``paginas=None``, a busca que o portal
            recusa por passar de :data:`MAX_RESULTS` ("muitos resultados") é
            dividida por data de julgamento (:func:`_baixar`). Sem
            ele, ou com ``paginas`` explícito, ela levanta ``ValueError``.
        sleep_time: Pausa, em segundos, entre as páginas.
        request_fn: Função HTTP que cuida do retry e do ``raise_for_status``; em
            uso normal, ``TJMGScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), chamada com o perfil
            :data:`PERFIL_CJSG`, que centraliza o backoff exponencial para
            403/429/500/502/503/504, timeout e conexão derrubada.
        session: Compartilhada com ``request_fn`` (mesma session do
            :class:`HTTPScraper`). Precisamos do handle direto para ler o
            ``JSESSIONID`` do cookie jar e montá-lo no body DWR do captcha.
        retomada: A pasta da coleta retomável, repassada a
            :func:`~juscraper.utils.divisao_por_data.baixar_com_teto`; com
            ela, as páginas vão para a pasta, e o retorno é vazio.

    Returns:
        HTML bruto de cada página baixada.
    """
    # Os nomes são resolvidos antes do captcha: o nome que não está no formulário não gasta a validação.
    selecoes = _selecoes_dos_filtros(inp, _abrir_formulario(request_fn))
    _validar_captcha(request_fn, session)

    def pedir(pagina: int, total: int, extra: Mapping[str, Parametro]) -> str:
        return _fetch_page_revalidating(request_fn, session, {**_build_params(inp, pagina, total, selecoes), **extra})

    base = _build_params(inp, 1, 1, selecoes)
    consulta = _Consulta(pedir, base)
    return _baixar(inp, _fetch_page(request_fn, base), consulta, sleep_time=sleep_time, retomada=retomada)


def _valores(valor: Parametro) -> list[str]:
    return valor if isinstance(valor, list) else [valor]


_LISTAS_DE_SELECAO = frozenset(lista for lista, _ in _LISTAS_DO_FORMULARIO.values())


def _muda_a_busca(chave: str, valor: list[str], base: dict) -> bool:
    """Se o parâmetro do link muda a busca: chave nova ou lista de seleção com outros valores.

    As demais chaves da busca (as datas da janela da divisão, por exemplo) ficam como na busca.
    """
    return chave not in base or (chave in _LISTAS_DE_SELECAO and base[chave] != valor)


def _listas(first_html: str, base: dict) -> list[tuple[str | None, dict[str, Parametro]]]:
    """As listas a baixar: ``[(None, {})]`` na busca comum, uma por categoria na categorizada.

    Na categorizada, cada lista leva os parâmetros que o link dela muda na
    busca (``excluirRepetitivos=true``, ``listaClasse=600``). Com a classe na
    busca, o link dos repetitivos repete as classes e acrescenta a dele
    (``listaClasse=8&listaClasse=600&listaClasse=600``, 18/12/2026): a lista
    vai com os valores do link. A página com o erro do banco (``ORA-20000``)
    levanta :class:`TJMGBuscaSemListaError`.
    """
    listas: list[tuple[str | None, dict[str, Parametro]]] = [
        (nome, {chave: valor for chave, valor in link.items() if _muda_a_busca(chave, valor, base)})
        for nome, link in listas_da_busca_categorizada(first_html)
    ]
    if listas and all(extra for _, extra in listas):
        return listas
    levantar_se_sem_lista(first_html)
    return [(None, {})]


def _total_da_pagina(html: str) -> int | None:
    """O total da página 1 de uma busca: o das categorias, o de "muitos resultados" ou ``totalLinhas``.

    ``0`` no aviso de nenhum resultado; ``None`` quando a página não traz contagem nenhuma.
    """
    for total in (total_da_busca_categorizada(html), _extract_total(html)):
        if total is not None:
            return total
    return 0 if _AVISO_VAZIO_RE.search(html) else None


@dataclass
class _Pagina:
    """Uma página da busca: o HTML e os acórdãos dele.

    A divisão por data retira de ``acordaos``, no lugar, o acórdão que já
    veio numa janela anterior, e :meth:`texto` remonta o HTML com os que
    ficaram. ``extra`` é o que a consulta da página acrescenta à busca: as
    datas da janela e, numa lista da busca categorizada, o parâmetro dela.
    """

    html: str
    extra: Mapping[str, Parametro]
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


def _acordaos_da_pagina(pagina: _Pagina) -> list[str] | None:
    """Os acórdãos da página, conferidos e, na divisão, sem os repetidos; ``None`` fora da lista."""
    return pagina.acordaos


def _contar(pagina: _Pagina) -> int | None:
    """O total da página: a de "muitos resultados" passa sempre do teto.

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


def _chave_da_lista(extra: Mapping[str, Parametro]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """A lista de uma página pelos parâmetros que ela acrescenta à busca (datas da janela e categoria)."""
    return tuple(sorted((chave, tuple(_valores(valor))) for chave, valor in extra.items()))


@dataclass
class _Consulta:
    """Os pedidos de uma busca: a página 1 de cada lista guarda o total que as seguintes mandam.

    ``pedir(pagina, total, extra)`` baixa uma página da busca, com ``extra``
    sobre os parâmetros dela; ``total`` é o ``totalLinhas`` que a página 1 da
    lista informou (``1`` na própria página 1). ``base`` são os parâmetros da
    página 1 da busca, para separar os de cada lista da busca categorizada.
    """

    pedir: Callable[[int, int, Mapping[str, Parametro]], str]
    base: dict
    totais: dict[tuple[tuple[str, tuple[str, ...]], ...], int] = field(default_factory=dict)

    def pagina(self, html: str, extra: Mapping[str, Parametro], numero: int) -> _Pagina:
        """A página lida; a 1 de uma lista guarda o total dela, e o erro do banco (``ORA-20000``) levanta."""
        if numero == 1 and (total := _total_da_pagina(html)) is not None:
            self.totais[_chave_da_lista(extra)] = total
        if total_da_busca_categorizada(html) is None:
            levantar_se_sem_lista(html)
        return _Pagina(html, extra)

    def pedir_pagina(self, extra: Mapping[str, Parametro], numero: int) -> _Pagina:
        # As páginas seguintes mandam o total lido na página 1 da lista, pedida antes delas.
        total = self.totais[_chave_da_lista(extra)] if numero > 1 else 1
        return self.pagina(self.pedir(numero, total, extra), extra, numero)

    def pedir_da_lista(self, extra: Mapping[str, Parametro], numero: int) -> _Pagina:
        """Uma página de uma lista da busca categorizada; a 1 tem de ser a lista (:data:`_LISTA`)."""
        pagina = self.pedir_pagina(extra, numero)
        if numero == 1:
            exigir_pagina(pagina.html, _LISTA, pagina=1, url=SEARCH_URL)
        return pagina

    def buscar(self, inicio: str | None, fim: str | None, numero: int) -> _Pagina:
        return self.pedir_pagina(_datas_da_janela(inicio, fim), numero)

    def listas_da_janela(self, pagina: _Pagina, _janela: JanelaDaColeta[_Pagina]) -> ListasDaJanela[_Pagina] | None:
        """As listas da busca categorizada; ``None`` quando a página já é a lista.

        A página "muitos resultados" levanta ``ValueError``
        (:func:`~.parse.levantar_se_muitos_resultados`): a divisão não chega
        aqui com ela, e o laço comum não tem o que baixar. O dia acima do teto
        não chega aqui (``lista_acima_do_teto=False``), e o índice não depende
        da janela.
        """
        levantar_se_muitos_resultados(pagina.html)
        if total_da_busca_categorizada(pagina.html) is None:
            exigir_pagina(pagina.html, _LISTA, pagina=1, url=SEARCH_URL)
            return None
        return ListasDaJanela([
            ListaDoIndice(nome or "", functools.partial(self.pedir_da_lista, {**pagina.extra, **extra}))
            for nome, extra in _listas(pagina.html, {**self.base, **pagina.extra})
        ])


def _baixar(
    inp: InputCJSGTJMG,
    primeira: str,
    consulta: _Consulta,
    *,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list[str]:
    """Baixa a busca pelo ponto de entrada comum (:func:`~juscraper.utils.divisao_por_data.baixar_com_teto`).

    A busca que passa de :data:`MAX_RESULTS` vem recusada ("muitos
    resultados"): com ``paginas=None`` e ``inp.auto_chunk``, ela é dividida
    por data de julgamento até caber. O portal não lista nada acima do teto,
    só a contagem (``lista_acima_do_teto=False``), e a busca ou janela que
    cabe nele pode vir como a busca categorizada, baixada lista a lista
    (``listas_da_janela``); ``paginas`` vale para cada lista.

    Args:
        inp: Entrada validada de ``cjsg``: o intervalo de julgamento pedido
            (``DD/MM/AAAA``, ou ``None``), as páginas e os resultados por
            página (``tamanho_pagina``).
        primeira: A página 1 da busca, já baixada, que não é pedida de novo.
        consulta: Os pedidos da busca (:class:`_Consulta`).
        sleep_time: Pausa, em segundos, entre as requisições.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio.

    Returns:
        O HTML de cada página baixada, sem os acórdãos repetidos entre janelas.
    """
    inicio, fim = data_usuario_iso(inp.data_julgamento_inicio), data_usuario_iso(inp.data_julgamento_fim)
    busca: BuscaComTeto[_Pagina] = BuscaComTeto(
        tribunal="TJMG",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=inp.tamanho_pagina,
        piso=PISO_DATA_JULGAMENTO,
        buscar=consulta.buscar,
        contar_resultados=_contar,
        itens=_acordaos_da_pagina,
        chave=id_do_acordao,
        parse=lambda paginas: cjsg_parse([pagina.texto() for pagina in paginas]),
        sleep_time=sleep_time,
        data_do_item=data_de_julgamento,
        nome_dos_itens="acórdãos",
        lista_acima_do_teto=False,
        listas_da_janela=consulta.listas_da_janela,
        recusas=(TJMGBuscaSemListaError, BuscaRecusadaError),
    )
    paginas = baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inicio,
        fim,
        auto_chunk=inp.auto_chunk,
        primeira=consulta.pagina(primeira, _datas_da_janela(inicio, fim), 1),
        retomada=retomada,
    )
    return [pagina.texto() for pagina in paginas]
