"""Baixa a pesquisa de jurisprudência do TJRS, na busca AJAX sobre Solr."""
import functools
from datetime import date
from urllib.parse import urlencode

from juscraper.common.avisos import avisar
from juscraper.common.datas import ler_data_usuario
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.common.texto import e_codigo
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import Contagem, RespostaJson, Retomada, baixar_paginas_pedidas

from ...utils.pagination.laco import OpcoesDoLaco
from .exceptions import SemInteiroTeorDoEprocWarning
from .parse import TJRSBuscaError, cjsg_parse_manager, exigir_resultados
from .schemas import InputCJSGTJRS

# ``TJRSBuscaError`` mora em ``parse``; este módulo é o caminho documentado dele.
__all__ = [
    "BASE_URL",
    "PERFIL_CJSG",
    "RESULTS_PER_PAGE",
    "TJRSBuscaError",
    "build_cjsg_inner_payload",
    "cjsg_download_manager",
]

BASE_URL = "https://www.tjrs.jus.br/buscas/jurisprudencia/ajax.php"
RESULTS_PER_PAGE = 10

#: Nome do perfil HTTP da busca de jurisprudência. O client declara a política
#: com a mesma chave em ``TJRSScraper.perfis_http``.
PERFIL_CJSG = "cjsg"

#: Valor de ``conteudo_busca`` (as opções do formulário) para cada ``buscar_em``.
_CONTEUDO_BUSCA = {"ementa": "ementa_completa", "inteiro_teor": "documento_text"}

#: Mês da primeira decisão do eproc vista no portal (julgada em 27/03/2019).
_INICIO_DO_EPROC = date(2019, 3, 1)


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("response", "numFound"), ("response", "docs"), "cod_ementa")


def build_cjsg_inner_payload(inp: InputCJSGTJRS, pagina_1based: int) -> dict:
    """Os parâmetros do Solr que vão em ``parametros`` da busca AJAX.

    Serve também ao script de captura. O filtro ausente vai com o valor "sem
    filtro" do formulário: ``"-1"`` nos seletores e ``""`` nas datas.

    Args:
        inp: Entrada validada da busca, com as datas já em ``DD/MM/AAAA``.
        pagina_1based: Página pedida (``pagina_atual``).
    """
    payload = {
        "aba": "jurisprudencia",
        "realizando_pesquisa": "1",
        "pagina_atual": str(pagina_1based),
        "start": "0",
        "q_palavra_chave": inp.pesquisa,
        "conteudo_busca": _CONTEUDO_BUSCA[inp.buscar_em],
        "filtroComAExpressao": "",
        "filtroComQualquerPalavra": "",
        "filtroSemAsPalavras": "",
        "filtroTribunal": "-1",
        "filtroRelator": inp.relator or "-1",
        "filtroOrgaoJulgador": inp.orgao_julgador or "-1",
        "filtroTipoProcesso": inp.tipo_processo or "-1",
        "filtroClasseCnj": inp.classe or "-1",
        "assuntoCnj": inp.assunto or "-1",
        "data_julgamento_de": inp.data_julgamento_inicio or "",
        "data_julgamento_ate": inp.data_julgamento_fim or "",
        "filtroNumeroProcesso": "",
        "data_publicacao_de": inp.data_publicacao_inicio or "",
        "data_publicacao_ate": inp.data_publicacao_fim or "",
        "facet": "on",
        "facet.sort": "index",
        "facet.limit": "index",
        "wt": "json",
        "ordem": "desc",
        "facet_orgao_julgador": "",
        "facet_origem": "",
        "facet_relator_redator": "",
        "facet_ano_julgamento": "",
        "facet_nome_classe_cnj": "",
        "facet_nome_assunto_cnj": "",
        "facet_nome_tribunal": "",
        "facet_tipo_processo": "",
        "facet_mes_ano_publicacao": "",
    }
    if inp.secao:
        # O formulário do site tem uma caixa por seção; o backend ignora
        # ``filtroSecao``. Validada em ``InputCJSGTJRS``: valor fora do mapa falha.
        campo = {"civel": "filtroSecaoCivel", "crime": "filtroSecaoCrime"}[inp.secao]
        payload[campo] = inp.secao
    return payload


