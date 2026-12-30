"""Download das páginas da busca de jurisprudência do STM."""
from __future__ import annotations

import functools
import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from juscraper.common.avisos import avisar
from juscraper.common.contagem_previa import tamanho_da_pagina
from juscraper.common.exceptions import BuscaIncompletaWarning
from juscraper.common.lacunas import LacunaDaBusca
from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.common.sob_demanda import requests
from juscraper.core.html import css_select, parse_html
from juscraper.core.http import RequestFn
from juscraper.utils.catalogo import conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.divisao.coleta import hoje
from juscraper.utils.pagination import (
    AvisoVazio,
    Contagem,
    Paginas,
    Retomada,
    baixar_paginas_pedidas,
    contagem_pelos_resultados,
    extract_count_with_cascade,
)

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import MARCA_DO_WAF, cjsg_parse_manager, levantar_se_bloqueio

if TYPE_CHECKING:
    from .schemas import InputCJSGSTM

BASE_URL = "https://jurisprudencia.stm.jus.br/consulta.php"
# A tela oferece 25, 50 e 100 documentos por página, mas o servidor aceita até
# 200 (25/12/2026: 4,7 s, com 3 MB) e corta em 200, sem avisar, o pedido maior.
RESULTS_PER_PAGE = 200

# Filtro do método público -> parâmetro da coluna "Filtrar por" do portal.
FILTROS_DO_CJSG = {
    "classe": "fq_classe",
    "relator": "fq_ministro_relator",
    "relator_acordao": "fq_ministro_relator_acordao",
    "revisor": "fq_ministro_revisor",
    "assunto": "fq_assunto_pesquisa",
}


def valor_do_filtro(valor: str) -> str:
    """O valor de um ``fq_*`` com as aspas escapadas, como o Solr do portal as lê.

    Com as aspas cruas, como a faceta as mostra (o assunto ``"LAVAGEM" OU
    OCULTAÇÃO DE BENS``), a busca volta vazia, também pelo link da própria
    faceta; escapadas, traz os documentos do assunto (17/12/2026: 0 contra 3
    no ``cjsg`` e 0 contra 10 no ``listar_processos``).
    """
    return valor.replace('"', '\\"')


# Pesquisa avançada do portal, a única que filtra por intervalo de datas. O
# formulário monta a consulta no navegador (``processAdvsearch``, em
# ``js/util.js``) e a manda pronta em ``q``.
# Filtro de data do método público -> campo de data da consulta avançada.
_CAMPOS_DE_DATA = {"data_julgamento": "data_decisao", "data_publicacao": "data_publicacao"}
_PONTUACAO_DO_NUMERO = re.compile(r"[.\-/]")
# Operadores e curingas da busca simples, que a expressão exata não aplica.
_OPERADORES = re.compile(r"\s|[*?]")

# Contador da página de resultados: "<b>1</b> - <b>100</b> de <b>351</b> documentos".
_COUNT_SELECTORS = ("div.row.message",)
# Abertura desse ``div`` no HTML bruto e quanto dele basta para ler o contador.
_COUNT_ANCHOR = '<div class="row message">'
_COUNT_TRECHO = 2000
_COUNT_PATTERNS = (re.compile(r"[\d.]+\s*-\s*[\d.]+\s*de\s*([\d.]+)\s*documentos", re.IGNORECASE),)
# Busca sem resultados: o portal redireciona para ``index.php`` e mostra o
# aviso num ``div.alert-danger``. O marcador só vale dentro desse aviso.
_AVISO_VAZIO = AvisoVazio(("div.alert-danger",), ("Nenhum documento encontrado",))
# Abertura desse ``div`` no HTML bruto; o aviso cabe em ``_COUNT_TRECHO``.
_AVISO_ANCHOR = '<div class="alert alert-danger'
_WAF_MARKER = MARCA_DO_WAF.encode()


def _termo_exato(pesquisa: str) -> tuple[str, bool]:
    """Devolve o termo sem o par de aspas que o envolve e se ele veio entre aspas."""
    termo = pesquisa.strip()
    entre_aspas = len(termo) > 1 and termo[0] == termo[-1] == '"'
    return (termo[1:-1].strip() if entre_aspas else termo), entre_aspas


