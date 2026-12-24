"""Capture cjsg samples for TJMT.

Run from repo root::

    python -m tests.fixtures.capture.tjmt
"""
import json
import logging

import requests

from juscraper.courts.tjmt.download import PRODUCTION_API_URL, _build_params, _filtros_da_api, _to_end_of_day
from juscraper.courts.tjmt.schemas import InputCJSGTJMT, TipoConsulta, TipoProcesso

from ._util import dump, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# ``documento`` traz o acórdão inteiro (``inteiro_teor``), ~56 KB por acórdão, e ``conteudo``, a ementa
# (``ementa``) ou, nas monocráticas, a decisão inteira. Só as amostras com ``truncar=True`` os cortam; nelas,
# os 500 caracteres de ``documento`` são só o começo do HTML, e ``inteiro_teor`` sai vazio. O texto inteiro
# fica nas demais: os acórdãos de ``results_normal_page_01``, ``filtro_classe`` e ``filtro_classe_com_virgula``,
# e as monocráticas de ``single_page`` e ``class_sigla_unavailable``.
_TRUNCAR = {"documento": 500, "conteudo": 1500}


def _minify(raw: bytes) -> bytes:
    """Corta os textos longos de cada resultado, para o sample com muitos resultados."""
    data = json.loads(raw)
    for item in data["value"]["resultados"]:
        truncar_campos(item, _TRUNCAR)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _capture(  # noqa: PLR0913 - um parâmetro por filtro do portal
    session: requests.Session,
    dest,
    pesquisa: str,
    pagina: int,
    filename: str,
    *,
    tipo_consulta: TipoConsulta = "Acordao",
    quantidade: int = 10,
    data_publicacao_inicio: str | None = None,
    data_publicacao_fim: str | None = None,
    relator: str | None = None,
    orgao_julgador: str | None = None,
    tipo_processo: TipoProcesso | None = None,
    classe: str | list[str] | None = None,
    thesaurus: bool = False,
    truncar: bool = False,
) -> None:
    # As datas já em ISO, como ``apply_input_pipeline_search`` as entrega ao download.
    inp = InputCJSGTJMT(
        pesquisa=pesquisa,
        tipo_consulta=tipo_consulta,
        tamanho_pagina=quantidade,
        data_publicacao_inicio=data_publicacao_inicio,
        data_publicacao_fim=data_publicacao_fim,
        relator=relator,
        orgao_julgador=orgao_julgador,
        tipo_processo=tipo_processo,
        classe=classe,
        thesaurus=thesaurus,
    )
    params = _build_params(
        inp,
        _filtros_da_api(inp),
        pagina=pagina - 1,
        inicio=data_publicacao_inicio,
        fim=_to_end_of_day(data_publicacao_fim),
    )
    response = session.get(f"{PRODUCTION_API_URL}/consulta", params=params, timeout=60)
    response.raise_for_status()
    dump(dest / filename, _minify(response.content) if truncar else response.content)
    logger.info("[tjmt] wrote %s", filename)


def main() -> None:
    """Capture cjsg JSON samples for TJMT."""
    dest = samples_dir_for("tjmt", "cjsg")
    session = sessao_de_captura()

    _capture(
        session,
        dest,
        "dano moral",
        1,
        "results_normal_page_01.json",
        tipo_consulta="Acordao",
        quantidade=1,
    )
    _capture(
        session,
        dest,
        "dano moral",
        1,
        "single_page.json",
        tipo_consulta="DecisaoMonocratica",
        quantidade=1,
    )
    _capture(
        session,
        dest,
        "habeas corpus",
        1,
        "class_sigla_unavailable.json",
        tipo_consulta="DecisaoMonocratica",
        quantidade=3,
    )
    _capture(
        session,
        dest,
        "dano moral",
        1,
        "filtro_classe.json",
        quantidade=2,
        data_publicacao_inicio="2025-03-10",
        data_publicacao_fim="2025-03-10",
        classe="Apelação Cível",
    )
    _capture(
        session,
        dest,
        "suspeição",
        1,
        "filtro_classe_com_virgula.json",
        quantidade=2,
        classe=["Exceção de Incompetência, Suspeição e Impedimento"],
    )
    # Contrato do auto_chunk: 20 acórdãos de dias diferentes, filtrados por
    # data de publicação pelo portal de mentira.
    _capture(
        session,
        dest,
        "dano moral",
        1,
        "janela_publicacao.json",
        quantidade=20,
        data_publicacao_inicio="2025-03-10",
        data_publicacao_fim="2025-03-21",
        truncar=True,
    )
    _capture(
        session,
        dest,
        "juscraper_probe_zero_hits_xyzqwe",
        1,
        "no_results.json",
        quantidade=1,
    )
    capturar_publicacao_sem_data(session, dest)


def capturar_publicacao_sem_data(session: requests.Session, dest) -> None:
    """Grava ``monocraticas_publicacao_0001.json``: monocráticas com ``dataPublicacao`` 0001-01-01.

    É como a API grava a publicação que falta (2.620 monocráticas sem termo em
    29/11/2026); o filtro de publicação no próprio dia as alcança.
    """
    _capture(
        session,
        dest,
        "",
        1,
        "monocraticas_publicacao_0001.json",
        tipo_consulta="DecisaoMonocratica",
        quantidade=3,
        data_publicacao_inicio="0001-01-01",
        data_publicacao_fim="0001-01-01",
        truncar=True,
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
