"""Parsing helpers for the TJMG second-degree case lookup (``cposg``).

Colunas produzidas por :func:`cposg_parse` (uma linha por recurso):
``id_cnj``, ``processo``, ``processo_interno``, ``segredo_justica``,
``situacao``, ``secretaria``, ``classe``, ``assunto``, ``orgao_julgador``,
``data_cadastramento``, ``data_distribuicao``, ``documento_origem``,
``tipo_documento_origem``, ``principal``, ``partes`` e ``motivo_falha``.

``partes`` e uma lista de dicts ``{"tipo", "nome", "baixa", "advogados"}``,
onde ``advogados`` e uma lista de ``{"oab", "nome"}``. ``oab`` vem como o
TJMG publica, sem validar formato, e e ``None`` quando a celula esta vazia.
"""
from __future__ import annotations

import re
from typing import NamedTuple

from juscraper.common.cnj import CNJ_FORMATADO, clean_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import clean_html
from juscraper.core.failures import COLUNA_MOTIVO_FALHA, MOTIVO_NAO_ENCONTRADO, MOTIVO_RESPOSTA_INESPERADA
from juscraper.core.html import HtmlElement, css_select, element_text, parse_html, remover_elemento
from juscraper.core.tabelas import coerce_br_date_columns

_BLOCK_TAG = '<table width="100%" class="tabela_formulario">'
_BLOCK_SEP = re.compile(_BLOCK_TAG)
_TOTAL_RE = re.compile(r"(Processos nesta p\S*gina</u>:\s*)(\d+)")
_SEM_PROXIMA_RE = re.compile(r'id="frmProximo"[^>]*>\s*&nbsp;\s*</form>')
_CNJ_RE = re.compile(rf"NUMERA\S*O \S*NICA:\s*({CNJ_FORMATADO})")
_PARTES_LINK_RE = re.compile(r"proc_partes_advogados2\.jsp\?listaProcessos=(\d{17})")
_PRINCIPAL_RE = re.compile(r'id="campoPrincipal"[^>]*>\s*<b>\s*Principal')
_SEGREDO_RE = re.compile(r"segredo de justi", re.IGNORECASE)
_NOT_FOUND_RE = re.compile(r"Nenhum processo encontrado", re.IGNORECASE)


def _field_by_id(block: str, field_id: str) -> str | None:
    m = re.search(rf'id="{field_id}"[^>]*>(.*?)</td>', block, re.DOTALL)
    return clean_html(m.group(1)) if m else None


def _field_by_label(block: str, label: str) -> str | None:
    m = re.search(
        r"<b>\s*" + re.escape(label) + r":(?:&nbsp;)?\s*</b>\s*</td>\s*<td[^>]*>(.*?)</td>",
        block,
        re.DOTALL | re.IGNORECASE,
    )
    return clean_html(m.group(1)) if m else None


def format_numero_tjmg(digits: str) -> str:
    """Formata 17 digitos no padrao ``1.0000.26.408376-7/001``."""
    return f"{digits[0]}.{digits[1:5]}.{digits[5:7]}.{digits[7:13]}-{digits[13]}/{digits[14:17]}"


def extract_partes_ids(html: str) -> list[str]:
    """Numeros TJMG (17 digitos) do link de partes/advogados de cada recurso, na ordem da pagina.

    O mesmo link que :func:`parse_resultado` liga ao recurso (``_partes_id``):
    o primeiro de cada bloco com a numeracao unica.
    """
    links = (_PARTES_LINK_RE.search(block) for block, _ in _blocos_de_recurso(html))
    return list(dict.fromkeys(m.group(1) for m in links if m))


def _blocos_de_recurso(html: str) -> list[tuple[str, str]]:
    """``(bloco, CNJ)`` de cada bloco da pagina de resultado com a numeracao unica; os demais nao sao recurso."""
    return [(block, m.group(1)) for block in _BLOCK_SEP.split(html)[1:] if (m := _CNJ_RE.search(block))]


def _numero_interno(block: str) -> str | None:
    """O numero TJMG do recurso, do cabecalho do bloco ou do link das partes; ``None`` sem nenhum dos dois."""
    if interno := re.search(r"MERO TJMG:\s*(\d\.\d{4}\.\d{2}\.\d{6}-\d/\d{3})", block):
        return interno.group(1)
    link = _PARTES_LINK_RE.search(block)
    return format_numero_tjmg(link.group(1)) if link else None