def _clausula_do_termo(pesquisa: str, buscar_em: str) -> str | None:
    """Cláusula do termo na consulta avançada; ``None`` quando não há termo."""
    termo, _ = _termo_exato(pesquisa)
    if not termo:
        return None
    if buscar_em == "numero":
        digitos = _PONTUACAO_DO_NUMERO.sub("", termo)
        if not digitos.isdigit():
            raise ValueError(
                "STM: com filtro de data, 'pesquisa' em buscar_em='numero' aceita só dígitos e a pontuação do número "
                f"do processo (recebido: {pesquisa!r})."
            )
        return f"(numero_processo:*{digitos}*)"
    if '"' in termo or "\\" in termo:
        raise ValueError(
            "STM: com filtro de data, 'pesquisa' é procurada como expressão exata e não pode ter aspas no meio "
            f"nem barra invertida (recebido: {pesquisa!r})."
        )
    return f'({buscar_em}:"{termo}")'


def avisar_expressao_exata(pesquisa: str, buscar_em: str) -> None:
    """Avisa quando a pesquisa avançada vai ler como expressão exata um termo com operador ou curinga."""
    termo, entre_aspas = _termo_exato(pesquisa)
    if buscar_em != "numero" and not entre_aspas and _OPERADORES.search(termo):
        avisar(
            "STM: com filtro de data, a busca vai pela pesquisa avançada do portal, que procura 'pesquisa' como "
            f"expressão exata ({termo!r}) e não aplica os operadores E, OU e NÃO nem os curingas. "
            "Ponha o termo entre aspas para confirmar a expressão exata e dispensar este aviso."
        )


def avisar_meses_recentes(entrada: InputCJSGSTM) -> None:
    """Avisa quando a busca alcança os últimos 60 dias, em que parte dos acórdãos ainda não entrou na busca."""
    recente = LacunaDaBusca(hoje() - timedelta(days=60), None, date(2026, 12, 28), "")
    if recente.alcancada(entrada):
        avisar(
            "STM: a busca alcança os últimos 60 dias, e o acórdão só entra no portal depois de publicado. Em "
            "28/12/2026, faltavam 2 de 8 processos julgados em outubro e novembro, e novembro tinha 50 documentos, "
            "contra 106 em 2025. Para uma série completa, termine o período antes disso ou repita a coleta depois.",
            BuscaIncompletaWarning,
        )


def montar_consulta_avancada(pesquisa: str, buscar_em: str, datas: Mapping[str, str | None]) -> str | None:
    """Monta a consulta da pesquisa avançada do STM; ``None`` quando não há filtro de data.

    Repete o que o formulário do portal envia: o termo como expressão exata
    no campo escolhido, ``(ementa:"deserção")``, e cada intervalo como
    ``(data_decisao:[2024-01-01T00:00:00.000Z TO 2024-01-31T23:59:59.000Z])``,
    ligados por ``AND``. ``datas`` traz ``data_julgamento_inicio/fim`` e
    ``data_publicacao_inicio/fim`` em ``AAAA-MM-DD``; o lado que falta num
    intervalo vai como ``*``. Sem termo, a consulta fica só com os intervalos.

    Raises:
        ValueError: Quando o termo tem aspas no meio ou barra invertida, ou,
            em ``buscar_em="numero"``, algo além do número do processo.
    """
    intervalos = []
    for filtro, campo_de_data in _CAMPOS_DE_DATA.items():
        inicio, fim = datas.get(f"{filtro}_inicio"), datas.get(f"{filtro}_fim")
        if inicio or fim:
            # O dia vai recortado em UTC, como no formulário do portal
            # (``convertDateToSolr``, em ``js/util.js``, usa ``Date.UTC``), e o
            # recorte bate com a data que o portal mostra. Medido em 29/11/2026:
            # a data sem hora fica guardada à meia-noite UTC (a decisão do
            # processo 7000319-50.2023.7.00.0000, mostrada como julgada em
            # 14/09/2023, está em ``2023-09-14T00:00:00.000Z``, e todas as 40
            # publicações de 01 a 20/03/2024 estão em ``T00:00:00.000Z``). Nos
            # 40 dias medidos de ``data_decisao`` (01 a 20/03/2024 e 04 a
            # 23/09/2023), nenhum documento caiu entre 00:00:00.001 e 02:59:59
            # UTC, o fim da noite em Brasília.
            de = f"{inicio}T00:00:00.000Z" if inicio else "*"
            # O fim em ``.000Z`` não perde documento: medido em 29/11/2026, o
            # índice guarda data e hora em UTC, mas em segundos inteiros (as
            # buscas por milissegundo acharam, nos dois campos, só instantes
            # ``.000``, como ``2024-03-14T18:02:13.000Z``), e nenhum documento
            # de 2018 a 2026 cai no último segundo UTC de algum dia.
            ate = f"{fim}T23:59:59.000Z" if fim else "*"
            intervalos.append(f"({campo_de_data}:[{de} TO {ate}])")
    if not intervalos:
        return None
    termo = _clausula_do_termo(pesquisa, buscar_em)
    return " AND ".join([termo, *intervalos] if termo else intervalos)


