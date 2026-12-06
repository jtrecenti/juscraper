"""Parser das páginas da busca de processos ("feitos") do STM.

Cada processo é um painel com a capa numa lista só (``<dl>``), com as seções
separadas por ``div.row-title``. Conferido em 05/12/2026 contra as 799
páginas do portal inteiro (159.701 processos): os campos preenchidos de cada
coluna, as partes (232.360) e os representantes (162.551) batem com uma
leitura independente do mesmo HTML.
"""
from __future__ import annotations

import html as htmlmod
import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pandas as pd

from ...core.parse_utils import desfazer_mojibake, ler_data_hora_br
from .parse import levantar_se_bloqueio

COLUNAS = [
    "processo",
    "classe",
    "orgao",
    "meio",
    "conselho",
    "relator",
    "relator_acordao",
    "revisor",
    "juiz",
    "situacao",
    "data_autuacao",
    "data_crime",
    "decisao",
    "observacao",
    "autos_findos",
    "origem",
    "cidade_origem",
    "encarregado",
    "requerente",
    "requerido",
    "titulo",
    "assunto",
    "partes",
    "representantes",
    "feitos_relacionados",
    "outros_campos",
    "id_processo",
    "url_processo",
]

# Rótulo do ``<dt>`` da capa (sem os dois-pontos) -> coluna. Os rótulos são
# todos os que apareceram nos 159.701 processos do portal em 05/12/2026; o
# rótulo novo vai para ``outros_campos``, em vez de sumir.
_COLUNA_DO_ROTULO = {
    "Número do Feito": "processo",
    "Classe": "classe",
    "Orgão": "orgao",
    "Conselho": "conselho",
    "Relator(a)": "relator",
    "Relator(a) do Acordão": "relator_acordao",
    "Revisor(a)": "revisor",
    "Juiz(a)": "juiz",
    "Situação": "situacao",
    "Data de Autuação": "data_autuacao",
    "Data do Crime": "data_crime",
    "Decisão": "decisao",
    "Observação": "observacao",
    "Autos Findos": "autos_findos",
    "Origem": "origem",
    "Cidade de Origem": "cidade_origem",
    "Encarregado": "encarregado",
    "Requerente": "requerente",
    "Requerido": "requerido",
}

_INICIO_DO_PAINEL = '<div class="panel panel-default">'
_CAPA = '<div class="row-title">Capa do Processo</div>'
# Os pedaços do corpo do painel, na ordem em que aparecem: o título, o início
# de uma seção, o rótulo e o valor. Lidos em sequência, um ``<dt>`` vale para
# os ``<dd>`` que vêm até o próximo (nas partes e nos representantes, um tipo
# para várias pessoas).
_PEDACO = re.compile(
    r'<div class="row-descrition[^"]*">(?P<titulo>.*?)</div>'
    r'|<div class="row-title">(?P<secao>.*?)</div>'
    r"|<dt>(?P<dt>.*?)</dt>"
    r"|<dd[^>]*>(?P<dd>.*?)</dd>",
    re.S,
)
_UUID = re.compile(r'data-uuid="([^"]+)"')
_LINK_EPROC = re.compile(r'data-link="([^"]+)"')
_ROTULO_DO_PAINEL = re.compile(r'<span class="label-processo[^"]*">(.*?)</span>', re.S)
_ICONE = re.compile(r'class="icone-forca"[^>]*title="([^"]*)"')
_PARTE_REPRESENTADA = re.compile(r'<div class="parte[^"]*">(.*?)</div>', re.S)
_SUMMARY = re.compile(r"<summary>(.*?)</summary>", re.S)
_LINK = re.compile(r"<a[^>]*href=['\"]([^'\"]*)['\"][^>]*>(.*?)</a>", re.S)
_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.I)
# Número com que o portal abre cada assunto ("1) ", "2) "), fora do valor.
_NUMERO_DO_ASSUNTO = re.compile(r"^\d+\)\s*")


def _texto(fragmento: str) -> str | None:
    r"""Texto de um pedaço de HTML: sem tags, com as entidades e o mojibake desfeitos e os espaços reduzidos.

    O mojibake sai antes de reduzir os espaços: ``str.split`` cortaria o par
    ``"Ã\xa0"`` (o ``à``) e o ``"Ã\x85"`` (o ``Å``), cujo segundo caractere é espaço.
    """
    texto = desfazer_mojibake(htmlmod.unescape(_TAG.sub(" ", _BR.sub("\n", fragmento))))
    linhas = (" ".join(linha.split()) for linha in texto.split("\n"))
    return "\n".join(linha for linha in linhas if linha) or None


def paineis(html: str) -> list[str]:
    """Os painéis de processo da página, na ordem: os que têm a capa (os demais são dicas e a janela modal)."""
    return [painel for painel in html.split(_INICIO_DO_PAINEL)[1:] if _CAPA in painel]


def _valor_da_capa(painel: str, rotulo: str) -> str:
    """O valor de um campo da capa lido direto no HTML, para a chave da página (sem o parse completo)."""
    achado = re.search(rf"<dt>{re.escape(rotulo)}:</dt>\s*<dd[^>]*>(.*?)</dd>", painel, re.S)
    return (_texto(achado.group(1)) or "") if achado else ""


def chave(painel: str) -> str:
    """Número, classe e órgão do processo: o mesmo número aparece em classes e órgãos diferentes."""
    return "|".join(_valor_da_capa(painel, rotulo) for rotulo in ("Número do Feito", "Classe", "Orgão"))


