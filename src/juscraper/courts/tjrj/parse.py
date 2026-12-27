"""Lê as respostas da pesquisa de jurisprudência do TJRJ."""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from typing import Any

from juscraper.common.datas import FUSO_DE_BRASILIA
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.tabelas import sem_repetidos
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao

from .schemas import ORIGEM_DA_INSTANCIA

_DATE_RE = re.compile(r"/Date\((-?\d+)\)/")


def _parse_aspnet_date(raw: object) -> date | None:
    """O dia, em Brasília, do ``/Date(ms)/`` do portal; ``None`` na data zero do .NET, que vale como ausente."""
    if not isinstance(raw, str):
        return None
    match = _DATE_RE.search(raw)
    if not match:
        return None
    millis = int(match.group(1))
    if millis <= 0:
        return None
    return datetime.fromtimestamp(millis / 1000, tz=timezone.utc).astimezone(FUSO_DE_BRASILIA).date()


# A chave que o download acrescenta ao ``d`` de cada página: a resposta do portal não diz a competência buscada.
CAMPO_COMPETENCIA = "Competencia"

# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "cod_documento", "processo", "numero_antigo", "competencia", "classe", "tipo_documento",
    "orgao_julgador", "relator", "data_julgamento", "data_publicacao", "ementa",
    "arq_ged", "segredo_justica", "instancia", "tipo_decisao", "decisoes",
]
_INSTANCIA_DA_ORIGEM: dict[str, Instancia] = {origem: instancia for instancia, origem in ORIGEM_DA_INSTANCIA.items()}


_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {"Acórdão": "acordao", "Decisão monocrática": "monocratica"}


def _texto(doc: dict) -> str | None:
    """``TextoSemFormat``, o texto sem a marcação da busca, ou, sem ele, ``Texto``; o que não é texto não conta."""
    processo = doc.get("NumProcCnj") or doc.get("Processo")
    return campo_de_texto(doc, "TextoSemFormat", processo) or campo_de_texto(doc, "Texto", processo)


def _arq_ged(doc: dict) -> str | None:
    """A chave do inteiro teor; ``None`` sem documento ou sem o portal dizer que não há segredo de justiça.

    No segredo, o JSON traz a chave, mas a página do portal põe "em Segredo
    de Justiça" no lugar do link; a chave não sai para que ninguém peça o
    documento que o portal não oferece.

    Na Turma Recursal, é a do voto. O resultado a traz em ``ArqGed``; a
    decisão de ``Decisoes``, em ``VotoJulgamento``, e o ``ArqGed`` dela é o
    da súmula do julgamento, de uma página.
    """
    if doc.get("IndSegJust") is not False:
        return None
    votos = doc.get("VotoJulgamento")
    return (votos[0] if votos else doc).get("ArqGed") or None


def _campos_da_decisao(doc: dict) -> dict[str, Any]:
    """Os campos comuns ao resultado e a cada decisão da lista ``Decisoes`` dele.

    Os nomes são os mesmos, e os valores nem sempre: ver :func:`_linha` e :func:`_arq_ged`.
    """
    return {
        "cod_documento": doc.get("CodDoc"),
        "tipo_documento": doc.get("DescrTipDoc"),
        "data_julgamento": _parse_aspnet_date(doc.get("DtHrMov")),
        "data_publicacao": _parse_aspnet_date(doc.get("DtHrPubl")),
        # O texto vem com um parágrafo por linha (``\n``), sem ``<br>``.
        "ementa": html_para_texto(_texto(doc), preservar_quebras=True) or "",
        "arq_ged": _arq_ged(doc),
    }


def _linha(doc: dict) -> dict[str, Any]:
    """A linha de um resultado.

    O portal deixa ``DtHrPubl`` do resultado na data zero; a publicação sai
    da decisão de mesmo ``CodDoc`` em ``Decisoes``. O segredo de justiça do
    resultado vale para todas as decisões dele.
    """
    linha = _campos_da_decisao(doc)
    decisoes = [_campos_da_decisao(decisao) for decisao in doc.get("Decisoes") or []]
    if linha["data_publicacao"] is None:
        linha["data_publicacao"] = next(
            (d["data_publicacao"] for d in decisoes if d["cod_documento"] == linha["cod_documento"]), None
        )
    if doc.get("IndSegJust") is not False:
        for decisao in decisoes:
            decisao["arq_ged"] = None
    return linha | {
        "processo": doc.get("NumProcCnj") or doc.get("Processo"),
        "numero_antigo": doc.get("NumAntigo"),
        "classe": doc.get("Classe") or doc.get("DescrRecurso"),
        "orgao_julgador": doc.get("NomeOrgJulg"),
        "relator": doc.get("NomeMagRel"),
        "segredo_justica": doc.get("IndSegJust"),
        "instancia": _INSTANCIA_DA_ORIGEM.get(str(doc.get("CodOrig"))),
        "tipo_decisao": _TIPO_DO_ROTULO.get(linha["tipo_documento"]),
        "decisoes": decisoes,
    }


def sem_processos_repetidos(tabela: pd.DataFrame) -> pd.DataFrame:
    """A tabela sem o processo que outra página já trouxe, pelo ``cod_documento`` (a primeira decisão dele).

    O portal repete o processo em cada página cuja janela tem uma decisão dele (``download.py::_ha_mais``). As cópias
    só diferem na grafia de ``numero_antigo`` (com e sem pontos) e do ``orgao_julgador`` (o nome atual ou o antigo).
    """
    return sem_repetidos(tabela, "cod_documento")


def cjsg_parse(raw_pages: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por processo de cada página JSON; os repetidos entre elas ficam."""
    rows = [
        _linha(doc) | {"competencia": page.get(CAMPO_COMPETENCIA)}
        for page in raw_pages if page for doc in page.get("DocumentosConsulta") or []
    ]
    return pd.DataFrame(rows, columns=_COLUNAS)