def build_cjsg_params(
    pesquisa: str,
    pagina: int = 1,
    buscar_em: str = "ementa",
    *,
    datas: Mapping[str, str | None] | None = None,
    **filtros: str | None,
) -> dict[str, str]:
    """Monta a query string da busca de jurisprudência do STM.

    Repete o que o formulário do portal envia. Na busca simples, o termo vai
    em ``q``, ``q_or`` e ``search_input``, e o portal traduz os operadores
    (``E``, ``OU``, ``NÃO``) do lado dele. Com filtro de data em ``datas``, a
    busca é a avançada: ``q`` leva a consulta de
    :func:`montar_consulta_avancada`. ``filtros`` aceita ``classe``,
    ``relator``, ``relator_acordao``, ``revisor`` e ``assunto``; ``None`` ou
    vazio não entra na query.
    """
    params = {"search_filter_option": "jurisprudencia"}
    consulta = montar_consulta_avancada(pesquisa, buscar_em, datas or {})
    if consulta is None:
        params |= {"search_filter": buscar_em, "search_input": pesquisa, "q": pesquisa, "q_or": pesquisa}
    else:
        params |= {"search_filter": "busca_avancada", "q": consulta, "q_or": ""}
    params |= {"start": str((pagina - 1) * RESULTS_PER_PAGE), "rows": str(tamanho_da_pagina(RESULTS_PER_PAGE))}
    for nome, valor in filtros.items():
        if valor:
            params[FILTROS_DO_CJSG[nome]] = valor_do_filtro(valor)
    return params


def conferir_bloqueio(resp: requests.Response) -> None:
    """Levanta :class:`BotChallengeBlockedError` se a resposta for a página do WAF.

    Vai em ``on_response=``, para valer antes da política de novas tentativas.
    A página e o erro estão em :func:`~juscraper.courts.stm.parse.levantar_se_bloqueio`.
    """
    if _WAF_MARKER in resp.content:
        levantar_se_bloqueio(resp.text, resp.url)


def build_modal_params(aba: str, uuid: str, doc_type: str) -> dict[str, str]:
    """A query string de um modal do portal, como a manda o botão (``carregarModal``): a aba, o id e o modal."""
    return {"search_filter_option": aba, "uuid": uuid, "doc_type": doc_type}


def baixar_pagina(request_fn: RequestFn, params: dict[str, str], perfil: str, url: str = BASE_URL) -> str:
    """O HTML de uma página do portal: todo pedido à Consulta Judicial Unificada passa por aqui.

    As abas e os modais dividem o WAF (:func:`conferir_bloqueio`, antes da
    política de novas tentativas) e o UTF-8, que o modal pode não declarar
    (sem ``charset``, o ``requests`` leria latin-1); as abas, também o
    endereço. O PDF do inteiro teor, que não é HTML, é a exceção.
    """
    resp = request_fn("GET", url, params=params, perfil=perfil, on_response=conferir_bloqueio)
    resp.encoding = "utf-8"
    return resp.text


def params_do_catalogo(params: Mapping[str, str]) -> dict[str, str]:
    """``params`` de uma aba sem filtro, com um documento só: a página traz o menu "Filtrar por" do portal inteiro."""
    return {**params, "rows": "1"}


