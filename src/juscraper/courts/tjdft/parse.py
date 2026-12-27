"""Lê os registros da pesquisa de jurisprudência do TJDFT."""

from __future__ import annotations

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, texto_em_linhas
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, coerce_iso_date_columns, tabela
from juscraper.schemas.cjsg import TipoDaDecisao, instancia_do_orgao

# Chaves da API com nome canonico no projeto (refs #12). As demais passam como
# vem: ``codigoClasseCnj``, por exemplo, e o codigo da classe, nao o nome que
# ``classe`` traz nos outros tribunais.
_RENOMEAR = {
    "nomeRelator": "relator",
    "descricaoOrgaoJulgador": "orgao_julgador",
    "dataJulgamento": "data_julgamento",
    "dataPublicacao": "data_publicacao",
}

# Colunas da busca sem resultado. Com resultados, saem todas as chaves da API,
# que o parser repassa; sem resultado, não há registro de onde lê-las, e saem
# só as canônicas, que todo registro traz, a ``data_hora_publicacao``, lida de ``data_publicacao``, e o
# ``inteiro_teor``, que toda linha tem, vazio quando a API não traz o ``inteiroTeor``.
_COLUNAS_CANONICAS = [
    "processo", "relator", "orgao_julgador", "data_julgamento", "data_publicacao", "data_hora_publicacao", "ementa",
    "instancia", "tipo_decisao", "inteiro_teor",
]


def cjsg_parse(resultados_brutos: list) -> list[dict]:
    """Uma linha por registro da API, com as chaves de :data:`_RENOMEAR` renomeadas.

    O ``inteiroTeor`` da API sai em ``inteiro_teor``, por :func:`texto_em_linhas` (``None`` sem texto, e
    também, com aviso, quando o valor não é texto: :func:`campo_de_texto`). A
    API o manda em texto puro (em 24/12/2026, nenhum de cerca de 200 registros
    trazia HTML): o acórdão com um parágrafo por linha, entre linhas só de
    espaços, e a monocrática numa linha só.
    """
    return [_linha(item) for item in resultados_brutos]


_TIPO_DA_SUBBASE: dict[object, TipoDaDecisao] = {
    "decisoes-monocraticas": "monocratica", "decisoes-presidencia": "decisao_presidencia",
}


def _tipo_da_decisao(item: dict) -> TipoDaDecisao | None:
    """O tipo pela base da API, que separa as decisões da Presidência das monocráticas."""
    return "acordao" if item.get("base") == "acordaos" else _TIPO_DA_SUBBASE.get(item.get("subbase"))


def _linha(item: dict) -> dict:
    linha = {
        _RENOMEAR.get(chave, chave): valor for chave, valor in item.items() if chave != "inteiroTeor"
    }
    # Pelo órgão, e não pelo ``turmaRecursal`` da API: em 26/12/2026, ele faltava nas 106 monocráticas vistas e vinha
    # ``False`` num acórdão das "TURMAS RECURSAIS REUNIDAS".
    linha["instancia"] = instancia_do_orgao(item.get("descricaoOrgaoJulgador"))
    linha["tipo_decisao"] = _tipo_da_decisao(item)
    inteiro_teor = campo_de_texto(item, "inteiroTeor", item.get("processo"))
    linha["inteiro_teor"] = texto_em_linhas(inteiro_teor) or None
    return linha


def cjsg_tabela(registros: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``: :func:`cjsg_parse` com as datas convertidas.

    A API grava o instante em UTC (``2026-11-14T00:56:36.000Z``), e a data sai no
    horário de Brasília. ``dataPublicacao`` traz às vezes a hora, que sai em
    ``data_hora_publicacao``; ``dataJulgamento`` é a meia-noite de Brasília, sem
    hora a guardar. Os códigos (``codigo*``) saem em ``Int64``, vazios onde a
    API não os traz. A busca sem resultado traz só as colunas canônicas.
    """
    df = tabela(cjsg_parse(registros), _COLUNAS_CANONICAS)
    coerce_iso_date_columns(df, ["data_julgamento"], com_hora=True)
    coerce_iso_date_and_datetime_columns(df, ["data_publicacao"])
    # A API manda o ``codigoClasseCnj`` ora em número, ora em texto, na mesma resposta (em 24/12/2026, na busca
    # "enfiteuse", 9 dos 13 acórdãos em texto), e ``df.codigoClasseCnj == 198`` perderia as linhas em texto; a
    # monocrática sem o código faria a coluna virar ``float``. Código que não for número sai vazio, como no TJRO.
    for coluna in [coluna for coluna in df.columns if coluna.startswith("codigo")]:
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce").astype("Int64")
    return df
