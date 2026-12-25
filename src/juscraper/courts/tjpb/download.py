"""Baixa as respostas da pesquisa de jurisprudência do TJPB (API Laravel)."""
import functools
from urllib.parse import unquote

from juscraper.common.avisos import avisar
from juscraper.common.datas import OPEN_ENDED_DATE_FLOOR_DATE, ler_data_usuario, to_br_date
from juscraper.core.corpo_json import exigir_json
from juscraper.core.exceptions import PaginaInesperadaError, RetryExhaustedError
from juscraper.core.failures import descrever_erro
from juscraper.core.http import RequestFn
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.divisao import (
    REQUISICOES_SEM_AVISO,
    SEM_A_DATA,
    BuscaComTeto,
    OpcoesDaColeta,
    baixar_com_teto,
    leitores_json,
)
from juscraper.utils.pagination import RespostaJson, Retomada

from .acordao import BASE_URL, PERFIL_ACORDAO, DocumentoIndisponivelError, campo_do_registro, url_do_documento
from .parse import DATA_DO_DOCUMENTO, cjsg_parse_manager
from .schemas import InputCJSGTJPB

CLASSES_URL = f"{BASE_URL}/api/pje/classes/list"
SEARCH_URL = f"{BASE_URL}/api/jurisprudencia/pesquisar"
RESULTS_PER_PAGE = 10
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


def fetch_csrf_token(request_fn: RequestFn) -> str:
    """Obtém o cookie ``XSRF-TOKEN`` exigido pela API de pesquisa do TJPB.

    O GET vai à API de classes, que responde sem o desafio do Cloudflare
    que hoje bloqueia a home. Ele passa por ``request_fn`` para que os
    cookies ``XSRF-TOKEN`` e ``laravel_session`` fiquem na sessão
    compartilhada pelo ``HTTPScraper``; os POSTs seguintes herdam esses
    cookies e enviam o token decodificado no header ``X-XSRF-TOKEN``.
    """
    response = request_fn("GET", CLASSES_URL, perfil="classes")
    response.raise_for_status()
    token = response.cookies.get("XSRF-TOKEN")
    if not token:
        raise RuntimeError("Could not find XSRF-TOKEN cookie in TJPB API response.")
    return unquote(token)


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
        self, request_fn: RequestFn, sleep_time: float, busca_inteira: tuple[str | None, str | None] | None
    ) -> None:
        self._request_fn = request_fn
        self._sleep_time = sleep_time
        self._busca_inteira = busca_inteira
        self._entre_registros = IntervaloEntrePedidos()
        # A decisão de cada janela sai da primeira página lida dela: o total pode mudar durante a coleta.
        self._consulta: dict[tuple[str, str], bool] = {}

    def completar(self, pagina: dict, inicio: str | None, fim: str | None) -> None:
        """Grava a data em ``DATA_DO_DOCUMENTO`` de cada item de ``pagina``, no formato do portal."""
        itens = _RESPOSTA.lista(pagina) or []
        if inicio and inicio == fim:
            for item in itens:
                item[DATA_DO_DOCUMENTO] = to_br_date(inicio)
        elif self._busca_inteira and inicio and fim and self._consultar(pagina, inicio, fim):
            self._entre_registros.marcar_pedido()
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
            with self._entre_registros.pedido(self._sleep_time):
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
    inp: InputCJSGTJPB, *, request_fn: RequestFn, sleep_time: float = 1.0, retomada: Retomada | None = None
) -> list:
    """Baixa as respostas JSON da busca, uma por página.

    Args:
        inp: Filtros validados da busca, repassados a :func:`build_cjsg_payload`.
        request_fn: Função HTTP com retry e ``raise_for_status``.
        sleep_time: Pausa, em segundos, antes de cada página depois da primeira.
        retomada: A pasta da coleta retomável; com ela, cada página vai para a
            pasta e o retorno é vazio.

    Raises:
        PaginaInesperadaError: Página sem ``total`` ou sem a lista ``hits``, ou
            página dentro do total vazia ou com as decisões de outra.
    """
    # O token sai antes do primeiro pedido de página, e não do começo do download: a pasta completa não pede nada.
    @functools.cache
    def headers() -> dict[str, str]:
        return {"X-Requested-With": "XMLHttpRequest", "X-XSRF-TOKEN": fetch_csrf_token(request_fn)}

    pela_do_documento = filtra_pela_data_do_documento(inp.pesquisa)
    # A busca inteira e com data; as páginas escolhidas a dedo não pagam os pedidos a mais.
    inteira = (
        pela_do_documento
        and inp.auto_chunk
        and inp.paginas_normalizadas is None
        and bool(inp.data_julgamento_inicio and inp.data_julgamento_fim)
    )
    datas = _DatasDosDocumentos(
        request_fn, sleep_time, (inp.data_julgamento_inicio, inp.data_julgamento_fim) if inteira else None
    )

    def _get_page(inicio: str | None, fim: str | None, pagina_1based: int) -> dict:
        janela = inp.model_copy(update={"data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        payload = build_cjsg_payload(janela, page=pagina_1based)
        resp = request_fn(
            "POST",
            SEARCH_URL,
            json=payload,
            headers=headers(),
            perfil="cjsg",
        )
        pagina: dict = exigir_json(resp, dict)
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
