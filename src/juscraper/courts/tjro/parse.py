"""Lê as respostas da pesquisa de jurisprudência do TJRO."""

from __future__ import annotations

from juscraper.common.cnj import format_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.tabelas import coerce_iso_date_columns
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao, instancia_do_orgao

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "tipo", "tipo_decisao", "classe", "orgao_julgador", "orgao_julgador_colegiado", "instancia",
    "relator", "assunto", "data_julgamento", "data_publicacao", "ementa", "inteiro_teor",
    "grau_jurisdicao", "sistema_origem",
    "id_processo", "id_processo_documento", "id_documento_principal", "id_documento",
]
# Ids inteiros que o portal manda nulos em parte dos documentos (``id_documento_principal`` só vem na ementa e no
# voto): inteiros com valor ausente, e não ``float``, para servirem de chave na junção. Cada ``sistema_origem``
# numera os seus: o ``_id`` do portal (``id_documento``) leva o sistema no fim.
_IDS = ["id_processo", "id_processo_documento", "id_documento_principal"]


def _instancia(source: dict) -> Instancia | None:
    """De quem é a decisão, pelo órgão colegiado; ``None`` no 1º grau.

    O ``grau_jurisdicao`` separa só o 1º grau: em 26/12/2026, valia 2 também nas turmas recursais, e 1 nas sentenças,
    que vêm sem o órgão colegiado e com a vara ou o juizado em ``ds_orgao_julgador``.
    """
    instancia = instancia_do_orgao(source.get("ds_orgao_julgador_colegiado") or source.get("ds_orgao_julgador"))
    return instancia if instancia == "turma_recursal" or str(source.get("grau_jurisdicao")) == "2" else None


#: ``tipo`` -> ``tipo_decisao``. A ementa, o voto e o relatório são partes do julgamento, em linhas à parte.
_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {
    "ACÓRDÃO": "acordao", "SENTENÇA": "sentenca", "EMENTA": "ementa", "RELATÓRIO": "relatorio",
    "VOTO": "voto", "VOTO VENCEDOR": "voto",
}


def _tipo_da_decisao(source: dict) -> TipoDaDecisao | None:
    """O tipo pelo ``tipo`` do documento; a "DECISÃO" é monocrática no 2º grau, e do juiz no 1º."""
    if source.get("tipo") != "DECISÃO":
        return _TIPO_DO_ROTULO.get(source.get("tipo"))
    grau = str(source.get("grau_jurisdicao"))
    # O grau vale para a decisão sem o órgão, que ``_instancia`` não situa.
    if grau == "2" or _instancia(source):
        return "monocratica"
    return "decisao_primeiro_grau" if grau == "1" else None


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por documento das respostas JSON da API.

    Args:
        resultados_brutos: Respostas JSON, uma por página.
    """
    registros = []
    for response in resultados_brutos:
        hits = response.get("hits", {}).get("hits", [])
        for hit in hits:
            source = hit.get("_source", {})
            # O portal manda o corpo de cada tipo no mesmo campo: a ementa no tipo
            # ``EMENTA`` e o documento inteiro nos demais (medido em 24/12/2026).
            texto = html_para_texto(campo_de_texto(source, "ds_modelo_documento", source.get("nr_processo")))
            e_ementa = source.get("tipo") == "EMENTA"
            registros.append({
                "processo": source.get("nr_processo"),
                "tipo": source.get("tipo"),
                "tipo_decisao": _tipo_da_decisao(source),
                "classe": source.get("ds_classe_judicial"),
                "orgao_julgador": source.get("ds_orgao_julgador"),
                "orgao_julgador_colegiado": source.get("ds_orgao_julgador_colegiado"),
                "instancia": _instancia(source),
                "relator": source.get("ds_nome"),
                "assunto": source.get("ds_assunto_trf"),
                "data_julgamento": source.get("dtjulgamento"),
                "data_publicacao": source.get("dtpublicacao"),
                "grau_jurisdicao": source.get("grau_jurisdicao"),
                "sistema_origem": source.get("sistema_origem"),
                "ementa": texto if e_ementa else None,
                "inteiro_teor": None if e_ementa else texto,
                # Chave do documento no índice. O portal indexa algumas decisões duas
                # vezes, com conteúdo igual: só esta coluna e ``id_processo_documento``
                # distinguem as linhas.
                "id_documento": hit.get("_id"),
                **{coluna: source.get(coluna) for coluna in _IDS},
            })

    df = pd.DataFrame(registros, columns=_COLUNAS)
    coerce_iso_date_columns(df, ["data_julgamento", "data_publicacao"], com_hora=True)
    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))
    # Id que não for número sai vazio, como a data fora do formato, sem derrubar a página.
    for coluna in _IDS:
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce").astype("Int64")
    return df
