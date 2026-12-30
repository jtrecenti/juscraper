"""Baixa as respostas da pesquisa de jurisprudência do TJPB (API Laravel)."""
import functools
import re
import time
from collections.abc import Callable
from http import HTTPStatus
from urllib.parse import unquote

import requests

from juscraper.common.avisos import avisar
from juscraper.common.datas import OPEN_ENDED_DATE_FLOOR_DATE, ler_data_usuario, to_br_date
from juscraper.common.opcoes import CatalogosLidos, Opcao, Opcoes
from juscraper.common.texto import chave_do_magistrado, e_codigo
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError, RetryExhaustedError
from juscraper.core.failures import descrever_erro, falha_vira_linha
from juscraper.core.http import RequestFn
from juscraper.utils.catalogo import ler_lista_avulsa
from juscraper.utils.divisao import (
    REQUISICOES_SEM_AVISO,
    SEM_A_DATA,
    BuscaComTeto,
    OpcoesDaColeta,
    baixar_com_teto,
    leitores_json,
)
from juscraper.utils.pagination import RespostaJson, Retomada

from .acordao import PERFIL_ACORDAO, DocumentoIndisponivelError, campo_do_registro, url_do_documento
from .parse import DATA_DO_DOCUMENTO, TIPO_DO_DOCUMENTO, cjsg_parse_manager
from .schemas import BASE_URL, LISTAS_DE_IDS, InputCJSGTJPB

CLASSES_URL = LISTAS_DE_IDS["id_classe"][0]
SEARCH_URL = f"{BASE_URL}/api/jurisprudencia/pesquisar"
RESULTS_PER_PAGE = 10
_COOKIE_DO_PORTAL = "XSRF-TOKEN"
#: Segundos antes do fim da validade em que o token já é trocado, para não vencer durante o pedido.
_FOLGA_DA_VALIDADE = 60
# O backend entrega só os 10.000 primeiros resultados de uma busca. Medido em
# 16/11/2026, em "dano moral" (``total`` 49.220): a página 1000 responde e a
# 1001 dá HTTP 500 ("Whoops, looks like something went wrong."), assim como a
# 1.000.000. Dentro do teto, a página além do total responde 200 com ``hits``
# vazio e o ``total`` da busca.
MAX_RESULTS = 10_000
# Início das janelas quando a busca dividida por data não informa
# ``data_julgamento_inicio``: o mesmo piso que a biblioteca dá à busca que só
# informa a data final (``OPEN_ENDED_DATE_FLOOR_DATE``). Medido em 29/11/2026, na
# busca sem termo, que o portal filtra por ``dt_teor``: com
# ``decisoes=True``, nada até 31/12/1999 e 11 resultados até 31/12/2009; com
# ``decisoes=False``, nada até 31/12/2013, em cada ``id_origem``. Em "dano
# moral", os 49.220 resultados caem todos entre 01/01/1900 e o dia da medição.
PISO_DATA_JULGAMENTO = OPEN_ENDED_DATE_FLOOR_DATE


# Onde a resposta traz a contagem, os itens e o id de cada item.
_RESPOSTA = RespostaJson(("total",), ("hits",), "_id")


def pedir_lista(request_fn: RequestFn, url: str) -> requests.Response:
    """O ``GET`` de uma lista de opções do portal."""
    response = request_fn("GET", url, perfil="classes")
    response.raise_for_status()
    return response


def token_da_resposta(response: requests.Response) -> str:
    """O cookie ``XSRF-TOKEN`` que a API de pesquisa exige, da resposta da lista de classes (:data:`CLASSES_URL`).

    A API de classes responde sem o desafio do Cloudflare que hoje bloqueia a
    home. O ``GET`` dela passa pela sessão do ``HTTPScraper`` (:func:`pedir_lista`),
    e os POSTs seguintes herdam os cookies ``XSRF-TOKEN`` e ``laravel_session`` e
    enviam o token decodificado no header ``X-XSRF-TOKEN``.
    """
    token = response.cookies.get(_COOKIE_DO_PORTAL)
    if not token:
        raise RuntimeError("Could not find XSRF-TOKEN cookie in TJPB API response.")
    return unquote(token)


