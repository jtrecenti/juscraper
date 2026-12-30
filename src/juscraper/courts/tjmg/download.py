"""HTTP-level helpers for the TJMG jurisprudence search."""
from __future__ import annotations

import functools
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, TypeVar
from urllib.parse import urlparse

import requests

from juscraper.common.contagem_previa import contando, ressalvar
from juscraper.common.datas import OPEN_ENDED_DATE_FLOOR_DATE, data_usuario_iso, to_br_date
from juscraper.common.opcoes import Opcao, Opcoes
from juscraper.core.exceptions import BuscaRecusadaError
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.divisao import (
    BuscaComTeto,
    JanelaDaColeta,
    ListaDoIndice,
    ListasDaJanela,
    OpcoesDaColeta,
    baixar_com_teto,
)
from juscraper.utils.pagination import (
    PaginaEsperada,
    exigir_pagina,
    pagina_pedida,
)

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

_T = TypeVar("_T")

BASE = "https://www5.tjmg.jus.br/jurisprudencia"
FORM_URL = f"{BASE}/formEspelhoAcordao.do"
SEARCH_URL = f"{BASE}/pesquisaPalavrasEspelhoAcordao.do"
_DOMINIO = urlparse(BASE).hostname
CODIFICACAO = "iso-8859-1"
"""Codificação da jurisprudência, na página e nos parâmetros da busca."""

Parametro = str | list[str]
"""Valor de um parâmetro da busca: as listas de seleção vão com um valor por opção."""

PERFIL_CJSG = "cjsg"
"""Perfil HTTP de todas as requisicoes do ``cjsg`` (formulario, captcha e busca)."""

# A busca comum (não a categorizada) com mais resultados que isto não é
# listada: o portal responde "Sua pesquisa encontrou muitos resultados (N) e
# não pode ser exibida", só com a contagem. Medido em 30/11/2026, em "dano
# moral" na ementa: as janelas do início de 2025 com 3.694, 3.961, 4.812 e
# 4.927 resultados vieram listadas (a de 3.961 até a última página, a 397), e
# as com 5.023, 5.090 e 5.124, recusadas. O teto exato fica entre 4.927 e
# 5.023; uma janela recusada abaixo dele também é partida (``_contar``). O
# ``N`` é o total real (ver ``total_de_muitos_resultados``). A busca
# categorizada, que aparece abaixo do teto quando há acórdãos de repetitivos,
# lista cada categoria inteira: a de 4.140 acórdãos de março de 2025 respondeu
# na última página, a 414.
MAX_RESULTS = 5000
# Início das janelas quando a busca dividida por data não informa
# ``data_julgamento_inicio``: o piso da biblioteca (``OPEN_ENDED_DATE_FLOOR_DATE``).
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
    "os códigos dos filtros saem dele",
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


def corpo_dwr2(servico: str, sessao: str, *parametros: str) -> str:
    """Corpo DWR 2 da jurisprudência para ``servico`` (``Classe.metodo``); o ``httpSessionId`` é obrigatório."""
    classe, metodo = servico.split(".")
    return "\n".join([
        "callCount=1",
        "page=/jurisprudencia/captcha.do",
        f"httpSessionId={sessao}",
        "scriptSessionId=juscrapertjmgsession",
        f"c0-scriptName={classe}",
        f"c0-methodName={metodo}",
        "c0-id=0",
        *parametros,
        "batchId=0\n",
    ])


def _corpo_dwr_cjsg(code: str, jsessionid: str) -> str:
    """Corpo DWR 2 da validação do captcha na jurisprudência."""
    return corpo_dwr2("ValidacaoCaptchaAction.isCaptchaValid", jsessionid, f"c0-param0=string:{code}")


CAPTCHA_CJSG = PortalCaptcha(BASE, _corpo_dwr_cjsg, PERFIL_CJSG)
"""Captcha da jurisprudência (``www5``), validado por DWR 2."""


