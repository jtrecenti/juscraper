"""Lê as respostas da pesquisa de jurisprudência do TJES."""

from __future__ import annotations

from typing import Final

from juscraper.common.avisos import avisar
from juscraper.common.cnj import CNJ_FORMATADO_RE, format_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import normalizar_texto
from juscraper.core.tabelas import (
    coerce_iso_date_and_datetime_columns,
    coerce_iso_date_columns,
    colunas_na_ordem,
)
from juscraper.schemas.cjsg import TipoDaDecisao, instancia_do_orgao

from .exceptions import DecisoesRepetidasWarning

DEFAULT_CORE: Final = "pje2g"
CJPG_CORE: Final = "pje1g"

# Source field name in the Solr response -> canonical output column name.
_FIELD_RENAMES = {
    "nr_processo": "processo",
    "magistrado": "relator",
    "classe_judicial": "classe",
    "assunto_principal": "assunto",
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

# Ordem das colunas: as principais primeiro, com o número antigo (logo depois de ``processo``,
# o primeiro de ``_MAIN_FIELDS``), a instância (depois do órgão), a hora da juntada e as datas dos cores legados.
_ORDEM_COLUNAS = [
    "processo", "numero_antigo", *_MAIN_FIELDS[1:4], "instancia", "tipo_decisao", *_MAIN_FIELDS[4:],
    "data_hora_juntada", "data_julgamento", "data_hora_julgamento", "data_publicacao",
]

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


# Colunas de nome: o índice guarda parte dos nomes com espaço no começo ou no
# fim ("TERCEIRA CÂMARA CÍVEL ", " INCIDENTE DE SUSPEIÇÃO CÍVEL"), e o mesmo nome
# aparece nas duas grafias. Saem aparadas, cada item no caso da lista; os textos
# longos têm a normalização própria, e os ``id_*`` não são texto.
_COLUNAS_DE_NOME = frozenset(
    {
        "relator",
        "orgao_julgador",
        "classe",
        "classe_judicial_sigla",
        "assunto",
        "lista_assunto",
        "jurisdicao",
        "comarca",
        "competencia",
        "localizacao",
        "cargo_julgador",
    }
)


def _aparado(valor: object) -> object:
    """O nome sem espaço nas pontas; na lista, cada item; o que não é texto segue como veio."""
    if isinstance(valor, str):
        return normalizar_texto(valor).strip()
    if isinstance(valor, list):
        return [_aparado(item) for item in valor]
    return valor


def _normalizar_documento(documento: dict, campos: dict[str, str]) -> dict:
    """Seleciona campos, apara os nomes e junta listas na ordem recebida, mantendo escalares."""
    linha = {}
    for campo, coluna in campos.items():
        valor = documento.get(campo)
        if coluna in _COLUNAS_DE_NOME:
            valor = _aparado(valor)
        if isinstance(valor, list):
            valor = "; ".join(str(item) for item in valor) if valor else None
        linha[coluna] = valor
    return linha


_CAMPOS_PADRAO = dict(_FIELD_RENAMES) | {
    campo: campo for campo in _MAIN_FIELDS + _EXTRA_FIELDS if campo not in _FIELD_RENAMES.values()
}

# Campo de origem -> coluna canônica, por core (``core_used`` da resposta), nos
# cores que fogem dos campos padrão: o ``pje1g`` soma a comarca, e os cores
# legados guardam os mesmos dados sob outros nomes.
_CAMPOS_POR_CORE = {
    CJPG_CORE: _CAMPOS_PADRAO | {"comarca": "comarca", "id_comarca": "id_comarca"},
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


# Segmento ``J.TR`` do CNJ do TJES (Justiça Estadual, tribunal 08).
_SEGMENTO_TJES: Final = "808"


# Os cores legados não dizem o tipo da decisão, que neles sai vazio.
_TIPO_DO_CORE: dict[object, TipoDaDecisao] = {"pje2g": "acordao", "pje2g_mono": "monocratica"}


def _digito_verificador_confere(cnj: str) -> bool:
    """Diz se o CNJ de 20 dígitos tem o dígito verificador certo (módulo 97, Resolução CNJ 65/2008)."""
    return 98 - int(cnj[:7] + cnj[9:] + "00") % 97 == int(cnj[7:9])


def _cnj_sem_zeros_a_esquerda(numero: object) -> object:
    """Formata o CNJ que a base da Turma Recursal manda sem os zeros à esquerda.

    ``145275020158080545`` sai ``0014527-50.2015.8.08.0545``. Completar com
    zeros só vale quando o número completado é do TJES (``J.TR`` ``8.08``) e o
    dígito verificador confere: o número antigo dos Juizados (``17320118831275``)
    completado passa no dígito, mas cai no ``J.TR`` ``8.83``. Fora disso, e no
    número com o dígito errado na própria fonte, o valor segue como veio.

    Em 18/12/2026, 333 dos 2.355 números distintos do core eram do Juizado (14
    dígitos, sem CNJ) e 9 já vinham com o dígito errado. Um número antigo com
    ``808`` nessa posição e o dígito certo por acaso sairia como CNJ inexistente;
    em 21/12/2026, dos 2.001 números de 14 dígitos do core, só um tinha ``808`` ali,
    e era CNJ (``0000004-78.2014.8.08.0024``): os antigos trazem ``88x`` ou ``89x``.
    """
    if not isinstance(numero, str) or not (numero.isascii() and numero.isdigit()) or len(numero) > 20:
        return numero
    completo = numero.zfill(20)
    if completo[13:16] != _SEGMENTO_TJES or not _digito_verificador_confere(completo):
        return numero
    return format_cnj(completo)


def _processo_do_legado(numero: object) -> dict[str, object]:
    """Separa o CNJ dos outros números que o ``legado`` junta com ``" | "``.

    ``"024.08.040308-2 | 0040308-32.2008.8.08.0024"`` dá ``processo``
    ``"0040308-32.2008.8.08.0024"`` e ``numero_antigo`` ``"024.08.040308-2"``.
    O primeiro número no formato CNJ vai para ``processo``; os demais, como
    vieram e na ordem da fonte, para ``numero_antigo`` (o número anterior ao
    CNJ e, em parte das decisões, outro número do processo, como o do
    inquérito ou o de origem). Sem CNJ, ``processo`` fica como veio.
    """
    partes = [parte.strip() for parte in numero.split("|")] if isinstance(numero, str) else []
    cnj = next((parte for parte in partes if CNJ_FORMATADO_RE.fullmatch(parte)), None)
    if cnj is None:
        return {"processo": numero, "numero_antigo": None}
    partes.remove(cnj)
    return {"processo": cnj, "numero_antigo": " | ".join(partes) or None}


def _colunas_do_core(core: str) -> dict[str, None]:
    """As colunas das páginas do ``core``, sem ordem: as dos campos e as que o parse monta."""
    colunas = dict.fromkeys(_campos_do_core(core).values())
    if core == "legado":
        colunas["numero_antigo"] = None
    if core == "turma_recursal_legado":
        colunas["data_hora_julgamento"] = None
    if core != CJPG_CORE:
        colunas |= {"instancia": None, "tipo_decisao": None}
    return colunas


def _campos_do_core(core: str) -> dict[str, str]:
    """Campo de origem -> coluna canônica nas páginas do ``core``."""
    return _CAMPOS_POR_CORE.get(core, _CAMPOS_PADRAO)


def cjsg_parse(resultados_brutos: list, *, core_sem_pagina: str = DEFAULT_CORE) -> pd.DataFrame:
    """Uma linha por decisão das respostas de ``cjsg_download``, com as colunas do core de cada página.

    Nos cores legados, as colunas canônicas vêm dos campos do core
    (:data:`_CAMPOS_POR_CORE`). Sem página, saem as colunas de ``core_sem_pagina``.
    No ``turma_recursal_legado``, ``processo`` passa por :func:`_cnj_sem_zeros_a_esquerda`;
    no ``legado``, por :func:`_processo_do_legado`, que dá também ``numero_antigo``.
    """
    linhas: list[dict] = []
    # As colunas saem dos campos do core de cada página, e não das linhas, para
    # a busca vazia também as trazer; sem página, valem as de ``core_sem_pagina``.
    colunas: dict[str, None] = {}
    for pagina in resultados_brutos:
        core = pagina.get("core_used")
        campos = _campos_do_core(core)
        colunas |= _colunas_do_core(core)
        for documento in pagina.get("docs", []):
            linha = _normalizar_documento(documento, campos)
            if core == "turma_recursal_legado":
                linha["processo"] = _cnj_sem_zeros_a_esquerda(linha["processo"])
            elif core == "legado":
                linha |= _processo_do_legado(linha["processo"])
            if core != CJPG_CORE:
                # Os cores legados não têm ``jurisdicao``, e o nome do órgão deles diz a turma.
                linha["instancia"] = instancia_do_orgao(linha.get("jurisdicao") or linha["orgao_julgador"])
                linha["tipo_decisao"] = _TIPO_DO_CORE.get(core)
            linhas.append(linha)
    df = pd.DataFrame(linhas, columns=list(colunas or _colunas_do_core(core_sem_pagina)))
    df = colunas_na_ordem(df, _ORDEM_COLUNAS)

    # ``dt_juntada`` traz a hora, e ``data_julgamento``, só no ``turma_recursal_legado``: as datas do ``legado`` são
    # a meia-noite de Brasília.
    coerce_iso_date_and_datetime_columns(df, ["dt_juntada"])
    coerce_iso_date_columns(df, ["data_publicacao"], com_hora=True)
    if "data_hora_julgamento" in df.columns:
        coerce_iso_date_and_datetime_columns(df, ["data_julgamento"])
    else:
        coerce_iso_date_columns(df, ["data_julgamento"], com_hora=True)
    return df


def cjpg_parse(resultados_brutos: list) -> pd.DataFrame:
    """Como :func:`cjsg_parse`, com as colunas do ``pje1g`` na lista sem página."""
    return cjsg_parse(resultados_brutos, core_sem_pagina=CJPG_CORE)


# O que identifica a decisão nos cores do PJe: o processo, o documento assinado (``id_bin``) e o texto. Medido em
# 26/12/2026, em dias inteiros de juntada: no ``pje1g``, 84 linhas de 21/12 eram 65 sentenças, e as 1.500 primeiras de
# 1.654 de 10/12, 1.091; no ``pje2g_mono``, 216 de 10/12 eram 197; no ``pje2g``, as 451 de 10/12 eram 451. Em todas, o
# mesmo processo com o mesmo ``id_bin`` tinha o mesmo texto; o texto entra na chave para a linha que fugir disso ficar.
# As cópias só diferem em ``id``, na versão do índice, na juntada (milésimos de segundo ou, no ``pje2g_mono``, até 13
# dias) e na localização, que uma delas costuma trazer vazia. Os cores legados não têm ``id_bin``, e neles a linha de
# mesmo processo e texto traz outra data ou outro recurso: ficam como vêm.
COLUNAS_DA_DECISAO = ["processo", "id_bin", "ementa", "acordao", "inteiro_teor"]


def conferir_copias(tabela: pd.DataFrame, metodo: str, *, tirar: bool) -> pd.DataFrame:
    """Avisa das cópias da mesma decisão (:data:`COLUNAS_DA_DECISAO`) e, com ``tirar``, deixa uma linha de cada.

    Fica a que traz ``localizacao``; sem ela, ou com ela nas duas, a primeira. A linha sem ``id_bin`` nunca é cópia.
    """
    if "id_bin" not in tabela:
        return tabela
    # A linha com a localização vai na frente, para o ``duplicated`` marcar a outra.
    com_localizacao_antes = tabela["localizacao"].isna().sort_values(kind="stable").index
    chaves = tabela.loc[com_localizacao_antes, COLUNAS_DA_DECISAO]
    copia = (chaves.duplicated() & chaves["id_bin"].notna()).sort_index()
    if not copia.any():
        return tabela
    destino = (
        "e saíram da tabela, que traz uma linha de cada decisão"
        if tirar
        else "e continuam na tabela: as linhas de mesmo processo e mesmo id_bin são uma decisão só. "
        f"O {metodo} com paginas=None já as tira"
    )
    avisar(
        f"TJES {metodo}: {int(copia.sum())} de {len(tabela)} linha(s) são cópias de outra: o portal guarda a decisão "
        f"em dobro, com o mesmo processo e documento e outro id. As cópias contam no total do portal {destino}.",
        DecisoesRepetidasWarning,
    )
    return tabela[~copia].reset_index(drop=True) if tirar else tabela
