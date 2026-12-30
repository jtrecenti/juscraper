"""O que outros testes usam de ``test_cjsg_contract.py``, fora dele para não os acoplar."""

from urllib.parse import urlencode

import responses
from responses.matchers import urlencoded_params_matcher

from juscraper.courts.tjrs.download import LISTAS
from tests._helpers import load_sample

BASE = "https://www.tjrs.jus.br/buscas/jurisprudencia/ajax.php"


def _inner_params(  # noqa: PLR0913 - assinatura de um parâmetro por campo do payload
    pesquisa: str,
    pagina: int,
    *,
    classe: str = "-1",
    assunto: str = "-1",
    orgao_julgador: str = "-1",
    relator: str = "-1",
    data_julgamento_inicio: str = "",
    data_julgamento_fim: str = "",
    data_publicacao_inicio: str = "",
    data_publicacao_fim: str = "",
    tipo_processo: str = "-1",
    secao: str | None = None,
    conteudo_busca: str = "ementa_completa",
    numero_processo: str = "",
) -> dict:
    payload = {
        "aba": "jurisprudencia",
        "realizando_pesquisa": "1",
        "pagina_atual": str(pagina),
        "start": "0",
        "q_palavra_chave": pesquisa,
        "conteudo_busca": conteudo_busca,
        "filtroComAExpressao": "",
        "filtroComQualquerPalavra": "",
        "filtroSemAsPalavras": "",
        "filtroTribunal": "-1",
        "filtroRelator": relator,
        "filtroOrgaoJulgador": orgao_julgador,
        "filtroTipoProcesso": tipo_processo,
        "filtroClasseCnj": classe,
        "assuntoCnj": assunto,
        "data_julgamento_de": data_julgamento_inicio,
        "data_julgamento_ate": data_julgamento_fim,
        "filtroNumeroProcesso": numero_processo,
        "data_publicacao_de": data_publicacao_inicio,
        "data_publicacao_ate": data_publicacao_fim,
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
    if secao:
        # Nomes das caixas de seção do formulário de busca do TJRS.
        campo = {"civel": "filtroSecaoCivel", "crime": "filtroSecaoCrime"}[secao]
        payload[campo] = secao
    return payload


def _form_payload(pesquisa: str, pagina: int, **kwargs) -> dict:
    return {
        "action": "consultas_solr_ajax",
        "metodo": "buscar_resultados",
        "parametros": urlencode(_inner_params(pesquisa, pagina, **kwargs), doseq=True),
    }


def _add_page(pesquisa: str, pagina: int, sample_path: str, **kwargs) -> None:
    responses.add(
        responses.POST,
        BASE,
        body=load_sample("tjrs", sample_path),
        status=200,
        content_type="application/json",
        match=[urlencoded_params_matcher(_form_payload(pesquisa, pagina, **kwargs), allow_blank=True)],
    )


def _add_listas() -> None:
    """As listas do formulário que levam o nome ao código, com as respostas gravadas do portal."""
    for metodo, id_tribunal in dict.fromkeys(pedido for pedidos in LISTAS.values() for pedido in pedidos):
        responses.add(
            responses.POST, BASE, body=load_sample("tjrs", f"cjsg/lista_{metodo}_{id_tribunal}.json"),
            match=[
                urlencoded_params_matcher(
                    {"action": "consultas_solr_ajax", "metodo": metodo, "id_tribunal": id_tribunal}
                )
            ],
        )