def jsessionid(session: requests.Session) -> str:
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
PREFIXO_DO_RELATOR = re.compile(r"^\s*des\.?\s*\(a\)\s*", re.IGNORECASE)
# O sufixo do juiz de direito no nome do relator: "(JD)", "(JD Convocado)", "(JD 2G)".
SUFIXO_DO_JD = re.compile(r"\s*\(\s*jd\b[^)]*\)\s*$", re.IGNORECASE)


def pares_da_caixa(form: HtmlElement, caixa: str) -> list[tuple[str, str]]:
    """``(nome, código)`` de cada opção de ``caixa``; a de "Todos", sem código, fica de fora."""
    pares = [
        (" ".join(element_text(opcao, " ").split()), opcao.get("value") or "")
        for opcao in css_select(form, f'select[name="{caixa}"] option')
    ]
    return [(nome, codigo) for nome, codigo in pares if nome and codigo]


def _opcoes(form: HtmlElement, filtro: str, caixa: str) -> Opcoes[str]:
    """As opções de ``caixa`` no formulário, com o código de cada uma, pela regra de :class:`Opcoes`.

    Dois códigos com o mesmo nome, a menos de caixa e acento (a classe "Arg
    Inconstitucionalidade", sete caminhos de assunto), vão juntos: a busca
    leva os dois, como o nome que o usuário vê. No assunto, o último nível
    do caminho ("Indenização por Dano Moral") é atalho, que vale quando não
    se repete em outro caminho. No relator, o nome sem o sufixo do juiz de
    direito ("X" de "X (JD Convocado)") é apelido: ``"X"`` leva ``"X"`` e
    ``"X (JD Convocado)"``, que têm códigos diferentes, e o nome com o
    sufixo leva só o dele.
    """
    opcoes = []
    for nome, codigo in pares_da_caixa(form, caixa):
        sem_sufixo = SUFIXO_DO_JD.sub("", nome) if filtro == "relator" else nome
        apelidos = (sem_sufixo,) if sem_sufixo != nome else ()
        atalhos = (nome.rsplit(">", 1)[-1],) if filtro == "assunto" and ">" in nome else ()
        opcoes.append(Opcao(nome, codigo, apelidos=apelidos, atalhos=atalhos))
    return Opcoes(opcoes, rotulo="TJMG cjsg", filtro=filtro, onde="no formulário")


def _codigos(filtro: str, nomes: list[str], opcoes: Opcoes[str]) -> list[str]:
    """Os códigos das opções de ``nomes``; no ``relator``, o ``"Des.(a)"`` da coluna sai do nome."""
    if filtro == "relator":
        nomes = [PREFIXO_DO_RELATOR.sub("", nome) for nome in nomes]
    return opcoes.valores(nomes)


