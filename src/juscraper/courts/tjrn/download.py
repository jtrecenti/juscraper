"""Baixa a pesquisa de jurisprudência do TJRN, na API JSON sobre Elasticsearch."""

import functools
from collections.abc import Mapping
from dataclasses import replace

from juscraper.common.opcoes import CatalogosLidos, Opcoes
from juscraper.core.corpo_json import exigir_json
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.catalogo import NomesConferidos, conferir_nomes, ler_lista, opcoes_do_portal
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas

from ...utils.pagination.laco import OpcoesDoLaco
from .parse import cjsg_parse_manager
from .schemas import InputCJSGTJRN

API_URL = "https://jurisprudencia.tjrn.jus.br/api"
BASE_URL = f"{API_URL}/pesquisar"
#: A lista de opções de cada filtro, a que o formulário lê ao abrir. Medido em 26/12/2026: todos os nomes das
#: decisões do PJe nos samples estão nelas, e a maior parte dos do SAJ, não ("1ª Câmara Cível", "Agravo Interno em
#: Apelação Cível"): elas não recusam nome. A de ``magistrado`` contém a de ``relator``, que só tem 82 nomes.
CATALOGOS_URL = {
    "classe": f"{API_URL}/classes_judiciais",
    "orgao_julgador": f"{API_URL}/orgaos_julgadores",
    "relator": f"{API_URL}/magistrado",
    "colegiado": f"{API_URL}/colegiado",
}
RESULTS_PER_PAGE = 10


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("hits", "total"), ("hits", "hits"), "_id")


def _ler_catalogo(request_fn: RequestFn, filtro: str) -> Opcoes[str]:
    """A lista de opções de ``filtro`` (:data:`CATALOGOS_URL`), que não tem todos os nomes do SAJ."""
    dados = exigir_json(request_fn("GET", CATALOGOS_URL[filtro], perfil="cjsg"), dict)
    return opcoes_do_portal(
        [str(item["_source"].get("nome") or "") for item in _RESPOSTA.lista(dados) or []],
        rotulo="TJRN cjsg",
        filtro=filtro,
        onde=f"na lista do formulário ({CATALOGOS_URL[filtro]})",
        completa=False,
    )


#: As palavras que o SAJ deixa em minúsculas no nome da classe.
_LIGACOES = frozenset({"a", "ao", "com", "contra", "da", "das", "de", "do", "dos", "e", "em", "na", "no", "ou", "para"})


def _com_a_classe_do_saj(nomes: Mapping[str, list[str]]) -> Mapping[str, list[str]]:
    """Junta à ``classe`` digitada de outro jeito que o da lista a grafia do SAJ, que a lista não traz.

    A lista tem ``APELAÇÃO CÍVEL``, do PJe, e o SAJ grava ``Apelação Cível``: sem ela, ``"apelação cível"`` deixava
    de fora mais da metade das decisões, sem aviso. O nome que não existe não muda o resultado.
    """
    classes = nomes.get("classe", [])
    do_saj = [
        " ".join(p if p in _LIGACOES else p.capitalize() for p in nome.lower().split()) for nome in classes[1:]
    ]
    return {**nomes, "classe": list(dict.fromkeys([*classes, *do_saj]))} if do_saj else nomes


def _lista_de_nomes(nomes: list[str] | None) -> list[str] | str:
    # O formulário manda a seleção de classe, órgão, relator e colegiado como
    # lista de nomes (``converterListas`` do ``index.js`` devolve o ``label`` de
    # cada opção). O texto solto, nome ou ``_id``, o servidor ignora e devolve a
    # busca sem o filtro; a lista com o ``_id`` dá 0 (17/12/2026).
    return nomes or ""


