"""Downloads raw results from the TJRO jurisprudence search (Elasticsearch API)."""
import re

import requests

from juscraper.core.anti_bot import BROWSER_HEADERS, conferir_desafio_f5
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.html import css_first, element_text, parse_html
from juscraper.core.http import USER_AGENT_DO_JUSCRAPER, RequestFn
from juscraper.core.parse_utils import exigir_json
from juscraper.utils.cnj import clean_cnj
from juscraper.utils.divisao_por_data import BuscaComTeto, baixar_com_teto
from juscraper.utils.pagination import RespostaJson, Retomada, contagem_json
from juscraper.utils.params import OPEN_ENDED_DATE_FLOOR_DATE

from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRO

BASE_URL = "https://juris-back.tjro.jus.br/search/varios_parametros/"
RESULTS_PER_PAGE = 10
# O backend Elasticsearch entrega só os 10.000 primeiros resultados de uma
# busca. Medido em 16/11/2026: ``from`` + ``size`` acima de 10.000 responde
# HTTP 500 (com 10 por página, ``from=9990`` responde e ``from=10000`` falha),
# embora ``hits.total`` informe o total inteiro (123.574 em "dano moral").
MAX_RESULTS = 10_000
# Início das janelas quando a busca dividida por data não informa
# ``data_julgamento_inicio``: o mesmo piso que a biblioteca dá à busca que só
# informa a data final. Medido em 16/11/2026: em "dano moral", os 123.585
# resultados têm data de julgamento entre 1990 e o dia da medição.
PISO_DATA_JULGAMENTO = OPEN_ENDED_DATE_FLOOR_DATE


SITE_URL = "https://juris.tjro.jus.br"
# Os cabeçalhos com que a página do JURIS chama a busca. O firewall (F5, com o
# desafio "TSPD") decide pelo User-Agent e pelo ``Referer``; medido em
# 16/12/2026, de IP residencial:
# - User-Agent que não é de navegador (o ``juscraper/...``, o do ``requests``,
#   ``Mozilla/5.0`` sozinho): a página "Página Bloqueada", com HTTP 200;
# - User-Agent de navegador sem ``Referer``: o desafio em JavaScript do F5,
#   também com HTTP 200 e ``text/html``;
# - User-Agent de navegador com ``Referer``: o JSON da busca.
# O desafio não depende só dos cabeçalhos: em 18/12/2026, o pedido só com o
# User-Agent de navegador, e os sem ``Referer``, receberam o JSON.
# O User-Agent é o de navegador seguido da identificação do juscraper, que o
# firewall aceita; ``Origin`` e ``Accept`` são os da página. O raspador os põe
# na sessão (``TJROScraper._configure_session``).
CJSG_HEADERS = {
    "User-Agent": f"{BROWSER_HEADERS['User-Agent']} {USER_AGENT_DO_JUSCRAPER}",
    "Accept": "application/json, text/plain, */*",
    "Origin": SITE_URL,
    "Referer": SITE_URL + "/",
}

# Título da página "STIC - Página Bloqueada" do WAF, servida com HTTP 200 e
# ``text/html`` no lugar do JSON. Só a parte ASCII do título, que vale em
# qualquer codificação da página.
_MARCA_DO_BLOQUEIO = b"Bloqueada</title>"
_SUPPORT_ID = re.compile(r"support ID é:\s*<(\d+)>")
# Com ``CJSG_HEADERS``, a página ainda vem quando o IP passa de um volume de
# pedidos, e o bloqueio vale para o IP inteiro por alguns minutos. Medido em
# 18/12/2026, de IP residencial: o 30º pedido seguido com a pausa padrão de
# 1 s; depois do primeiro bloqueio, 6 pedidos com 3 ou 4 s de pausa, mesmo
# após 15 minutos parado. O caso está em ``docs/condutas-dos-sistemas.qmd``.
_DICA_DO_BLOQUEIO = (
    " O firewall do TJRO bloqueia o IP inteiro, por alguns minutos, depois de uma sequência de"
    " pedidos. Espere antes de repetir e use retomada= para continuar a coleta sem pedir de"
    " novo as páginas já baixadas."
)
_DICA_DO_DESAFIO = (
    "No TJRO, espere alguns minutos antes de repetir e, se a sessão do raspador foi alterada,"
    " confira se ela mantém os cabeçalhos da página do JURIS"
    " (juscraper.courts.tjro.download.CJSG_HEADERS)."
)