def _ler_catalogo(request_fn: RequestFn, aba: Aba) -> dict[str, Opcoes[str]]:
    """As opções do menu "Filtrar por" da ``aba``, que vem em toda página de resultados.

    Medido em 26/12/2026: o menu não tem teto. Na jurisprudência, as 53 classes somam os 26.677 documentos, e nos
    processos, as 103 classes, os 42 órgãos e as 72 situações somam os 159.705 processos.
    """
    doc = parse_html(baixar_pagina(request_fn, params_do_catalogo(aba.params), aba.perfil))
    links = [link.attrib["href"] for link in css_select(doc, "ul.dropdown-menu a[href]")]
    # O filtro é o último parâmetro do link, com o valor sem codificação (também o "&").
    listas = {
        filtro: opcoes_do_portal(
            [link.split(f"&{campo}=", 1)[1] for link in links if f"&{campo}=" in link],
            rotulo="STM",
            filtro=filtro,
            onde='no menu "Filtrar por" do portal',
        )
        for filtro, campo in aba.campos.items()
    }
    return {filtro: replace(opcoes, ignora_espaco=True) for filtro, opcoes in listas.items()}


@dataclass(frozen=True)
class Aba:
    """Uma aba do portal, para ler o menu "Filtrar por" dela.

    Attributes:
        perfil: O perfil HTTP da aba.
        params: A busca sem termo nem filtro, que traz o menu inteiro.
        campos: O filtro pelo nome e o parâmetro dele no portal.
    """

    perfil: str
    params: Mapping[str, str]
    campos: Mapping[str, str]


def conferir_filtros(
    filtros: Mapping[str, str | None], aba: Aba, request_fn: RequestFn, catalogos: CatalogosLidos | None
) -> dict[str, str | None]:
    """Os filtros da ``aba``, com o valor como o menu "Filtrar por" dela o escreve.

    O menu custa um pedido, só quando algum filtro vem, e uma vez por aba em cada raspador. O portal aceita um valor
    só, e guarda o nome de alguns relatores do acórdão também com espaço nas pontas (26/12/2026: 1 ou 2 documentos
    em cada um, contra 14 a 117 no nome sem ele): vai o nome sem o espaço, com um aviso do que ficou de fora.

    Args:
        filtros: O valor de cada filtro de ``aba.campos``; ``None`` ou em branco volta como ``None``.
        aba: A aba da busca.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        catalogos: As listas já lidas pela instância do raspador; com ``None``, são lidas nesta busca.

    Raises:
        ValueError: Valor que não está no menu, com os mais parecidos, ou que casa com mais de uma opção.
    """
    lidas = catalogos or CatalogosLidos()

    def _ler(filtro: str) -> Opcoes[str]:
        return ler_lista(lidas, aba.perfil, filtro, lambda: _ler_catalogo(request_fn, aba))

    nomes = conferir_nomes({filtro: filtros.get(filtro) for filtro in aba.campos}, _ler, varios=False).nomes
    for filtro, [nome] in nomes.items():
        # Quem escreveu o nome com o espaço já sabe do outro.
        if nome == " ".join(nome.split()) and (outros := _ler(filtro).com_outro_espaco(nome)):
            avisar(
                f"STM: o portal guarda {filtro} {nome!r} também como {outros}, com outro espaço, e aceita um nome por "
                "busca: os documentos desses nomes ficaram de fora. Para trazê-los, repita a busca com cada um."
            )
    return {filtro: nomes[filtro][0] if filtro in nomes else None for filtro in aba.campos}


def _no_trecho(html: str, ancora: str, **cascata: Any) -> int | None:
    """A contagem de :func:`extract_count_with_cascade` só no trecho que começa em ``ancora``; ``None`` sem ela."""
    inicio = html.find(ancora)
    if inicio < 0:
        return None
    # O trecho termina no fim de uma tag: cortado dentro de um atributo, a
    # libxml2 2.11 e 2.12 registram um erro fatal falso, e a leitura o recusa.
    fim = html.rfind(">", inicio, inicio + _COUNT_TRECHO) + 1
    return extract_count_with_cascade(html[inicio:fim], **cascata)