def build_cjsg_payload(inp: InputCJSGTJRN, page: int = 1, nomes: Mapping[str, list[str]] | None = None) -> dict:
    """Monta o corpo JSON da busca.

    ``classe``, ``orgao_julgador``, ``relator`` e ``colegiado`` vão aos campos
    ``id_*`` do corpo, que levam o nome, e não o id. ``pesquisa`` vai no campo
    de ``buscar_em``, e o outro vai vazio; o filtro ausente vai como ``""``.

    Args:
        inp: Busca validada, com as datas já em ``DD-MM-AAAA``.
        page: Página pedida (1-based).
        nomes: Os nomes de cada filtro como o portal os escreve (:func:`~juscraper.utils.catalogo.conferir_nomes`);
            sem eles, os de ``inp``.
    """
    pesquisa = inp.pesquisa
    if nomes is None:
        nomes = {filtro: [valor] for filtro in CATALOGOS_URL if (valor := getattr(inp, filtro))}

    return {
        "jurisprudencia": {
            "ementa": pesquisa if inp.buscar_em == "ementa" else "",
            "inteiro_teor": pesquisa if inp.buscar_em == "inteiro_teor" else "",
            "nr_processo": inp.numero_processo or "",
            "id_classe_judicial": _lista_de_nomes(nomes.get("classe")),
            "id_orgao_julgador": _lista_de_nomes(nomes.get("orgao_julgador")),
            "id_relator": _lista_de_nomes(nomes.get("relator")),
            "id_colegiado": _lista_de_nomes(nomes.get("colegiado")),
            "id_juiz": "",
            "id_vara": "",
            "dt_inicio": inp.data_julgamento_inicio or "",
            "dt_fim": inp.data_julgamento_fim or "",
            "origem": "",
            "sistema": inp.sistema or "",
            "decisoes": inp.decisoes or "",
            "jurisdicoes": inp.jurisdicoes or "",
            "grau": inp.grau or "",
        },
        "page": page,
        "usuario": {"matricula": "", "token": ""},  # nosec B105  # campo vazio que o portal exige, não é senha
    }


def cjsg_download_manager(
    inp: InputCJSGTJRN,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as páginas pedidas, uma resposta JSON por página.

    Args:
        inp: Busca validada, com as páginas pedidas.
        request_fn: Função HTTP com retentativa e ``raise_for_status``.
        sleep_time: Pausa, em segundos, entre páginas.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
        catalogos: As listas do formulário já lidas pela instância do raspador; com ``None``, são lidas nesta busca.

    Raises:
        PaginaInesperadaError: Primeira página sem ``hits.total``, ou página
            dentro do total sem ``hits.hits``, vazia ou repetida.
    """
    request_fn = IntervaloEntrePedidos().em_cada(sleep_time, request_fn)  # a lista de opções também espera

    @functools.cache
    def _conferido() -> NomesConferidos:
        # Lida no primeiro pedido da busca, e não antes: a retomada completa não pede nada.
        lidas = catalogos or CatalogosLidos()
        conferidos = conferir_nomes(
            {filtro: getattr(inp, filtro) for filtro in CATALOGOS_URL},
            lambda filtro: ler_lista(lidas, filtro, filtro, lambda: {filtro: _ler_catalogo(request_fn, filtro)}),
            varios=True,
        )
        return replace(conferidos, nomes=_com_a_classe_do_saj(conferidos.nomes))

    def _get_page(pagina_1based: int) -> dict:
        payload = build_cjsg_payload(inp, pagina_1based, _conferido().nomes)
        resp = request_fn("POST", BASE_URL, json=payload, perfil="cjsg")
        return exigir_json(resp, dict)

    def _contagem(first: dict) -> Contagem:
        lida = _RESPOSTA.contagem(first, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJRN")
        _conferido().avisar_se_vazia(lida.n_resultados)
        return lida

    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _get_page,
        _contagem,
        OpcoesDoLaco(
            tribunal="TJRN",
            ler_parcial=cjsg_parse_manager,
            sleep_time=sleep_time,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="decisões",
            retomada=retomada,
        ),
    )