class LidoDoPortal(CatalogosLidos):
    """O que a instância do raspador já leu do portal: as listas de opções e o token da busca.

    O token vem na resposta da lista de classes (:data:`CLASSES_URL`) e vale para todas as buscas da sessão. O portal
    diz a validade no cookie dele, duas horas a contar da última resposta (medido em 28/12/2026), e outro só é pedido
    depois dela ou quando o portal pode ter recusado o guardado (:meth:`buscar`).
    """

    def __init__(self) -> None:
        """Começa sem lista nem token."""
        super().__init__()
        self.token: str | None = None
        self.vence: float | None = None
        #: Se o token é de uma busca anterior, e o portal ainda não o aceitou nesta.
        self.token_de_antes = False
        self._classes: requests.Response | None = None

    def nova_busca(self) -> None:
        """Marca o token como de uma busca anterior e solta a resposta que o trouxe: a lista ilegível não se repete."""
        self.token_de_antes = self.token is not None
        self._classes = None

    def _anotar_validade(self, resposta: requests.Response) -> None:
        for cookie in resposta.cookies:
            if cookie.name == _COOKIE_DO_PORTAL:
                self.vence = cookie.expires

    def _pedir_classes(self, request_fn: RequestFn) -> requests.Response:
        classes = pedir_lista(request_fn, CLASSES_URL)
        self.token = token_da_resposta(classes)
        self.token_de_antes = False
        self._anotar_validade(classes)
        self._classes = classes
        return classes

    def pedir(self, request_fn: RequestFn, url: str) -> requests.Response:
        """A lista de ``url``; a de classes, se veio com o token desta busca, não é pedida de novo."""
        if url != CLASSES_URL:
            return pedir_lista(request_fn, url)
        return self._classes or self._pedir_classes(request_fn)

    def token_valido(self, request_fn: RequestFn) -> str:
        """O token guardado ou, sem ele ou vencido, um novo."""
        vencido = self.vence is not None and time.time() > self.vence - _FOLGA_DA_VALIDADE
        if self.token is None or vencido:
            return token_da_resposta(self._pedir_classes(request_fn))
        return self.token

    def buscar(self, request_fn: RequestFn, payload: dict) -> requests.Response:
        """O ``POST`` da busca, com o token guardado.

        Ao token de outra sessão o portal responde HTTP 500, com a mesma página de qualquer falha dele (medido em
        29/12/2026). O 500 não prova a recusa: com o token de uma busca anterior, o pedido se repete uma vez com outro;
        com o que acabou de sair do portal, ou que ele já aceitou nesta busca, o erro sobe. O token do 500 não fica
        guardado: com o portal fora do ar, a busca seguinte pede outro e não se repete.
        """
        de_antes = self.token_de_antes
        try:
            return self._enviar(request_fn, payload)
        except (RetryExhaustedError, requests.HTTPError):
            if self.token is not None or not de_antes:
                raise
        return self._enviar(request_fn, payload)

    def _enviar(self, request_fn: RequestFn, payload: dict) -> requests.Response:
        headers = {"X-Requested-With": "XMLHttpRequest", "X-XSRF-TOKEN": self.token_valido(request_fn)}
        try:
            resposta = request_fn("POST", SEARCH_URL, json=payload, headers=headers, perfil="cjsg")
        except (RetryExhaustedError, requests.HTTPError) as erro:
            # Com ``politica=`` que não repete o 500, o erro é o ``HTTPError``.
            status = erro.status_code if isinstance(erro, RetryExhaustedError) else erro.response.status_code
            if status == HTTPStatus.INTERNAL_SERVER_ERROR:
                self.token = None
            raise
        self.token_de_antes = False
        self._anotar_validade(resposta)
        return resposta


#: O campo com o nome em cada lista de :data:`LISTAS_DE_IDS`.
_CAMPO_DO_NOME = {"id_classe": "classe", "id_orgao_julgador": "ds_orgao_julgador_colegiado", "id_relator": "relator"}

#: O que fazer com o nome que não está na lista do portal (:func:`conferir_opcoes`).
_DICA = {
    "id_orgao_julgador": "A lista do portal não traz todos os órgãos: para os que faltam (em 26/12/2026, os de id 3, "
    "4, 11 e 12), passe o id.",
    "id_relator": "A lista do portal não traz todos os relatores: para os que faltam, passe o id.",
}

