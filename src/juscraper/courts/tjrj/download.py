"""Baixa as respostas da pesquisa de jurisprudência do TJRJ."""
from __future__ import annotations

import re
from collections.abc import Callable, Hashable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, partial
from typing import Any, cast
from urllib.parse import parse_qs, urlparse

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import anotar_total, contando
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.common.texto import chave_do_magistrado, e_codigo
from juscraper.core.corpo_json import corpo_json_objeto
from juscraper.core.exceptions import PaginaInesperadaError, RetryExhaustedError
from juscraper.core.html import css_select, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.catalogo import ler_lista
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Paginas,
    RespostaJson,
    Retomada,
    baixar_em_sequencia,
    baixar_paginas_pedidas,
    coleta_completa_ate_o_fim,
    exigir_pagina,
    mensagem_de_coleta_parcial,
)

from ...utils.pagination.fim import SEM_SEGUINTE, PaginaAlemDaUltima
from ...utils.pagination.laco import OpcoesDoLaco
from .parse import CAMPO_COMPETENCIA, cjsg_parse
from .schemas import COMBO_DO_CODIGO, FORM_URL, InputCJSGTJRJ, codigos_de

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


# O campo oculto que leva os códigos de cada filtro.
_CAMPO_DOS_CODIGOS = {"magistrado_codigo": "hfCodMags", "orgao_codigo": "hfCodOrgs"}
# Os combos que a busca preenche com uma opção do formulário: o servidor responde HTTP 500 ao valor vazio (#278) e ao
# que a origem não oferece.
_COMBOS = ("cmbAnoInicio", "cmbAnoFim", "cmbCompetencia")
# Os nomes de ``cmbCompetencia``. Ficam aqui, e não na leitura do formulário, que a pasta completa não pede.
# O Conselho da Magistratura, que não tem competência, só oferece a "0" ("Selecione...").
_NOME_DA_COMPETENCIA = {"1": "Cível", "2": "Criminal", "3": "Fazendária"}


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


_DICA = (
    "Os nomes conferidos são os das instâncias e das competências da busca. O código, o value da opção no combo, também"
    " vale."
)


def _opcoes_do_combo(pagina: str, filtro: str) -> Opcoes[str]:
    """As opções do combo de ``filtro`` no formulário ``pagina``.

    Raises:
        PaginaInesperadaError: O formulário veio sem opção nenhuma no combo; o do Conselho da Magistratura, que não tem
            órgãos, traz o "Selecione...".
    """
    combo = COMBO_DO_CODIGO[filtro]
    achadas = css_select(parse_html(pagina), f'select[name="{_FIELD_PREFIX}{combo}"] option')
    if not achadas:
        raise PaginaInesperadaError(
            f"TJRJ: o formulário de busca veio sem as opções do combo {combo}, a lista de {filtro}.",
            tribunal="TJRJ", etapa="formulário de busca", url=FORM_URL,
        )
    return Opcoes(
        [
            Opcao(element_text(opcao, strip=True), codigo)
            for opcao in achadas
            if (codigo := (opcao.get("value") or "").strip())
        ],
        rotulo="TJRJ cjsg",
        filtro=filtro,
        onde=f"no combo {combo} do formulário ({FORM_URL})",
        chave=chave_do_magistrado,  # nenhum órgão começa por um título
        dica=_DICA,
        com_valor=True,
    )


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
            anos conferidos contra os combos da origem (ver :class:`_Formulario`).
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


def _valor_do_form(html: str, campo: str, nome: str, valor: str, origem: str) -> str:
    """Devolve ``valor``, pedido no filtro ``nome`` da API, se o combo ``campo`` do form da ``origem`` o oferece.

    O servidor responde HTTP 500 a um valor que o combo não oferece; o erro sai aqui, antes da busca, com as opções.
    """
    opcoes = extract_select_options(html, campo)
    if valor not in opcoes:
        raise ValueError(
            f"TJRJ: {nome}={valor!r} nao existe no formulario da origem {origem!r}; "
            f"opcoes: {', '.join(opcoes)}."
        )
    return valor


