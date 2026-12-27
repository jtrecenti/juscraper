"""Lê as respostas da pesquisa de jurisprudência do TJBA."""

from __future__ import annotations

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, texto_em_linhas
from juscraper.core.tabelas import coerce_iso_date_columns
from juscraper.schemas.cjsg import TipoDaDecisao, instancia_do_orgao

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "relator", "orgao_julgador", "instancia", "classe", "tipo_decisao",
    "data_publicacao", "ementa", "hash", "relator_id", "orgao_julgador_id",
    "classe_id", "inteiro_teor", "tipo_decisao_portal",
]

# O campo da API com o documento inteiro, em texto puro, pelo sistema de origem (``source``). Conferido em 24/12/2026
# contra o arquivo de ``/inteiroTeor/<hash>``. Os acórdãos do PJe (``"PJE"``) ficam de fora: neles, os dois campos
# trazem só o cabeçalho, a ementa e o acórdão, e o relatório e o voto vêm por ``baixar_acordaos``.
_CAMPO_DO_INTEIRO_TEOR = {
    "PROJUDI": "conteudo",
    "SAJ": "conteudo",
    # Sem ``conteudo`` nem ``hash``: conferido pelo fim do texto, que vai até a assinatura.
    "PJE_MONO": "ementa",
}


#: O tipo de cada rótulo nas páginas que a pasta da 0.7.0 guardou: sem o sistema de origem, a "monocrática" pode ser
#: do SAJ.
TIPOS_DA_PASTA_ANTIGA: dict[str, TipoDaDecisao | None] = {"ACORDAO": "acordao", "DECISAO_MONOCRATICA": None}


def _tipo_da_decisao(decisao: dict) -> TipoDaDecisao | None:
    """O tipo pelo rótulo do portal; ``None`` na "monocrática" do SAJ.

    Das 210 decisões do SAJ com esse rótulo olhadas em 24 e 25/12/2026, todas eram acórdãos (ver
    ``docs/condutas-dos-sistemas.md``). A amostra não prova que o sejam todas: o tipo fica vazio.
    """
    rotulo = decisao.get("tipoDecisao")
    if rotulo == "ACORDAO":
        return "acordao"
    return "monocratica" if rotulo == "DECISAO_MONOCRATICA" and decisao.get("source") != "SAJ" else None


def _inteiro_teor(decisao: dict, ementa: str | None) -> str | None:
    """O texto inteiro da decisão, um parágrafo por linha; ``None`` quando a API só traz parte dele."""
    campo = _CAMPO_DO_INTEIRO_TEOR.get(decisao.get("source") or "")
    if campo is None:
        return None
    # A ementa vem já lida: lida de novo, repetiria o aviso do campo que não é texto.
    texto = ementa if campo == "ementa" else campo_de_texto(decisao, campo, decisao.get("numeroProcesso"))
    return texto_em_linhas(texto) or None


def cjsg_parse(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das respostas GraphQL de ``cjsg_download``."""
    rows = []
    for page_data in resultados_brutos:
        # Defensive chain: TJBA's GraphQL can legitimately return ``null`` for
        # any intermediate container when a search hits zero results, mirroring
        # what TJMT does with ``AcordaoCollection: null``. ``.get(key, {})`` only
        # covers the missing-key case; ``or {}`` also normalizes explicit nulls.
        data = page_data.get("data") or {}
        filter_ = data.get("filter") or {}
        decisoes = filter_.get("decisoes") or []
        for d in decisoes:
            relator = d.get("relator") or {}
            orgao = d.get("orgaoJulgador") or {}
            classe = d.get("classe") or {}
            ementa = campo_de_texto(d, "ementa", d.get("numeroProcesso"))
            rows.append({
                "processo": d.get("numeroProcesso"),
                "relator": relator.get("nome"),
                "relator_id": relator.get("id"),
                "orgao_julgador": orgao.get("nome"),
                "orgao_julgador_id": orgao.get("id"),
                "instancia": instancia_do_orgao(orgao.get("nome")),
                "classe": classe.get("descricao"),
                "classe_id": classe.get("id"),
                "tipo_decisao": _tipo_da_decisao(d),
                "tipo_decisao_portal": d.get("tipoDecisao"),
                "data_publicacao": d.get("dataPublicacao"),
                "ementa": ementa,
                "hash": d.get("hash"),
                "inteiro_teor": _inteiro_teor(d, ementa),
            })

    df = pd.DataFrame(rows, columns=_COLUNAS)
    coerce_iso_date_columns(df, ["data_publicacao"], com_hora=True)
    return df