#: O que a lista dos relatores põe em volta do nome: "Gabinete 02 - Desa. Fulana", "Des. Fulano (aposentado)" e
#: "Des. Fulano : Antigo".
_GABINETE = re.compile(r"^Gabinete \d+ - ")
_SITUACAO = re.compile(r"\s*(?:\((?:aposentado|antigo)\)|: Antigo)$")


def _ler_opcoes(pedir: Callable[[str], requests.Response], filtro: str) -> Opcoes[str]:
    """As opções da lista de ``filtro`` (:data:`LISTAS_DE_IDS`); o id casa como o nome."""
    url, campo = LISTAS_DE_IDS[filtro]
    itens = exigir_json(pedir(url), list)
    opcoes = []
    for item in itens:
        if isinstance(item, dict) and item.get(campo) is not None:
            id_ = str(item[campo])
            nome = item.get(_CAMPO_DO_NOME[filtro]) or id_
            sem_gabinete = _SITUACAO.sub("", _GABINETE.sub("", nome)) if filtro == "id_relator" else nome
            opcoes.append(Opcao(nome, id_, apelidos=(id_, sem_gabinete)))
    return Opcoes(
        opcoes,
        rotulo="TJPB cjsg",
        filtro=filtro,
        onde=f"na lista do portal ({url})",
        chave=chave_do_magistrado,  # nenhum órgão começa por um título
        dica=_DICA.get(filtro, ""),
        com_valor=True,
    )


def conferir_opcoes(
    inp: InputCJSGTJPB, pedir: Callable[[str], requests.Response], catalogos: CatalogosLidos
) -> InputCJSGTJPB:
    """Leva o nome do órgão e do relator ao id da lista do portal, e avisa do id que não está nela.

    A API responde zero decisões, sem erro, ao id que não existe. Avisa, e não recusa, porque as listas têm falhas.
    Medido em 26/12/2026, em "recurso" (198.325 acórdãos): a soma das 14 opções de órgão dá 197.151, e as 1.174 que
    faltam são dos órgãos 3, 4, 11 e 12, fora da lista; faltam também 94 decisões na soma das 108 classes e 57 na dos
    66 relatores. O id 999999 deu zero nos três filtros.

    Cada filtro informado custa o ``GET`` da sua lista, só na primeira busca
    que a usa: ela fica em ``catalogos``, da instância do raspador. A das
    classes vem no pedido que já busca o token.

    A lista que falha também vira aviso, e a busca pelo id segue: ele não depende dela. A busca pelo nome para.

    Raises:
        ValueError: Um nome fora da lista, com os mais parecidos, ou que vale para mais de um id, com eles.
        Exception: A falha da lista, na busca pelo nome.
    """
    ids: dict[str, str] = {}
    for filtro, (url, _) in LISTAS_DE_IDS.items():
        if not (pedido := getattr(inp, filtro)):
            continue
        pelo_id = e_codigo(pedido)
        try:
            opcoes = ler_lista_avulsa(catalogos, filtro, functools.partial(_ler_opcoes, pedir, filtro))
        except Exception as erro:
            if not (pelo_id and falha_vira_linha(erro)):
                raise
            avisar(
                f"TJPB: a lista de {filtro} do portal não pôde ser lida ({descrever_erro(erro)}), e a busca segue sem "
                f"conferir o id {pedido!r}. O portal devolve zero decisões, sem erro, para o id que não existe."
            )
            continue
        if not pelo_id:
            ids[filtro] = opcoes.valor(pedido)
        elif opcoes.procurar(pedido) is None:
            avisar(
                f"TJPB: {filtro} {pedido!r} não está na lista do portal ({url}). A busca segue com ele, porque a lista "
                "não traz todos os ids, mas o portal devolve zero decisões, sem erro, para o id que não existe."
                + (" O filtro leva o id interno do PJe, e não o código do CNJ." if filtro == "id_classe" else "")
            )
    return inp.model_copy(update=ids)