def separar_por_numero(html: str, numeros: list[str]) -> dict[str, str | None] | None:
    """A pagina de resultado de cada um dos ``numeros`` (so digitos) pedidos juntos; ``None`` no que o portal nao tem.

    O portal responde a um CNJ com todos os recursos da base (o numero TJMG sem
    a sequencia, ``1.0000.21.077223-2``) em que ha recurso com ele, inclusive os
    de CNJ proprio, como o agravo; e ao numero TJMG, com aquele recurso so. A
    mesma regra refaz a pagina de cada numero, com os recursos na ordem do lote,
    que e a da consulta de um so (conferido em 26/12/2026, #1479).

    Devolve ``None`` quando a ligacao nao e certa: total da pagina ausente ou
    diferente do de recursos lidos, botao "Proximo" preenchido (ele vem vazio
    mesmo com 102 recursos: a consulta por numero nao pagina), recurso sem numero TJMG ou que nao e de
    nenhum dos ``numeros``.
    """
    if _NOT_FOUND_RE.search(html):
        return dict.fromkeys(numeros)
    recursos = [
        _Recurso(block, clean_cnj(cnj), clean_cnj(_numero_interno(block) or ""))
        for block, cnj in _blocos_de_recurso(html)
    ]
    do_numero = {numero: _recursos_do_numero(recursos, numero) for numero in numeros}
    ligados = {recurso for lista in do_numero.values() for recurso in lista}
    total = _TOTAL_RE.search(html)
    if total is None or int(total.group(2)) != len(recursos) or not _SEM_PROXIMA_RE.search(html):
        return None
    if not ligados.issuperset(recursos):
        return None
    cabecalho = _BLOCK_SEP.split(html, maxsplit=1)[0]
    return {numero: _pagina_com(cabecalho, lista) if lista else None for numero, lista in do_numero.items()}


class _Recurso(NamedTuple):
    """Um bloco da pagina de resultado, com o CNJ e o numero TJMG so em digitos (vazio, se a pagina nao o traz)."""

    block: str
    cnj: str
    interno: str

    @property
    def base(self) -> str:
        """O numero TJMG sem os tres digitos da sequencia."""
        return self.interno[:-3]


def _recursos_do_numero(recursos: list[_Recurso], numero: str) -> list[_Recurso]:
    """Os recursos que a consulta so de ``numero`` traria: os das bases do CNJ, ou o do numero TJMG."""
    bases = {recurso.base for recurso in recursos if recurso.cnj == numero}
    return [r for r in recursos if r.interno and (r.base in bases or r.interno == numero)]


def _pagina_com(cabecalho: str, recursos: list[_Recurso]) -> str:
    """A pagina de resultado so com ``recursos``, com o total deles no cabecalho."""
    inicio = _TOTAL_RE.sub(rf"\g<1>{len(recursos)}", cabecalho)
    return _BLOCK_TAG.join([inicio, *(recurso.block for recurso in recursos)])


def motivo_do_resultado(html: str) -> str | None:
    """Motivo de falha da pagina ``proc_resultado2.jsp`` que nao traz recurso; ``None`` quando traz.

    ``nao_encontrado`` e o aviso "Nenhum processo encontrado" do portal.
    ``resposta_inesperada`` e a pagina sem esse aviso e sem bloco com a
    numeracao unica (manutencao, formulario, pagina de outro tipo), que antes
    saia como numero nao encontrado. Recurso e o mesmo bloco que
    :func:`parse_resultado` le.
    """
    if _NOT_FOUND_RE.search(html):
        return MOTIVO_NAO_ENCONTRADO
    if not _blocos_de_recurso(html):
        return MOTIVO_RESPOSTA_INESPERADA
    return None


def parse_resultado(html: str) -> list[dict]:
    """Extrai um dict por recurso (bloco com a numeracao unica) da pagina ``proc_resultado2.jsp``."""
    if _NOT_FOUND_RE.search(html):
        return []
    rows = []
    for block, cnj in _blocos_de_recurso(html):
        link = _PARTES_LINK_RE.search(block)
        # O aviso de segredo aparece logo apos o cabecalho, antes do proximo bloco.
        segredo = link is None and bool(_SEGREDO_RE.search(block))
        rows.append({
            "processo": cnj,
            "processo_interno": _numero_interno(block),
            "segredo_justica": segredo,
            "situacao": _field_by_id(block, "campoStatus"),
            "secretaria": _field_by_id(block, "campoSecretaria"),
            "classe": _field_by_id(block, "campoClasse"),
            "assunto": _field_by_label(block, "Assunto"),
            "orgao_julgador": _field_by_id(block, "campoCamara"),
            "data_cadastramento": _field_by_label(block, "Data Cadastramento"),
            "data_distribuicao": _field_by_label(block, "Data Distribuição"),
            "documento_origem": _field_by_label(block, "Documento Origem") or None,
            "tipo_documento_origem": _field_by_label(block, "Tipo Documento Origem") or None,
            "principal": None if segredo else _PRINCIPAL_RE.search(block) is not None,
            "_partes_id": link.group(1) if link else None,
        })
    return rows


