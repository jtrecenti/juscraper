"""Downloads raw pages from the TJTO jurisprudence search."""
import re
from typing import Any

import requests

from juscraper.core.exceptions import BotChallengeBlockedError, InvalidJSONResponseError
from juscraper.core.html import css_first, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.core.waf import eh_desafio_waf
from juscraper.utils.pagination import (
    Contagem,
    PaginaEsperada,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    exigir_pagina,
    extract_count_with_cascade,
    mensagem_de_coleta_parcial,
)

from .parse import cjsg_parse_manager, ids_dos_documentos
from .schemas import InputCJPGTJTO, InputCJSGTJTO

BASE_URL = "https://jurisprudencia.tjto.jus.br/consulta.php"
EMENTA_URL = "https://jurisprudencia.tjto.jus.br/ementa.php"
RESULTS_PER_PAGE = 20

# type_minuta_selected: 1 = Acórdãos, 2 = Decisões Monocráticas, 3 = Sentenças
TYPE_MINUTA_MAP = {
    "acordaos": "1",
    "decisoes": "2",
    "sentencas": "3",
}


# Vale para o ``cjsg`` e o ``cjpg``, que usam a mesma busca.
_RESULTADOS = PaginaEsperada(
    "TJTO",
    "busca",
    lambda html: "panel-document" in html,
    "a lista de resultados (.panel-document)",
    "o portal devolveu outra página no lugar da busca, como manutenção ou erro",
)


def _documentos(html: str) -> tuple[int, tuple[str, ...]] | None:
    """Documentos da página e o ``data-id`` de cada um; ``None`` se ela não é a lista.

    O aviso de nenhum documento conta ``0``. Um parse só para a contagem e os ids.
    """
    ids = ids_dos_documentos(html)
    return None if ids is None else (len(ids), ids)


_NUM_ABA_RE = re.compile(r"\(([\d.]+)\)")
_N_RESULTADOS_RE = re.compile(r"\((\d[\d.]*)\s*resultados?\)", re.IGNORECASE)


def eh_bloqueio_waf(resp: requests.Response) -> bool:
    """Diz se o AWS WAF do TJTO desafiou (HTTP 202) ou pediu CAPTCHA em vez de responder."""
    # O consulta.php não responde 202 fora do desafio, que pode vir sem o cabeçalho.
    return resp.status_code == 202 or eh_desafio_waf(resp) or resp.headers.get("x-amzn-waf-action") == "captcha"


def _get_total_results(html: str, type_minuta: str) -> int | None:
    """Total de resultados da aba do ``type_minuta`` pedido, ou ``None`` sem a contagem.

    A aba é escolhida pelo ``type_minuta``, e não pela classe ``active``: sem
    ela, o primeiro "(N)" da página é sempre o da aba de acórdãos. Sem a aba,
    vale o "(N resultados)" acima da paginação, que só aparece em busca de mais
    de uma página e já traz o total do tipo pedido. Sem ``aviso_vazio``: a
    página além do total também diz "Nenhum documento encontrado", mas a aba
    traz o total da busca (``pagina_alem_do_total.html``); a busca sem
    resultados traz ``(0)`` na aba.
    """
    aba = css_first(parse_html(html), f'li[type_minuta="{type_minuta}"] .num_minuta')
    if aba is not None:
        return extract_count_with_cascade(aba, regex_patterns=(_NUM_ABA_RE,), fallback_html=True)
    return extract_count_with_cascade(html, regex_patterns=(_N_RESULTADOS_RE,), fallback_html=True)


def _type_minuta(inp: InputCJSGTJTO | InputCJPGTJTO) -> str:
    """O ``type_minuta_selected`` do ``tipo_documento`` pedido; acórdãos (``"1"``) quando não mapeado.

    Fonte única para o corpo da busca e para a leitura da contagem da aba.
    """
    return TYPE_MINUTA_MAP.get(inp.tipo_documento, "1")