def total_de_documentos(html: str) -> int | None:
    """Lê o total de documentos de uma página do STM: o contador, ou 0 no aviso de busca vazia.

    ``None`` quando a página não traz nem um nem outro. A página de
    resultados passa de 1 MB, e por isso o contador e o aviso são lidos
    primeiro só no trecho que os contém; a página inteira é parseada quando
    nenhum dos dois aparece ali.
    """
    no_trecho = _no_trecho(html, _COUNT_ANCHOR, css_selectors=_COUNT_SELECTORS, regex_patterns=_COUNT_PATTERNS)
    if no_trecho is None:
        no_trecho = _no_trecho(html, _AVISO_ANCHOR, aviso_vazio=_AVISO_VAZIO)
    if no_trecho is not None:
        return no_trecho
    return extract_count_with_cascade(
        html, css_selectors=_COUNT_SELECTORS, regex_patterns=_COUNT_PATTERNS, aviso_vazio=_AVISO_VAZIO
    )


# Cada documento é um ``div.panel`` com ``data-id="numero_processo"`` (a regra
# de ``cjsg_parse``) e o id do documento em ``data-id="id"``.
_DOCUMENTO = 'data-id="numero_processo"'
_DOCUMENTO_ID = re.compile(r'<span data-id="id"[^>]*>\s*([^<\s]+)\s*<')


def cjsg_documentos(html: str) -> tuple[int, list[str]] | None:
    """Documentos de uma página do STM e os ids deles, na ordem; ``None`` sem o contador nem o aviso de busca vazia.

    O contador e o aviso saem do trecho de :func:`total_de_documentos`, e os
    documentos são contados no HTML bruto: a página, que passa de 1 MB, não
    é parseada. Ver o contador só pela abertura do ``div``, ou o aviso em
    qualquer lugar da página, aceitaria a página sem contador cuja ementa
    cita "Nenhum documento encontrado".
    """
    if total_de_documentos(html) is None:
        return None
    return html.count(_DOCUMENTO), _DOCUMENTO_ID.findall(html)


def cjsg_contagem(html: str) -> Contagem:
    """Lê os totais de documentos e de páginas de uma página de resultados do STM.

    Raises:
        ValueError: Quando a página não traz o contador nem o aviso de busca
            vazia; ver :func:`~juscraper.utils.pagination.resolve_total_pages`.
    """
    return contagem_pelos_resultados(total_de_documentos(html), resultados_por_pagina=RESULTS_PER_PAGE, tribunal="STM")


def cjsg_download_manager(
    pesquisa: str,
    paginas: Paginas | None = None,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    **busca: Any,
) -> list[str]:
    """Baixa as páginas de resultados da busca de jurisprudência do STM.

    ``busca`` leva os demais argumentos de :func:`build_cjsg_params`:
    ``buscar_em``, ``datas`` e os filtros da coluna "Filtrar por", conferidos
    antes da busca no menu do portal (:func:`conferir_filtros`), e, em
    ``catalogos``, os menus já lidos pela instância do raspador.

    Raises:
        BotChallengeBlockedError: Quando o WAF recusa a requisição.
        ValueError: Quando há filtro de data e o termo não cabe na consulta
            avançada (ver :func:`montar_consulta_avancada`), ou filtro que não
            está no menu do portal.
        PaginaInesperadaError: Quando a primeira página pedida não traz o
            contador de documentos nem o aviso de busca vazia, ou quando uma
            página dentro do total vem sem documento ou com os documentos de
            outra. Herda de ``ValueError``.

    Returns:
        O HTML de cada página, na ordem pedida; vazio com ``retomada``, cujas
            tabelas ficam na pasta.
    """
    # O menu é lido no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    catalogos: CatalogosLidos | None = busca.pop("catalogos", None)
    aba = Aba("cjsg", build_cjsg_params("*"), FILTROS_DO_CJSG)
    conferido = functools.cache(lambda: busca | conferir_filtros(busca, aba, request_fn, catalogos))
    return baixar_paginas_pedidas(
        paginas,
        lambda pagina: baixar_pagina(request_fn, build_cjsg_params(pesquisa, pagina, **conferido()), "cjsg"),
        cjsg_contagem,
        OpcoesDoLaco(
            tribunal="STM",
            ler_parcial=cjsg_parse_manager,
            sleep_time=sleep_time,
            itens_da_pagina=cjsg_documentos,
            itens="documentos",
            retomada=retomada,
        ),
    )