def _parse_advogados(content_td: HtmlElement) -> list[dict]:
    advogados = []
    for tr in content_td.iter("tr"):
        tds = [c for c in tr if c.tag == "td"]
        # Linha-folha de duas celulas: o <b> e a subtabela excluem a linha do
        # rotulo "Advogado(s):", que envolve a tabela interna. Usa a estrutura,
        # nao o rotulo, para aceitar variacoes de rotulo; uma tabela alheia de
        # duas celulas sem <b>/subtabela pode entrar como advogado, mas nenhum
        # sample capturado tem esse caso.
        # A OAB nao e validada para preservar inscricoes fora do padrao.
        if (
            len(tds) != 2
            or next(tds[0].iter("b"), None) is not None
            or next(tds[1].iter("table"), None) is not None
        ):
            continue
        oab = element_text(tds[0], strip=True) or None
        nome = re.sub(r"^-\s*", "", element_text(tds[1], " ", strip=True))
        if oab is not None or nome:
            advogados.append({"oab": oab, "nome": nome})
    return advogados


def _parse_parte(label_td: HtmlElement, content_td: HtmlElement) -> dict:
    tipo = element_text(label_td, " ", strip=True).rstrip(":").strip()
    tipo = re.sub(r"\s*\(.*?\)", "", tipo).strip()
    advogados = _parse_advogados(content_td)
    for table in list(content_td.iter("table")):
        remover_elemento(table)

    baixa = None
    baixa_b = next(
        (b for b in content_td.iter("b") if b.text and "Baixa" in b.text and len(b) == 0),
        None,
    )
    if baixa_b is not None:
        if baixa_b.tail:
            texto = baixa_b.tail
        else:
            irmao = baixa_b.getnext()
            texto = element_text(irmao) if irmao is not None else ""
        baixa = texto.strip() or None
        remover_elemento(baixa_b)
    nome = element_text(content_td, " ", strip=True)
    if baixa:
        nome = nome.replace(baixa, "").strip()
    return {"tipo": tipo, "nome": nome, "baixa": baixa, "advogados": advogados}


def parse_partes(html: str) -> list[dict]:
    """Extrai partes e advogados da pagina ``proc_partes_advogados2.jsp``."""
    # Cada parte é a célula do rótulo e a ``td`` seguinte, com o nome e os advogados (o comentário no meio não conta).
    rotulos = css_select(parse_html(html), 'td[width="10%"][valign="top"]')
    pares = ((label_td, next(label_td.itersiblings("td"), None)) for label_td in rotulos)
    return [_parse_parte(label_td, content_td) for label_td, content_td in pares if content_td is not None]


def _linhas_do_item(item: dict) -> list[dict]:
    """Linhas de um item de :func:`cposg_download`: uma por recurso, ou a do numero sem recurso."""
    html = item.get("resultado")
    recursos = parse_resultado(html) if html else []
    if not recursos:
        motivo = motivo_do_resultado(html) if html else item.get("motivo_falha")
        return [{"id_cnj": item["id_cnj"], COLUNA_MOTIVO_FALHA: motivo}]
    partes = item.get("partes", {})
    motivos_partes = item.get("motivo_falha_partes") or {}
    rows = []
    for rec in recursos:
        partes_id = rec.pop("_partes_id")
        partes_html = partes.get(partes_id) if partes_id else None
        rec["partes"] = parse_partes(partes_html) if partes_html else None
        rows.append({"id_cnj": item["id_cnj"], **rec, COLUNA_MOTIVO_FALHA: motivos_partes.get(partes_id)})
    return rows


def cposg_parse(raw: list[dict]) -> pd.DataFrame:
    """Transforma a saida de :func:`cposg_download` em DataFrame (uma linha por recurso).

    O numero sem recurso (nao encontrado ou consulta que falhou) vira uma
    linha so com ``id_cnj`` e ``motivo_falha``, para distinguir "consultado
    mas ausente" de "nunca consultado". Com a pagina de resultado, o motivo
    sai dela, por :func:`motivo_do_resultado`; sem a pagina, do
    ``motivo_falha`` do item. No recurso, ``motivo_falha`` e o
    da pagina de partes (``motivo_falha_partes`` do item), e ``partes`` fica
    ``None``. Recurso em segredo de justica vem com ``segredo_justica=True``,
    ``partes=None`` e ``motivo_falha=None``. O parse nao avisa: o aviso das
    falhas sai no download.
    """
    df = pd.DataFrame([row for item in raw for row in _linhas_do_item(item)])
    coerce_br_date_columns(df, ["data_cadastramento", "data_distribuicao"])
    return df