def build_cjsg_payload(inp: InputCJSGTJTO | InputCJPGTJTO, start: int = 0, *, instancia: str) -> dict:
    """Build the form-encoded body for the TJTO jurisprudence search.

    Shared by ``cjsg`` and ``cjpg``: only ``tip_criterio_inst`` differs
    (``'2'`` for the 2nd-instance shortcut, ``'1'`` for the 1st-instance
    shortcut). ``start`` is a 0-based Solr offset
    (page = ``start // RESULTS_PER_PAGE + 1``). The backend only applies
    ``dat_jul_ini``/``dat_jul_fim`` when ``tempo_julgados="pers"`` (the
    "Intervalo personalizado" option in the UI); an empty value silently
    falls back to "all dates". As datas vão como chegam, em ``DD/MM/AAAA``,
    o ``BACKEND_DATE_FORMAT`` em que ``apply_input_pipeline_search`` as deixa.

    Args:
        inp: Entrada validada da busca: ``tipo_documento`` vira
            ``type_minuta_selected`` (:data:`TYPE_MINUTA_MAP`), ``ordenacao``
            vai em ``tip_criterio_data`` e ``soementa`` vira ``soementa=on``.
        start: Offset 0-based do Solr.
        instancia: ``tip_criterio_inst``: ``'2'`` no ``cjsg``, ``'1'`` no
            ``cjpg``; vazio não filtra. Não está no schema porque vem do
            método chamado, e não do usuário.
    """
    dat_jul_ini = inp.data_julgamento_inicio or ""
    dat_jul_fim = inp.data_julgamento_fim or ""
    tempo_julgados = "pers" if (dat_jul_ini or dat_jul_fim) else ""
    payload: dict[str, str] = {
        "start": str(start),
        "rows": str(RESULTS_PER_PAGE),
        "type_minuta_selected": _type_minuta(inp),
        "q": inp.pesquisa,
        "tip_criterio_inst": instancia,
        "tip_criterio_data": inp.ordenacao,
        "numero_processo": inp.numero_processo or "",
        "tempo_julgados": tempo_julgados,
        "dat_jul_ini": dat_jul_ini,
        "dat_jul_fim": dat_jul_fim,
    }
    if inp.soementa:
        payload["soementa"] = "on"
    return payload


def _fetch_ementa(request_fn: RequestFn, uuid: str) -> dict[Any, Any]:
    """Fetch ementa JSON for a given document UUID.

    O Solr devolve ``response.docs`` também quando não acha o documento
    (lista vazia); o objeto sem eles, como o envelope de erro do Solr, é forma
    errada, e não ementa vazia.
    """
    resp = request_fn("GET", EMENTA_URL, params={"id": uuid}, perfil="ementa")
    resposta = exigir_json(resp, dict).get("response")
    docs = resposta.get("docs") if isinstance(resposta, dict) else None
    if not isinstance(docs, list) or not all(isinstance(doc, dict) for doc in docs):
        raise InvalidJSONResponseError.fora_da_forma(resp)
    doc: dict[Any, Any] = docs[0] if docs else {}
    return doc


def cjsg_download_manager(
    inp: InputCJSGTJTO | InputCJPGTJTO,
    *,
    instancia: str,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Download raw HTML pages from TJTO jurisprudence search.

    Args:
        inp: Entrada validada da busca: termo, filtros (montados por
            :func:`build_cjsg_payload`) e ``paginas`` (1-based; ``None`` baixa
            todas). A menor página pedida sai antes, e o total dela descarta,
            sem requisição e com aviso no logger ``juscraper.tjto``, as
            páginas além do fim da busca.
        instancia: ``tip_criterio_inst``: ``'2'`` no ``cjsg``, ``'1'`` no
            ``cjpg``; vazio não filtra.
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJTOScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        sleep_time: Delay (em segundos) entre páginas. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.

    Returns:
        List of raw HTML strings, one per page.

    Raises:
        ValueError: Quando a primeira página não traz a contagem da aba do
            ``tipo_documento`` pedido nem o "(N resultados)"; ver
            :func:`~juscraper.utils.pagination.resolve_total_pages`.
    """
    type_minuta = _type_minuta(inp)

    def _get_page(pagina: int) -> str:
        payload = build_cjsg_payload(inp, start=(pagina - 1) * RESULTS_PER_PAGE, instancia=instancia)
        resp = request_fn("POST", BASE_URL, data=payload, perfil="cjsg")
        return exigir_pagina(resp.text, _RESULTADOS, pagina=pagina, url=BASE_URL)

    def _contagem(html: str) -> Contagem:
        # Sem ``n_linhas``: a menor página pedida pode estar além do total, e
        # a contagem da aba é a da busca, não a desta página.
        return contagem_pelos_resultados(
            _get_total_results(html, type_minuta), resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJTO"
        )

    # O bloqueio do AWS WAF, que chega depois de algumas buscas seguidas, não
    # descarta o que já veio: a página que falha com outra baixada levanta
    # ``ColetaParcialError``.
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _get_page,
        _contagem,
        tribunal="TJTO",
        sleep_time=sleep_time,
        ler_parcial=cjsg_parse_manager,
        mensagem_parcial=_mensagem_parcial,
        itens_da_pagina=_documentos,
        itens="documentos",
        retomada=retomada,
    )


def _mensagem_parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
    """Texto do ``ColetaParcialError``: o padrão e, no bloqueio do WAF, quando pedir de novo."""
    mensagem = mensagem_de_coleta_parcial("TJTO", faltando, n_baixadas, exc)
    if isinstance(exc, BotChallengeBlockedError):
        mensagem += " Peça-as de novo depois de pelo menos 10 minutos, quando o bloqueio do AWS WAF passa."
    return mensagem