#: Os pedidos que dão a lista de cada filtro, como o formulário os faz: o ``metodo`` e o ``id_tribunal``. O tribunal
#: ``-1`` são todos, menos nos órgãos, que o recusam: ali, ``0`` traz o TJRS e o Tribunal de Alçada, e ``6``, as Turmas
#: Recursais. Medido em 26/12/2026, contra as facetas de "recurso" (5.632.656 decisões), por nome: a dos relatores
#: cobre os 656 da busca; a dos órgãos não traz a "Turma Recursal da Fazenda Pública" (204.593 decisões); a das
#: classes não traz 24 de 97, entre elas o Recurso Inominado (774.845) e o Recurso Especial (178.296); e a dos tipos
#: de processo, 9 de 168 (121 decisões). Por isso o código vai à busca sem conferência.
LISTAS: dict[str, tuple[tuple[str, str], ...]] = {
    "classe": (("listarClassesCNJ", "-1"),),
    "orgao_julgador": (("listarOrgaosJulgadores", "0"), ("listarOrgaosJulgadores", "6")),
    "relator": (("listarRelatores", "-1"),),
    "tipo_processo": (("listarTiposDeProcessos", "-1"),),
}


def _ler_lista(request_fn: RequestFn, filtro: str, campo: str = "id") -> Opcoes[str]:
    """As opções de ``filtro`` no formulário; ``campo`` é o que vai à busca, o código ou o próprio nome (``label``).

    Raises:
        PaginaInesperadaError: Uma resposta que não traz opção nenhuma.
    """
    opcoes = []
    for metodo, id_tribunal in LISTAS[filtro]:
        data = {"action": "consultas_solr_ajax", "metodo": metodo, "id_tribunal": id_tribunal}
        lista = exigir_json(request_fn("POST", BASE_URL, data=data, perfil=PERFIL_CJSG), dict)
        # Um objeto por opção, com a posição na chave, ao lado de ``url`` (texto).
        itens = [item for item in lista.values() if isinstance(item, dict) and item.get("id") and item.get("label")]
        if not itens:
            raise PaginaInesperadaError(
                f"TJRS cjsg: a lista de {filtro} do formulário ({metodo}) veio sem opções: {str(lista)[:300]}",
                tribunal="TJRS",
                etapa=f"lista de {filtro}",
            )
        opcoes += [Opcao(item["label"], item[campo]) for item in itens]
    return Opcoes(
        opcoes,
        rotulo="TJRS cjsg",
        filtro=filtro,
        onde="na lista do formulário",
        dica="A lista do portal não traz todos os nomes: o código, das colunas cod_* do cjsg, também vale.",
        com_valor=campo == "id",
    )


def conferir_opcoes(inp: InputCJSGTJRS, request_fn: RequestFn, catalogos: CatalogosLidos) -> InputCJSGTJRS:
    """Leva o nome em ``classe``, ``orgao_julgador``, ``relator`` e ``tipo_processo`` ao valor da lista do portal.

    O código vai como veio, sem pedido. O tipo de processo o Solr compara pelo
    texto exato: em 26/12/2026, "apelacao civel" dava 0, sem erro, e "Apelação
    Cível", 2.972. O tipo fora da lista também vai como veio, com aviso, porque
    ela tem falhas (:data:`LISTAS`). Cada lista só é pedida na primeira busca
    que a usa, e fica em ``catalogos``, da instância do raspador.

    Raises:
        ValueError: Um nome fora da lista, com os mais parecidos, ou que vale
            para mais de um código, com eles.
        PaginaInesperadaError: Uma lista que veio sem opções.
    """
    da_lista: dict[str, str] = {}
    for filtro in ("classe", "orgao_julgador", "relator"):
        valor = getattr(inp, filtro)
        if valor and not e_codigo(valor):
            da_lista[filtro] = catalogos.ler(filtro, functools.partial(_ler_lista, request_fn, filtro)).valor(valor)
    if inp.tipo_processo:
        tipos = catalogos.ler("tipo_processo", lambda: _ler_lista(request_fn, "tipo_processo", "label"))
        if (tipo := tipos.procurar(inp.tipo_processo)) is not None:
            da_lista["tipo_processo"] = tipo
        else:
            avisar(
                f"TJRS: tipo_processo {inp.tipo_processo!r} não está na lista do formulário. A busca segue com ele, "
                "porque a lista não traz todos, mas o portal devolve zero decisões, sem erro, para o tipo que "
                "não existe ou que não está escrito como na coluna tipo_processo."
            )
    return inp.model_copy(update=da_lista)


