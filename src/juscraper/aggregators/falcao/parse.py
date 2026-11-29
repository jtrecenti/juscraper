"""Parsing das respostas do endpoint Falcao ``/no-auth/pesquisa``.

Cada colecao (:data:`.schemas.COLECOES`) devolve um shape proprio, mas todas
compartilham o mesmo envelope ``{documentos, quantidadeTotal, temasTopFive}``.
:func:`parse_documentos` normaliza um nucleo canonico comum (``processo``,
``colecao``, ``tribunal``, ``relator``, ``classe``, ``classe_sigla``,
``ementa``, ``data_julgamento``, ``data_juntada``) e propaga os demais campos
brutos da colecao, exceto os ``highlight*`` (ver :data:`_PREFIXO_HIGHLIGHT`).
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from typing import Any

from ...core.parse_utils import html_para_texto, normalizar_texto
from ...utils.pagination import contagem_json

logger = logging.getLogger(__name__)

# Chaves brutas candidatas a virar a coluna canonica ``classe`` (nome por
# extenso) — ordem de preferencia (a primeira presente vence). Colecoes
# distintas usam nomes diferentes para o mesmo conceito.
_CLASSE_KEYS: tuple[str, ...] = (
    "classeProcesso",
    "classeProcessualPorExtenso",
    "classeProcessual",
)

# Campos que o backend devolve para destacar o termo buscado (``<mark>``).
# Incluem o texto com marcação e variantes anonimizadas, que podem diferir
# do original. Ficam fora da saída; os campos brutos de inteiro teor seguem
# preservados. O JSON de listar_decisoes_download mantém todas as variantes.
_PREFIXO_HIGHLIGHT = "highlight"

# Campos brutos de texto corrido, que chegam com ``\r\n``. Os de HTML
# (``textoAcordao``, ``conteudoDecisao``, ``conteudoDocumento``...) ficam como
# vem.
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
    "PRECEDENTE_NORMATIVO": "PN",
}

# No TST, cada orgao numera as proprias OJs a partir de 1, entao
# ``TST-OJ-130`` sozinho e ambiguo. A chave de OJ leva a sigla do orgao; OJ
# de orgao fora deste mapa leva o ``id`` do backend, que e unico.
_ORGAOS_OJ: dict[str, str] = {
    "Subseção I Especializada em Dissídios Individuais": "SBDI1",
    "Subseção II Especializada em Dissídios Individuais": "SBDI2",
    "Seção Especializada em Dissídios Coletivos": "SDC",
    "Tribunal Pleno": "TP",
}


def parse_total(data: dict[str, Any]) -> int | None:
    """Le ``quantidadeTotal`` do envelope JSON.

    Devolve ``None`` quando a chave falta ou nao e inteiro >= 0
    (:func:`~juscraper.utils.pagination.contagem_json`): o client o passa a
    :func:`~juscraper.utils.pagination.contagem_pelos_resultados`, que levanta
    ``PaginaInesperadaError`` em vez de estimar o total.
    """
    return contagem_json(data, "quantidadeTotal")


def eh_pagina_de_documentos(data: object) -> bool:
    """Diz se a resposta é uma página da busca: objeto JSON com a lista ``documentos``."""
    return isinstance(data, dict) and isinstance(data.get("documentos"), list)


def chaves_dos_documentos(data: dict[str, Any]) -> list[str]:
    """Um resumo (``blake2b``) de cada documento da página, para conferir que ela não repete outra.

    As coleções não têm um identificador comum (``idDocumentoAcordao``,
    ``idSentenca``, ``id`` só em parte dos precedentes); o documento inteiro,
    serializado, serve a todas. A página que repete outra traz os mesmos
    documentos, campo a campo. O resumo, e não o texto, fica na conferência
    durante a coleta inteira.
    """
    return [chave_do_documento(doc) for doc in data["documentos"]]


def chave_do_documento(doc: dict[str, Any]) -> str:
    """O resumo (``blake2b``) de um documento serializado (ver :func:`chaves_dos_documentos`)."""
    return hashlib.blake2b(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode(), digest_size=16).hexdigest()


def data_juntada(doc: dict[str, Any]) -> date | None:
    """O ``dataJuntada`` (``DD/MM/AAAA``) de um documento; ``None`` sem ele ou em outro formato.

    Os ``precedentes`` não têm data de juntada.
    """
    try:
        dia, mes, ano = doc["dataJuntada"].split("/")
        return date(int(ano), int(mes), int(dia))
    except (AttributeError, KeyError, TypeError, ValueError):
        return None


def _chave_precedente(doc: dict[str, Any]) -> str | None:
    """Monta a chave legivel de um precedente, ex.: ``TST-SUM-392``.

    O ``numero`` sozinho se repete entre tipos (Sumula 392 x OJ 392) e entre
    tribunais, e falta em parte dos precedentes regionais. Registro sem ``id``
    e com ``idTema`` (precedentes BANJUR) usa ``{tribunal}-idTema{idTema}``;
    esse ramo vem antes do de ``tipo``/``numero``, que nos registros BANJUR
    observados chegam nulos. Nos demais, sem ``tipo`` ou ``numero``, a chave
    cai para ``{tribunal}-id{id}``, ou ``None`` quando também falta ``id``.
    """
    tribunal = doc.get("tribunal") or "?"
    tipo = doc.get("tipo")
    numero = doc.get("numero")
    ident = doc.get("id")
    if ident in (None, "") and doc.get("idTema") not in (None, ""):
        return f"{tribunal}-idTema{doc['idTema']}"
    if not tipo or numero in (None, ""):
        return f"{tribunal}-id{ident}" if ident is not None else None
    partes = [tribunal, _TIPOS_PRECEDENTE.get(tipo, tipo)]
    if tipo == "ORIENTACAO_JURISPRUDENCIAL":
        orgao = _ORGAOS_OJ.get(doc.get("orgaoJulgador") or "")
        if orgao is None:
            return f"{'-'.join(partes)}-{numero}-id{ident}"
        partes.append(orgao)
    partes.append(str(numero))
    return "-".join(partes)


def _texto_limpo(html: Any) -> str | None:
    """Converte a ementa HTML em texto, um parágrafo por linha; vazia vira ``None``."""
    if not isinstance(html, str):
        return None
    return html_para_texto(html) or None


def _primeiro_nao_vazio(doc: dict[str, Any], *chaves: str) -> Any:
    for chave in chaves:
        valor = doc.get(chave)
        if valor not in (None, ""):
            return valor
    return None


def _normalizar_documento(raw: dict[str, Any], colecao: str) -> dict[str, Any]:
    """Aplica os renames canonicos a um documento bruto, preservando o resto."""
    doc = {k: v for k, v in raw.items() if not k.startswith(_PREFIXO_HIGHLIGHT)}

    # processo: numeroProcesso nas colecoes de decisao; 'precedentes' nao tem
    # processo e recebe a chave de _chave_precedente.
    if colecao == "precedentes":
        doc["processo"] = _chave_precedente(doc)
    else:
        doc["processo"] = doc.pop("numeroProcesso", None)

    doc["colecao"] = colecao
    doc["tribunal"] = doc.get("tribunal")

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

    # classe_sigla: o valor que o filtro ``classe`` aceita. Acordaos e
    # decisoes monocraticas trazem 'siglaClasseProcesso'; sentencas e
    # recursos de revista trazem a sigla em 'classeProcessual', ao lado do
    # nome em 'classeProcessualPorExtenso'.
    sigla = doc.get("siglaClasseProcesso")
    if not sigla and doc.get("classeProcessualPorExtenso"):
        sigla = doc.get("classeProcessual")
    doc["classe_sigla"] = sigla or None

    if "ementa" in doc:
        doc["ementa"] = _texto_limpo(doc["ementa"])

    for campo in _CAMPOS_TEXTO:
        if campo in doc:
            doc[campo] = normalizar_texto(doc[campo])

    return doc


#: Colunas que :func:`parse_documentos` garante em toda linha, as da busca sem
#: resultado. Com resultados, entram também os campos brutos de cada coleção.
COLUNAS_GARANTIDAS = ["processo", "colecao", "tribunal", "relator", "classe", "classe_sigla"]


def parse_documentos(data: dict[str, Any], colecao: str) -> list[dict[str, Any]]:
    """Extrai e normaliza a lista ``documentos`` do envelope JSON.

    Args:
        data: JSON ja decodificado da resposta.
        colecao: Colecao consultada (usada para preencher a coluna ``colecao``
            e escolher os renames apropriados).

    Returns:
        Lista de dicionarios prontos para virar linhas de ``pd.DataFrame``,
            cada um com as colunas canonicas garantidas (:class:`.schemas.
            OutputListarDecisoesFalcao`) alem dos campos brutos da colecao.
    """
    documentos = data.get("documentos")
    if documentos is None:
        return []
    return [_normalizar_documento(doc, colecao) for doc in documentos]
