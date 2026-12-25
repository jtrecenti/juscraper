"""Capture cjsg samples for TJMT.

Run from repo root::

    python -m tests.fixtures.capture.tjmt                         # tudo
    python -m tests.fixtures.capture.tjmt consulta_processual     # só a Consulta Processual
"""
import json
import logging
import sys
import time

import requests

from juscraper.core.download import tem_cabecalho_pdf
from juscraper.courts.tjmt.acordao import AUTOS_POR_PEDIDO, CONSULTA_URL
from juscraper.courts.tjmt.download import PRODUCTION_API_URL, _build_params, _filtros_da_api, _to_end_of_day
from juscraper.courts.tjmt.schemas import InputCJSGTJMT, TipoConsulta, TipoProcesso

from ._util import dump, request_fn_da_sessao, samples_dir_for, sessao_de_captura, truncar_campos

logger = logging.getLogger(__name__)

# ``documento`` traz o acórdão inteiro (``inteiro_teor``), ~56 KB por acórdão, e ``conteudo``, a ementa
# (``ementa``) ou, nas monocráticas, a decisão inteira. Só as amostras com ``truncar=True`` os cortam; nelas,
# os 500 caracteres de ``documento`` são a imagem do brasão, em base64, e ``inteiro_teor`` sai vazio. O texto
# inteiro fica nas demais (``_TJMT_TEXTOS_INTEIROS`` em ``tests/test_ementa_paragrafos.py``).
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


# A primeira monocrática de ``cjsg/monocraticas_publicacao_0001.json``, que a jurisprudência manda sem texto.
PROCESSO_DA_CONSULTA = "10148777820198110001"
ID_DA_CONSULTA = 84541950

# O que o raspador lê das respostas. O resto fica de fora do sample: traz CPF, filiação e nascimento das partes.
_CAMPOS_DOS_AUTOS = ("numeroUnico", "codigoProcesso", "idInstancia")
_CAMPOS_DO_DOCUMENTO = ("idDocumento", "chaveAcesso", "sigiloso")


def _so(item: dict, campos: tuple[str, ...]) -> dict:
    return {campo: item[campo] for campo in campos}


def capturar_consulta_processual() -> None:
    """Grava ``consulta_processual/``: os autos, os documentos, o PDF (fictício), a chave inexistente e o bloqueio."""
    dest = samples_dir_for("tjmt", "consulta_processual")
    session = sessao_de_captura()
    request_fn = request_fn_da_sessao(session)

    def pedir(caminho: str, **params: str | int) -> requests.Response:
        time.sleep(1)
        return request_fn("GET", f"{CONSULTA_URL}/{caminho}", params=params)

    def gravar_json(nome: str, corpo: dict) -> None:
        dump(dest / nome, json.dumps(corpo, ensure_ascii=False, indent=1).encode("utf-8"))

    busca = {"Skip": 0, "Take": AUTOS_POR_PEDIDO}
    autos = pedir("ProcessosJudiciais/v2", **busca, numeroUnico=PROCESSO_DA_CONSULTA).json()
    autos["itens"] = [_so(item, _CAMPOS_DOS_AUTOS) for item in autos["itens"]]
    gravar_json("autos.json", autos)
    gravar_json("autos_inexistentes.json", pedir("ProcessosJudiciais/v2", **busca, numeroUnico="0" * 20).json())

    codigo = next(item["codigoProcesso"] for item in autos["itens"] if item["idInstancia"] == 2)
    detalhe = pedir(f"ProcessosJudiciais/{PROCESSO_DA_CONSULTA}/{codigo}").json()
    eventos = [
        {"documentos": [_so(documento, _CAMPOS_DO_DOCUMENTO) for documento in evento["documentos"] or []]}
        for evento in detalhe["eventos"]
    ]
    gravar_json("documentos.json", {"codigoProcesso": codigo, "eventos": eventos})

    chave = next(d["chaveAcesso"] for e in eventos for d in e["documentos"] if d["idDocumento"] == ID_DA_CONSULTA)
    pasta = f"DocumentosProcessosJudiciais/{PROCESSO_DA_CONSULTA}/{codigo}/documentos"
    pdf = pedir(f"{pasta}/{chave}").content
    if not tem_cabecalho_pdf(pdf):
        raise RuntimeError(f"consulta_processual/decisao.pdf: a resposta mudou ({pdf[:60]!r})")
    dump(dest / "decisao.pdf", pdf)
    # O firewall do portal recusa 100 autos por pedido com a página "Acesso Negado".
    time.sleep(1)
    cem_autos: dict[str, str | int] = {"Skip": 0, "Take": 100, "numeroUnico": PROCESSO_DA_CONSULTA}
    negado = session.get(f"{CONSULTA_URL}/ProcessosJudiciais/v2", params=cem_autos, timeout=60)
    if negado.status_code != 403:
        raise RuntimeError(f"consulta_processual/acesso_negado.html: HTTP {negado.status_code}, e não 403")
    dump(dest / "acesso_negado.html", negado.content)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if sys.argv[1:] != ["consulta_processual"]:
        main()
    capturar_consulta_processual()
