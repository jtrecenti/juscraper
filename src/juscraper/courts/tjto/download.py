"""
Downloads raw pages from the TJTO jurisprudence search.
"""
import functools
import re
from typing import Any

import requests
from bs4 import BeautifulSoup

from juscraper.core.exceptions import BotChallengeBlockedError, InvalidJSONResponseError
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.core.waf import eh_desafio_waf
from juscraper.utils.pagination import (
    PaginaEsperada,
    Paginas,
    baixar_paginas_pedidas,
    exigir_pagina,
    extract_count_with_cascade,
    mensagem_de_coleta_parcial,
    resolve_total_pages,
)
from juscraper.utils.params import to_br_date

from .parse import cjsg_parse_manager, ids_dos_documentos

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


# ``n_itens`` e ``chaves`` leem a mesma página em seguida: um parse só para os dois.
_ids_da_pagina = functools.lru_cache(maxsize=1)(ids_dos_documentos)


def _n_documentos(html: str) -> int | None:
    """Documentos da página: ``0`` no aviso de nenhum documento, ``None`` se ela não é a lista."""
    ids = _ids_da_pagina(html)
    return None if ids is None else len(ids)


def _ids(html: str) -> tuple[str, ...]:
    return _ids_da_pagina(html) or ()


_NUM_ABA_RE = re.compile(r"\(([\d.]+)\)")
_N_RESULTADOS_RE = re.compile(r"\((\d[\d.]*)\s*resultados?\)", re.IGNORECASE)


def eh_bloqueio_waf(resp: requests.Response) -> bool:
    """Diz se o AWS WAF do TJTO desafiou (HTTP 202) ou pediu CAPTCHA em vez de responder."""
    # O consulta.php não responde 202 fora do desafio, que pode vir sem o cabeçalho.
    return resp.status_code == 202 or eh_desafio_waf(resp) or resp.headers.get("x-amzn-waf-action") == "captcha"


# ``contar_paginas`` e ``contar_resultados`` leem a mesma primeira página em seguida: um parse só para os dois.
@functools.lru_cache(maxsize=1)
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
    aba = BeautifulSoup(html, "html.parser").select_one(f'li[type_minuta="{type_minuta}"] .num_minuta')
    if aba is not None:
        return extract_count_with_cascade(aba, regex_patterns=(_NUM_ABA_RE,), fallback_html=True)
    return extract_count_with_cascade(html, regex_patterns=(_N_RESULTADOS_RE,), fallback_html=True)


def build_cjsg_payload(
    termo: str,
    start: int = 0,
    *,
    type_minuta: str = "1",
    tip_criterio_inst: str = "",
    tip_criterio_data: str = "DESC",
    numero_processo: str = "",
    dat_jul_ini: str = "",
    dat_jul_fim: str = "",
    soementa: bool = False,
) -> dict:
    """Build the form-encoded body for the TJTO jurisprudence search.

    Shared by ``cjsg`` and ``cjpg``: only ``tip_criterio_inst`` differs
    (``'2'`` for the 2nd-instance shortcut, ``'1'`` for the 1st-instance
    shortcut). ``start`` is a 0-based Solr offset
    (page = ``start // RESULTS_PER_PAGE + 1``). The backend only applies
    ``dat_jul_ini``/``dat_jul_fim`` when ``tempo_julgados="pers"`` (the
    "Intervalo personalizado" option in the UI); an empty value silently
    falls back to "all dates".
    """
    dat_ini_br = to_br_date(dat_jul_ini) or ""
    dat_fim_br = to_br_date(dat_jul_fim) or ""
    tempo_julgados = "pers" if (dat_ini_br or dat_fim_br) else ""
    payload: dict[str, str] = {
        "start": str(start),
        "rows": str(RESULTS_PER_PAGE),
        "type_minuta_selected": type_minuta,
        "q": termo,
        "tip_criterio_inst": tip_criterio_inst,
        "tip_criterio_data": tip_criterio_data,
        "numero_processo": numero_processo,
        "tempo_julgados": tempo_julgados,
        "dat_jul_ini": dat_ini_br,
        "dat_jul_fim": dat_fim_br,
    }
    if soementa:
        payload["soementa"] = "on"
    return payload