def _selecoes_dos_filtros(inp: InputCJSGTJMG, request_fn: RequestFn) -> dict[str, list[str]]:
    """As listas de seleção da busca, com os códigos dos nomes de ``inp``; sem nomes, o formulário não é pedido."""
    if not any(getattr(inp, filtro) for filtro in _LISTAS_DO_FORMULARIO):
        return {}
    arvore = parse_html(_abrir_formulario(request_fn))
    return {
        lista: _codigos(filtro, nomes, _opcoes(arvore, filtro, caixa))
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


def _na_codificacao_do_portal(params: Mapping[str, Parametro]) -> dict[str, bytes | list[bytes]]:
    """Os parâmetros em bytes ISO-8859-1, a codificação das páginas e a que o servidor lê.

    Em UTF-8, o padrão do ``requests``, o termo com acento chega trocado e a
    busca volta sem nenhum resultado, sem erro. O caractere fora do ISO-8859-1
    vai como referência HTML, como o navegador envia o formulário.
    """

    def codificar(valor: str) -> bytes:
        return valor.encode(CODIFICACAO, errors="xmlcharrefreplace")

    return {
        campo: [codificar(item) for item in valor] if isinstance(valor, list) else codificar(valor)
        for campo, valor in params.items()
    }


def _fetch_page(request_fn: RequestFn, params: dict, *, url: str = SEARCH_URL) -> str:
    resp = request_fn("GET", url, params=_na_codificacao_do_portal(params), perfil=PERFIL_CJSG)
    resp.encoding = CODIFICACAO
    return resp.text


def validar_captcha(request_fn: RequestFn, session: requests.Session, max_attempts: int = 3) -> None:
    """Valida o captcha na sessão, que a própria imagem abre se ainda não existe (ver :mod:`.captcha`).

    Raises:
        CaptchaEsgotadoError: O portal recusou o captcha nas ``max_attempts``
            tentativas (motivo ``captcha_esgotado``).
    """
    exigir_captcha(request_fn, CAPTCHA_CJSG, jsessionid=lambda: jsessionid(session), max_attempts=max_attempts)


def resolver_nomes_e_captcha(
    resolver: Callable[[RequestFn], _T], *, request_fn: RequestFn, session: requests.Session, sleep_time: float
) -> _T:
    """O que ``resolver`` leu nas listas do portal, com o captcha validado depois: o nome errado não o gasta.

    O formulário só é pedido para ler as listas: ``resolver`` recebe a função HTTP com o ``sleep_time`` entre os
    pedidos, e o captcha também o espera. Os pedidos do próprio captcha saem em seguida, como no navegador.
    """
    intervalo = IntervaloEntrePedidos()
    resolvidos = resolver(intervalo.em_cada(sleep_time, request_fn))
    with intervalo.pedido(sleep_time):
        validar_captcha(request_fn, session)
    return resolvidos


def _abrir_formulario(request_fn: RequestFn) -> str:
    """O HTML do formulário de acórdãos (828 KB), de onde saem os códigos dos filtros."""
    resp = exigir_pagina(request_fn("GET", FORM_URL, perfil=PERFIL_CJSG), _FORMULARIO, url=FORM_URL)
    resp.encoding = CODIFICACAO
    return resp.text


def fetch_page_revalidating(
    request_fn: RequestFn,
    session: requests.Session,
    params: dict,
    *,
    url: str = SEARCH_URL,
) -> str:
    """Fetch a result page, re-solving the captcha when the session expires.

    A validacao do captcha vale para 15 paginas (25/12/2026), e a seguinte
    volta com HTTP 401. Nesse caso, revalidamos o captcha na mesma sessao e
    repetimos a pagina.
    """
    return repetir_revalidando(
        lambda: _fetch_page(request_fn, params, url=url),
        lambda: validar_captcha(request_fn, session),
    )


def total_de_linhas(html: str) -> int | None:
    """O ``totalLinhas`` dos links da lista; ``None`` na página sem ele."""
    m = _TOTAL_RE.search(html)
    return int(m.group(1)) if m else None


def _extract_total(html: str) -> int | None:
    muitos = total_de_muitos_resultados(html)
    return muitos if muitos is not None else total_de_linhas(html)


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
        inp: Entrada validada de ``cjsg``, com as datas em ``DD/MM/AAAA``; a
            divisão por data fica em :func:`_baixar`.
        sleep_time: Pausa, em segundos, entre as páginas.
        request_fn: Função HTTP com retry e ``raise_for_status``, chamada com o
            perfil :data:`PERFIL_CJSG`.
        session: A sessão de ``request_fn``, de onde sai o ``JSESSIONID`` que
            vai no corpo DWR do captcha.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio.

    Returns:
        HTML bruto de cada página baixada.
    """
    @functools.cache
    def abrir_a_sessao() -> dict[str, list[str]]:
        return resolver_nomes_e_captcha(
            functools.partial(_selecoes_dos_filtros, inp),
            request_fn=request_fn, session=session, sleep_time=sleep_time,
        )

    def pedir(pagina: int, total: int, extra: Mapping[str, Parametro]) -> str:
        params = {**_build_params(inp, pagina, total, abrir_a_sessao()), **extra}
        return fetch_page_revalidating(request_fn, session, params)

    @functools.cache
    def base() -> dict:
        return _build_params(inp, 1, 1, abrir_a_sessao())

    consulta = _Consulta(pedir, base)
    # Com pasta (e a página 1 na seleção), a sessão e a página 1 saem do primeiro pedido de página,
    # para a pasta completa voltar sem requisição.
    adiar = retomada is not None and pagina_pedida(inp.paginas_normalizadas, 1)
    primeira = None if adiar else _fetch_page(request_fn, base())
    return _baixar(inp, primeira, consulta, sleep_time=sleep_time, retomada=retomada)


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


def _contar(pagina: _Pagina, *, divide: bool = True) -> int | None:
    """O total da página: a de "muitos resultados" passa sempre do teto.

    Ela não tem lista, e a janela é partida mesmo que o ``N`` não passe de
    :data:`MAX_RESULTS`, que é um valor medido entre os dois lados do teto.
    Nesse caso, e só nele (``N`` de 4.928 a 5.000), o total da janela vale
    ``MAX_RESULTS + 1``, que é o que os avisos da divisão mostram: a divisão
    decide pelo total, que a pasta de ``retomada`` guarda sem a página, e o
    ``N`` real abaixo do teto mandaria baixar a lista que o portal não dá.
    O ``count_only`` devolve o ``N`` real e, sem ``divide`` (``auto_chunk=False``), diz que a coleta não traz nada.
    """
    muitos = total_de_muitos_resultados(pagina.html)
    if muitos is not None:
        if not contando():
            return max(muitos, MAX_RESULTS + 1)
        if not divide:  # o mesmo texto da entrada comum, que não o repete acima do teto
            ressalvar("maximo", "Sem auto_chunk, o TJMG não entrega nada de uma busca deste tamanho.")
        return muitos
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
    lista informou (``1`` na própria página 1). ``base()`` são os parâmetros da
    página 1 da busca, para separar os de cada lista da busca categorizada; ela
    abre a sessão, se ainda não está aberta.
    """

    pedir: Callable[[int, int, Mapping[str, Parametro]], str]
    base: Callable[[], dict]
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
        não chega aqui (``acima_do_teto="nada"``), e o índice não depende
        da janela.
        """
        levantar_se_muitos_resultados(pagina.html)
        if total_da_busca_categorizada(pagina.html) is None:
            exigir_pagina(pagina.html, _LISTA, pagina=1, url=SEARCH_URL)
            return None
        return ListasDaJanela([
            ListaDoIndice(nome or "", functools.partial(self.pedir_da_lista, {**pagina.extra, **extra}))
            for nome, extra in _listas(pagina.html, {**self.base(), **pagina.extra})
        ])


def _baixar(
    inp: InputCJSGTJMG,
    primeira: str | None,
    consulta: _Consulta,
    *,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list[str]:
    """Baixa a busca pelo ponto de entrada comum (:func:`~juscraper.utils.divisao.baixar_com_teto`).

    O portal não lista nada acima de :data:`MAX_RESULTS`, só a contagem
    (``acima_do_teto="nada"``), e a busca ou janela que cabe pode vir
    categorizada, baixada lista a lista (``listas_da_janela``).

    Args:
        inp: Entrada validada de ``cjsg``.
        primeira: A página 1 da busca, já baixada, que não é pedida de novo; ``None`` com ``retomada`` e a
            página 1 na seleção, em que ela sai do primeiro pedido de página (a pasta completa não pede nada).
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
        contar_resultados=functools.partial(_contar, divide=inp.auto_chunk),
        itens=_acordaos_da_pagina,
        chave=id_do_acordao,
        parse=lambda paginas: cjsg_parse([pagina.texto() for pagina in paginas]),
        sleep_time=sleep_time,
        data_do_item=data_de_julgamento,
        nome_dos_itens="acórdãos",
        acima_do_teto="nada",
        listas_da_janela=consulta.listas_da_janela,
        recusas=(TJMGBuscaSemListaError, BuscaRecusadaError),
    )
    paginas = baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inicio,
        fim,
        OpcoesDaColeta(
            auto_chunk=inp.auto_chunk,
            primeira=None if primeira is None else consulta.pagina(primeira, _datas_da_janela(inicio, fim), 1),
            retomada=retomada,
        ),
    )
    return [pagina.texto() for pagina in paginas]
