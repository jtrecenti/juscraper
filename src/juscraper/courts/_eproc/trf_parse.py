"""Lê o HTML da pesquisa de jurisprudência do eproc do TRF2 e do TRF4."""
from __future__ import annotations

import re

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import sem_acento
from juscraper.core.html import HtmlElement
from juscraper.core.tabelas import coerce_br_date_columns, colunas_na_ordem
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao, instancia_do_orgao

from .parse import avisar_campos_vazios, id_do_resultado, ler_campos, resultados, tipo_do_resultado

# O rótulo que não está aqui vira coluna com o próprio nome (``REFERÊNCIA LEGISLATIVA`` -> ``referencia_legislativa``).
_COLUNA = {
    "DATA DO JULGAMENTO": "data_julgamento",
    "DATA DA PUBLICACAO": "data_publicacao",
    "RELATORA": "relator",
    "MAGISTRADO": "relator",
    "MAGISTRADA": "relator",
    "RELATOR PARA ACORDAO": "relator_acordao",
    "RELATORA PARA ACORDAO": "relator_acordao",
    "REVISORA": "revisor",
    "OBSERVACOES": "observacao",
    "FONTE": "fonte",
}
_TEXTOS_LONGOS = frozenset({
    "ementa", "decisao", "indexacao", "referencia_legislativa", "doutrina", "observacao", "outras_fontes",
    "veja_tambem", "sucessivos",
})
_TIPO_DA_DECISAO: dict[str | None, TipoDaDecisao] = {
    "Acórdão": "acordao", "Decisão monocrática": "monocratica", "Sentença": "sentenca",
}

_PRINCIPAIS = ["processo", "classe", "orgao_julgador", "relator", "data_julgamento", "data_publicacao"]
_DO_DOCUMENTO = ["id_jurisprudencia", "tipo_documento", "instancia", "tipo_decisao"]


def _coluna_do_rotulo(rotulo: str) -> str | None:
    nome = sem_acento(rotulo)
    return _COLUNA.get(nome) or re.sub(r"\W+", "_", nome.lower()).strip("_") or None


def _instancia(tipo: str | None, orgao: str | None) -> Instancia | None:
    """De quem é o documento, pelo nome do órgão; ``None`` nas sentenças, que são do primeiro grau."""
    return None if tipo == "Sentença" else instancia_do_orgao(orgao)


def _registro(item: HtmlElement) -> dict[str, str | None]:
    """Uma linha da tabela, com ``ementa`` e ``decisao`` também quando o portal não as mostra."""
    campos = ler_campos(item, _coluna_do_rotulo, _TEXTOS_LONGOS)
    tipo = tipo_do_resultado(item)
    return {
        "ementa": None,
        "decisao": None,
        **campos,
        "id_jurisprudencia": id_do_resultado(item),
        "tipo_documento": tipo,
        "instancia": _instancia(tipo, campos.get("orgao_julgador")),
        "tipo_decisao": _TIPO_DA_DECISAO.get(tipo),
    }


def _tabela(paginas: list[str], busca: str) -> pd.DataFrame:
    """Uma linha por documento, com as colunas do ``cjsg`` também na busca vazia."""
    registros = [_registro(item) for item in resultados(paginas)]
    if not registros:
        return pd.DataFrame(columns=[*_PRINCIPAIS, "ementa", "decisao", "uf", *_DO_DOCUMENTO])
    avisar_campos_vazios(busca, registros)
    return coerce_br_date_columns(pd.DataFrame(registros), ["data_julgamento", "data_publicacao"])


def ler_cjsg(paginas: list[str], tribunal: str) -> pd.DataFrame:
    """Uma linha por documento das páginas HTML do ``cjsg``."""
    return colunas_na_ordem(_tabela(paginas, f"{tribunal} cjsg"), [*_PRINCIPAIS, "ementa"], _DO_DOCUMENTO)


def ler_cjpg(paginas: list[str], tribunal: str) -> pd.DataFrame:
    """Uma linha por sentença das páginas HTML do ``cjpg``, com o texto dela em ``inteiro_teor``."""
    tabela = _tabela(paginas, f"{tribunal} cjpg").rename(columns={"decisao": "inteiro_teor"})
    # A sentença não tem ementa, e a instância é uma só. O portal não mostra o assunto, coluna de todo ``cjpg``.
    tabela = tabela.drop(columns=["ementa", "instancia"]).assign(assunto=None)
    do_documento = [coluna for coluna in _DO_DOCUMENTO if coluna != "instancia"]
    return colunas_na_ordem(tabela, [*_PRINCIPAIS, "assunto", "inteiro_teor"], do_documento)
