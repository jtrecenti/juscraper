"""Lê as respostas da pesquisa de jurisprudência do TJRN."""

from __future__ import annotations

import re
from datetime import date
from itertools import pairwise

from juscraper.common.cnj import format_cnj
from juscraper.common.datas import e_data_ausente
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import campo_de_texto, html_para_texto
from juscraper.core.tabelas import coerce_iso_date_and_datetime_columns, esvaziar_data_ausente
from juscraper.schemas.cjsg import Instancia, TipoDaDecisao, instancia_do_orgao

#: Como o índice grava a data que falta nas decisões vindas do SAJ: 30/12/1899, o "zero" de data do
#: Delphi e do OLE, em ``dt_assinatura_teor``, ``dt_assinatura_ementa`` e ``dt_publicacao`` ao mesmo
#: tempo. Em 20/12/2026, sem termo, 388 decisões do SAJ tinham esse dia, todas de processos de 2012 em
#: diante; nenhuma tinha 01/01/1970, 01/01/1900 ou 01/01/0001.
DATA_AUSENTE = date(1899, 12, 30)

#: Onde o texto das decisões de 2º grau do SAJ diz o relator, que o ``magistrado`` do índice quase nunca é
#: (#1275): a marcação ``<nmRelator>`` do HTML, a linha "Relator:" do cabeçalho (ou "Relator - ", nas
#: decisões antigas, como as de 2006), antes do corpo, e a assinatura, na linha antes de "Relator". Só o
#: cabeçalho, e não o texto todo, como faz o site, que às vezes mostra o relator de uma decisão citada.
_NM_RELATOR = re.compile(r"<nmRelator>\s*(.*?)\s*</nmRelator>", re.S)
_INICIO_DO_CORPO = re.compile(r"(EMENTA|DECIS[AÃ]O|AC[OÓ]RD[AÃ]O|RELAT[OÓ]RIO|VOTO)\b", re.I)
_LINHA_DO_RELATOR = re.compile(r"Relator(?:a|\(a\))?(?:\s*:|\s+[–—-]\s)\s*(.+)", re.I)
_ASSINATURA = re.compile(r"Relator(?:a|\(a\))?", re.I)
_LINHAS_DO_CABECALHO = 20


def _nome(texto: str) -> str | None:
    return texto.strip().rstrip(".").strip() or None


def _relator_do_texto(html: str | None, texto: str | None) -> str | None:
    """O relator escrito na decisão do SAJ (``html``, o ``inteiro_teor`` bruto; ``texto``, o lido); ``None`` sem ele."""
    if html and (marcado := _NM_RELATOR.search(html)):
        return _nome(marcado.group(1))
    linhas = [linha.strip() for linha in (texto or "").split("\n") if linha.strip()]
    for linha in linhas[:_LINHAS_DO_CABECALHO]:
        if _INICIO_DO_CORPO.match(linha):
            break
        if cabecalho := _LINHA_DO_RELATOR.match(linha):
            return _nome(cabecalho.group(1))
    assinaturas = [nome for nome, cargo in pairwise(linhas) if _ASSINATURA.fullmatch(cargo)]
    return _nome(assinaturas[-1]) if assinaturas else None


def _relator(source: dict, html: str | None, inteiro_teor: str | None) -> str | None:
    """O ``magistrado`` do índice ou, no 2º grau do SAJ, o relator escrito no texto (:func:`_relator_do_texto`)."""
    if source.get("sistema") == "SAJ" and str(source.get("grau")) == "2":
        return _relator_do_texto(html, inteiro_teor)
    return source.get("magistrado")


def _instancia(source: dict) -> Instancia | None:
    """De quem é a decisão: no PJe, pelo colegiado; no SAJ, que não o traz, pelo órgão; ``None`` no 1º grau.

    No PJe, ``orgao_julgador`` é o gabinete, que não diz a turma.
    """
    if str(source.get("grau")) != "2":
        return None
    return instancia_do_orgao(source.get("orgao_julgador" if source.get("sistema") == "SAJ" else "colegiado"))


#: O tipo de cada rótulo nas páginas que a pasta da 0.7.0 guardou: sem o grau, a "Decisão" pode ser do 1º.
TIPOS_DA_PASTA_ANTIGA: dict[str, TipoDaDecisao | None] = {
    "Acórdão": "acordao", "Decisão": None, "Sentença": "sentenca",
}


_TIPO_DA_DECISAO_NO_GRAU: dict[str, TipoDaDecisao] = {"1": "decisao_primeiro_grau", "2": "monocratica"}


def _tipo_da_decisao(rotulo: str | None, grau: object) -> TipoDaDecisao | None:
    """O tipo pelo rótulo do portal; a "Decisão" só é monocrática no 2º grau: no 1º, é a do juiz fora da sentença."""
    if rotulo == "Decisão":
        return _TIPO_DA_DECISAO_NO_GRAU.get(str(grau))
    return TIPOS_DA_PASTA_ANTIGA.get(rotulo or "")


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer.
_COLUNAS = [
    "processo", "classe", "orgao_julgador", "colegiado", "instancia",
    "relator", "tipo_decisao", "data_julgamento", "data_hora_julgamento",
    "data_publicacao", "data_hora_publicacao", "ementa", "inteiro_teor", "sistema", "sigiloso",
    "id_documento", "tipo_decisao_portal",
]


def _data_julgamento(source: dict) -> object:
    """A assinatura do teor ou, sem ela, a da ementa; a que vem como :data:`DATA_AUSENTE` conta como ausente."""
    datas = (source.get("dt_assinatura_teor"), source.get("dt_assinatura_ementa"))
    return next((data for data in datas if data and not e_data_ausente(data, DATA_AUSENTE)), None)


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das respostas JSON da API.

    As datas vêm vazias quando o índice grava 30/12/1899 (:data:`DATA_AUSENTE`), e o ``relator`` do 2º grau do
    SAJ sai do texto (:func:`_relator`).

    Args:
        resultados_brutos: Respostas JSON, uma por página.
    """
    registros = []
    for response in resultados_brutos:
        hits = response.get("hits", {}).get("hits", [])
        for hit in hits:
            source = hit.get("_source", {})
            processo = source.get("numero_processo")
            html = campo_de_texto(source, "inteiro_teor", processo)
            inteiro_teor = html_para_texto(html)
            registros.append({
                "processo": processo,
                "classe": source.get("classe_judicial"),
                "orgao_julgador": source.get("orgao_julgador"),
                "colegiado": source.get("colegiado"),
                "instancia": _instancia(source),
                "relator": _relator(source, html, inteiro_teor),
                "tipo_decisao": _tipo_da_decisao(source.get("tipo_teor"), source.get("grau")),
                "tipo_decisao_portal": source.get("tipo_teor"),
                "data_julgamento": _data_julgamento(source),
                "data_publicacao": source.get("dt_publicacao"),
                "sistema": source.get("sistema"),
                "sigiloso": source.get("sigiloso"),
                "ementa": html_para_texto(campo_de_texto(source, "ementa", processo)),
                "inteiro_teor": inteiro_teor,
                "id_documento": source.get("id_documento_teor"),
            })

    df = pd.DataFrame(registros, columns=_COLUNAS)
    if df.empty:
        return df

    esvaziar_data_ausente(df, ["data_publicacao"], DATA_AUSENTE)
    # O índice grava a hora em UTC (``2026-11-20T01:30:40.805Z``): o dia e a hora saem no horário de Brasília.
    coerce_iso_date_and_datetime_columns(df, ["data_julgamento", "data_publicacao"])

    df["processo"] = df["processo"].apply(lambda v: format_cnj(v, strict=False))

    return df
