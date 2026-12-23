"""Baixa as respostas da pesquisa de jurisprudência do TJRJ."""
from __future__ import annotations

import re
from functools import partial
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

from juscraper.core.corpo_json import corpo_json_objeto
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import (
    PaginaEsperada,
    RespostaJson,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa,
    exigir_pagina,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_parse
from .schemas import InputCJSGTJRJ

FORM_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
RESULT_URL = (
    "https://www3.tjrj.jus.br/EJURIS/ProcessarConsJurisES.aspx"
    "/ExecutarConsultarJurisprudencia"
)
RESULTS_PER_PAGE = 10

_FIELD_PREFIX = "ctl00$ContentPlaceHolder1$"
_BLOCKED_WORDS_FIELD = f"{_FIELD_PREFIX}hfListaPalavrasBloqueadas"

_HIDDEN_RE = re.compile(
    r'<input[^>]*name="(?P<name>__VIEWSTATE|__VIEWSTATEGENERATOR|__EVENTVALIDATION'
    r'|ctl00\$ContentPlaceHolder1\$hfListaPalavrasBloqueadas)"[^>]*value="(?P<value>[^"]*)"',
    re.IGNORECASE,
)

_OPTION_RE = re.compile(r'<option[^>]*value="(?P<value>[^"]*)"', re.IGNORECASE)
_SELECTED_OPTION_RE = re.compile(
    r'<option[^>]*selected="selected"[^>]*value="(?P<value>[^"]*)"', re.IGNORECASE
)


# Os combos que a busca preenche com uma opção do formulário, com o nome de cada um na API: o servidor responde
# HTTP 500 ao valor vazio (#278) e ao que a origem não oferece.
_COMBOS = {"cmbAnoInicio": "ano_inicio", "cmbAnoFim": "ano_fim", "cmbCompetencia": "competencia"}


def _e_o_formulario(html: str) -> bool:
    """Se ``html`` traz o ``__VIEWSTATE`` e as opções de cada combo de :data:`_COMBOS`."""
    return "__VIEWSTATE" in extract_viewstate_fields(html) and all(
        extract_select_options(html, campo) for campo in _COMBOS
    )


_FORMULARIO = PaginaEsperada(
    "TJRJ",
    "formulário de busca",
    _e_o_formulario,
    "o formulário de busca (com __VIEWSTATE e as opções de ano e de competência)",
    "o POST da busca precisa dos campos ocultos e de uma opção de cada combo do formulário, e sem eles o servidor "
    "responde com erro. O portal pode ter mudado de layout",
)
# Onde a página (o objeto ``d`` do JSON) traz o total de documentos, os documentos e o id de cada um.
_RESPOSTA = RespostaJson(("TotalDocs",), ("DocumentosConsulta",), "CodDoc")
_RESULTADOS = PaginaEsperada(
    "TJRJ",
    "cjsg",
    _RESPOSTA.tem_lista,
    "a página de resultados (DocumentosConsulta)",
    "o portal respondeu sem a lista de documentos; a busca pode ter se perdido na sessão",
)


def _select_block(html: str, campo: str) -> str | None:
    """Bloco ``<select name="...<campo>">...</select>`` do form, ou ``None``."""
    match = re.search(
        rf'<select[^>]*name="{re.escape(_FIELD_PREFIX + campo)}".*?</select>',
        html,
        re.IGNORECASE | re.DOTALL,
    )
    return match.group(0) if match else None


def extract_select_options(html: str, campo: str) -> list[str]:
    """Valores não vazios das ``<option>`` do ``<select>`` ``campo``, na ordem da página.

    Devolve ``[]`` quando o ``<select>`` não aparece ou não tem opção com
    ``value``: o formulário assim não passa na conferência (:data:`_FORMULARIO`).
    """
    block = _select_block(html, campo)
    if block is None:
        return []
    return [valor for valor in _OPTION_RE.findall(block) if valor.strip()]


def _selected_option(html: str, campo: str) -> str | None:
    """Valor da ``<option selected>`` do ``<select>`` ``campo``, ou ``None``."""
    block = _select_block(html, campo)
    match = _SELECTED_OPTION_RE.search(block) if block else None
    return match.group("value") if match else None


def extract_viewstate_fields(html: str) -> dict:
    """Os campos ocultos do formulário que o ``POST`` ASP.NET exige; os ausentes ficam fora.

    São ``__VIEWSTATE``, ``__VIEWSTATEGENERATOR``, ``__EVENTVALIDATION`` e
    ``hfListaPalavrasBloqueadas``, a lista de palavras bloqueadas que o servidor
    lê de volta para validar o termo: sem ela, o ``POST`` pode dar HTTP 500 (#143).
    """
    fields: dict = {}
    for match in _HIDDEN_RE.finditer(html):
        fields[match.group("name")] = match.group("value")
    return fields


def extract_default_year(html: str) -> str:
    """O ano padrão do formulário: a primeira ``<option>`` de ``cmbAnoInicio``, a mais nova.

    O servidor responde HTTP 500 ao ano vazio (#278). O ano vem do formulário, e
    não de ``date.today()``, que na virada do ano poderia não estar entre as
    opções. ``html`` é o formulário conferido (:data:`_FORMULARIO`), que tem as
    opções do combo.
    """
    return extract_select_options(html, "cmbAnoInicio")[0]


def build_cjsg_payload(
    hidden: dict,
    inp: InputCJSGTJRJ,
    *,
    ano_inicio: str = "",
    ano_fim: str = "",
    competencia: str = "1",
) -> dict:
    """Monta o corpo do ``POST`` ASPX do TJRJ.

    ``g-recaptcha-response`` vai vazio: o servidor não valida o token.

    Args:
        hidden: Os campos ocultos de :func:`extract_viewstate_fields`.
        inp: Busca validada; dela saem o termo, a origem, os tipos de
            decisão e os códigos de magistrado e órgão.
        ano_inicio: Valor de ``cmbAnoInicio``. Fica fora de ``inp`` porque o
            form vai primeiro com o ano padrão e só depois recebe o ano
            conferido contra o combo da origem (ver :func:`_init_session`).
        ano_fim: Valor de ``cmbAnoFim``, como ``ano_inicio``.
        competencia: Valor de ``cmbCompetencia``, como ``ano_inicio``.
    """
    data = {
        "__EVENTTARGET": f"{_FIELD_PREFIX}btnPesquisar",
        "__EVENTARGUMENT": "",
        "__LASTFOCUS": "",
        "__VIEWSTATE": hidden.get("__VIEWSTATE", ""),
        "__VIEWSTATEGENERATOR": hidden.get("__VIEWSTATEGENERATOR", ""),
        "__EVENTVALIDATION": hidden.get("__EVENTVALIDATION", ""),
        _BLOCKED_WORDS_FIELD: hidden.get(_BLOCKED_WORDS_FIELD, ""),
        f"{_FIELD_PREFIX}hfCodRamos": "",
        f"{_FIELD_PREFIX}hfCodMags": inp.magistrado_codigo or "",
        f"{_FIELD_PREFIX}hfCodOrgs": inp.orgao_codigo or "",
        f"{_FIELD_PREFIX}txtTextoPesq": inp.pesquisa,
        f"{_FIELD_PREFIX}cmbOrigem": inp.origem,
        f"{_FIELD_PREFIX}cmbAnoInicio": ano_inicio,
        f"{_FIELD_PREFIX}cmbAnoFim": ano_fim,
        f"{_FIELD_PREFIX}cmbCompetencia": competencia,
        f"{_FIELD_PREFIX}cmbRamo": "",
        f"{_FIELD_PREFIX}cmbMagistrado": "",
        f"{_FIELD_PREFIX}chkAtivo": "on",
        f"{_FIELD_PREFIX}chkInativo": "on",
        f"{_FIELD_PREFIX}cmbOrgaoJulgador": "",
        f"{_FIELD_PREFIX}cmbTipNumeracao": "1",
        f"{_FIELD_PREFIX}txtNumeracao": "",
        # chkEmentario fica de fora. Marcado junto com os outros, o servidor
        # ignorava chkAcordao/chkDecMon desmarcados (tipo_acordao=False e
        # tipo_monocratica=False sem efeito); depois do postback de origem,
        # trocava a busca para o ementario e desmarcava acordao e monocratica.
        f"{_FIELD_PREFIX}chkIntTeor": "on",
        "g-recaptcha-response": "",
    }
    if inp.tipo_acordao:
        data[f"{_FIELD_PREFIX}chkAcordao"] = "on"
    if inp.tipo_monocratica:
        data[f"{_FIELD_PREFIX}chkDecMon"] = "on"
    return data


def _valor_do_form(html: str, campo: str, nome: str, valor: str | None, origem: str) -> str:
    """Devolve o valor do combo ``campo`` (``nome`` na API) para a busca, conferido contra o ``<select>`` do form.

    Vazio vira o padrão do navegador: a opção marcada ou, sem ela, a primeira.
    O servidor responde HTTP 500 a um valor que o combo da origem não oferece;
    o erro sai aqui, antes da busca, com as opções da origem. ``html`` é o
    formulário conferido (:data:`_FORMULARIO`), que tem as opções do combo.
    """
    opcoes = extract_select_options(html, campo)
    if not valor:
        return _selected_option(html, campo) or opcoes[0]
    if valor not in opcoes:
        raise ValueError(
            f"TJRJ: {nome}={valor!r} nao existe no formulario da origem {origem!r}; "
            f"opcoes: {', '.join(opcoes)}."
        )
    return valor


def _init_session(request_fn: RequestFn, inp: InputCJSGTJRJ) -> str:
    """Submete o form de busca e devolve o ``PageSeq`` que o servidor deu a ela.

    O servidor numera as buscas de uma mesma sessão ASP.NET (0, 1, 2...) e
    guarda os parâmetros de cada uma em separado; o XHR de resultados escolhe
    a busca pelo ``pageSeq``. O número vem na URL do redirect do POST.

    ``ano_inicio``, ``ano_fim`` e ``competencia`` vazios ficam com o padrão do
    form da origem, como no navegador: a opção marcada do combo ou, sem ela, a
    primeira. A exceção é ``ano_inicio`` vazio com ``ano_fim`` preenchido, que
    vira o ano mais antigo da origem. Valor que o combo da origem não oferece
    levanta ``ValueError``.
    """
    origem = inp.origem
    ano_inicio = str(inp.ano_inicio) if inp.ano_inicio is not None else None
    ano_fim = str(inp.ano_fim) if inp.ano_fim is not None else None
    resp = request_fn("GET", FORM_URL, perfil="formulario")
    html = exigir_pagina(resp.text, _FORMULARIO, url=FORM_URL)
    # Anos e competencia aqui sao os padroes do form inicial e so alimentam o
    # postback de origem; os da busca saem do form da origem, mais abaixo. O
    # backend exige anos nao-vazios (refs #278).
    default_year = extract_default_year(html)
    data = build_cjsg_payload(extract_viewstate_fields(html), inp, ano_inicio=default_year, ano_fim=default_year)
    if _selected_option(html, "cmbOrigem") != origem:
        # Trocar a origem no mesmo POST da busca dispara o evento de troca de
        # cmbOrigem no servidor, que recarrega os combos de ano no padrao (ano
        # corrente) depois de ler os anos enviados: o filtro de ano se perdia
        # sem erro. O navegador faz este postback ao mudar o combo; a busca
        # vai em seguida com o estado devolvido por ele. O postback leva os
        # anos e a competencia padrao do form inicial: a ``"3"`` (Fazendaria),
        # por exemplo, so existe depois que a Turma Recursal carrega.
        postback = dict(data, __EVENTTARGET=f"{_FIELD_PREFIX}cmbOrigem")
        resp = request_fn("POST", FORM_URL, data=postback, perfil="formulario")
        html = exigir_pagina(resp.text, _FORMULARIO, url=FORM_URL)
        data.update(extract_viewstate_fields(html))
    # Cada origem tem seus combos: os Tribunais de Alcada vao de 1975 a 1998,
    # o de Alcada Criminal so tem a competencia "2" e o Conselho da
    # Magistratura so a "0" (15/11/2026). Fora deles, o servidor responde 500.
    if ano_fim and not ano_inicio:
        # So o fim: o inicio vira o ano mais antigo da origem. O padrao do
        # combo (o mais recente) invertia o intervalo, e o portal devolvia 0
        # documentos.
        ano_inicio = min(extract_select_options(html, "cmbAnoInicio"))
    pedidos = {"ano_inicio": ano_inicio, "ano_fim": ano_fim, "competencia": inp.competencia}
    for campo, nome in _COMBOS.items():
        data[_FIELD_PREFIX + campo] = _valor_do_form(html, campo, nome, pedidos[nome], origem)
    resp = request_fn("POST", FORM_URL, data=data, allow_redirects=True, perfil="formulario")
    page_seq = parse_qs(urlparse(resp.url).query).get("PageSeq")
    if not page_seq:
        raise RuntimeError(
            "TJRJ: o form de busca nao redirecionou para os resultados "
            f"(URL final: {resp.url}); a busca nao foi registrada no servidor."
        )
    return page_seq[0]


def _fetch_page(request_fn: RequestFn, num_pagina_0: int, page_seq: str) -> dict[str, Any]:
    """A página ``num_pagina_0`` (0-based) da busca ``page_seq``: o objeto ``d`` do JSON.

    Raises:
        PaginaInesperadaError: A resposta não traz ``d.DocumentosConsulta``.
            Antes, o ``d`` ausente valia ``{}``, e a página saía vazia.
    """
    payload = {"numPagina": num_pagina_0, "pageSeq": page_seq}
    resp = request_fn(
        "POST",
        RESULT_URL,
        json=payload,
        headers={
            "Content-Type": "application/json; charset=UTF-8",
            "X-Requested-With": "XMLHttpRequest",
        },
        perfil="cjsg",
    )
    resp.encoding = "utf-8"
    dados = corpo_json_objeto(resp).get("d")  # ``None`` também na sessão perdida, que volta em HTML
    return cast("dict[str, Any]", exigir_pagina(dados, _RESULTADOS, pagina=num_pagina_0 + 1, url=RESULT_URL))


def cjsg_download(
    inp: InputCJSGTJRJ,
    *,
    request_fn: RequestFn,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list:
    """Faz a busca e devolve o objeto ``d`` do JSON de cada página.

    Args:
        inp: Busca validada (:func:`build_cjsg_payload`, :func:`_init_session`).
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.
    """
    if coleta_completa(retomada, inp.paginas_normalizadas, None, tribunal="TJRJ"):
        return []
    page_seq = _init_session(request_fn, inp)
    # A sessão abre na página 1 (``numPagina`` 0), que traz o total; ela vai
    # ao laço comum em ``pagina_1``, e as demais saem de ``buscar``.
    first = _fetch_page(request_fn, 0, page_seq)
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        lambda pagina: _fetch_page(request_fn, pagina - 1, page_seq),
        partial(_RESPOSTA.contagem, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJRJ"),
        OpcoesDoLaco(
            tribunal="TJRJ",
            ler_parcial=cjsg_parse,
            sleep_time=sleep_time,
            pagina_1=first,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="documentos",
            retomada=retomada,
        ),
    )
