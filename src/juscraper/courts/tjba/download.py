"""Baixa a pesquisa de jurisprudência do TJBA na API GraphQL.

**Definição de pronto do** ``cjsg`` **do TJBA.** A área está fechada enquanto estes itens valerem; sessão nova nela, só
para defeito ou para mudar esta lista. Entre parênteses, o que confere cada um.

* A coleta completa traz toda decisão que o portal entrega, uma vez cada, e só repassa as páginas ou avisa quando o
  total não se explica pelas distintas e pelas cópias da mesma página (``tests/utils/test_repasse_de_paginas.py`` e
  ``tests/tjba/test_cjsg_contract.py``).
* Com ``paginas=``, a tabela fica como o portal a entrega, e o aviso separa a cópia da mesma página da repetição entre
  páginas (``tests/tjba/test_cjsg_contract.py``).
* Combinação de filtros que o portal ignora é recusada antes do pedido: os dois tipos e as duas instâncias desligados, o
  relator pelo id, e o relator, o órgão ou a classe fora da lista (``tests/tjba/test_cjsg_filters_contract.py``).
* A tabela diz só o que a API sustenta: ``inteiro_teor`` vazio onde o texto vem pela metade, ``tipo_decisao`` com o
  rótulo do portal e aviso quando ele tira os acórdãos do SAJ (``tests/tjba/test_inteiro_teor_parse.py``).
* Duas decisões que só diferem no texto são duas, com ou sem ``hash`` (``tests/tjba/test_cjsg_contract.py``), e a pasta
  de ``retomada`` começada com outra chave é recusada (``tests/tjba/test_cjsg_filters_contract.py``).

**Limites conhecidos**, medidos em 25/12/2026, que não pedem sessão:

* No dia com mais decisões que ``tamanho_pagina`` (250), as cópias que caem em páginas diferentes não se distinguem da
  troca de ordem: a coleta completa faz duas passadas a mais, e o aviso diz as duas causas. Quem precisa da diferença
  usa página maior, num período curto (2.000 responde num dia só). O padrão para em 250 pelo peso: em "dano moral", 250
  decisões são 11 MB, e 1.000 são 44 MB, em mais de 60 s.
* A pasta de ``retomada`` com ``paginas=`` não guarda na tabela a página de cada linha: o aviso não separa as cópias.
* Os totais do portal contam as cópias, e o raspador não os corrige.
* O dia que sozinho passa de 10.000 decisões vem cortado, com aviso, e sem repasse.
"""

import functools
from datetime import date

from juscraper.common.avisos import avisar
from juscraper.common.identidade import impressao_dos_itens
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.divisao import BuscaComTeto, OpcoesDaColeta, baixar_com_teto, leitores_json
from juscraper.utils.pagination import RespostaJson, Retomada, paginas_declaradas_json

from .exceptions import AcordaosDoSajForaWarning, DecisoesNaoServidasWarning
from .parse import cjsg_parse
from .schemas import InputCJSGTJBA

GRAPHQL_URL = "https://jurisprudenciaws.tjba.jus.br/graphql"
# O portal entrega só os 10.000 primeiros resultados de uma busca. Medido em
# 16/11/2026: quando ``(pageNumber + 1) * itemsPerPage`` passa de 10.000, a
# resposta é HTTP 200 com ``data: null`` e ``errors`` (com 10 por página, o
# ``pageNumber`` 999 responde e o 1000 falha; com 20, o 499 e o 500), embora
# ``pageCount`` informe o total inteiro (109.200 páginas em "dano moral").
MAX_RESULTS = 10_000
# Início que o portal já recebe quando a busca não informa
# ``data_publicacao_inicio``, e início das janelas da busca dividida por data.
# Medido em 16/11/2026: em "dano moral", os 1.091.994 resultados têm data de
# publicação entre essa data e o dia da medição.
PISO_DATA_PUBLICACAO = date(1980, 2, 1)

