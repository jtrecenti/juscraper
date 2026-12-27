"""Leitura da busca de jurisprudência e dos catálogos do formulário do TSE."""

from __future__ import annotations

import re
from typing import Any

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.exceptions import HTTPSemanticError
from juscraper.core.tabelas import coerce_br_date_columns, tabela
from juscraper.schemas.cjsg import TipoDaDecisao

# Chaves da API com nome canônico no projeto. As demais saem como vêm
# (``siglaClasse``, ``numeroUnico``, ``siglaTribunalJE``, ``partes``...).
_RENOMEAR = {
    "descricaoClasse": "classe",
    "descricaoTipoDecisao": "tipo_decisao_portal",
    "dataDecisao": "data_julgamento",
    "textoEmenta": "ementa",
    "textoDecisao": "decisao",
    "codigoDecisao": "codigo_decisao",
}
# A "Resolução" e a "Decisão sem resolução" não são nenhum dos três, e o tipo sai vazio.
_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {
    "Acórdão": "acordao", "Decisão monocrática": "monocratica", "Sentença": "sentenca",
}
# Os textos que a API manda em HTML.
_HTML = frozenset({"textoEmenta", "textoDecisao"})
# Os tipos em que ``textoDecisao`` é a decisão inteira: em 24/12/2026, 100 monocráticas do TSE (2008 a 2012 e 2024),
# 70 de 17 TREs e 50 sentenças, sem sinal de corte. Nos demais, é só o resultado, também na decisão sem PDF (38261).
_TIPOS_COM_TEXTO_INTEIRO = ("Decisão monocrática", "Sentença")
# A marcação com que a API destaca o termo buscado, em qualquer campo da busca
# (``assuntos[].nomeAssunto``, ``catalogos[].nomeTema``...).
_DESTAQUE = re.compile(r"""<span class=['"]highlighted['"]>(.*?)</span>""", re.DOTALL)

# Colunas da busca sem resultado; com resultados, vêm primeiro.
_COLUNAS_CANONICAS = [
    "processo",
    "classe",
    "assunto",
    "tipo_decisao",
    "tipo_decisao_portal",
    "relator",
    "data_julgamento",
    "data_publicacao",
    "ementa",
    "decisao",
    "inteiro_teor",
    "codigo_decisao",
]

COLUNAS_CLASSES = {"siglaClasse": "sigla_classe", "descricaoClasse": "descricao_classe"}
COLUNAS_NORMAS = ("sigla", "tipo", "numero", "ano", "norma")


class CatalogoInesperadoError(HTTPSemanticError):
    """O catálogo veio em JSON, mas fora do formato esperado (lista de itens)."""


def _itens(dados: object, catalogo: str, tipo: type) -> list:
    if not isinstance(dados, list) or not all(isinstance(item, tipo) for item in dados):
        raise CatalogoInesperadoError(
            f"O catálogo {catalogo!r} do TSE não veio como lista de {tipo.__name__}: {str(dados)[:200]!r}"
        )
    return dados


def parse_registros(dados: object, catalogo: str, colunas: dict[str, str] | tuple[str, ...]) -> pd.DataFrame:
    """Tabela de um catálogo que vem como lista de objetos.

    ``colunas`` vêm primeiro e existem também no catálogo vazio; um ``dict``
    as renomeia. Chave que o backend acrescentar entra depois delas.

    Raises:
        CatalogoInesperadoError: Se ``dados`` não for lista de objetos ou se
            algum item vier sem uma das ``colunas``: chave renomeada no
            backend não vira coluna vazia.
    """
    itens = _itens(dados, catalogo, dict)
    incompleto = next((item for item in itens if not set(colunas) <= set(item)), None)
    if incompleto is not None:
        raise CatalogoInesperadoError(
            f"Item do catálogo {catalogo!r} do TSE sem as chaves {sorted(colunas)}: {str(incompleto)[:200]!r}"
        )
    tabela = pd.DataFrame(itens)
    extras = [coluna for coluna in tabela.columns if coluna not in colunas]
    # ``astype``: no catálogo vazio, as colunas criadas pelo ``reindex`` nasceriam ``float64``.
    tabela = tabela.reindex(columns=[*colunas, *extras]).astype(object)
    return tabela.rename(columns=colunas) if isinstance(colunas, dict) else tabela