def conferir_bloqueio(resp: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` se a resposta for o desafio do F5 ou a "Página Bloqueada".

    Vai em ``on_response=``, para valer antes da política de novas tentativas:
    o perfil ``cjsg`` exige JSON e repetiria o pedido ao firewall. O desafio em
    JavaScript sai como :class:`~juscraper.core.exceptions.DesafioF5Error`,
    com o cabeçalho que falta. A mensagem da "STIC - Página Bloqueada" traz o
    texto da página, que pede um chamado ao suporte do tribunal, o support ID
    que ela mostra e o que fazer diante do bloqueio por volume de pedidos.
    """
    conferir_desafio_f5(resp, "TJRO", _DICA_DO_DESAFIO)
    if _MARCA_DO_BLOQUEIO not in resp.content:
        return
    doc = parse_html(resp.content)
    paragrafo = css_first(doc, "#content p")
    texto = " ".join(element_text(paragrafo).split()) if paragrafo is not None else ""
    support_id = _SUPPORT_ID.search(element_text(doc, " "))
    referencia = support_id.group(1) if support_id else None
    mensagem = f'O portal do TJRO bloqueou a requisição em {resp.url} (página "Página Bloqueada", com HTTP 200)'
    mensagem += f': "{texto}".' if texto else "."
    if referencia:
        mensagem += f" Support ID: {referencia}."
    mensagem += _DICA_DO_BLOQUEIO
    raise BotChallengeBlockedError(
        "TJRO",
        resp.url,
        reference=referencia,
        bot_manager="WAF",
        mensagem=mensagem,
    )


def build_cjsg_payload(inp: InputCJSGTJRO, offset: int = 0) -> dict:
    """Build the JSON payload for the TJRO CJSG search API.

    Public parameters use canonical names (``relator``, ``classe``); the
    backend Elasticsearch field names (``ds_nome.raw``, ``ds_classe_judicial.raw``)
    are an internal detail of the JURIS API and stay unchanged. ``tipo=None``
    usa o padrão ``["EMENTA"]``; os demais filtros vazios (``None``, ``""`` ou
    lista vazia) ficam fora de ``fields``.

    Args:
        inp: Entrada validada da busca; as datas de julgamento já no
            ``BACKEND_DATE_FORMAT`` do schema (``AAAA-MM-DD``).
        offset: Posição do primeiro resultado (``from`` do Elasticsearch).
    """
    tipo = inp.tipo if inp.tipo is not None else ["EMENTA"]
    pesquisa = inp.pesquisa
    # A busca exata é o termo entre aspas. O campo ``termoExato`` que o juscraper mandava zerava qualquer busca
    # (19/12/2026: "dano moral" em março de 2025, 2.029 ementas sem ele, 0 com ele e 1.198 entre aspas).
    # Termo que já traz aspas segue como veio: o usuário escreveu a frase.
    if inp.termo_exato and (termo := pesquisa.strip()) and '"' not in termo:
        pesquisa = f'"{termo}"'

    fields: dict = {"tipo.raw": tipo, "query": pesquisa}
    if inp.numero_processo:
        # O índice guarda o número só com os dígitos: com a máscara, 0 resultados
        # sem erro (17/12/2026).
        fields["nr_processo"] = clean_cnj(inp.numero_processo)
    if inp.relator:
        # O campo exato: em ``ds_nome`` a busca casava cada palavra do nome
        # (19/12/2026: "ROBERTO GIL DE OLIVEIRA" trazia 221 resultados, com
        # outro "OLIVEIRA", contra 207 no ``.raw``). O schema já o deixou como
        # o índice o guarda.
        fields["ds_nome.raw"] = inp.relator
    if inp.orgao_julgador is not None and (orgao := str(inp.orgao_julgador).strip()):
        fields["id_orgao_julgador"] = orgao
    if inp.orgao_julgador_colegiado is not None and (colegiado := str(inp.orgao_julgador_colegiado).strip()):
        fields["id_orgao_julgador_colegiado"] = colegiado
    if inp.classe:
        # O campo exato: em ``ds_classe_judicial`` a busca casava cada palavra da classe.
        # O schema já a deixou como o índice a guarda.
        fields["ds_classe_judicial.raw"] = inp.classe
    if inp.data_julgamento_inicio:
        fields["dtjulgamento_inicio"] = inp.data_julgamento_inicio
    if inp.data_julgamento_fim:
        fields["dtjulgamento_fim"] = inp.data_julgamento_fim
    if inp.instancia:
        fields["grau_jurisdicao"] = inp.instancia

    return {
        "from": offset,
        "size": RESULTS_PER_PAGE,
        "fields": fields,
        "sort": [{"_score": "desc"}, {"dtjulgamento": "desc"}],
        "token": "",  # nosec
        "highlight": {
            "type": "plain",
            "number_of_fragments": 1,
            "fragment_size": 3000,
            "require_field_match": "true",
            "pre_tags": ["<em>"],
            "post_tags": ["</em>"],
            "fields": [{"ds_modelo_documento": {"number_of_fragments": 1}}],
        },
    }


def _total(pagina: dict) -> int | None:
    """O ``hits.total`` de uma página: o ``value`` do objeto do Elasticsearch 7, ou o inteiro; ``None`` sem ele."""
    if (contagem := contagem_json(pagina, "hits", "total")) is not None:
        return contagem
    return contagem_json(pagina, "hits", "total", "value")


# Onde a resposta traz as decisões e o id de cada uma; a contagem tem duas formas, lidas por ``_total``.
_RESPOSTA = RespostaJson(("hits", "total", "value"), ("hits", "hits"), "_id")


def cjsg_download_manager(
    inp: InputCJSGTJRO,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
) -> list:
    """Download raw results from the TJRO jurisprudence search.

    Returns a list of raw JSON responses (one per page).

    Args:
        inp: Entrada validada da busca: termo, filtros, ``paginas`` (1-based)
            e ``auto_chunk``, que com ``paginas=None`` divide por data de
            julgamento a busca que passa de ``MAX_RESULTS`` (ver
            :func:`juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).
        request_fn: HTTP callable que faz retry + raise_for_status — em uso
            normal e ``TJROScraper._request_with_retry`` (via
            ``core.http.HTTPScraper``), centralizando backoff para 429/5xx.
        sleep_time: Delay (em segundos) entre páginas. Default 1.0; o client
            normalmente passa ``self.sleep_time`` herdado de ``HTTPScraper``.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Raises:
        BotChallengeBlockedError: O firewall do portal serviu a página
            "Página Bloqueada" ou o desafio em JavaScript do F5
            (``DesafioF5Error``) no lugar do JSON; sem nova tentativa.
        PaginaInesperadaError: Quando a primeira página pedida (ou a de uma
            janela de data) não traz ``hits.total``, ou quando uma página
            dentro do total vem sem a lista ``hits.hits``, sem decisão ou com
            as decisões de outra.
    """
    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = inp.model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        payload = build_cjsg_payload(janela, offset=(pagina_1based - 1) * RESULTS_PER_PAGE)
        resp = request_fn("POST", BASE_URL, json=payload, perfil="cjsg", on_response=conferir_bloqueio)
        return exigir_json(resp, dict)

    busca: BuscaComTeto[dict] = BuscaComTeto(
        tribunal="TJRO",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=_get_page,
        contar_resultados=_total,
        itens=_RESPOSTA.lista,
        chave=_RESPOSTA.chave_de,
        parse=cjsg_parse_manager,
        sleep_time=sleep_time,
        nome_dos_itens="decisões",
    )
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_julgamento_inicio,
        inp.data_julgamento_fim,
        auto_chunk=inp.auto_chunk,
        retomada=retomada,
    )