# No máximo, as passadas extras pelas páginas de uma janela cujo total as decisões vistas não explicam; duas seguidas
# sem decisão nova as encerram. Medido em 16/12/2026, o portal não tem ordem estável (``ordenadoPor`` só aceita
# ``dataPublicacao`` e ``relevancia``): em 14/03/2024 (1.020 resultados, 10 por página), uma passada trouxe 996
# distintas, duas passadas 1.016, e mais duas, nada a mais. Nada faltava: numa página só, em 25/12/2026, os 1.020 eram
# 1.017 decisões e 3 cópias, ou 1.016 pela chave de então, que juntava duas decisões sem ``hash``.
REPASSADAS = 4

# O período de publicação das decisões do SAJ, em ``AAAA-MM-DD``. Medido em 25/12/2026: até 30/06/2012, o portal não
# tem nenhuma decisão rotulada de monocrática, e, das de julho de 2022 a dezembro de 2024, nenhuma é do SAJ.
PERIODO_DO_SAJ = ("2012-07-01", "2022-06-30")

FILTER_QUERY = """
query filter(
  $decisaoFilter: DecisaoFilter!,
  $pageNumber: Int!,
  $itemsPerPage: Int!
) {
  filter(
    decisaoFilter: $decisaoFilter,
    pageNumber: $pageNumber,
    itemsPerPage: $itemsPerPage
  ) {
    decisoes {
      dataPublicacao
      relator { id nome }
      orgaoJulgador { id nome }
      classe { id descricao }
      conteudo
      tipoDecisao
      ementa
      hash
      numeroProcesso
      source
    }
    relatores { key value }
    orgaos { key value }
    classes { key value }
    pageCount
    itemCount
  }
}
""".strip()


#: A lista dos relatores, que a busca compara pelo nome exato. Em 20/12/2026, trazia 216 nomes, todos em
#: maiúsculas e sem acento, e cobria os relatores das 3.888.202 decisões da faceta (``relatores`` da busca sem
#: termo, acórdãos e monocráticas): as 265 ids da faceta estão em ``findAllRelatoresGroupByInstancia.todos``, que
#: dá uma id por instância e os mesmos 216 nomes.
RELATORES_QUERY = "query relatores { findAllRelatores { nome } }"

#: As listas dos filtros que vão pelo id: o filtro, a consulta, o campo do nome e o nome da lista no GraphQL. Em
#: 26/12/2026, traziam 38 órgãos e 263 classes, e cobriam os 36 órgãos e as 110 classes das 3.152.524 decisões da
#: faceta da busca sem termo.
ORGAOS_QUERY = "query orgaos { findAllOrgaosJulgadores { id nome } }"
CLASSES_QUERY = "query classes { findAllClasses { id descricao } }"
_LISTAS_DE_IDS = (
    ("orgaos", ORGAOS_QUERY, "nome", "findAllOrgaosJulgadores"),
    ("classe", CLASSES_QUERY, "descricao", "findAllClasses"),
)


def _post_graphql(request_fn: RequestFn, payload: dict) -> dict:
    """O ``POST`` de ``payload`` ao GraphQL, com o JSON da resposta.

    Raises:
        ValueError: Quando a API responde com ``errors``.
    """
    data: dict = exigir_json(request_fn("POST", GRAPHQL_URL, json=payload, perfil="cjsg"), dict)
    if "errors" in data:
        raise ValueError(f"GraphQL errors: {data['errors']}")
    return data