def _avisar_do_eproc(inp: InputCJSGTJRS) -> None:
    """Avisa que a busca no inteiro teor deixa de fora as decisões do eproc, se o período pedido as alcança."""
    if inp.buscar_em != "inteiro_teor":
        return
    fins = (ler_data_usuario(inp.data_julgamento_fim), ler_data_usuario(inp.data_publicacao_fim))
    if any(fim and fim < _INICIO_DO_EPROC for fim in fins):
        return
    avisar(
        "TJRS: a busca no inteiro teor não acha as decisões do eproc, que começam em 2019 e são quase todas as de "
        "2024 em diante: nelas, o portal só procura na ementa. Para somar as que trazem o termo na ementa, busque "
        'também com buscar_em="ementa" e tire as repetidas (coluna cod_ementa). A medição está em '
        "https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html.",
        SemInteiroTeorDoEprocWarning,
    )


def cjsg_download_manager(
    inp: InputCJSGTJRS,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: CatalogosLidos | None = None,
) -> list:
    """Baixa as páginas pedidas, uma resposta JSON por página.

    Args:
        inp: Entrada validada da busca, com as páginas pedidas.
        request_fn: Função HTTP com retentativa e ``raise_for_status``; recebe
            ``perfil=PERFIL_CJSG``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, as tabelas ficam na
            pasta e o retorno é vazio.
        catalogos: As listas do formulário já lidas pela instância do raspador;
            com ``None``, são lidas nesta busca.

    Raises:
        ValueError: Um nome fora da lista do formulário, ou de mais de um
            código, antes da busca (:func:`conferir_opcoes`).
        TJRSBuscaError: Erro do Solr na primeira página pedida.
        PaginaInesperadaError: Lista do formulário sem opções, ou primeira página sem ``response.numFound``, ou sem
            ``response.docs`` ou ementa dentro do total.
        ColetaParcialError: Falha numa página seguinte; ``.resultado`` traz as
            anteriores.
    """
    _avisar_do_eproc(inp)

    # As listas são lidas antes do primeiro pedido da busca, e não antes: a retomada completa não pede nada.
    conferido = functools.cache(lambda: conferir_opcoes(inp, request_fn, catalogos or CatalogosLidos()))

    def _fetch_page(pagina_1based: int) -> dict:
        payload = build_cjsg_inner_payload(conferido(), pagina_1based)
        parametros_str = urlencode(payload, doseq=True)
        data = {
            'action': 'consultas_solr_ajax',
            'metodo': 'buscar_resultados',
            'parametros': parametros_str,
        }
        resp = request_fn("POST", BASE_URL, data=data, perfil=PERFIL_CJSG)
        return exigir_resultados(exigir_json(resp))

    def _contagem(data: dict) -> Contagem:
        return _RESPOSTA.contagem(data, resultados_por_pagina=RESULTS_PER_PAGE, tribunal="TJRS")

    # Vale para toda falha da página: rede depois das tentativas, corpo que não
    # é JSON e o erro do Solr.
    return baixar_paginas_pedidas(
        inp.paginas_normalizadas,
        _fetch_page,
        _contagem,
        OpcoesDoLaco(
            tribunal="TJRS",
            sleep_time=sleep_time,
            ler_parcial=cjsg_parse_manager,
            itens_da_pagina=_RESPOSTA.itens_da_pagina,
            itens="ementas",
            retomada=retomada,
        ),
    )