def parse_lista(dados: object, catalogo: str, coluna: str) -> pd.DataFrame:
    """Tabela de uma coluna para um catálogo que vem como lista de textos."""
    return pd.DataFrame({coluna: pd.Series(_itens(dados, catalogo, str), dtype=object)})


def _sem_destaque(valor: object) -> object:
    """``valor`` sem a marcação do termo buscado, também nas listas e objetos aninhados."""
    if isinstance(valor, str):
        return _DESTAQUE.sub(r"\1", valor)
    if isinstance(valor, list):
        return [_sem_destaque(item) for item in valor]
    if isinstance(valor, dict):
        return {chave: _sem_destaque(item) for chave, item in valor.items()}
    return valor


def _relator(relatores: object) -> str | None:
    """Os nomes de quem relata (``competencia`` "Relator(a)"), juntos por ``"; "``; sem eles, o primeiro nome."""
    if not isinstance(relatores, list):
        return None
    com_nome = [r for r in relatores if isinstance(r, dict) and r.get("nome")]
    nomes = [r["nome"] for r in com_nome]
    relatam = [r["nome"] for r in com_nome if "Relator" in (r.get("competencia") or "")]
    return "; ".join(relatam or nomes[:1]) or None


def _preenchidos(itens: object, chave: str) -> list[str]:
    """O valor de ``chave`` em cada objeto da lista que o traz preenchido; vazia quando ``itens`` não é lista."""
    if not isinstance(itens, list):
        return []
    return [item[chave] for item in itens if isinstance(item, dict) and item.get(chave)]


def _inteiro_teor(linha: dict[str, Any]) -> str | None:
    """O texto de ``decisao``, nos tipos em que ele é a decisão inteira."""
    return linha.get("decisao") if linha.get("tipo_decisao_portal") in _TIPOS_COM_TEXTO_INTEIRO else None


def _linha(bruto: dict) -> dict:
    """A linha de uma decisão da API, com as colunas canônicas primeiro."""
    item: dict[str, Any] = {chave: _sem_destaque(valor) for chave, valor in bruto.items()}
    # A publicação que vale é a primeira com data (``dd/mm/aaaa``).
    datas = _preenchidos(item.get("publicacoes"), "dataPublicacao")
    linha: dict = {
        "processo": item.get("numeroUnicoFormatado") or item.get("numeroProcesso"),
        "relator": _relator(item.get("relatores")),
        "data_publicacao": datas[0] if datas else None,
        "assunto": "; ".join(_preenchidos(item.get("assuntos"), "nomeAssunto")) or None,
    }
    for chave, valor in item.items():
        if chave == "assuntos":
            continue
        linha[_RENOMEAR.get(chave, chave)] = (
            html_para_texto(campo_de_texto(item, chave, linha["processo"])) if chave in _HTML else valor
        )
    linha["tipo_decisao"] = _TIPO_DO_ROTULO.get(linha.get("tipo_decisao_portal"))
    linha["inteiro_teor"] = _inteiro_teor(linha)
    return {**{coluna: linha.get(coluna) for coluna in _COLUNAS_CANONICAS}, **linha}


def cjsg_parse(registros: list[dict]) -> list[dict]:
    """Uma linha por decisão da API.

    ``processo`` é o número único formatado (CNJ) e, nas decisões antigas
    sem ele, o ``numeroProcesso``; ``relator`` e ``data_publicacao`` saem
    das listas ``relatores`` e ``publicacoes``, que também ficam como vêm, e
    ``assunto`` da lista ``assuntos``, que sai no lugar dela. Nas decisões
    monocráticas e nas sentenças, ``inteiro_teor`` repete ``decisao``, que ali é o texto inteiro.
    Ementa e decisão chegam em HTML e saem em texto, e a marcação com que a
    API destaca o termo buscado sai de todos os campos.
    """
    return [_linha(bruto) for bruto in registros]


def cjsg_tabela(registros: list[dict]) -> pd.DataFrame:
    """O DataFrame do ``cjsg``: :func:`cjsg_parse` com as datas convertidas; sem resultado, só as canônicas."""
    df = tabela(cjsg_parse(registros), _COLUNAS_CANONICAS)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return df