def _fetch_ementa(request_fn: RequestFn, uuid: str) -> dict[Any, Any]:
    """Fetch ementa JSON for a given document UUID."""
    resp = request_fn("GET", EMENTA_URL, params={"id": uuid}, perfil="ementa")
    resposta = exigir_json(resp, dict).get("response", {})
    docs = resposta.get("docs", []) if isinstance(resposta, dict) else None
    if not isinstance(docs, list) or not all(isinstance(doc, dict) for doc in docs):
        raise InvalidJSONResponseError.da_resposta(resp)
    doc: dict[Any, Any] = docs[0] if docs else {}
    return doc


def cjsg_download_manager(
    termo: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    type_minuta: str = "1",
    tip_criterio_inst: str = "",
    tip_criterio_data: str = "DESC",
    numero_processo: str = "",
    dat_jul_ini: str = "",
    dat_jul_fim: str = "",
    soementa: bool = False,
) -> list:
    """Download raw HTML pages from TJTO jurisprudence search.

    Args:
        termo: Search term.
        paginas: Pages to download (1-based). None = all. A menor página pedida
            sai antes, e o total dela descarta, sem requisição e com aviso no
            logger ``juscraper.tjto``, as páginas além do fim da busca.
        request_fn: HTTP callable that handles retry + raise_for_status — em
            uso normal e ``TJTOScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff exponencial
            para 429/5xx.
        sleep_time: Delay (em segundos) entre páginas. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.
        type_minuta: '1' (Acórdãos), '2' (Decisões Monocráticas), '3' (Sentenças).

    Returns:
        List of raw HTML strings, one per page.

    Raises:
        ValueError: Quando a primeira página não traz a contagem da aba do
            ``type_minuta`` pedido nem o "(N resultados)"; ver
            :func:`~juscraper.utils.pagination.resolve_total_pages`.
    """
    fetch_kwargs: dict[str, Any] = {
        "type_minuta": type_minuta,
        "tip_criterio_inst": tip_criterio_inst,
        "tip_criterio_data": tip_criterio_data,
        "numero_processo": numero_processo,
        "dat_jul_ini": dat_jul_ini,
        "dat_jul_fim": dat_jul_fim,
        "soementa": soementa,
    }

    def _get_page(pagina: int) -> str:
        payload = build_cjsg_payload(termo, start=(pagina - 1) * RESULTS_PER_PAGE, **fetch_kwargs)
        resp = request_fn("POST", BASE_URL, data=payload, perfil="cjsg")
        return exigir_pagina(resp.text, _RESULTADOS, pagina=pagina, url=BASE_URL)

    def _n_pags(html: str) -> int:
        # Sem ``n_linhas``: a menor página pedida pode estar além do total, e
        # a contagem da aba é a da busca, não a desta página.
        return resolve_total_pages(
            _get_total_results(html, type_minuta), resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJTO"
        )

    # O bloqueio do AWS WAF, que chega depois de algumas buscas seguidas, não
    # descarta o que já veio: a página que falha com outra baixada levanta
    # ``ColetaParcialError``.
    return baixar_paginas_pedidas(
        paginas,
        _get_page,
        _n_pags,
        tribunal="TJTO",
        sleep_time=sleep_time,
        ler_parcial=cjsg_parse_manager,
        mensagem_parcial=_mensagem_parcial,
        n_itens=_n_documentos,
        chaves=_ids,
        itens="documentos",
        contar_resultados=lambda html: _get_total_results(html, type_minuta),
    )


def _mensagem_parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
    """Texto do ``ColetaParcialError``: o padrão e, no bloqueio do WAF, quando pedir de novo."""
    mensagem = mensagem_de_coleta_parcial("TJTO", faltando, n_baixadas, exc)
    if isinstance(exc, BotChallengeBlockedError):
        mensagem += " Peça-as de novo depois de pelo menos 10 minutos, quando o bloqueio do AWS WAF passa."
    return mensagem
