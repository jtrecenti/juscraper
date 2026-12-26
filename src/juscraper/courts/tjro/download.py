"""Baixa a pesquisa de jurisprudência do TJRO, no backend do JURIS sobre Elasticsearch."""
import functools
import re
from collections.abc import Mapping
from dataclasses import replace

import requests

from juscraper.common.cnj import clean_cnj
from juscraper.common.datas import OPEN_ENDED_DATE_FLOOR_DATE
from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.core.anti_bot import BROWSER_HEADERS, conferir_desafio_f5
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import BotChallengeBlockedError
from juscraper.core.html import css_first, element_text, parse_html
from juscraper.core.http import USER_AGENT_DO_JUSCRAPER, RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.catalogo import NomesConferidos, conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, Retomada

from .parse import cjsg_parse_manager
from .schemas import TIPOS, InputCJSGTJRO

BASE_URL = "https://juris-back.tjro.jus.br/search/varios_parametros/"
#: As contagens por nome com que a página do JURIS monta as listas do formulário.
AGREGACOES_URL = "https://juris-back.tjro.jus.br/search/agregacoes"
#: Filtro pelo nome -> (campo exato do índice, lista das agregações).
CAMPOS_PELO_NOME = {
    "relator": ("ds_nome.raw", "juizes"),
    "classe": ("ds_classe_judicial.raw", "classes_judiciais"),
    "orgao_julgador": ("ds_orgao_julgador.raw", "orgaos_julgadores"),
    "orgao_julgador_colegiado": ("ds_orgao_julgador_colegiado.raw", "orgaos_julgadores_colegiados"),
}
#: Os filtros de órgão, que aceitam também o ID -> campo do ID.
CAMPOS_PELO_ID = {
    "orgao_julgador": "id_orgao_julgador",
    "orgao_julgador_colegiado": "id_orgao_julgador_colegiado",
}
#: A chave da lista dos IDs de ``orgao_julgador``; o portal não publica a dos IDs de ``orgao_julgador_colegiado``.
_IDS_DO_ORGAO = "id de orgao_julgador"
# Medido em 25/12/2026, em "recurso" (332.802 decisões): a página de 100 veio em
# 11,6 s, com 4,5 MB. O portal bloqueia o IP que manda muitos pedidos seguidos.
RESULTS_PER_PAGE = 100
# O backend Elasticsearch entrega só os 10.000 primeiros resultados de uma
# busca. Medido em 16/11/2026: ``from`` + ``size`` acima de 10.000 responde
# HTTP 500 (com ``size=10``, ``from=9990`` responde e ``from=10000`` falha),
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
# após 15 minutos parado. O caso está em ``docs/condutas-dos-sistemas.md``.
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


def corpo_das_agregacoes() -> dict:
    """O corpo do pedido das listas do formulário, com os documentos de todos os tipos."""
    return {"fields": {"tipo.raw": list(TIPOS), "query": ""}}


def _ler_catalogo(request_fn: RequestFn) -> dict[str, Opcoes[str]]:
    """As listas de opções do formulário, numa resposta só (:data:`AGREGACOES_URL`).

    Medido em 26/12/2026, em 3.189.961 documentos: a lista dos magistrados (235), a dos órgãos (186) e a dos
    colegiados (15) são completas, e a das classes para em 300, com 39 documentos fora dela. O
    ``sum_other_doc_count`` da resposta diz quantos ficaram fora de cada uma.
    """
    resp = request_fn(
        "POST", AGREGACOES_URL, json=corpo_das_agregacoes(), perfil="cjsg", on_response=conferir_bloqueio
    )
    agregacoes = exigir_json(resp, dict).get("aggregations") or {}

    def _opcoes(filtro: str, lista: str) -> Opcoes[str]:
        agregacao = agregacoes.get(lista) or {}
        return opcoes_do_portal(
            [str(balde["key"]) for balde in agregacao.get("buckets", [])],
            rotulo="TJRO cjsg",
            filtro=filtro,
            onde="na lista do formulário",
            completa=not agregacao.get("sum_other_doc_count"),
        )

    pelo_nome = {filtro: _opcoes(filtro, lista) for filtro, (_, lista) in CAMPOS_PELO_NOME.items()}
    return {**pelo_nome, _IDS_DO_ORGAO: _opcoes(_IDS_DO_ORGAO, "ids_orgaos_julgadores")}


def _e_id(filtro: str, valor: int | str | None) -> bool:
    return filtro in CAMPOS_PELO_ID and valor is not None and str(valor).strip().isdigit()


def _conferir_filtros(inp: InputCJSGTJRO, request_fn: RequestFn, catalogos: CatalogosLidos) -> NomesConferidos:
    """Leva os filtros pelo nome ao que está nas listas do formulário e confere o ID de ``orgao_julgador``.

    Raises:
        ValueError: O nome ou o ID fora de uma lista completa, ou o nome que casa com mais de uma opção.
    """
    def _ler(filtro: str) -> Opcoes[str]:
        return ler_lista(catalogos, "agregacoes", filtro, lambda: _ler_catalogo(request_fn))

    if _e_id("orgao_julgador", inp.orgao_julgador):
        _ler(_IDS_DO_ORGAO).valor(str(inp.orgao_julgador))
    informados = {filtro: valor for filtro in CAMPOS_PELO_NOME if (valor := getattr(inp, filtro)) is not None}
    conferidos = conferir_nomes({f: str(valor) for f, valor in informados.items() if not _e_id(f, valor)}, _ler)
    if not (classes := conferidos.nomes.get("classe")):
        return conferidos
    # A classe digitada vai junto das da lista, que não tem todas, e no índice todas estão em maiúsculas.
    em_maiusculas = list(dict.fromkeys(nome.upper() for nome in classes))
    return replace(conferidos, nomes={**conferidos.nomes, "classe": em_maiusculas})


