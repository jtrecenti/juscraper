"""Capture cjsg samples for TJPA.

Run from repo root::

    python -m tests.fixtures.capture.tjpa

Saves raw JSON responses (BFF) under ``tests/tjpa/samples/cjsg/``.
The BFF paginates 0-based server-side — passing user-facing page 1
means we send ``page=0`` in the body. Post-processes each response
to drop ``facets``/``highlighting``/``consultaUtilizada`` at the top
level and the heavy ``textooriginal``/``textopuro``/``*Highlight``
fields per hit, so ``inteiro_teor`` comes out empty in them. With 100
decisions per page, samples stay under ~750 KB. The full texts go to
``inteiro_teor_completo_*.json``, one decision each
(:func:`capturar_textos_inteiros`).
"""
import json
import logging
from typing import Any

from juscraper.core.http import requisitar_pelo_raspador
from juscraper.courts.tjpa.client import TJPAScraper
from juscraper.courts.tjpa.download import (
    BASE_URL,
    CJSG_HEADERS,
    FILTROS_URL,
    RESULTS_PER_PAGE,
    build_cjsg_payload,
    post_cjsg,
)
from juscraper.courts.tjpa.schemas import InputCJSGTJPA

from ._pseudonimizar import lote_pseudonimizado
from ._util import dump, samples_dir_for

logger = logging.getLogger(__name__)

#: Decisões por página dos samples ``datas_variadas_*`` e ``dia_1970_*``. Os portais de mentira dos contratos de
#: divisão por data e de subdivisão do dia os usam como reserva de decisões e paginam pelo ``size`` do pedido; os
#: testes contam com as 50 decisões de cada par (relatores, classes, contagens), capturadas com 25 por página antes
#: de o ``cjsg`` passar a pedir 100 (#1169).
_RESERVA = 25

# Top-level keys the parser ignores under ``data``; drop from samples.
# ``highlighting`` is a defensive entry — not present in current captures,
# but the Elasticsearch BFF may include it if highlight config changes.
_DATA_DROP = {"facets", "highlighting", "consultaUtilizada"}

# Per-hit heavy fields: drop entirely. The parser reads the full text from
# ``textooriginal`` or ``textopuro``, kept only in ``inteiro_teor_completo_*``.
_HIT_DROP = {
    "textooriginal",
    "textopuro",
    "textoementa",
    "textopuroHighlight",
    "ementatextopuroHighlight",
    "binario",
}