@dataclass(frozen=True)
class _Formulario:
    """O formulário de uma origem, já conferido: o HTML e o corpo do ``POST``, a completar com os combos."""

    origem: str
    html: str
    corpo: dict[str, str]

    def _opcoes(self, campo: str, nome: str, pedido: str | int | None) -> list[str]:
        """O valor pedido no filtro ``nome``, conferido, ou, sem ele, todas as opções do combo ``campo``."""
        if pedido in (None, ""):
            return extract_select_options(self.html, campo)
        return [_valor_do_form(self.html, campo, nome, str(pedido), self.origem)]

    def anos(self, inp: InputCJSGTJRJ) -> tuple[str, str]:
        """O primeiro e o último ano da busca; sem o filtro, o mais antigo e o mais recente da origem."""
        return (
            min(self._opcoes("cmbAnoInicio", "ano_inicio", inp.ano_inicio)),
            max(self._opcoes("cmbAnoFim", "ano_fim", inp.ano_fim)),
        )

    def competencias(self, inp: InputCJSGTJRJ) -> list[str]:
        """A competência pedida ou, sem ela, todas as da origem."""
        return self._opcoes("cmbCompetencia", "competencia", inp.competencia)


def abrir_formulario(request_fn: RequestFn) -> str:
    """O HTML do formulário de busca, que serve às buscas de todas as origens da pesquisa."""
    return exigir_pagina(request_fn("GET", FORM_URL, perfil="formulario").text, _FORMULARIO, url=FORM_URL)


def _formulario_da_origem(request_fn: RequestFn, inp: InputCJSGTJRJ, origem: str, html: str) -> _Formulario:
    """O formulário ``html`` ou, se a ``origem`` não é a marcada nele, o que o portal devolve para ela."""
    # Anos e competencia aqui sao os padroes do form inicial e so alimentam o
    # postback de origem; os da busca saem do form da origem. O backend exige
    # anos nao-vazios (refs #278).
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
    return _Formulario(origem, html, data)


def _formulario_da_competencia(request_fn: RequestFn, formulario: _Formulario, competencia: str) -> str:
    """O HTML do ``formulario`` com a ``competencia`` escolhida, que troca a lista de órgãos, como no navegador."""
    campo = f"{_FIELD_PREFIX}cmbCompetencia"
    data = formulario.corpo | {"__EVENTTARGET": campo, campo: competencia}
    resp = request_fn("POST", FORM_URL, data=data, perfil="formulario")
    return exigir_pagina(resp.text, _FORMULARIO, url=FORM_URL)


def _registrar_busca(
    request_fn: RequestFn, formulario: _Formulario, competencia: str, anos: tuple[str, str]
) -> str:
    """Submete a busca e devolve o ``PageSeq`` que o servidor deu a ela.

    O servidor numera as buscas de uma mesma sessão ASP.NET (0, 1, 2...) e
    guarda os parâmetros de cada uma em separado; o XHR de resultados escolhe
    a busca pelo ``pageSeq``. O número vem na URL do redirect do POST. O mesmo
    formulário serve a várias buscas.
    """
    combos = dict(zip(_COMBOS, (*anos, competencia), strict=True))
    data = formulario.corpo | {_FIELD_PREFIX + campo: valor for campo, valor in combos.items()}
    # Só o endereço da página de resultados é lido, mas carregá-la é obrigatório: é ela que prepara a busca no servidor.
    # Com o ``PageSeq`` lido do ``Location``, sem abrir a página, o XHR responde HTTP 500, inclusive na segunda busca da
    # sessão; depois do GET da página, o mesmo XHR responde 200 (29/12/2026).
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

    def __init__(self, coleta: ColetaDoCjsg, page_seq: str, recorte: _Recorte, retomada: Retomada | None) -> None:
        self._request_fn = coleta.request_fn
        self.page_seq = page_seq
        self._sleep_time = coleta.sleep_time
        self.recorte = recorte
        self.primeira = self._pedir(1)
        self.contagem = _contagem(self.primeira)
        self.total: int = self.primeira["TotalDocs"]
        self.processos: set[Hashable] = set()
        self.cortada = False
        """Se a página do teto veio e a busca continua depois dela."""
        gravadas = {} if retomada is None else retomada.gravadas()
        if retomada is not None and retomada.mudanca_de_total(self.contagem.n_pags, self.total) is None:
            # Sem eles, a sessão seguinte não saberia que os processos já vieram todos, e iria até a última página.
            # A página da versão anterior, sem ``cursor``, não conta: ela não diz onde a busca parou.
            for numero in (n for n, gravada in gravadas.items() if gravada.cursor is not None):
                self.processos.update(retomada.valores_gravados(numero, "cod_documento"))
        self._existem_ate = max(
            [self.contagem.n_pags, *(g.cursor for g in gravadas.values() if isinstance(g.cursor, int))]
        )
        self._ler(1, self.primeira)

    def _pedir(self, pagina: int) -> dict[str, Any]:
        return _fetch_page(self._request_fn, pagina - 1, self.page_seq) | {CAMPO_COMPETENCIA: self.recorte.nome}

    def _ler(self, pagina: int, dados: dict[str, Any]) -> None:
        self.processos.update(_RESPOSTA.chave_de(doc) for doc in _RESPOSTA.lista(dados) or [])
        if _ha_mais(dados):
            self._existem_ate = max(self._existem_ate, pagina + 1)
        if pagina == TETO_PAGINAS:
            self.cortada = self.falta_processo(dados)

    def falta_processo(self, dados: dict[str, Any]) -> bool:
        """Se vem outra página depois desta e ela ainda pode trazer processo novo.

        Com todos os processos do total já lidos, as páginas que restam só repetem os mesmos.
        """
        return len(self.processos) < self.total and _ha_mais(dados)

    def buscar(self, pagina: int) -> dict[str, Any]:
        """A página ``pagina``; se ela vem depois da última da busca, avisa e levanta ``PaginaAlemDaUltima``."""
        existe = pagina <= self._existem_ate
        try:
            dados = self._pedir(pagina)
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


