"""Lê os registros da pesquisa de jurisprudência do TJDFT."""
import pandas as pd

from juscraper.common.texto import normalizar_texto
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, coerce_iso_date_columns, tabela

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
    "inteiro_teor",
]


def cjsg_parse(resultados_brutos: list) -> list[dict]:
    """Uma linha por registro da API, com as chaves de :data:`_RENOMEAR` renomeadas.

    A ``ementa`` passa por :func:`normalizar_texto`, e o ``inteiroTeor`` da API
    sai em ``inteiro_teor``, por :func:`_texto_em_linhas`. O código em texto
    (``codigo*``) sai em ``int``, por :func:`_valor`.
    """
    return [_linha(item) for item in resultados_brutos]


def _linha(item: dict) -> dict:
    linha = {
        _RENOMEAR.get(chave, chave): _valor(chave, valor) for chave, valor in item.items() if chave != "inteiroTeor"
    }
    linha["inteiro_teor"] = _texto_em_linhas(item.get("inteiroTeor"))
    return linha


def _valor(chave: str, valor: object) -> object:
    """``valor`` da ``chave`` na linha: a ``ementa`` normalizada e o código em texto (``"198"``) em ``int``.

    A API manda o ``codigoClasseCnj`` ora em número, ora em texto, na mesma
    resposta (em 24/12/2026, na busca "enfiteuse", 9 dos 13 acórdãos em texto), e
    ``df.codigoClasseCnj == 198`` perderia as linhas em texto.
    """
    if chave == "ementa":
        return normalizar_texto(valor)
    if chave.startswith("codigo") and isinstance(valor, str) and valor.isdecimal():
        return int(valor)
    return valor


def _texto_em_linhas(texto: str | None) -> str | None:
    """``texto`` sem as linhas vazias e com os espaços de cada linha colapsados; ``None`` sem texto.

    A API manda o ``inteiroTeor`` em texto puro (em 24/12/2026, nenhum de cerca
    de 200 registros trazia HTML): o acórdão com um parágrafo por linha, entre
    linhas só de espaços, e a monocrática numa linha só. Por isso não passa por
    :func:`~juscraper.common.texto.html_para_texto`, que apagaria o que parece
    tag, como ``<https://...>``, e decodificaria ``&sect``.
    """
    if not texto:
        return None
    linhas = (" ".join(linha.split()) for linha in normalizar_texto(texto).split("\n"))
    return "\n".join(linha for linha in linhas if linha) or None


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
    # O código que falta (a monocrática sem ``codigoClasseCnj``) faria a coluna virar ``float``, ou ``object`` na
    # página em que falta em todos; com a ``retomada``, as páginas se juntam uma a uma e a coluna sairia ``object``.
    for coluna in df.columns:
        valores = df[coluna]
        numerica = pd.api.types.is_numeric_dtype(valores) and not pd.api.types.is_bool_dtype(valores)
        if coluna.startswith("codigo") and (numerica or valores.isna().all()):
            df[coluna] = valores.astype("Int64")
    return df