def _ler_lista(request_fn: RequestFn, filtro: str, consulta: str, campo: str, nome: str) -> list[dict]:
    """Os itens de uma lista de opções do portal que trazem o texto ``campo``, o nome de cada uma.

    Raises:
        ValueError: A API responde com ``errors``.
        PaginaInesperadaError: Uma resposta que não traz a lista dos nomes.
    """
    resposta = _post_graphql(request_fn, {"query": consulta})
    itens = (resposta.get("data") or {}).get(nome)
    itens = itens if isinstance(itens, list) else []
    lista = [item for item in itens if isinstance(item, dict) and isinstance(item.get(campo), str)]
    # O item sem nome não tem o que casar e fica de fora; a lista sem nome nenhum é outra resposta.
    if not lista:
        raise PaginaInesperadaError(
            f"TJBA cjsg: a lista de {filtro} do portal ({GRAPHQL_URL}, {nome}) não veio: {str(resposta)[:300]}",
            tribunal="TJBA",
            etapa=f"lista de {filtro}",
        )
    return lista


def _ler_relatores(request_fn: RequestFn) -> Opcoes[str]:
    """A lista de relatores do portal, com o nome como a lista o escreve em cada opção (ver :func:`_ler_lista`)."""
    lista = _ler_lista(request_fn, "relatores", RELATORES_QUERY, "nome", "findAllRelatores")
    return Opcoes(
        [Opcao(nome, nome) for nome in dict.fromkeys(relator["nome"] for relator in lista)],
        rotulo="TJBA cjsg",
        filtro="relatores",
        onde="na lista de relatores do portal",
        dica="O portal compara o nome exato e devolve 0 resultados, sem erro, para nome fora dela.",
    )


def _ler_ids(request_fn: RequestFn, filtro: str, consulta: str, campo: str, nome: str) -> Opcoes[int]:
    """A lista de ``filtro`` do portal, com o id de cada opção, que também vale como entrada."""
    lista = _ler_lista(request_fn, filtro, consulta, campo, nome)
    return Opcoes(
        [Opcao(item[campo], int(item["id"]), apelidos=(str(item["id"]),)) for item in lista],
        rotulo="TJBA cjsg",
        filtro=filtro,
        onde=f"na lista de {filtro} do portal",
        dica="O portal devolve 0 resultados, sem erro, para id fora dela.",
        com_valor=True,
    )


def conferir_opcoes(inp: InputCJSGTJBA, request_fn: RequestFn, catalogos: CatalogosLidos) -> InputCJSGTJBA:
    """Leva ``relatores``, ``orgaos`` e ``classe`` ao valor das listas do portal, antes da busca.

    O GraphQL compara o nome exato do relator: em 20/12/2026, o nome em
    minúsculas, com acento, com espaço no fim ou cortado devolvia 0 resultados,
    sem erro. O órgão e a classe vão pelo id: em 26/12/2026, o id inexistente
    devolvia 0, sem erro, e o nome, "Internal Server Error(s)". O nome casa com
    a lista pela regra de :class:`~juscraper.common.opcoes.Opcoes` (sem
    diferença de acento, de caixa e de espaços). Cada lista custa um pedido, só
    quando o filtro vem, e só na primeira busca que a usa: ela fica em
    ``catalogos``, da instância do raspador.

    Returns:
        ``inp`` com ``relatores`` trocado pelos nomes da lista, e ``orgaos`` e
            ``classe``, pelos ids.

    Raises:
        ValueError: Um nome ou id fora da lista, com os mais parecidos, ou a
            API responde com ``errors``.
        PaginaInesperadaError: Uma resposta que não traz a lista.
    """
    da_lista: dict[str, list] = {}
    if inp.relatores:
        da_lista["relatores"] = catalogos.ler("relatores", lambda: _ler_relatores(request_fn)).valores(inp.relatores)
    for filtro, consulta, campo, nome in _LISTAS_DE_IDS:
        if pedidos := getattr(inp, filtro):
            opcoes = catalogos.ler(filtro, functools.partial(_ler_ids, request_fn, filtro, consulta, campo, nome))
            da_lista[filtro] = opcoes.valores([str(pedido) for pedido in pedidos])
    return inp.model_copy(update=da_lista)