def build_cjsg_payload(inp: InputCJSGTJPB, *, page: int = 1) -> dict:
    """Monta o corpo JSON da busca do TJPB.

    O número do processo vai em ``nr_processo``, o campo que o formulário do
    portal liga ao input (``v-model="jurisprudencia.nr_processo"``). O
    ``nr_rocesso`` do objeto inicial do ``index.js`` do portal o servidor
    ignora: em 17/12/2026, a busca com ele trazia o total sem o filtro (744),
    e com ``nr_processo``, só o processo pedido.

    As datas de julgamento chegam em ``AAAA-MM-DD`` e vão em ``dt_inicio`` e
    ``dt_fim`` em ``DD/MM/AAAA``. Medido em 29/11/2026: com a data em ISO, a
    API responde HTTP 500 ("Whoops, looks like something went wrong.").

    O portal as compara com ``dt_ementa`` na busca com termo e com ``dt_teor``,
    a data do documento, que só o registro dele traz, na busca sem termo. Medido
    em 25/12/2026: 7 de 7 documentos com as duas datas diferentes, buscados pelo
    número do processo, só vieram no dia da ``dt_ementa`` com termo e só no da
    ``dt_teor`` sem termo. Em páginas sorteadas de três meses (03/2019, 05/2023
    e 08/2025), a ``dt_ementa`` saiu da janela ou veio vazia em 0 de 201 linhas
    com termo e, sem termo, em 69 de 120 acórdãos e 119 de 120 monocráticas (40
    vazias). Na página 1 de cada ``id_origem``, o mesmo (com termo, ``8`` só
    tinha 5 linhas).

    Args:
        inp: Filtros validados da busca; o filtro ausente vai como ``""``.
        page: Página pedida, a partir de 1.

    Returns:
        O corpo JSON do ``POST`` de :data:`SEARCH_URL`.
    """
    return {
        "jurisprudencia": {
            "ementa": inp.pesquisa,
            "teor": "",
            "nr_processo": inp.numero_processo or "",
            "id_classe_judicial": inp.id_classe or "",
            "id_orgao_julgador": inp.id_orgao_julgador or "",
            "id_relator": inp.id_relator or "",
            "dt_inicio": to_br_date(inp.data_julgamento_inicio or ""),
            "dt_fim": to_br_date(inp.data_julgamento_fim or ""),
            "id_origem": inp.id_origem,
            "decisoes": inp.decisoes,
        },
        "page": page,
    }


def filtra_pela_data_do_documento(pesquisa: str | None) -> bool:
    """Se o portal aplica as datas à do documento, ``dt_teor``: a busca sem termo (:func:`build_cjsg_payload`).

    O termo só de espaços conta como termo: em 25/12/2026, as monocráticas de
    agosto de 2025 eram 3.039 com ``""`` e 1.126 com ``"   "``, estas com a
    ``dt_ementa`` no mês.
    """
    return not pesquisa


class _DatasDosDocumentos:
    """Põe em cada decisão da página a data do documento, que a resposta da busca não traz.

    Na busca de um dia só, sem termo, é o próprio dia. Na de vários dias, com
    ``busca_inteira`` (as datas da busca baixada inteira; ``None`` nas demais),
    sai do registro de cada documento, um pedido por decisão: ela só chega aqui
    assim com menos decisões que dias, porque as outras são divididas em dias
    (``BuscaComTeto.por_dia``).
    """

    def __init__(
        self, request_fn: RequestFn, busca_inteira: tuple[str | None, str | None] | None
    ) -> None:
        self._request_fn = request_fn
        self._busca_inteira = busca_inteira
        # A decisão de cada janela sai da primeira página lida dela: o total pode mudar durante a coleta.
        self._consulta: dict[tuple[str, str], bool] = {}

    def completar(self, pagina: dict, inicio: str | None, fim: str | None) -> None:
        """Grava a data em ``DATA_DO_DOCUMENTO`` de cada item de ``pagina``, no formato do portal."""
        itens = _RESPOSTA.lista(pagina) or []
        if inicio and inicio == fim:
            for item in itens:
                item[DATA_DO_DOCUMENTO] = to_br_date(inicio)
        elif self._busca_inteira and inicio and fim and self._consultar(pagina, inicio, fim):
            for item in itens:
                item[DATA_DO_DOCUMENTO] = self._do_registro(item["_id"])

    def _consultar(self, pagina: dict, inicio: str, fim: str) -> bool:
        """Se a janela tem menos decisões que dias; a que tem mais vai ser dividida em dias e não paga a consulta."""
        janela = (inicio, fim)
        if janela not in self._consulta:
            total = _RESPOSTA.n_resultados(pagina)
            primeiro, ultimo = ler_data_usuario(inicio), ler_data_usuario(fim)
            if total is None or primeiro is None or ultimo is None:
                return False  # sem o total, a coleta levanta ao conferir a página
            self._consulta[janela] = total <= (ultimo - primeiro).days
            # Na busca dividida, o aviso da divisão já conta estes pedidos.
            if self._consulta[janela] and janela == self._busca_inteira and total > REQUISICOES_SEM_AVISO:
                avisar(
                    f"TJPB: a busca tem {total} resultados, e a data de cada documento custa um pedido: são cerca de "
                    f"{total + total // RESULTS_PER_PAGE} requisições.{SEM_A_DATA}"
                )
        return self._consulta[janela]

    def _do_registro(self, id_documento: str) -> str | None:
        """A data no registro; ``None`` quando o portal responde sem ela, com ``UserWarning`` se a resposta falhou.

        A falha de rede e o bloqueio (4xx, 429 inclusive) sobem: a coleta para e pode ser retomada.
        """
        try:
            resposta = self._request_fn("GET", url_do_documento(id_documento), perfil=PERFIL_ACORDAO)
            return campo_do_registro(resposta, id_documento, "dt_teor")
        except DocumentoIndisponivelError:
            return None
        except (PaginaInesperadaError, RetryExhaustedError) as exc:
            if isinstance(exc, RetryExhaustedError) and (exc.status_code is None or exc.status_code < 500):
                raise
            avisar(f"TJPB: a data do documento {id_documento} não pôde ser lida e sai vazia: {descrever_erro(exc)}.")
            return None


