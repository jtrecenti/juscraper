"""Capture cjsg samples for TJRN.

Run from repo root::

    python -m tests.fixtures.capture.tjrn

``python -m tests.fixtures.capture.tjrn opcoes`` grava só ``opcoes_<filtro>.json``,
as listas de opções do formulário, só com o nome de cada opção.

Saves raw JSON responses (Elasticsearch) under
``tests/tjrn/samples/cjsg/``. Truncates long ``inteiro_teor`` blobs
on each hit, except in the ``inteiro_teor_completo_*`` and ``relator_saj_*``
samples, which :func:`capturar_textos_inteiros` records with one decision each.
"""
import json
import logging
import sys

import requests

from juscraper.courts.tjrn.download import BASE_URL, CATALOGOS_URL, build_cjsg_payload
from juscraper.courts.tjrn.schemas import Decisoes, InputCJSGTJRN

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# Heavy fields on each hit: truncate to keep samples small while preserving
# structure. The full text is covered by ``inteiro_teor_completo_*``.
_HIT_TRUNCATE = {"inteiro_teor": 500}


def _minify(raw: bytes) -> bytes:
    data = json.loads(raw)
    for hit in data.get("hits", {}).get("hits", []) or []:
        src = hit.get("_source", {}) or {}
        truncar_campos(src, _HIT_TRUNCATE)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(
    session: requests.Session, dest, pesquisa: str, pagina: int, filename: str, **filtros,
) -> None:
    payload = build_cjsg_payload(InputCJSGTJRN(pesquisa=pesquisa, **filtros), page=pagina)
    response = session.post(BASE_URL, json=payload, timeout=30)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content))
    logger.info("[tjrn] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJRN."""
    dest = samples_dir_for("tjrn", "cjsg")
    session = sessao_de_captura()

    _capture(session, dest, "dano moral", 1, "results_normal_page_01.json")
    _capture(session, dest, "dano moral", 2, "results_normal_page_02.json")
    _capture(session, dest, "mandado de seguranca", 1, "single_page.json")
    _capture(session, dest, "juscraper_probe_zero_hits_xyzqwe", 1, "no_results.json")
    # Um sample por valor do filtro ``decisoes``. So os acordaos tem ementa, e
    # ``pesquisa`` busca na ementa: monocraticas e sentencas vem sem termo,
    # recortadas por periodo de julgamento.
    periodo = {"data_julgamento_inicio": "01-11-2026", "data_julgamento_fim": "20-11-2026"}
    _capture(session, dest, "dano moral", 1, "decisoes_acordao.json", decisoes="Acórdão")
    _capture(session, dest, "", 1, "decisoes_decisao.json", decisoes="Decisão", **periodo)
    _capture(session, dest, "", 1, "decisoes_sentenca.json", decisoes="Sentença", **periodo)
    # Um sample por valor do filtro ``jurisdicoes``: "TJ" traz camaras e pleno do
    # Tribunal de Justica; "TR", Turmas Recursais e Turma de Uniformizacao.
    _capture(session, dest, "dano moral", 1, "jurisdicoes_tj.json", jurisdicoes="TJ")
    _capture(session, dest, "dano moral", 1, "jurisdicoes_tr.json", jurisdicoes="TR")
    # ``sistema="SAJ"`` traz so processos do SAJ (a maioria das buscas e do PJe).
    _capture(session, dest, "dano moral", 1, "sistema_saj.json", sistema="SAJ")
    # ``grau="1"`` traz so decisoes de 1o grau, que nao tem ementa: vai sem termo.
    _capture(session, dest, "", 1, "grau_1.json", grau="1", **periodo)
    # ``buscar_em="inteiro_teor"``: o termo vai no campo ``inteiro_teor`` do
    # payload, que monocraticas e sentencas tem (ao contrario da ementa).
    _capture(
        session, dest, "dano moral", 1, "inteiro_teor_sentenca.json",
        buscar_em="inteiro_teor", decisoes="Sentença",
    )
    capturar_dia_sem_data(session, dest)
    capturar_textos_inteiros(session, dest)
    capturar_opcoes(session, dest)


def so_os_nomes(raw: bytes) -> bytes:
    """A lista de opções sem os outros campos de cada item, que o raspador não lê."""
    dados = json.loads(raw)
    for hit in dados["hits"]["hits"]:
        hit["_source"] = {"nome": hit["_source"].get("nome")}
    return json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def capturar_opcoes(session: requests.Session, dest) -> None:
    """Grava ``opcoes_<filtro>.json``, a lista que o formulário oferece para cada filtro pelo nome."""
    for filtro, url in CATALOGOS_URL.items():
        response = session.get(url, timeout=30)
        response.raise_for_status()
        dump(dest / f"opcoes_{filtro}.json", so_os_nomes(response.content))
        logger.info("[tjrn] wrote opcoes_%s.json", filtro)


# Uma decisão de cada tipo, pelo número do processo e pelo ``id_documento_teor``.
# Escolhidas à mão em 22/12/2026: sem dado sensível e sem nome de parte ou de
# advogado que o extrator deixe passar no texto corrido. Ao trocar uma, leia o
# sample inteiro antes de commitar. A monocrática traz o brasão em base64 e o XML
# do Word num comentário; a do SAJ, o texto sem quebra de linha no código-fonte.
_TEXTOS_INTEIROS: dict[str, tuple[str, Decisoes, str]] = {
    "acordao_pje": ("08235835420188205001", "Acórdão", "43435355"),
    "acordao_saj": ("20120028287", "Acórdão", "1189874"),
    "decisao": ("08270867020268200000", "Decisão", "43425274"),
    "sentenca": ("08665350920228205001", "Sentença", "208249803"),
}

# Uma decisão de 2º grau do SAJ por lugar em que o texto diz o relator (#1275), além da marcação
# ``<nmRelator>`` do ``inteiro_teor_completo_acordao_saj``. Escolhidas à mão em 23/12/2026, entre as mais curtas.
_RELATOR_SAJ: dict[str, tuple[str, Decisoes, str]] = {
    "cabecalho": ("20120045991", "Decisão", "808016"),
    "cabecalho_com_hifen": ("20060073623", "Decisão", "83878"),  # "Relator - Juiz FULANO", das decisões antigas
    "assinatura": ("20110125193", "Acórdão", "629539"),
    "sem_relator": ("20040030037", "Decisão", "1588452"),  # ato ordinatório da Presidência
}


def capturar_textos_inteiros(session: requests.Session, dest) -> None:
    """Grava ``inteiro_teor_completo_<tipo>.json`` e ``relator_saj_<caso>.json``: uma decisão por arquivo, sem cortes.

    ``hits.total`` fica como veio, com todas as decisões do processo: pode ser maior que 1.
    """
    escolhidas = {
        **{f"inteiro_teor_completo_{nome}": decisao for nome, decisao in _TEXTOS_INTEIROS.items()},
        **{f"relator_saj_{nome}": decisao for nome, decisao in _RELATOR_SAJ.items()},
    }
    for nome, (numero, decisoes, id_teor) in escolhidas.items():
        payload = build_cjsg_payload(InputCJSGTJRN(pesquisa="", numero_processo=numero, decisoes=decisoes), page=1)
        response = session.post(BASE_URL, json=payload, timeout=30)
        response.raise_for_status()
        dados = response.json()
        hits = [hit for hit in dados["hits"]["hits"] if str(hit["_source"]["id_documento_teor"]) == id_teor]
        if len(hits) != 1:
            raise RuntimeError(f"[tjrn] {nome}: {len(hits)} decisões com id_documento_teor={id_teor}; esperava 1")
        dados["hits"]["hits"] = hits
        filename = f"{nome}.json"
        dump(dest / filename, json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        logger.info("[tjrn] wrote %s", filename)


def capturar_dia_sem_data(session: requests.Session, dest) -> None:
    """Grava ``dia_1899_sem_data.json``: a página 1 do dia 30/12/1899, sem termo.

    É como o índice grava a data que falta nas decisões do SAJ: as três datas
    (``dt_assinatura_teor``, ``dt_assinatura_ementa`` e ``dt_publicacao``) em
    1899-12-30 (388 decisões em 20/12/2026). O filtro vai em ``DD-MM-AAAA``,
    como o raspador o manda.
    """
    _capture(
        session, dest, "", 1, "dia_1899_sem_data.json",
        data_julgamento_inicio="30-12-1899", data_julgamento_fim="30-12-1899",
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] == ["opcoes"]:
        capturar_opcoes(sessao_de_captura(), samples_dir_for("tjrn", "cjsg"))
    else:
        main()