def _minify(raw: bytes, *, facetas: bool = False) -> bytes:
    data = json.loads(raw)
    payload = data.get("data")
    if isinstance(payload, dict):
        for key in _DATA_DROP - ({"facets"} if facetas else set()):
            payload.pop(key, None)
        for hit in payload.get("content", []) or []:
            for field in _HIT_DROP:
                hit.pop(field, None)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(  # noqa: PLR0913 - os filtros da busca vão em **filtros
    scraper: TJPAScraper, dest, pesquisa: str, pagina_1based: int, filename: str, *, facetas: bool = False,
    tamanho: int = RESULTS_PER_PAGE, **filtros: Any,
) -> None:
    payload = build_cjsg_payload(InputCJSGTJPA(pesquisa=pesquisa, **filtros), pagina_0based=pagina_1based - 1)
    payload["size"] = tamanho
    response = post_cjsg(requisitar_pelo_raspador(scraper), payload)
    response.encoding = "utf-8"
    dump(dest / filename, _minify(response.content, facetas=facetas))
    logger.info("[tjpa] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJPA."""
    dest = samples_dir_for("tjpa", "cjsg")
    scraper = TJPAScraper()

    # Em ``ignorar``, palavras de falsos nomes ("Tema Repetitivo") usadas em outro sentido e os magistrados citados;
    # em ``partes_hash``, as partes que só o texto livre cita (22/12/2026), pelo hash do nome.
    with lote_pseudonimizado(
        ignorar=("Direitos", "EXTENSÃO", "NESSA", "PARÁ", "PORTAL", "Tema", "Mauro"),
        partes_hash=(
            "6dd7a644534b9c8589e742edbf9a362b67947135f2e77b64542789f613ebf96a",
            "cb2513ca35e5982bc4f87e6d3a2344a89945b74d23d96905915012374cd5ca1d",
            "ad03a816798082582d02c5b8d9a2e5ff05ff7ecfe81640792db685ceb4b14c08",
        ),
    ):
        _capture(scraper, dest, "dano moral", 1, "results_normal_page_01.json")
    # "Código de Processo Penal Brasileiro" e "Conselho de Sentença".
    with lote_pseudonimizado(ignorar=("Brasileiro", "Conselho")):
        _capture(scraper, dest, "dano moral", 2, "results_normal_page_02.json")
    with lote_pseudonimizado(ignorar=("CONDUTA", "EXTENSÃO", "Misto", "NESSA", "SOCIAL", "Transtorno")):
        _capture(scraper, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(scraper, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    capturar_divisao(scraper, dest)
    capturar_dia_1970(scraper, dest)
    capturar_filtros(scraper, dest)
    capturar_textos_inteiros(scraper, dest)


#: A busca por número do documento, que a página ``/documento/<id>`` do portal faz.
_BUSCA_POR_ID_URL = BASE_URL.removesuffix("buscar") + "buscar-por-numero-documento"
#: Uma decisão de cada caso, pelo ``id``, tiradas dos outros samples. Leia o sample inteiro antes de commitar, e
#: troque a que tiver dado sensível ou nome que o extrator deixe passar no texto corrido.
_TEXTOS_INTEIROS = {
    "acordao": 24085927,
    "acordao_sem_ementa": 647209,
    "monocratica": 41426417,
    "monocratica_libra": 20170121753150,
}


def capturar_textos_inteiros(scraper: TJPAScraper, dest) -> None:
    """Grava ``inteiro_teor_completo_<caso>.json``: uma decisão por arquivo, com os textos sem corte (#1339)."""
    for caso, id_decisao in _TEXTOS_INTEIROS.items():
        corpo = json.dumps({"id": id_decisao, "page": 0, "size": 1}).encode("utf-8")
        response = requisitar_pelo_raspador(scraper)(
            "POST", _BUSCA_POR_ID_URL, data=corpo, headers=CJSG_HEADERS, perfil="cjsg"
        )
        dados = json.loads(response.content)
        ids = [decisao["id"] for decisao in dados["data"]["content"]]
        if ids != [id_decisao]:
            raise RuntimeError(f"[tjpa] {caso}: o portal devolveu os ids {ids}; esperava só {id_decisao}")
        filename = f"inteiro_teor_completo_{caso}.json"
        dump(dest / filename, json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        logger.info("[tjpa] wrote %s", filename)


def capturar_filtros(scraper: TJPAScraper, dest) -> None:
    """O catálogo de filtros do portal (``filtros.json``), que ``relator``, o órgão e ``classe`` conferem.

    Os nomes são de magistrados e de órgãos, sem partes: o catálogo vai como veio.
    """
    response = requisitar_pelo_raspador(scraper)("GET", FILTROS_URL, headers=CJSG_HEADERS, perfil="cjsg")
    response.encoding = "utf-8"
    dump(dest / "filtros.json", _minify(response.content))
    logger.info("[tjpa] wrote filtros.json")


def capturar_divisao(scraper: TJPAScraper, dest) -> None:
    """Samples da divisão por data: a resposta no teto, a janela abaixo dele e decisões de datas variadas.

    ``teto_sem_termo.json`` é a busca sem termo, que passa do teto e traz
    ``excedeuLimiteTecnico``/``limiteMaximo``; ``janela_abaixo_do_teto.json``,
    três dias, sem esses sinais e com várias páginas. As duas páginas de 2024 por relevância
    espalham as datas de julgamento pelo ano, para o portal de mentira de
    ``tests/tjpa/test_cjsg_auto_chunk_contract.py`` filtrar por data.
    """
    with lote_pseudonimizado(ignorar=("CONDUTA", "EXTENSÃO", "PARÁ", "SOCIAL")):
        _capture(scraper, dest, "", 1, "teto_sem_termo.json")
    tres_dias: dict[str, Any] = {"data_julgamento_inicio": "2024-03-04", "data_julgamento_fim": "2024-03-06"}
    # Ficam o juiz convocado Sérgio Augusto e a procuradora de justiça; "SEAP", "JULGAR" e "PREJUDICADO"
    # são da secretaria e do dispositivo; o paciente e o advogado réu só aparecem no texto livre.
    with lote_pseudonimizado(
        ignorar=("AUGUSTO", "JULGAR", "LOBATO", "PREJUDICADO", "SEAP"),
        partes_hash=(
            "6b5560b2993984fab092bec94efd1b6461a6f5f036333269662d8d3f0a64248c",
            "87f113c3f66096bef262d6fc6fcbc4c71bca44dc8f006a65586b9989bdc338bc",
        ),
        representantes_hash=("dcbdbe85138384f867046496cf08bd665e29d5a07515d6c7baba65567bc8cf28",),
    ):
        _capture(scraper, dest, "", 1, "janela_abaixo_do_teto.json", **tres_dias)
    ano: dict[str, Any] = {
        "data_julgamento_inicio": "2024-01-01", "data_julgamento_fim": "2024-12-31", "sort_by": "relevancia",
    }
    for pagina in (1, 2):
        _capture(
            scraper, dest, "dano moral", pagina, f"datas_variadas_page_{pagina:02d}.json", tamanho=_RESERVA, **ano
        )


def capturar_dia_1970(scraper: TJPAScraper, dest) -> None:
    """Samples do dia 01/01/1970, onde o índice põe a decisão sem data de julgamento, com as facetas.

    As duas origens, sem termo. Em ``dia_1970_julgamento_texto.json`` (por
    relevância) a data vem ``"1970-01-01"``; em ``dia_1970_julgamento_nulo.json``
    (pela publicação, da mais recente) vem ``null``, e o filtro conta as duas
    no mesmo dia (18/12/2026). As facetas (``data.facets``: relatores, órgãos,
    classes), que a subdivisão do dia acima do teto lê, ficam no sample.
    """
    dia: dict[str, Any] = {
        "data_julgamento_inicio": "1970-01-01",
        "data_julgamento_fim": "1970-01-01",
        "origem": ["tribunal de justiça do estado do pará", "turmas recursais dos juizados especiais"],
        "facetas": True,
    }
    _capture(scraper, dest, "", 1, "dia_1970_julgamento_texto.json", sort_by="relevancia", tamanho=_RESERVA, **dia)
    _capture(scraper, dest, "", 1, "dia_1970_julgamento_nulo.json", sort_by="datapublicacao", tamanho=_RESERVA, **dia)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