def cjsg_download_manager(
    inp: InputCJSGTJPB,
    *,
    request_fn: RequestFn,
    sleep_time: float = 1.0,
    retomada: Retomada | None = None,
    catalogos: LidoDoPortal | None = None,
) -> list:
    """Baixa as respostas JSON da busca, uma por página.

    Args:
        inp: Filtros validados da busca, repassados a :func:`build_cjsg_payload`.
        request_fn: Função HTTP com retry e ``raise_for_status``, já com a
            pausa entre os pedidos (``CjsgComCatalogos``).
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.
        catalogos: As listas e o token já lidos pela instância do raspador; com
            ``None``, são lidos nesta busca.

    Raises:
        ValueError: Um nome fora da lista do portal, ou de mais de um id, antes da busca (:func:`conferir_opcoes`).
        PaginaInesperadaError: Página sem ``total`` ou sem a lista ``hits``, ou página dentro do total vazia ou
            com as decisões de outra.
    """
    lido = catalogos or LidoDoPortal()
    lido.nova_busca()
    pedir = functools.partial(lido.pedir, request_fn)

    # O token e as listas saem antes do primeiro pedido de página, e não do começo do download: a pasta completa não
    # pede nada.
    @functools.cache
    def preparar() -> InputCJSGTJPB:
        lido.token_valido(request_fn)
        return conferir_opcoes(inp, pedir, lido)

    pela_do_documento = filtra_pela_data_do_documento(inp.pesquisa)
    # A busca inteira e com data; as páginas escolhidas a dedo não pagam os pedidos a mais.
    inteira = (
        pela_do_documento
        and inp.auto_chunk
        and inp.paginas_normalizadas is None
        and bool(inp.data_julgamento_inicio and inp.data_julgamento_fim)
    )
    datas = _DatasDosDocumentos(
        request_fn, (inp.data_julgamento_inicio, inp.data_julgamento_fim) if inteira else None
    )

    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = preparar().model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        payload = build_cjsg_payload(janela, page=pagina_1based)
        pagina: dict = exigir_json(lido.buscar(request_fn, payload), dict)
        for item in _RESPOSTA.lista(pagina) or []:
            item[TIPO_DO_DOCUMENTO] = "monocratica" if inp.decisoes else "acordao"
        if pela_do_documento:
            datas.completar(pagina, inicio, fim)
        return pagina

    busca: BuscaComTeto[dict] = BuscaComTeto(
        **leitores_json(_RESPOSTA),
        tribunal="TJPB",
        rotulo="data_julgamento",
        teto=MAX_RESULTS,
        por_pagina=RESULTS_PER_PAGE,
        piso=PISO_DATA_JULGAMENTO,
        buscar=_get_page,
        parse=cjsg_parse_manager,
        sleep_time=sleep_time,
        nome_dos_itens="decisões",
        por_dia=inteira,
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