@dataclass(frozen=True)
class _Recorte:
    """O pedaço da coleta que vai ao portal como uma busca: uma origem, uma competência e um intervalo de anos."""

    origem: str
    nome: str | None
    anos: tuple[str, str]

    def __str__(self) -> str:
        """Como as mensagens chamam o recorte: "origem 1, Criminal, 1975 a 2026"."""
        inicio, fim = self.anos
        anos = inicio if inicio == fim else f"{inicio} a {fim}"
        return ", ".join(filter(None, (f"origem {self.origem}", self.nome, anos)))


def _avisar_se_faltou(busca: _PaginasDaBusca, retomada: Retomada | None) -> None:
    """Avisa se a busca inteira trouxe menos processos que o total do portal."""
    processos = busca.processos
    if retomada is not None and len(processos) < busca.total:  # outras sessões gravaram parte das páginas
        gravados = (retomada.valores_gravados(numero, "cod_documento") for numero in retomada.gravadas())
        processos = {codigo for da_pagina in gravados for codigo in da_pagina}
    if len(processos) < busca.total:
        avisar(
            f"TJRJ: a busca ({busca.recorte}) informou {busca.total} processos, e as páginas que o portal entrega "
            f"trouxeram {len(processos)}. Restrinja a busca para alcançar os demais, ou repita-a, se o portal mudou "
            "durante a coleta."
        )


