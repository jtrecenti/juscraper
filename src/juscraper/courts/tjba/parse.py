"""Lê as respostas da pesquisa de jurisprudência do TJBA."""
import pandas as pd

from juscraper.common.texto import campo_de_texto, normalizar_texto, texto_em_linhas, traduzir_c1_cp1252
from juscraper.core.tabelas import coerce_iso_date_columns

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "relator", "orgao_julgador", "classe", "tipo_decisao",
    "data_publicacao", "ementa", "hash", "relator_id", "orgao_julgador_id",
    "classe_id", "inteiro_teor",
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


def _textos(decisao: dict) -> dict[str, str | None]:
    r"""``ementa`` e ``conteudo``, com as aspas e os travessões do windows-1252 no lugar dos controles C1 (``\x96``).

    Em 25/12/2026, numa amostra de decisões publicadas em março de vários anos, vinham com C1 117 de 381 ementas do SAJ
    e 4 de 797 do Projudi. Os códigos sem caractere no windows-1252, como o ``\x81``, ficam como vieram.
    """
    processo = decisao.get("numeroProcesso")
    lidos = {campo: campo_de_texto(decisao, campo, processo) for campo in ("ementa", "conteudo")}
    return {campo: texto and traduzir_c1_cp1252(texto) for campo, texto in lidos.items()}


def _inteiro_teor(decisao: dict, textos: dict[str, str | None]) -> str | None:
    """O texto inteiro da decisão, um parágrafo por linha; ``None`` quando a API só traz parte dele."""
    campo = _CAMPO_DO_INTEIRO_TEOR.get(decisao.get("source") or "")
    return texto_em_linhas(textos[campo]) or None if campo else None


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
            textos = _textos(d)
            rows.append({
                "processo": d.get("numeroProcesso"),
                "relator": relator.get("nome"),
                "relator_id": relator.get("id"),
                "orgao_julgador": orgao.get("nome"),
                "orgao_julgador_id": orgao.get("id"),
                "classe": classe.get("descricao"),
                "classe_id": classe.get("id"),
                "tipo_decisao": d.get("tipoDecisao"),
                "data_publicacao": d.get("dataPublicacao"),
                "ementa": normalizar_texto(textos["ementa"]),
                "hash": d.get("hash"),
                "inteiro_teor": _inteiro_teor(d, textos),
            })

    df = pd.DataFrame(rows, columns=_COLUNAS)
    coerce_iso_date_columns(df, ["data_publicacao"], com_hora=True)
    return df
