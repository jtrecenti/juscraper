"""Baixa a pesquisa de jurisprudência do TJTO, de 1º e de 2º grau."""
from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from juscraper.common.contagem_previa import tamanho_da_pagina
from juscraper.common.sob_demanda import requests
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import BotChallengeBlockedError, InvalidJSONResponseError
from juscraper.core.html import css_first, parse_html
from juscraper.core.http import RequestFn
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

from ...schemas.cjsg import Instancia
from ...utils.pagination.laco import OpcoesDoLaco
from .parse import (
    COMPETENCIA_DAS_TURMAS,
    TYPE_MINUTA_MAP,
    cjpg_parse_manager,
    cjsg_parse_manager,
    ids_dos_documentos,
)
from .schemas import InputCJPGTJTO, InputCJSGTJTO

if TYPE_CHECKING:
    import pandas as pd

BASE_URL = "https://jurisprudencia.tjto.jus.br/consulta.php"
EMENTA_URL = "https://jurisprudencia.tjto.jus.br/ementa.php"
# Medido em 25/12/2026: a página de 100 veio em 3,8 s, com 1,9 MB. O WAF desafia
# depois de 6 ou 7 pedidos, e a tela usa 20 por página.
RESULTS_PER_PAGE = 100


@dataclass(frozen=True)
class Escopo:
    """De quem são as decisões da busca: os campos do formulário que as escolhem e quem lê as páginas delas."""

    campos: Mapping[str, str]
    ler: Callable[[list], pd.DataFrame] = cjsg_parse_manager


PRIMEIRO_GRAU = Escopo({"tip_criterio_inst": "1"}, cjpg_parse_manager)
#: O portal guarda as turmas recursais no 1º grau; o filtro lateral da competência as separa. Em 26/12/2026,
#: "dano moral" nelas tinha 6.959 acórdãos, 1.649 monocráticas e 31 sentenças.
ESCOPO_DA_INSTANCIA: Mapping[Instancia, Escopo] = {
    "segundo_grau": Escopo({"tip_criterio_inst": "2"}),
    "turma_recursal": Escopo({"tip_criterio_inst": "", f"fq_competencia[{COMPETENCIA_DAS_TURMAS}]": "on"}),
}
#: Sem filtro de instância. Nos acórdãos, que o 1º grau não tem, são o 2º grau e as turmas, na mesma busca: "despejo"
#: deu 806, os 792 do tribunal e os 14 das turmas (26/12/2026).
TODAS_AS_INSTANCIAS = Escopo({"tip_criterio_inst": ""})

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


def escopos_do_cjsg(inp: InputCJSGTJTO) -> dict[str, Escopo]:
    """As buscas das instâncias pedidas: uma por instância nas monocráticas, e uma só nos outros tipos.

    O 1º grau não tem acórdãos, e o 2º não tem sentenças: em 26/12/2026, "dano moral" nele dava 70.242 acórdãos,
    19.853 monocráticas e nenhuma sentença.
    """
    if len(inp.instancias) > 1:
        if inp.tipo_documento == "acordaos":
            return {"todas": TODAS_AS_INSTANCIAS}
        if inp.tipo_documento == "sentencas":
            return {"turma_recursal": ESCOPO_DA_INSTANCIA["turma_recursal"]}
    return {instancia: ESCOPO_DA_INSTANCIA[instancia] for instancia in inp.instancias}


def build_cjsg_payload(inp: InputCJSGTJTO | InputCJPGTJTO, start: int = 0, *, escopo: Escopo) -> dict:
    """Monta o corpo do formulário da busca, comum ao ``cjsg`` e ao ``cjpg``.

    O portal só aplica ``dat_jul_ini``/``dat_jul_fim`` com
    ``tempo_julgados="pers"`` ("Intervalo personalizado"); sem ele, ignora as
    datas sem erro.

    Args:
        inp: Entrada validada, com as datas já em ``DD/MM/AAAA``.
        start: Offset 0-based do Solr.
        escopo: Os campos da instância: :data:`PRIMEIRO_GRAU` no ``cjpg`` e um dos
            :func:`escopos_do_cjsg` no ``cjsg``.
    """
    dat_jul_ini = inp.data_julgamento_inicio or ""
    dat_jul_fim = inp.data_julgamento_fim or ""
    tempo_julgados = "pers" if (dat_jul_ini or dat_jul_fim) else ""
    payload: dict[str, str] = {
        "start": str(start),
        "rows": str(tamanho_da_pagina(RESULTS_PER_PAGE)),
        "type_minuta_selected": _type_minuta(inp),
        "q": inp.pesquisa,
        **escopo.campos,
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
    """O documento da ementa de ``uuid``; ``{}`` quando o Solr não o acha.

    O objeto sem ``response.docs``, como o envelope de erro do Solr, levanta,
    em vez de virar ementa vazia.
    """
    resp = request_fn("GET", EMENTA_URL, params={"id": uuid}, perfil="ementa")
    resposta = exigir_json(resp, dict).get("response")
    docs = resposta.get("docs") if isinstance(resposta, dict) else None
    if not isinstance(docs, list) or not all(isinstance(doc, dict) for doc in docs):
        raise InvalidJSONResponseError.fora_da_forma(resp)
    doc: dict[Any, Any] = docs[0] if docs else {}
    return doc


fetch_ementa = _fetch_ementa


def cjsg_download_manager(
    inp: InputCJSGTJTO | InputCJPGTJTO,
    *,
    escopo: Escopo,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Baixa as páginas pedidas, uma string HTML por página.

    Args:
        inp: Entrada validada da busca, com as páginas pedidas.
        escopo: A instância, como em :func:`build_cjsg_payload`, e a leitura das páginas para a pasta e para o
            ``.resultado`` do erro.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio e
            as tabelas ficam na pasta.

    Raises:
        ValueError: A primeira página não traz a contagem da aba pedida nem
            o "(N resultados)".
    """
    type_minuta = _type_minuta(inp)

    def _get_page(pagina: int) -> str:
        payload = build_cjsg_payload(inp, start=(pagina - 1) * RESULTS_PER_PAGE, escopo=escopo)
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
        OpcoesDoLaco(
            tribunal="TJTO",
            sleep_time=sleep_time,
            ler_parcial=escopo.ler,
            mensagem_parcial=_mensagem_parcial,
            itens_da_pagina=_documentos,
            itens="documentos",
            retomada=retomada,
        ),
    )


def _mensagem_parcial(faltando: list[int], n_baixadas: int, exc: Exception) -> str:
    """Texto do ``ColetaParcialError``: o padrão e, no bloqueio do WAF, quando pedir de novo."""
    mensagem = mensagem_de_coleta_parcial("TJTO", faltando, n_baixadas, exc)
    if isinstance(exc, BotChallengeBlockedError):
        mensagem += " Peça-as de novo depois de pelo menos 10 minutos, quando o bloqueio do AWS WAF passa."
    return mensagem
