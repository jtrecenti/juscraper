"""Parsing das respostas do ``/no-auth/pesquisa`` do Falcao.

Cada coleção tem seu formato no mesmo envelope (``documentos``, ``quantidadeTotal``); :func:`parse_documentos`
dá a todas as colunas canônicas e mantém os demais campos brutos, exceto os ``highlight*``. Nas coleções de
decisões, ``inteiro_teor`` traz em texto o campo HTML com o texto inteiro, que tem nome diferente em cada uma.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from datetime import date
from typing import Any

from juscraper.common.sob_demanda import pd

from ...common.datas import ler_data_br
from ...common.texto import html_para_texto, normalizar_texto
from ...core.tabelas import coerce_br_date_columns, tabela
from ...utils.pagination import RespostaJson

logger = logging.getLogger(__name__)

# Chaves brutas candidatas a virar a coluna canonica ``classe`` (nome por
# extenso) — ordem de preferencia (a primeira presente vence). Colecoes
# distintas usam nomes diferentes para o mesmo conceito.
_CLASSE_KEYS: tuple[str, ...] = (
    "classeProcesso",
    "classeProcessualPorExtenso",
    "classeProcessual",
)

# Chaves brutas candidatas a virar a coluna canonica ``orgao_julgador`` (#12), na mesma
# regra de ``classe``: acordaos trazem a turma em 'turma'; decisoes monocraticas, o orgao
# em 'orgaoJulgador'; sentencas e recursos de revista, o codigo em 'orgaoJulgador' e o
# nome em 'orgaoJulgadorPorExtenso', que vem antes. O valor so de digitos e o codigo
# do orgao, e nao o nome: fica de fora.
_ORGAO_KEYS: tuple[str, ...] = (
    "orgaoJulgadorPorExtenso",
    "turma",
    "orgaoJulgador",
)

# Campos que o backend devolve para destacar o termo buscado (``<mark>``).
# Incluem o texto com marcação e variantes anonimizadas, que podem diferir
# do original. Ficam fora da saída; os campos brutos de inteiro teor seguem
# preservados. O JSON de listar_decisoes_download mantém todas as variantes.
_PREFIXO_HIGHLIGHT = "highlight"

# Campo HTML com o texto inteiro da decisão, por coleção; vira ``inteiro_teor`` em texto, sem as imagens em base64
# que o HTML embute. ``precedentes`` traz enunciados, e não decisões. Nas monocráticas, ``textoDocumentoAnonim`` não
# serve: é o texto com os nomes trocados por ``____`` (também palavras comuns, como "São ____") e espaço em volta
# da pontuação ("Intimem - se ."), visto em 24/12/2026.
_CAMPOS_INTEIRO_TEOR: dict[str, str] = {
    "acordaos": "textoAcordao",
    "sentencas": "textoSentenca",
    "decisoesmonocraticas": "conteudoDocumento",
    "recursorevista": "textoRecursoRevista",
}

# Parte dos acórdãos do TST vem com o HTML dentro de ``<![CDATA[...]]>`` (visto em 24/12/2026), que
# ``html_para_texto`` deixaria no começo e no fim do texto.
_CDATA = re.compile(r"<!\[CDATA\[(.*?)\]\]>", re.DOTALL)

# Campos brutos de texto corrido, que chegam com ``\r\n``. Os de HTML
# (``textoAcordao``, ``conteudoDecisao``, ``conteudoDocumento``...) ficam como
# vêm; o texto inteiro deles sai em ``inteiro_teor``.
_CAMPOS_TEXTO: tuple[str, ...] = (
    "textoAcordaoMerito",
    "textoDecisaoAdmissao",
    "textoDocumentoAnonim",
    "textoEmentaAdmissao",
    "textoEmentaMerito",
)

# Abreviacao do ``tipo`` de precedente usada na chave ``processo``. Tipo fora
# do mapa entra na chave com o valor bruto do backend.
_TIPOS_PRECEDENTE: dict[str, str] = {
    "SUMULA": "SUM",
    "ORIENTACAO_JURISPRUDENCIAL": "OJ",
    "ORIENTACAO_JURISPRUDENCIAL_TRANSITORIA": "OJT",
    "PRECEDENTE_NORMATIVO": "PN",
}

# No TST, cada orgao numera as proprias OJs (transitorias inclusive) a partir
# de 1, entao ``TST-OJ-130`` sozinho e ambiguo. A chave de todo tipo
# ``ORIENTACAO_JURISPRUDENCIAL*`` leva a sigla do orgao; OJ de orgao fora deste
# mapa leva o ``id`` do backend, que e unico.
_ORGAOS_OJ: dict[str, str] = {
    "Subseção I Especializada em Dissídios Individuais": "SBDI1",
    "Subseção II Especializada em Dissídios Individuais": "SBDI2",
    "Seção Especializada em Dissídios Coletivos": "SDC",
    "Tribunal Pleno": "TP",
}


def chave_do_documento(doc: dict[str, Any]) -> str:
    """Resumo ``blake2b`` do documento serializado (as coleções não têm id comum), para achar página repetida."""
    return hashlib.blake2b(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode(), digest_size=16).hexdigest()


#: Onde a resposta da busca traz o total (``quantidadeTotal``), os documentos e a chave de cada um. A contagem
#: ausente ou que não é inteiro >= 0 vale ``None``, e :func:`~juscraper.utils.pagination.contagem_pelos_resultados`
#: levanta ``PaginaInesperadaError`` em vez de estimar o total.
RESPOSTA = RespostaJson(("quantidadeTotal",), ("documentos",), chave_do_documento)


def data_juntada(doc: dict[str, Any]) -> date | None:
    """O ``dataJuntada`` (``DD/MM/AAAA``) do documento; ``None`` sem ele (``precedentes``) ou fora do padrão."""
    return ler_data_br(doc.get("dataJuntada")) if isinstance(doc, dict) else None


def _chave_precedente(doc: dict[str, Any]) -> str | None:
    """Monta a chave legível de um precedente, como ``TST-SUM-392``, pois o ``numero`` se repete entre tipos.

    Sem ``id``, o precedente BANJUR usa ``idTema``; sem ``tipo`` ou ``numero``, a chave usa ``id`` ou é ``None``,
    como a OJ de órgão fora do mapa, que só o ``id`` desambigua.
    """
    tribunal = doc.get("tribunal") or "?"
    tipo = doc.get("tipo")
    numero = doc.get("numero")
    ident = doc.get("id")
    tem_id = ident not in (None, "")
    if not tem_id and doc.get("idTema") not in (None, ""):
        return f"{tribunal}-idTema{doc['idTema']}"
    if not (isinstance(tipo, str) and tipo) or numero in (None, ""):
        return f"{tribunal}-id{ident}" if tem_id else None
    sufixo: str | None = str(numero)
    if tipo.startswith("ORIENTACAO_JURISPRUDENCIAL"):
        sufixo = _sufixo_da_oj(doc, numero, ident if tem_id else None)
    return f"{tribunal}-{_TIPOS_PRECEDENTE.get(tipo, tipo)}-{sufixo}" if sufixo else None


def _sufixo_da_oj(doc: dict[str, Any], numero: object, ident: object) -> str | None:
    """Órgão e número da OJ; com órgão fora de ``_ORGAOS_OJ``, o número e o ``id``, ou ``None`` sem ``id``."""
    orgao = _ORGAOS_OJ.get(doc.get("orgaoJulgador") or "")
    if orgao:
        return f"{orgao}-{numero}"
    return f"{numero}-id{ident}" if ident is not None else None


def _texto_limpo(html: object) -> str | None:
    """Converte o HTML (ementa, texto inteiro) em texto, um parágrafo por linha; vazio vira ``None``."""
    if not isinstance(html, str):
        return None
    return html_para_texto(_CDATA.sub(r"\1", html)) or None


def _primeiro_nao_vazio(doc: dict[str, Any], *chaves: str) -> object:
    for chave in chaves:
        valor = doc.get(chave)
        if valor not in (None, ""):
            return valor
    return None


def _nome_do_orgao(doc: dict[str, Any]) -> str | None:
    """O primeiro nome de órgão das chaves de :data:`_ORGAO_KEYS`, sem o valor que é só o código numérico."""
    for chave in _ORGAO_KEYS:
        valor = doc.get(chave)
        if isinstance(valor, str) and valor.strip() and not valor.strip().isdigit():
            return valor
    return None


def _normalizar_documento(raw: dict[str, Any], colecao: str) -> dict[str, Any]:
    """Aplica os nomes canônicos a um documento bruto, preservando o resto."""
    doc = {k: v for k, v in raw.items() if not k.startswith(_PREFIXO_HIGHLIGHT)}

    # processo: numeroProcesso nas colecoes de decisao; 'precedentes' nao tem
    # processo e recebe a chave de _chave_precedente.
    if colecao == "precedentes":
        doc["processo"] = _chave_precedente(doc)
    else:
        doc["processo"] = doc.pop("numeroProcesso", None)

    doc["colecao"] = colecao
    doc["tribunal"] = doc.get("tribunal")

    # score: na ordenação por data (``ordenacao="menos_recente"``), sem relevância, o backend manda o texto "NaN"
    # no lugar do número, e a coluna misturaria número e texto (em todos os samples com essa ordenação).
    if doc.get("score") == "NaN":
        doc["score"] = math.nan

    # relator: 'acordaos' ja traz 'relator'. Nas demais, 'nomeRelator' vem
    # vazio quando o documento e de juiz singular (sentencas, decisoes
    # monocraticas) e o nome do magistrado fica em 'nomeRedator'.
    if not doc.get("relator"):
        doc["relator"] = _primeiro_nao_vazio(doc, "nomeRelator", "nomeRedator")

    # datas -> snake_case canonico.
    if "dataJulgamento" in doc:
        doc["data_julgamento"] = doc.pop("dataJulgamento")
    if "dataJuntada" in doc:
        doc["data_juntada"] = doc.pop("dataJuntada")

    # classe: nome por extenso, primeira chave bruta disponivel.
    if "classe" not in doc:
        doc["classe"] = _primeiro_nao_vazio(doc, *_CLASSE_KEYS)

    # orgao_julgador: nome, primeira chave bruta disponivel.
    if "orgao_julgador" not in doc:
        doc["orgao_julgador"] = _nome_do_orgao(doc)

    # classe_sigla: o valor que o filtro ``classe`` aceita. Acordaos e
    # decisoes monocraticas trazem 'siglaClasseProcesso'; sentencas e
    # recursos de revista trazem a sigla em 'classeProcessual', ao lado do
    # nome em 'classeProcessualPorExtenso'.
    sigla = doc.get("siglaClasseProcesso")
    if not sigla and doc.get("classeProcessualPorExtenso"):
        sigla = doc.get("classeProcessual")
    doc["classe_sigla"] = sigla or None

    _limpar_textos(doc, colecao)
    return doc


def _limpar_textos(doc: dict[str, Any], colecao: str) -> None:
    """Põe em texto a ``ementa`` e o ``inteiro_teor`` da coleção, e normaliza os campos de texto corrido."""
    if "ementa" in doc:
        doc["ementa"] = _texto_limpo(doc["ementa"])

    if campo_inteiro_teor := _CAMPOS_INTEIRO_TEOR.get(colecao):
        doc["inteiro_teor"] = _texto_limpo(doc.get(campo_inteiro_teor))

    for campo in _CAMPOS_TEXTO:
        if campo in doc:
            doc[campo] = normalizar_texto(doc[campo])


#: Colunas que :func:`parse_documentos` garante em toda linha, as da busca sem
#: resultado. Com resultados, entram também os campos brutos de cada coleção.
COLUNAS_GARANTIDAS = ["processo", "colecao", "tribunal", "relator", "classe", "classe_sigla", "orgao_julgador"]


def parse_documentos(data: dict[str, Any], colecao: str) -> list[dict[str, Any]]:
    """Normaliza os ``documentos`` do envelope em linhas com as colunas canônicas e os campos brutos de ``colecao``."""
    documentos = data.get("documentos")
    if documentos is None:
        return []
    return [_normalizar_documento(doc, colecao) for doc in documentos]


def tabela_de_documentos(linhas: list[dict[str, Any]]) -> pd.DataFrame:
    """O DataFrame das linhas de :func:`parse_documentos`, com ``data_julgamento`` e ``data_juntada`` em ``date``.

    Sem linha, vazio com :data:`COLUNAS_GARANTIDAS`.
    """
    return coerce_br_date_columns(tabela(linhas, COLUNAS_GARANTIDAS), ["data_julgamento", "data_juntada"])
