"""Baixa as respostas da pesquisa de jurisprudência do TJRJ."""
from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Sequence
from dataclasses import replace
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

from juscraper.common.avisos import avisar
from juscraper.core.corpo_json import corpo_json_objeto
from juscraper.core.exceptions import PaginaInesperadaError, RetryExhaustedError
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    RespostaJson,
    Retomada,
    baixar_paginas_pedidas,
    coleta_completa_ate_o_fim,
    exigir_pagina,
    mensagem_de_coleta_parcial,
)

from ...utils.pagination.fim import PaginaAlemDaUltima
from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_parse
from .schemas import InputCJSGTJRJ

FORM_URL = "https://www3.tjrj.jus.br/ejuris/ConsultarJurisprudencia.aspx"
RESULT_URL = (
    "https://www3.tjrj.jus.br/EJURIS/ProcessarConsJurisES.aspx"
    "/ExecutarConsultarJurisprudencia"
)
RESULTS_PER_PAGE = 10
# A última página que o portal entrega: da 2000 em diante, HTTP 500, mesmo com mais decisões (25/12/2026, "dano moral"
# de 2024 e "recurso" criminal de 2023). São as 20.000 primeiras decisões, que a janela da página 1999 completa.
TETO_PAGINAS = 1999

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
# A janela de decisões achadas que a página lê (:func:`_ha_mais`).
_JANELA = RespostaJson(("TotalDocs",), ("ResultConsulta",), "CodDoc")


def _tem_decisao_sem_linha(dados: dict[str, Any]) -> bool:
    """Se alguma decisão da janela da página (``ResultConsulta``) não está no processo de nenhuma linha dela."""
    nas_linhas = {
        _RESPOSTA.chave_de(decisao) for doc in _RESPOSTA.lista(dados) or [] for decisao in doc.get("Decisoes") or []
    }
    return any(_JANELA.chave_de(achada) not in nas_linhas for achada in _JANELA.lista(dados) or [])


def _e_a_pagina_inteira(dados: dict[str, Any]) -> bool:
    """Se a página traz a janela e as linhas dela: 10, ou menos, quando poucos processos têm todas as decisões."""
    n_linhas = _RESPOSTA.n_itens(dados)
    if n_linhas is None or not _JANELA.tem_lista(dados):
        return False
    return n_linhas >= RESULTS_PER_PAGE or not _tem_decisao_sem_linha(dados)


def _ha_mais(dados: dict[str, Any]) -> bool:
    """Se vem outra página depois desta.

    O portal pagina as decisões achadas, e não as linhas: a página ``p`` lê uma janela de 20 decisões
    (``ResultConsulta``) a partir da ``10 * (p - 1)`` e mostra, um por linha, os 10 primeiros processos dela.
    ``TotalDocs`` conta processos; com mais de uma decisão achada por processo, as páginas passam de
    ``TotalDocs / 10``, e o processo reaparece em cada página cuja janela tem decisão dele (medido em 25/12/2026, ver
    ``docs/condutas-dos-sistemas.md``). A janela de menos de 20 chegou ao fim da lista; se as linhas mostram todas as
    decisões dela, a página é a última.
    """
    return len(_JANELA.lista(dados) or []) >= 2 * RESULTS_PER_PAGE or _tem_decisao_sem_linha(dados)


_RESULTADOS = PaginaEsperada(
    "TJRJ",
    "cjsg",
    _e_a_pagina_inteira,
    "a página de resultados inteira (DocumentosConsulta e ResultConsulta)",
    "o portal respondeu sem a lista de documentos ou com documentos a menos; a busca pode ter se perdido na sessão",
)


