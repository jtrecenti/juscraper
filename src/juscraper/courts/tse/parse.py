"""Leitura da busca de jurisprudência e dos catálogos do formulário do TSE."""

from __future__ import annotations

import re
from typing import Any

from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.exceptions import HTTPSemanticError
from juscraper.core.tabelas import coerce_br_date_columns, tabela

# Chaves da API com nome canônico no projeto. As demais saem como vêm
# (``siglaClasse``, ``numeroUnico``, ``siglaTribunalJE``, ``partes``...).
_RENOMEAR = {
    "descricaoClasse": "classe",
    "descricaoTipoDecisao": "tipo_decisao",
    "dataDecisao": "data_julgamento",
    "textoEmenta": "ementa",
    "textoDecisao": "decisao",
    "codigoDecisao": "codigo_decisao",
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


def _assunto(assuntos: object) -> str | None:
    """Os ``nomeAssunto`` da lista ``assuntos``, juntos por ``"; "``."""
    if not isinstance(assuntos, list):
        return None
    nomes = [a["nomeAssunto"] for a in assuntos if isinstance(a, dict) and a.get("nomeAssunto")]
    return "; ".join(nomes) or None


def _data_publicacao(publicacoes: object) -> str | None:
    """A data da primeira publicação que traz uma (``dd/mm/aaaa``)."""
    if not isinstance(publicacoes, list):
        return None
    return next((p["dataPublicacao"] for p in publicacoes if isinstance(p, dict) and p.get("dataPublicacao")), None)


def _inteiro_teor(linha: dict[str, Any]) -> str | None:
    """O texto de ``decisao``, nos tipos em que ele é a decisão inteira."""
    return linha.get("decisao") if linha.get("tipo_decisao") in _TIPOS_COM_TEXTO_INTEIRO else None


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
    linhas = []
    for bruto in registros:
        item: dict[str, Any] = {chave: _sem_destaque(valor) for chave, valor in bruto.items()}
        linha: dict = {
            "processo": item.get("numeroUnicoFormatado") or item.get("numeroProcesso"),
            "relator": _relator(item.get("relatores")),
            "data_publicacao": _data_publicacao(item.get("publicacoes")),
            "assunto": _assunto(item.get("assuntos")),
        }
        for chave, valor in item.items():
            if chave == "assuntos":
                continue
            linha[_RENOMEAR.get(chave, chave)] = (
                html_para_texto(campo_de_texto(item, chave, linha["processo"])) if chave in _HTML else valor
            )
        linha["inteiro_teor"] = _inteiro_teor(linha)
        linhas.append({**{coluna: linha.get(coluna) for coluna in _COLUNAS_CANONICAS}, **linha})
    return linhas


def cjsg_tabela(registros: list[dict]) -> pd.DataFrame:
    """O DataFrame do ``cjsg``: :func:`cjsg_parse` com as datas convertidas; sem resultado, só as canônicas."""
    df = tabela(cjsg_parse(registros), _COLUNAS_CANONICAS)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])
    return df