def _build_filter(inp: InputCJSGTJBA, inicio: str | None, fim: str | None) -> dict:
    """O ``DecisaoFilter`` da consulta, com os filtros de ``inp`` e a janela de publicação em ``AAAA-MM-DD``.

    Sem ``inicio``, a janela começa em :data:`PISO_DATA_PUBLICACAO`; sem ``fim``,
    não vai ``dataFinal``.
    """
    filtro = {
        "assunto": inp.pesquisa or "",
        "orgaos": inp.orgaos or [],
        "relatores": inp.relatores or [],
        "classes": inp.classe or [],
        "dataInicial": _to_iso(inicio or PISO_DATA_PUBLICACAO.isoformat()),
        "segundoGrau": inp.segundo_grau,
        "turmasRecursais": inp.turmas_recursais,
        "tipoAcordaos": inp.tipo_acordaos,
        "tipoDecisoesMonocraticas": inp.tipo_decisoes_monocraticas,
        "ordenadoPor": inp.ordenado_por,
    }
    if fim:
        filtro["dataFinal"] = _to_iso(fim)
    if inp.numero_recurso:
        filtro["numeroRecurso"] = inp.numero_recurso
    return filtro


def _avisar_do_saj(inp: InputCJSGTJBA) -> None:
    """Avisa que a busca sem as monocráticas perde os acórdãos do SAJ, se o período e a instância os alcançam."""
    if inp.tipo_decisoes_monocraticas or not inp.segundo_grau:
        return
    primeira, ultima = PERIODO_DO_SAJ
    if (inp.data_publicacao_inicio or primeira) > ultima or (inp.data_publicacao_fim or ultima) < primeira:
        return
    avisar(
        "TJBA: tipo_decisoes_monocraticas=False deixa de fora os acórdãos das Câmaras que vieram do SAJ, o sistema "
        "anterior, publicados de 2012 a junho de 2022: o portal os rotula de decisão monocrática. Para tê-los, busque "
        f'também com tipo_acordaos=False e data_publicacao_fim="{ultima}" e fique com as linhas que têm hash: as '
        "monocráticas do PJe, o sistema atual, vêm sem ele. A medição está em https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html.",
        AcordaosDoSajForaWarning,
    )


def _to_iso(date_str: str | None) -> str | None:
    """O instante ISO 8601 da data ``AAAA-MM-DD`` (o ``BACKEND_DATE_FORMAT`` do schema), com o fuso."""
    if not date_str:
        return None
    # ``T03:00:00.000Z`` é a meia-noite de Brasília, como o portal envia, e
    # o fim nesse instante não perde o dia final: a API guarda só a data.
    # Medido em 29/11/2026: ``dataPublicacao`` vem sempre em ``T03:00:00Z``, e
    # de 14/03/2024 a 14/03/2024 deu 1.020 decisões, de 15/03 a 15/03, 753, e
    # de 14/03 a 15/03, 1.773 (a soma, sem perder nem repetir dia).
    return f"{date_str}T03:00:00.000Z"


def _chave_da_decisao(decisao: dict) -> tuple:
    """Identifica a linha de uma decisão, para retirar a que o portal devolver em duas páginas ou janelas de data.

    O ``hash`` sozinho não serve. Medido em 16/11/2026, em "dano moral" de
    01/01 a 20/02/2024: 444 das 11.361 linhas repetem o ``hash`` de outra, com
    outro órgão julgador, outra data de publicação ou outro processo, e 3 vêm
    sem ``hash``. Nem com o processo, o dia e o órgão: em 15/03/2016, duas
    decisões do SAJ têm os quatro iguais e textos diferentes. Por isso a chave
    leva a impressão da ementa e do conteúdo, e não o texto, que a pasta de
    ``retomada`` guardaria duas vezes. As cópias que o portal guarda têm o texto igual.

    A decisão sem ``hash`` leva também o relator, a classe e o tipo.
    """
    chave = (
        decisao.get("hash"),
        decisao.get("numeroProcesso"),
        decisao.get("dataPublicacao"),
        (decisao.get("orgaoJulgador") or {}).get("id"),
        impressao_dos_itens([decisao.get("ementa"), decisao.get("conteudo")]),
    )
    if chave[0]:
        return chave
    return (
        *chave,
        (decisao.get("relator") or {}).get("id"),
        (decisao.get("classe") or {}).get("id"),
        decisao.get("tipoDecisao"),
    )