def _mensagem_parcial(faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    return (
        f"{mensagem_de_coleta_parcial('TJRJ', faltando, n_baixadas, exc)} O portal não diz quantas páginas a busca "
        f"tem: {TETO_PAGINAS} é o máximo que ele entrega, e a coleta para antes, na última."
    )


def _cortada_na_pasta(retomada: Retomada) -> bool:
    """Se a página do teto está na pasta e não diz ser a última; a versão anterior a gravava sem dizer."""
    ultima = retomada.gravadas().get(TETO_PAGINAS)
    return ultima is not None and ultima.cursor != SEM_SEGUINTE


@dataclass
class ColetaDoCjsg:
    """As buscas numa origem: uma por competência e, na que passa do teto do portal, uma por ano.

    Cada página é o objeto ``d`` do JSON, com a competência buscada a mais, em :data:`CAMPO_COMPETENCIA`.

    Na pasta da retomada, cada competência tem a sua parte, e os anos da busca dividida são partes da parte dela. As
    competências e os anos ficam gravados (``anotar`` e ``filhas``): a sessão seguinte refaz a mesma divisão sem pedir
    o formulário nem abrir de novo a busca inteira. Retomada depois da virada do ano, a coleta não ganha o ano novo.

    Attributes:
        inp: Busca validada.
        origem: Valor de ``cmbOrigem``, uma das ``inp.origens``.
        abrir_formulario: Dá o HTML do formulário (:func:`abrir_formulario`); só é chamada se há busca a fazer.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira e de cada busca depois da primeira.
        da_pesquisa: As coletas de todas as origens da pesquisa, em cujos formulários se procura o nome que o desta não
            tem.
        entre_pedidos: O intervalo entre os pedidos da pesquisa, o mesmo em todas as coletas dela.
        catalogos: As listas de órgãos das competências com que os formulários não abrem, guardadas no raspador.
    """

    inp: InputCJSGTJRJ
    origem: str
    abrir_formulario: Callable[[], str]
    request_fn: RequestFn
    sleep_time: float
    da_pesquisa: Mapping[str, ColetaDoCjsg] = field(default_factory=dict, repr=False, compare=False)
    catalogos: CatalogosLidos = field(default_factory=CatalogosLidos, repr=False, compare=False)
    entre_pedidos: IntervaloEntrePedidos = field(default_factory=IntervaloEntrePedidos)
    veio_vazia: bool = False
    """Se a origem, baixada inteira nesta chamada, não trouxe decisão; a parte lida da pasta conta como trazida."""
    _totais: dict[str, int] = field(default_factory=dict)
    """O maior total das buscas abertas em cada competência: a inteira e, se ela é dividida, as de cada ano."""

    @cached_property
    def formulario_aberto(self) -> _Formulario:
        """O formulário da origem, pedido uma vez e só quando alguma busca precisa dele, sem os filtros com nome."""
        sem_nomes = self.inp.model_copy(update=dict.fromkeys(self._filtros_com_nome()))
        return _formulario_da_origem(self.request_fn, sem_nomes, self.origem, self.abrir_formulario())

    @cached_property
    def _formulario(self) -> _Formulario:
        """O formulário da origem, com o código de cada nome de magistrado e de órgão."""
        codigos = {
            f"{_FIELD_PREFIX}{_CAMPO_DOS_CODIGOS[filtro]}": self._codigos(filtro)
            for filtro in self._filtros_com_nome()
        }
        return replace(self.formulario_aberto, corpo=self.formulario_aberto.corpo | codigos)

    def _filtros_com_nome(self) -> list[str]:
        return [f for f in COMBO_DO_CODIGO if not all(map(e_codigo, codigos_de(getattr(self.inp, f))))]

    def _codigos(self, filtro: str) -> str:
        """Os códigos pedidos em ``filtro`` e os dos nomes, separados por ``;``.

        O código do nome achado em qualquer das :meth:`_listas` vai a todas as origens, e dá zero na que não o tem.
        O mesmo código pode ter um nome em cada origem (o 20080 é "CINTIA SOUTO MACHADO DE ANDRADE GUEDES" na 2ª
        instância e "JDS. CINTIA SOUTO MACHADO DE ANDRADE" na Turma Recursal): valem os dois.

        Raises:
            ValueError: Um nome que não está em nenhuma das listas, com os mais parecidos.
        """
        pedidos = codigos_de(getattr(self.inp, filtro))
        nomes = [pedido for pedido in pedidos if not e_codigo(pedido)]
        lidas: dict[Opcao[str], None] = {}
        for lista in self._listas(filtro):
            lidas |= dict.fromkeys(lista.opcoes)
            opcoes = replace(lista, opcoes=list(lidas))
            if all(map(opcoes.grafias, nomes)):
                break
        return ";".join(dict.fromkeys([*filter(e_codigo, pedidos), *opcoes.valores(nomes)]))

    def _listas(self, filtro: str) -> Iterator[Opcoes[str]]:
        """As opções de ``filtro`` em cada lista da pesquisa.

        Primeiro, as dos formulários das origens, que a pesquisa abriria de qualquer modo. A lista de órgãos muda com
        a competência (a de magistrados, não: 27/12/2026): as das outras custam um pedido cada, e só são lidas para o
        nome que falta.
        """
        yield _opcoes_do_combo(self.formulario_aberto.html, filtro)
        self.entre_pedidos.marcar_pedido()  # o do formulário que acaba de abrir, de que o próximo se afasta
        for coleta in self.da_pesquisa.values():
            if coleta is not self:
                with self.entre_pedidos.pedido(self.sleep_time):
                    pagina = coleta.formulario_aberto.html
                yield _opcoes_do_combo(pagina, filtro)
        if filtro == "orgao_codigo":
            # Na mesma ordem em todas as origens: a lista em que uma achou o nome é a que a outra encontra guardada.
            for coleta in self.da_pesquisa.values():
                yield from coleta.orgaos_das_outras_competencias()

    def orgaos_das_outras_competencias(self) -> Iterator[Opcoes[str]]:
        """Os órgãos de cada competência da busca, menos a com que o formulário da origem abre."""
        formulario = self.formulario_aberto
        for competencia in formulario.competencias(self.inp):
            if competencia != _selected_option(formulario.html, "cmbCompetencia"):
                yield ler_lista(
                    self.catalogos,
                    f"origem {self.origem}, competência {competencia}",
                    "orgao_codigo",
                    partial(self._ler_orgaos, competencia),
                )

    def _ler_orgaos(self, competencia: str) -> dict[str, Opcoes[str]]:
        with self.entre_pedidos.pedido(self.sleep_time):
            pagina = _formulario_da_competencia(self.request_fn, self.formulario_aberto, competencia)
        return {"orgao_codigo": _opcoes_do_combo(pagina, "orgao_codigo")}

    def baixar(self, retomada: Retomada | None) -> list[dict[str, Any]]:
        """Baixa cada competência; o retorno é vazio com ``retomada``, que fica com as tabelas."""
        baixar = self._baixar_inteira if self.inp.paginas_normalizadas is None else self._baixar_paginas
        competencias = {_NOME_DA_COMPETENCIA.get(c, c): c for c in self._competencias(retomada)}
        paginas = _em_sequencia(competencias, baixar, retomada)
        self.veio_vazia = all(self._totais.get(competencia) == 0 for competencia in competencias.values())
        return paginas

    def codigos_desconhecidos(self, filtro: str) -> set[str]:
        """Os códigos de ``filtro`` fora do formulário da origem; o nome sempre está no de alguma."""
        return set(filter(e_codigo, codigos_de(getattr(self.inp, filtro)))) - set(
            extract_select_options(self.formulario_aberto.html, COMBO_DO_CODIGO[filtro])
        )

    def _competencias(self, retomada: Retomada | None) -> list[str]:
        if self.inp.competencia:
            return [self.inp.competencia]
        competencias = None if retomada is None else cast("list[str] | None", retomada.anotacao())
        if competencias is None:
            competencias = self._formulario.competencias(self.inp)
            if retomada is not None:
                retomada.anotar(competencias)
        return competencias

    def _anos(self) -> tuple[str, str]:
        self._formulario.competencias(self.inp)  # recusa também a competência que a origem não tem
        return self._formulario.anos(self.inp)

    def _baixar_paginas(self, competencia: str, retomada: Retomada | None) -> list[dict[str, Any]]:
        """As ``paginas`` pedidas da competência."""
        paginas = self.inp.paginas_normalizadas
        if coleta_completa_ate_o_fim(retomada, paginas, TETO_PAGINAS):
            return []
        inicio, fim = self._anos()
        busca = self._abrir(competencia, (inicio, fim), retomada)
        if contando() and inicio != fim:  # sem a ressalva do teto: a coleta completa divide a busca por ano
            anotar_total(busca.total)
            return []
        return self._baixar_busca(busca, retomada, paginas)

    def _baixar_inteira(self, competencia: str, retomada: Retomada | None) -> list[dict[str, Any]]:
        """Todas as páginas da competência, numa busca só ou, acima do teto, numa por ano."""
        anos = None if retomada is None else retomada.filhas()
        if anos is None:
            paginas = self._baixar_sem_dividir(competencia, retomada)
            if paginas is not None:
                return paginas
            inicio, fim = self._anos()
            anos = [str(ano) for ano in range(int(fim), int(inicio) - 1, -1)]  # a ordem do portal: do mais novo
            if retomada is not None:
                _descartar_a_sem_divisao(retomada)
                retomada.registrar_filhas(anos)
        cortados: list[str] = []
        try:
            return _em_sequencia(
                {ano: ano for ano in anos if ano}, partial(self._baixar_ano, competencia, cortados), retomada
            )
        finally:  # a falha num ano também entrega os anteriores, e o cortado entre eles tem de ser dito
            if cortados:
                avisar(
                    f"TJRJ: na divisão por ano (origem={self.origem!r}, competencia={competencia!r}), {len(cortados)} "
                    f"ano(s) sozinho(s) passam do limite do portal ({', '.join(cortados)}): vieram só as "
                    f"{TETO_PAGINAS} primeiras páginas de cada um. Restrinja a busca (órgão julgador, magistrado, "
                    "tipo de decisão ou termo) para alcançar os demais processos."
                )

    def _baixar_sem_dividir(self, competencia: str, retomada: Retomada | None) -> list[dict[str, Any]] | None:
        """As páginas da busca numa vez só; ``None`` se ela passa do teto e tem de ser dividida por ano.

        O total só dá o mínimo de páginas (:func:`_ha_mais`): a busca que passa do teto sem que ele o diga só se
        conhece na página do teto, e as páginas já baixadas se perdem. Por isso ela é sondada antes, quando é provável.
        """
        if (
            retomada is not None and coleta_completa_ate_o_fim(retomada, None, TETO_PAGINAS)
            and (retomada.concluida or not _cortada_na_pasta(retomada))
        ):
            return []
        inicio, fim = self._anos()
        busca = self._abrir(competencia, (inicio, fim), retomada)
        if inicio != fim and self._passa_do_teto(busca, retomada):
            _anunciar_divisao(busca)
            return None
        paginas, cortada = self._baixar_ate_o_teto(busca, retomada)
        if inicio != fim and cortada:
            _anunciar_divisao(busca)
            return None
        if busca.contagem.n_pags <= TETO_PAGINAS:  # acima dele, o laço já avisou do corte
            _avisar_se_faltou(busca, retomada)
        if retomada is not None:
            retomada.concluir()
        return paginas

    def _passa_do_teto(self, busca: _PaginasDaBusca, retomada: Retomada | None) -> bool:
        """Se já se sabe que a busca tem mais páginas que o portal entrega.

        Com o total acima da metade do teto, a página do teto diz se há mais; o HTTP 500 dela é a busca que acaba
        antes. Com páginas na pasta, a sessão anterior já a sondou.
        """
        if busca.contagem.n_pags > TETO_PAGINAS:
            return True
        if busca.contagem.n_pags <= TETO_PAGINAS / 2 or (retomada is not None and retomada.gravadas()):
            return False
        with self.entre_pedidos.pedido(self.sleep_time):
            try:
                return _ha_mais(_fetch_page(self.request_fn, TETO_PAGINAS - 1, busca.page_seq))
            except RetryExhaustedError as erro:
                if erro.status_code != 500:
                    raise
                return False

    def _baixar_ano(
        self, competencia: str, cortados: list[str], ano: str, retomada: Retomada | None
    ) -> list[dict[str, Any]]:
        """Um ano da busca dividida; o que sozinho passa do teto do portal entra em ``cortados``."""
        if retomada is not None and coleta_completa_ate_o_fim(retomada, None, TETO_PAGINAS):
            if _cortada_na_pasta(retomada):
                cortados.append(ano)
            return []
        busca = self._abrir(competencia, (ano, ano), retomada)
        paginas, cortada = self._baixar_ate_o_teto(busca, retomada, avisar_do_corte=False)
        if cortada:
            cortados.append(ano)
        else:
            _avisar_se_faltou(busca, retomada)
        return paginas

    def _abrir(self, competencia: str, anos: tuple[str, str], retomada: Retomada | None) -> _PaginasDaBusca:
        """Registra a busca no portal e lê a página 1."""
        recorte = _Recorte(self.origem, _NOME_DA_COMPETENCIA.get(competencia), anos)
        with self.entre_pedidos.pedido(self.sleep_time):
            page_seq = _registrar_busca(self.request_fn, self._formulario, competencia, anos)
            busca = _PaginasDaBusca(self, page_seq, recorte, retomada)
        self._totais[competencia] = max(busca.total, self._totais.get(competencia, 0))
        return busca

    def _baixar_ate_o_teto(
        self, busca: _PaginasDaBusca, retomada: Retomada | None, *, avisar_do_corte: bool = True
    ) -> tuple[list[dict[str, Any]], bool]:
        """Todas as páginas que o portal entrega da busca, e se ela continua depois delas."""
        # Pedidas por extenso, as páginas até o teto não levam ao aviso do laço.
        calada = not avisar_do_corte and busca.contagem.n_pags > TETO_PAGINAS
        paginas = self._baixar_busca(busca, retomada, Paginas(range(1, TETO_PAGINAS + 1)) if calada else None)
        return paginas, busca.cortada if retomada is None else _cortada_na_pasta(retomada)

    def _baixar_busca(
        self, busca: _PaginasDaBusca, retomada: Retomada | None, paginas: Paginas | None
    ) -> list[dict[str, Any]]:
        # A página 1 (``numPagina`` 0), que traz o total, vai ao laço comum em ``pagina_1``; as demais saem de
        # ``buscar``.
        return baixar_paginas_pedidas(
            paginas,
            busca.buscar,
            busca.contagem,
            OpcoesDoLaco(
                tribunal="TJRJ",
                ler_parcial=cjsg_parse,
                sleep_time=self.sleep_time,
                teto=TETO_PAGINAS,
                pagina_1=busca.primeira,
                mensagem_parcial=_mensagem_parcial,
                itens_da_pagina=_itens_da_pagina,
                itens="processos",
                retomada=retomada,
                intervalo=self.entre_pedidos,
                ha_mais=busca.falta_processo if self.inp.paginas_normalizadas is None else _ha_mais,
            ),
        )


def avisar_de_codigo_sem_decisao(coletas: Sequence[ColetaDoCjsg]) -> None:
    """Avisa do código que não está em nenhum formulário aberto, quando a pesquisa inteira voltou sem decisão.

    O portal devolve zero, sem erro, para o código que não existe (26/12/2026: ``999999``, no órgão e no magistrado).
    A conferência não vem antes da busca, nem recusa, porque a lista de órgãos muda com a competência: a do formulário
    aberto é a da cível, e as 16 opções próprias da criminal só vêm num postback a mais. Em 690 decisões de "recurso"
    de vários anos, os 8 órgãos fora da lista eram todos câmaras criminais, e nenhum magistrado estava fora dela.
    """
    if not all(coleta.veio_vazia for coleta in coletas):
        return
    for filtro, combo in COMBO_DO_CODIGO.items():
        if fora := set.intersection(*(coleta.codigos_desconhecidos(filtro) for coleta in coletas)):
            avisar(
                f"TJRJ: a busca não trouxe decisão, e {filtro} {', '.join(sorted(fora))} não está no combo "
                f"{combo} do formulário aberto ({FORM_URL}). O portal devolve zero, sem erro, para o "
                "código que não existe."
                + (
                    " A lista muda com a competência, e a conferida é a da cível: confira os órgãos criminais "
                    "escolhendo a competência criminal no formulário."
                    if filtro == "orgao_codigo"
                    else ""
                )
            )


def _em_sequencia(
    buscas: Mapping[str, str],
    baixar: Callable[[str, Retomada | None], list[dict[str, Any]]],
    retomada: Retomada | None,
) -> list[dict[str, Any]]:
    return baixar_em_sequencia(buscas, baixar, cjsg_parse, tribunal="TJRJ", retomada=retomada)


def _anunciar_divisao(busca: _PaginasDaBusca) -> None:
    avisar(
        f"TJRJ: a busca ({busca.recorte}) tem {busca.total} processos, e o portal só entrega as {TETO_PAGINAS} "
        f"primeiras páginas de uma busca. Ela será dividida por ano, numa coleta de cerca de "
        f"{busca.contagem.n_pags} páginas, uma por pedido: mais, se os processos têm várias decisões, ou menos, se "
        "algum ano sozinho passa do limite. Para uma coleta menor, passe ano_inicio e ano_fim, ou paginas. Com "
        "retomada=<pasta>, as páginas ficam no disco, e não na memória, e a coleta interrompida continua na "
        "chamada repetida com a mesma pasta, sem pedir de novo as recebidas."
    )


def _descartar_a_sem_divisao(retomada: Retomada) -> None:
    if n_paginas := retomada.descartar(incluir_subpartes=True):
        avisar(
            f"TJRJ: as {n_paginas} página(s) da busca sem divisão gravadas em {retomada.pasta} saem do resultado, e "
            "a busca é baixada de novo, dividida por ano."
        )