def _contagem(dados: dict[str, Any]) -> Contagem[int]:
    """Os processos da busca e o mínimo de páginas.

    A página 1 pode vir com menos de 10 linhas: quem a confere é :func:`_e_a_pagina_inteira`.
    """
    contagem = _RESPOSTA.contagem(dados, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJRJ")
    return replace(contagem, resultados_por_pagina=None)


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
    """O ano padrão do formulário conferido (:data:`_FORMULARIO`): a primeira opção de ``cmbAnoInicio``, a mais nova.

    Vem do formulário, e não de ``date.today()``, que na virada do ano poderia não estar entre as opções.
    """
    return extract_select_options(html, "cmbAnoInicio")[0]


def build_cjsg_payload(
    hidden: dict,
    inp: InputCJSGTJRJ,
    *,
    origem: str,
    ano: str = "",
    competencia: str = "1",
) -> dict:
    """Monta o corpo do ``POST`` ASPX do TJRJ.

    ``g-recaptcha-response`` vai vazio: o servidor não valida o token.

    Args:
        hidden: Os campos ocultos de :func:`extract_viewstate_fields`.
        inp: Busca validada; dela saem o termo, os tipos de decisão e os
            códigos de magistrado e órgão.
        origem: Valor de ``cmbOrigem``, uma das ``inp.origens``.
        ano: Valor de ``cmbAnoInicio`` e de ``cmbAnoFim``. Fica fora de ``inp``
            porque o form vai primeiro com o ano padrão e só depois recebe os
            anos conferidos contra os combos da origem (ver :func:`iniciar_busca`).
        competencia: Valor de ``cmbCompetencia``, como ``ano``.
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
        f"{_FIELD_PREFIX}cmbOrigem": origem,
        f"{_FIELD_PREFIX}cmbAnoInicio": ano,
        f"{_FIELD_PREFIX}cmbAnoFim": ano,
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


def abrir_formulario(request_fn: RequestFn) -> str:
    """O HTML do formulário de busca, que serve às buscas de todas as origens da pesquisa."""
    return exigir_pagina(request_fn("GET", FORM_URL, perfil="formulario").text, _FORMULARIO, url=FORM_URL)


def iniciar_busca(request_fn: RequestFn, inp: InputCJSGTJRJ, origem: str, html: str) -> str:
    """Submete o form de busca (``html``) na ``origem`` e devolve o ``PageSeq`` que o servidor deu a ela.

    O servidor numera as buscas de uma mesma sessão ASP.NET (0, 1, 2...) e
    guarda os parâmetros de cada uma em separado; o XHR de resultados escolhe
    a busca pelo ``pageSeq``. O número vem na URL do redirect do POST.

    ``ano_inicio``, ``ano_fim`` e ``competencia`` vazios ficam com o padrão do
    form da origem, como no navegador: a opção marcada do combo ou, sem ela, a
    primeira. A exceção é ``ano_inicio`` vazio com ``ano_fim`` preenchido, que
    vira o ano mais antigo da origem. Valor que o combo da origem não oferece
    levanta ``ValueError``.
    """
    ano_inicio = str(inp.ano_inicio) if inp.ano_inicio is not None else None
    ano_fim = str(inp.ano_fim) if inp.ano_fim is not None else None
    # Anos e competencia aqui sao os padroes do form inicial e so alimentam o
    # postback de origem; os da busca saem do form da origem, mais abaixo. O
    # backend exige anos nao-vazios (refs #278).
    data = build_cjsg_payload(
        extract_viewstate_fields(html), inp, origem=origem, ano=extract_default_year(html)
    )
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


def _itens_da_pagina(dados: dict[str, Any]) -> tuple[int, list[Hashable]] | None:
    """Quantas linhas a página tem e as decisões da janela dela.

    A repetição se confere pela janela: duas páginas seguidas podem mostrar os mesmos processos, se cada um tem muitas
    decisões, mas nunca lêem as mesmas decisões.
    """
    n_linhas, janela = _RESPOSTA.n_itens(dados), _JANELA.itens_da_pagina(dados)
    return None if n_linhas is None or janela is None else (n_linhas, janela[1])


class _PaginasDaBusca:
    """As páginas de uma busca, com o que já se sabe dela: os processos que vieram e até que página ela vai.

    O portal responde HTTP 500 à página além da última, como a qualquer falha. A página que o total garante ou que
    outra anunciou existe, e o erro dela sobe. Nas outras (``paginas=[50]``, ``range(1, 100, 10)``), o erro só vale
    como fim da busca se o portal ainda responde à última que o total garante.
    """

    def __init__(self, request_fn: RequestFn, page_seq: str, sleep_time: float, retomada: Retomada | None) -> None:
        self._request_fn = request_fn
        self._page_seq = page_seq
        self._sleep_time = sleep_time
        self.primeira = _fetch_page(request_fn, 0, page_seq)
        self.contagem = _contagem(self.primeira)
        self.total: int = self.primeira["TotalDocs"]
        self.processos: set[Hashable] = set()
        gravadas = {} if retomada is None else retomada.gravadas()
        self._existem_ate = max(
            [self.contagem.n_pags, *(g.cursor for g in gravadas.values() if isinstance(g.cursor, int))]
        )
        self._ler(1, self.primeira)

    def _ler(self, pagina: int, dados: dict[str, Any]) -> None:
        self.processos.update(_RESPOSTA.chave_de(doc) for doc in _RESPOSTA.lista(dados) or [])
        if _ha_mais(dados):
            self._existem_ate = max(self._existem_ate, pagina + 1)

    def falta_processo(self, dados: dict[str, Any]) -> bool:
        """Se vem outra página depois desta e ela ainda pode trazer processo novo.

        Com todos os processos do total já lidos, as páginas que restam só repetem os mesmos.
        """
        return len(self.processos) < self.total and _ha_mais(dados)

    def buscar(self, pagina: int) -> dict[str, Any]:
        """A página ``pagina``; se ela vem depois da última da busca, avisa e levanta ``PaginaAlemDaUltima``."""
        existe = pagina <= self._existem_ate
        try:
            dados = _fetch_page(self._request_fn, pagina - 1, self._page_seq)
        except RetryExhaustedError as erro:
            if existe or erro.status_code != 500:
                raise
            intervalo = IntervaloEntrePedidos()
            intervalo.marcar_pedido()  # o que acabou de falhar
            with intervalo.pedido(self._sleep_time):
                self.buscar(self.contagem.n_pags)  # existe: a falha dela sobe, e ela pode anunciar a ``pagina``
            if pagina <= self._existem_ate:
                raise
            avisar(
                f"TJRJ: o portal respondeu à página {pagina} com HTTP 500, como faz com as que passam da última, e "
                "continua respondendo às outras: ela e as maiores ficaram de fora. Se a busca as tem, repita a chamada."
            )
            raise PaginaAlemDaUltima from erro
        if existe and not _JANELA.lista(dados):
            raise PaginaInesperadaError(
                f"TJRJ: a página {pagina} da busca veio sem processos, mas deveria trazer processos, porque a anterior "
                "ou o total diz que ela existe.",
                tribunal="TJRJ", etapa="paginação", pagina=pagina, url=RESULT_URL,
            )
        self._ler(pagina, dados)
        return dados


def _mensagem_parcial(faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    return (
        f"{mensagem_de_coleta_parcial('TJRJ', faltando, n_baixadas, exc)} O portal não diz quantas páginas a busca "
        f"tem: {TETO_PAGINAS} é o máximo que ele entrega, e a coleta para antes, na última."
    )


def _avisar_se_faltou(busca: _PaginasDaBusca, retomada: Retomada | None) -> None:
    """Avisa se a busca inteira trouxe menos processos que o total do portal."""
    processos = busca.processos
    if retomada is not None and len(processos) < busca.total:  # outras sessões gravaram parte das páginas
        gravados = (retomada.valores_gravados(numero, "cod_documento") for numero in retomada.gravadas())
        processos = {codigo for da_pagina in gravados for codigo in da_pagina}
    if len(processos) < busca.total:
        avisar(
            f"TJRJ: a busca informou {busca.total} processos, e as páginas que o portal entrega trouxeram "
            f"{len(processos)}. Restrinja a busca para alcançar os demais, ou repita-a, se o portal mudou durante a "
            "coleta."
        )


def cjsg_download(
    inp: InputCJSGTJRJ,
    *,
    iniciar: Callable[[], str],
    request_fn: RequestFn,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list:
    """Faz a busca numa origem do portal e devolve o objeto ``d`` do JSON de cada página.

    Args:
        inp: Busca validada.
        iniciar: Registra a busca na origem dela (:func:`iniciar_busca`) e dá o ``PageSeq``; só é chamada se há
            página a pedir.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.
    """
    if coleta_completa_ate_o_fim(retomada, inp.paginas_normalizadas, TETO_PAGINAS):
        return []
    # A sessão abre na página 1 (``numPagina`` 0), que traz o total; ela vai
    # ao laço comum em ``pagina_1``, e as demais saem de ``buscar``.
    busca = _PaginasDaBusca(request_fn, iniciar(), sleep_time, retomada)
    inteira = inp.paginas_normalizadas is None
    resultados = baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        busca.buscar,
        busca.contagem,
        OpcoesDoLaco(
            tribunal="TJRJ",
            ler_parcial=cjsg_parse,
            sleep_time=sleep_time,
            teto=TETO_PAGINAS,
            pagina_1=busca.primeira,
            mensagem_parcial=_mensagem_parcial,
            itens_da_pagina=_itens_da_pagina,
            itens="processos",
            retomada=retomada,
            ha_mais=busca.falta_processo if inteira else _ha_mais,
        ),
    )
    if inteira and busca.contagem.n_pags <= TETO_PAGINAS:  # acima dele, o laço já avisou do corte
        _avisar_se_faltou(busca, retomada)
    return resultados