def _campos_de_nome(inp: InputCJSGTJRO, nomes: Mapping[str, list[str]]) -> dict[str, str | list[str]]:
    """Os filtros de :data:`CAMPOS_PELO_NOME` informados, no campo do nome ou, com um número, no do ID.

    O campo do nome é o exato (``.raw``): em ``ds_nome`` e ``ds_classe_judicial`` a busca casava cada palavra
    (19/12/2026: "ROBERTO GIL DE OLIVEIRA" trazia 221 resultados, com outro "OLIVEIRA", contra 207 no ``.raw``).
    """
    campos: dict[str, str | list[str]] = {}
    for filtro, (campo, _) in CAMPOS_PELO_NOME.items():
        valor = getattr(inp, filtro)
        if _e_id(filtro, valor):
            campos[CAMPOS_PELO_ID[filtro]] = str(valor).strip()
        elif conferidos := nomes.get(filtro):
            campos[campo] = conferidos[0] if len(conferidos) == 1 else conferidos
    return campos


def build_cjsg_payload(
    inp: InputCJSGTJRO, offset: int = 0, nomes: Mapping[str, list[str]] | None = None
) -> dict:
    """Monta o corpo JSON da busca.

    Os filtros vazios ficam fora de ``fields``; o ``tipo`` sempre vai, e o schema
    já preencheu o padrão.

    Args:
        inp: Entrada validada, com as datas já em ``AAAA-MM-DD``.
        offset: Posição do primeiro resultado (``from`` do Elasticsearch).
        nomes: Os nomes de cada filtro como o portal os escreve; sem eles, os de ``inp``.
    """
    pesquisa = inp.pesquisa
    # A busca exata é o termo entre aspas. O campo ``termoExato`` que o juscraper mandava zerava qualquer busca
    # (19/12/2026: "dano moral" em março de 2025, 2.029 ementas sem ele, 0 com ele e 1.198 entre aspas).
    # Termo que já traz aspas segue como veio: o usuário escreveu a frase.
    if inp.termo_exato and (termo := pesquisa.strip()) and '"' not in termo:
        pesquisa = f'"{termo}"'

    fields: dict = {"tipo.raw": inp.tipo, "query": pesquisa}
    if inp.numero_processo:
        # O índice guarda o número só com os dígitos: com a máscara, 0 resultados
        # sem erro (17/12/2026).
        fields["nr_processo"] = clean_cnj(inp.numero_processo)
    if nomes is None:
        digitados = inp.model_dump(include=set(CAMPOS_PELO_NOME))
        nomes = {filtro: [str(valor).strip()] for filtro, valor in digitados.items() if str(valor or "").strip()}
    fields |= _campos_de_nome(inp, nomes)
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
        "token": "",  # nosec B105  # campo vazio que o portal exige, não é senha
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


# Onde a resposta traz a contagem (o ``hits.total`` do Elasticsearch 7, ``{"value", "relation"}``), as decisões e
# o id de cada uma.
_RESPOSTA = RespostaJson(("hits", "total", "value"), ("hits", "hits"), "_id")


def cjsg_download_manager(
    inp: InputCJSGTJRO,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as páginas, divididas por data de julgamento quando a busca passa de :data:`MAX_RESULTS`.

    Args:
        inp: Entrada validada, com as páginas e ``auto_chunk``.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.
        catalogos: As listas de opções já lidas pela instância do raspador; com ``None``, são lidas nesta busca.

    Raises:
        ValueError: Filtro fora da lista do formulário ou que casa com mais de uma opção, quando ela é completa,
            antes da busca.
        BotChallengeBlockedError: A "Página Bloqueada" ou o desafio do F5
            (``DesafioF5Error``) no lugar do JSON; sem nova tentativa.
        PaginaInesperadaError: Primeira página (da busca ou da janela) sem
            ``hits.total``, ou página dentro do total sem ``hits.hits``, vazia
            ou repetida.
    """
    request_fn = IntervaloEntrePedidos().em_cada(sleep_time, request_fn)  # a lista de opções também espera

    @functools.cache
    def _conferido() -> NomesConferidos:
        # A lista é lida no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
        return _conferir_filtros(inp, request_fn, catalogos or CatalogosLidos())

    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = inp.model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        payload = build_cjsg_payload(janela, (pagina_1based - 1) * RESULTS_PER_PAGE, _conferido().nomes)
        resp = request_fn("POST", BASE_URL, json=payload, perfil="cjsg", on_response=conferir_bloqueio)
        dados = exigir_json(resp, dict)
        # Só na busca inteira: a janela da divisão por data pode vir vazia com o nome certo.
        if (inicio, fim) == (inp.data_julgamento_inicio, inp.data_julgamento_fim):
            _conferido().avisar_se_vazia(_RESPOSTA.n_resultados(dados))
        return dados

    busca: BuscaComTeto[dict] = BuscaComTeto(
        tribunal="TJRO",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=_get_page,
        **leitores_json(_RESPOSTA),
        parse=cjsg_parse_manager,
        sleep_time=sleep_time,
        nome_dos_itens="decisões",
    )
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_julgamento_inicio,
        inp.data_julgamento_fim,
        OpcoesDaColeta(
            auto_chunk=inp.auto_chunk,
            retomada=retomada,
        ),
    )
