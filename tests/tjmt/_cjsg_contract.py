"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

import json

import responses
from responses.matchers import query_param_matcher

from tests._helpers import load_sample

# Os samples da busca foram capturados com quantidade=1 (tests/fixtures/capture/tjmt.py): a página 1 de
# uma busca de várias páginas tem de trazer o tamanho pedido, e por isso os testes pedem 1 por página.
TAMANHO_DOS_SAMPLES = 1


API_URL = "https://hellsgate.tjmt.jus.br/jurisprudencia/consulta"


def _params(  # noqa: PLR0913 - assinatura de um parâmetro por campo do payload
    pesquisa: str,
    pagina: int,
    *,
    tamanho_pagina: int = 10,
    tipo_consulta: str = "Acordao",
    data_publicacao_inicio: str = "",
    data_publicacao_fim: str = "",
    relator: str = "",
    orgao_julgador: str = "",
    tipo_processo: str = "",
    classe: str = "",
    thesaurus: bool = False,
) -> dict:
    params = {
        "indicePagina": str(pagina - 1),
        "quantidadePagina": str(tamanho_pagina),
        "tipoConsulta": "1" if tipo_consulta == "Acordao" else "2",
        "termoDeBusca": pesquisa,
        "tipoBusca": "1",
        "OrdenarPor": "Relevancia",
        "Decrescente": "true",
        "thesaurus": str(thesaurus).lower(),
        "exibirArquivados": "true",
    }
    if relator:
        params["fqRelator"] = relator.upper()
    if orgao_julgador:
        params["fqOrgaoJulgador"] = orgao_julgador.upper()
    if tipo_processo:
        params["tipoProcesso"] = {"Criminal": "1", "Civel": "2", "Cível": "2"}[tipo_processo]
    if classe:
        params["fqTipoProcesso"] = classe.upper()
    if data_publicacao_inicio:
        params["periodoDataDe"] = data_publicacao_inicio
    if data_publicacao_fim:
        params["periodoDataAte"] = data_publicacao_fim
    return params


def _add_page(pesquisa: str, pagina: int, sample_path: str, **kwargs) -> None:
    body = json.loads(load_sample("tjmt", sample_path))
    responses.add(
        responses.GET,
        API_URL,
        json=body,
        status=200,
        content_type="application/json",
        match=[
            query_param_matcher(_params(pesquisa, pagina, **kwargs)),
        ],
    )