def _feito_relacionado(dd: str) -> dict[str, str | None]:
    """Feito relacionado: a descrição do link e o número que ele pesquisa (parâmetro ``q``)."""
    link = _LINK.search(dd)
    if link is None:
        return {"descricao": _texto(dd), "processo": None}
    numero = parse_qs(urlsplit(htmlmod.unescape(link.group(1))).query).get("q", [None])[0]
    return {"descricao": _texto(link.group(2)), "processo": numero}


def _representante(tipo: str | None, dd: str) -> dict[str, Any]:
    """Representante e as partes que ele representa (os ``div.parte`` dentro do ``<details>``)."""
    nome = _SUMMARY.search(dd)
    representadas = [_texto(parte) for parte in _PARTE_REPRESENTADA.findall(dd)]
    return {
        "tipo": tipo,
        "nome": _texto(nome.group(1)) if nome else _texto(_PARTE_REPRESENTADA.sub("", dd)),
        "partes": representadas,
    }


def _ler_corpo(corpo: str, linha: dict[str, Any]) -> None:
    """Preenche ``linha`` com os pedaços do corpo do painel, seção a seção."""
    secao, rotulo = "Capa do Processo", None
    for pedaco in _PEDACO.finditer(corpo):
        if pedaco.group("titulo") is not None:
            linha["titulo"] = _texto(pedaco.group("titulo"))
        elif pedaco.group("secao") is not None:
            secao, rotulo = _texto(pedaco.group("secao")) or "", None
        elif pedaco.group("dt") is not None:
            rotulo = (_texto(pedaco.group("dt")) or "").rstrip(":").strip()
        else:
            _ler_valor(secao, rotulo, pedaco.group("dd"), linha)


def _ler_valor(secao: str, rotulo: str | None, dd: str, linha: dict[str, Any]) -> None:
    """Põe um ``<dd>`` na coluna da seção e do rótulo; o que não tem coluna vai para ``outros_campos``."""
    if secao == "Assuntos":
        assunto = _NUMERO_DO_ASSUNTO.sub("", _texto(dd) or "")
        if assunto:
            linha["assunto"].append(assunto)
    elif secao == "Partes":
        icone = _ICONE.search(dd)
        linha["partes"].append(
            {"tipo": rotulo, "nome": _texto(dd), "qualificacao": htmlmod.unescape(icone.group(1)) if icone else None}
        )
    elif secao == "Representantes":
        linha["representantes"].append(_representante(rotulo, dd))
    elif secao == "Feitos Relacionados":
        linha["feitos_relacionados"].append(_feito_relacionado(dd))
    elif secao == "Capa do Processo" and rotulo in _COLUNA_DO_ROTULO:
        linha[_COLUNA_DO_ROTULO[rotulo]] = _texto(dd)
    else:
        nome = rotulo if secao == "Capa do Processo" else f"{secao}: {rotulo or ''}".rstrip(": ")
        linha["outros_campos"].setdefault(nome, []).append(_texto(dd))


def parse_painel(painel: str) -> dict[str, Any]:
    """Lê um painel de processo: a capa e as seções que vêm depois dela.

    O painel é uma lista só (``<dl>``), com as seções separadas por
    ``div.row-title``: "Capa do Processo", "Assuntos", "Partes",
    "Representantes" e, nos processos em papel, "Feitos Relacionados".
    ``assunto`` é a lista dos assuntos, sem o número com que o portal abre
    cada um ("1) ", "2) "); o processo sem assunto fica com a lista vazia.
    ``qualificacao`` de uma parte é o posto e a força do ícone que o portal
    mostra ao lado do nome. ``id_processo`` é o identificador do botão de
    movimentações, que só os processos em papel têm; ``url_processo``, o
    endereço no eproc, que só os eletrônicos têm, e por ele sai ``meio``.
    """
    uuid = _UUID.search(painel)
    link = _LINK_EPROC.search(painel)
    linha: dict[str, Any] = dict.fromkeys(COLUNAS)
    linha |= {"assunto": [], "partes": [], "representantes": [], "feitos_relacionados": [], "outros_campos": {}}
    linha["id_processo"] = uuid.group(1) if uuid else None
    linha["url_processo"] = htmlmod.unescape(link.group(1)) if link else None
    linha["meio"] = "ELETRÔNICO" if link else "FÍSICO"
    _ler_corpo(painel.split('<div class="panel-body">', 1)[-1], linha)
    if linha["processo"] is None:
        rotulo = _ROTULO_DO_PAINEL.search(painel)
        linha["processo"] = _texto(rotulo.group(1)) if rotulo else None
    # Campo repetido na capa (nenhum nos 159.701 processos de 05/12/2026) fica com todos os valores.
    linha["outros_campos"] = {nome: valores[0] if len(valores) == 1 else valores
                              for nome, valores in linha["outros_campos"].items()} or None
    return linha


def processos_parse_manager(paginas: list[str]) -> pd.DataFrame:
    """Extrai os processos das páginas baixadas por ``listar_processos_download``.

    ``data_autuacao`` vira ``datetime`` (o valor fora do formato vira ``NaT``,
    como nas datas do cjsg); o restante sai como o portal publica.

    Raises:
        BotChallengeBlockedError: Uma página é a "Request Rejected" do WAF.
    """
    linhas: list[dict[str, Any]] = []
    for html in paginas:
        levantar_se_bloqueio(html)
        linhas.extend(parse_painel(painel) for painel in paineis(html))
    df = pd.DataFrame(linhas, columns=COLUNAS)
    df["data_autuacao"] = pd.to_datetime(df["data_autuacao"].map(ler_data_hora_br))
    return df
