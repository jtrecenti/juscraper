"""Parse raw results from the TJES jurisprudence search."""
import pandas as pd

from juscraper.core.parse_utils import coerce_date_columns, normalizar_colunas_texto

# Source field name in the Solr response -> canonical output column name.
_FIELD_RENAMES = {
    "nr_processo": "processo",
    "magistrado": "relator",
    "classe_judicial": "classe",
    "assunto_principal": "assunto",
}

# Os cores legados guardam os mesmos dados sob outros nomes. Campo de origem ->
# coluna canonica, por core (``core_used`` da resposta).
_CAMPOS_POR_CORE_LEGADO = {
    "legado": {
        "numero_processo_legado": "processo",
        "conteudo_decisao_html": "ementa",
        "nome_desembargador": "relator",
        "orgao_julgador": "orgao_julgador",
        "data_julgamento": "data_julgamento",
        "data_publicacao": "data_publicacao",
        "id": "id",
        "conteudo_decisao_completa_html": "acordao",
    },
    "turma_recursal_legado": {
        "num_processo": "processo",
        "cont_ementa": "ementa",
        "nome_juiz": "relator",
        "orgao_julgador": "orgao_julgador",
        "classe_processo": "classe",
        "data_julgamento": "data_julgamento",
        "id": "id",
    },
}

# Campos que só um dos cores atuais traz, somados aos campos padrão. Core ->
# {campo de origem: coluna}.
_CAMPOS_SO_DO_CORE = {
    "pje1g": {"comarca": "comarca", "id_comarca": "id_comarca"},
}

_MAIN_FIELDS = [
    "processo",
    "ementa",
    "relator",
    "orgao_julgador",
    "classe",
    "classe_judicial_sigla",
    "assunto",
    "jurisdicao",
    "competencia",
    "dt_juntada",
]

# Ordem das colunas: as principais primeiro, com as datas dos cores legados.
_ORDEM_COLUNAS = [*_MAIN_FIELDS, "data_julgamento", "data_publicacao"]

_EXTRA_FIELDS = [
    "id",
    "acordao",
    "inteiro_teor",
    "lista_assunto",
    "localizacao",
    "cargo_julgador",
    "cd_assunto_principal",
    "cd_classe_judicial",
    "id_assunto_principal",
    "id_classe_judicial",
    "id_jurisdicao",
    "id_localizacao",
    "id_cargo_julgador",
    "id_bin",
]


def _normalizar_documento(documento: dict, campos: dict[str, str]) -> dict:
    """Seleciona campos e junta listas na ordem recebida, mantendo escalares."""
    linha = {}
    for campo, coluna in campos.items():
        valor = documento.get(campo)
        if isinstance(valor, list):
            valor = "; ".join(str(item) for item in valor) if valor else None
        linha[coluna] = valor
    return linha


def _campos_do_core(core: str) -> dict[str, str]:
    """Campo de origem -> coluna canônica nas páginas do ``core``."""
    campos_padrao = dict(_FIELD_RENAMES) | {
        campo: campo for campo in _MAIN_FIELDS + _EXTRA_FIELDS if campo not in _FIELD_RENAMES.values()
    }
    return _CAMPOS_POR_CORE_LEGADO.get(core) or campos_padrao | _CAMPOS_SO_DO_CORE.get(core, {})


def cjsg_parse(resultados_brutos: list, *, core_sem_pagina: str = "pje2g") -> pd.DataFrame:
    """Extrai os dados estruturados dos resultados brutos da pesquisa do TJES.

    Args:
        resultados_brutos: Lista das respostas JSON brutas de ``cjsg_download``.
        core_sem_pagina: Core cujas colunas a lista sem nenhuma página traz.

    Returns:
        Uma linha por decisão. Nos cores ``legado`` e ``turma_recursal_legado``,
            as colunas canônicas vêm dos campos próprios do core (ver
            ``_CAMPOS_POR_CORE_LEGADO``), e a data é ``data_julgamento`` (mais
            ``data_publicacao`` no ``legado``), em vez de ``dt_juntada``. A
            busca sem resultado traz as colunas do core consultado.
    """
    linhas: list[dict] = []
    # As colunas saem dos campos do core de cada página, e não das linhas, para
    # a busca vazia também as trazer; sem página, valem as de ``core_sem_pagina``.
    colunas: dict[str, None] = {}
    for pagina in resultados_brutos:
        campos = _campos_do_core(pagina.get("core_used"))
        colunas |= dict.fromkeys(campos.values())
        documentos = pagina.get("docs", [])
        linhas.extend(_normalizar_documento(documento, campos) for documento in documentos)
    colunas = colunas or dict.fromkeys(_campos_do_core(core_sem_pagina).values())

    principais = [coluna for coluna in _ORDEM_COLUNAS if coluna in colunas]
    extras = [coluna for coluna in colunas if coluna not in _ORDEM_COLUNAS]
    df = pd.DataFrame(linhas, columns=principais + extras)

    coerce_date_columns(df, ["dt_juntada", "data_julgamento", "data_publicacao"])
    normalizar_colunas_texto(df, ["ementa", "acordao", "inteiro_teor"])
    return df


def cjpg_parse(resultados_brutos: list) -> pd.DataFrame:
    """Como :func:`cjsg_parse`, com as colunas do ``pje1g`` na lista sem página.

    Args:
        resultados_brutos: Lista das respostas JSON brutas de ``cjpg_download``.

    Returns:
        Uma linha por sentença, com ``comarca`` e ``id_comarca``.
    """
    return cjsg_parse(resultados_brutos, core_sem_pagina="pje1g")