# Entra na identidade da pasta de ``retomada``: a que guarda as chaves de antes, sem o texto, é recusada, porque nenhuma
# chave gravada casaria com as de hoje e as decisões repetidas ficariam. Mude o valor se a chave mudar.
IDENTIDADE_DA_CHAVE = {"chave_da_decisao": "com o texto"}

# As colunas da tabela com os campos de ``_chave_da_decisao``, que conferem a decisão repetida na tabela.
COLUNAS_DA_DECISAO = ["hash", "processo", "data_publicacao", "orgao_julgador_id", "ementa", "inteiro_teor"]

# Onde a resposta traz a contagem, as decisões e a chave de cada uma.
_RESPOSTA = RespostaJson(("data", "filter", "itemCount"), ("data", "filter", "decisoes"), _chave_da_decisao)


def copias_na_mesma_pagina(paginas: list[dict]) -> int:
    """Quantas decisões com ``hash`` repetem outra da mesma página: as cópias que o portal guarda."""
    n_copias = 0
    for pagina in paginas:
        chaves = [_chave_da_decisao(d) for d in _RESPOSTA.lista(pagina) or [] if d.get("hash") is not None]
        n_copias += len(chaves) - len(set(chaves))
    return n_copias


def cjsg_download(
    inp: InputCJSGTJBA,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as páginas da pesquisa, divididas por data de publicação quando a busca passa do teto.

    Args:
        inp: Filtros validados da busca.
        request_fn: HTTP callable que aplica retry + ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.
        catalogos: As listas do portal já lidas pela instância do raspador;
            com ``None``, são lidas nesta busca.

    Returns:
        As respostas GraphQL, uma por página.

    Raises:
        ValueError: ``relatores``, ``orgaos`` ou ``classe`` fora da lista do
            portal, antes da busca (:func:`conferir_opcoes`).
        PaginaInesperadaError: Quando a lista do portal não vem, quando a
            primeira página pedida não traz o ``itemCount``, ou quando uma
            página dentro do total vem sem a lista de decisões, sem decisão ou
            com as decisões de outra.
    """
    _avisar_do_saj(inp)

    # A lista é lida antes do primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    conferido = functools.cache(lambda: conferir_opcoes(inp, request_fn, catalogos or CatalogosLidos()))

    def _fetch_page(page_number: int, inicio: str | None, fim: str | None) -> dict:
        payload = {
            "operationName": "filter",
            "variables": {
                "decisaoFilter": _build_filter(conferido(), inicio, fim),
                "pageNumber": page_number,
                "itemsPerPage": inp.tamanho_pagina,
            },
            "query": FILTER_QUERY,
        }
        return _post_graphql(request_fn, payload)

    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(_RESPOSTA),
        tribunal="TJBA",
        rotulo="data_publicacao",
        teto=MAX_RESULTS,
        por_pagina=inp.tamanho_pagina,
        piso=PISO_DATA_PUBLICACAO,
        buscar=lambda inicio, fim, pagina: _fetch_page(pagina - 1, inicio, fim),
        parse=cjsg_parse,
        sleep_time=sleep_time,
        nome_dos_itens="decisões",
        paginas_declaradas=lambda pagina: paginas_declaradas_json(pagina, "data", "filter", "pageCount"),
        repassadas=REPASSADAS,
        aviso_do_repasse=DecisoesNaoServidasWarning,
    )
    return baixar_com_teto(
        busca,
        inp.paginas_normalizadas,
        inp.data_publicacao_inicio,
        inp.data_publicacao_fim,
        OpcoesDaColeta(
            auto_chunk=inp.auto_chunk,
            retomada=retomada,
        ),
    )
