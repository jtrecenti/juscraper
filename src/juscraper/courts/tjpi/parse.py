"""Lê o HTML da pesquisa de jurisprudência do TJPI."""

from __future__ import annotations

import re

from juscraper.common.avisos import avisar
from juscraper.common.cnj import CNJ_FORMATADO_RE
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import normalizar_texto
from juscraper.core.html import HtmlElement, css_first, css_select, element_text, parse_html
from juscraper.core.tabelas import coerce_br_date_columns
from juscraper.schemas.cjsg import TipoDaDecisao, instancia_do_orgao

#: O link de cada decisão, ``/jurisprudences/<id>/public``.
_LINK_DA_DECISAO = re.compile(r"/jurisprudences/(\d+)/public")


# A citação que o portal põe no fim do texto, um campo por linha:
# "(TJPI - \n APELAÇÃO CÍVEL\n 0800346-03.2026.8.18.0042 -\n Relator: FULANO -\n 3ª Câmara\n - Data 16/12/2026\n )".
# A das súmulas traz "SÚMULA\n 14 -" e o Tribunal Pleno como relator, e fica de fora.
_CITACAO = re.compile(
    r"\(TJPI -\s*\n\s*(?P<classe>[^\n]+)\n\s*[\d./-]{8,} -\s*\n"
    r"\s*Relator:[ \t]*(?P<relator>[^\n]*?)[ \t]*-\n"
    r"\s*(?P<orgao_julgador>[^\n]*)\n"
    r"\s*- Data [^\n]*\n\s*\)$"
)
_ROTULO_DA_EMENTA = re.compile(r"\Aementa\b[\s:.–-]*", re.IGNORECASE)

# Nas decisões terminativas e nas teses, a ementa própria fica entre o cabeçalho (partes e, em parte delas, o
# título "DECISÃO TERMINATIVA") e o corpo. O texto vem sem quebras de linha: dois ou mais espaços separam os blocos.
_TITULO = r"(?:DECISÃO|Decisão|JULGAMENTO|Julgamento)(?: (?i:TERMINATIVA|MONOCRÁTIC[AO]))+"
_TROCA_DE_BLOCO = r"(?<!\s)\s{2,}"
# O rótulo ("EMENDA" é erro de digitação do portal) ou, sem ele, uma frase em maiúsculas com ponto ou travessão
# ("DIREITO CIVIL. APELAÇÃO"). O bloco que segue dois-pontos é citação de precedente.
_ROTULO = r"(?:EMEN[TD]A|Ementa)\b[\s:.–-]*"
_INICIO_DA_EMENTA = re.compile(
    rf"\A{_ROTULO}|(?<![:\s])\s{{2,}}(?:{_TITULO}:?\s+)*"
    rf"(?:{_ROTULO}|(?!{_TITULO})(?=[A-ZÀ-Ú]{{4,}},?(?: [A-ZÀ-Ú/,-]+)*(?:\.| –) [A-Z\d]))"
)
# O título, o relatório ou a frase que abre o corpo. O título seguido de outra palavra em maiúsculas é frase da
# ementa ("DECISÃO MONOCRÁTICA MANTIDA"), e "Trata-se" só abre o corpo depois de um título ou da troca de bloco.
_INICIO_DO_CORPO = re.compile(
    rf"{_TROCA_DE_BLOCO}(?:{_TITULO}|DECISÃO\b)(?!\.| (?!RELAT|VISTOS)[A-ZÀ-Ú]{{2,}})|\s{_TITULO}(?=\s{{2,}})"
    rf"|{_TROCA_DE_BLOCO}(?:(?:[IVX]+|\d+)\s*[-–.]?\s*)?(?:DO )?(?i:RELAT(?:ÓRI)?O)\b"
    rf"|(?<=[^\w,]\s)(?:{_TITULO}\s+)?(?:Vistos|VISTOS|Visto etc)\b"
    rf"|(?:{_TROCA_DE_BLOCO}|(?:{_TITULO}|DECISÃO)\s+)(?i:(?:trata|cuida)m?(?:-se| os autos))\b"
)


def _ementa_propria(texto: str) -> str | None:
    """A ementa da própria decisão, sem o rótulo; ``None`` sem ela, ou quando não se reconhece onde ela acaba."""
    inicio = _INICIO_DA_EMENTA.search(texto)
    if not inicio or _INICIO_DO_CORPO.search(texto, 0, inicio.start()):
        return None
    corpo = _INICIO_DO_CORPO.search(texto, inicio.end())
    return texto[inicio.end():corpo.start()].strip() if corpo else None


def _extrair_campos_inteiro_teor(full_text: str) -> dict:
    campos: dict = {"inteiro_teor": full_text, "ementa": _ementa_propria(full_text)}
    if classe := re.search(r"CLASSE:\s*(.+?)(?:\s*\(\d+\))", full_text, re.IGNORECASE):
        campos["classe"] = classe.group(1).strip()
    if assunto := re.search(r"ASSUNTO\(?S?\)?\s*:\s*\[(.+?)\]", full_text, re.IGNORECASE):
        campos["assunto"] = assunto.group(1).strip()
    return campos


# As reticências que a página põe, numa linha própria, depois do trecho cortado.
_RETICENCIAS_DO_TRECHO = re.compile(r"\s*\n\s*\.\.\.$")


def _texto_visivel(div: HtmlElement) -> str:
    """O resumo que a página mostra: o texto do bloco, com os termos destacados, até o ``div`` do inteiro teor.

    As reticências do corte ficam, na mesma linha, para que o trecho não pareça completo.
    """
    partes = [div.text or ""]
    for filho in div:
        if filho.tag == "div":
            break
        partes += (element_text(filho), filho.tail or "")
    return _RETICENCIAS_DO_TRECHO.sub(" ...", "".join(partes).strip())


def _id_documento(item_div: HtmlElement) -> dict:
    """``{"id_documento": <id>}``, do link da decisão; vazio sem ele."""
    links = (_LINK_DA_DECISAO.search(a.get("href") or "") for a in item_div.iter("a"))
    return next(({"id_documento": link.group(1)} for link in links if link), {})


def _campos_do_texto(full_text: str, visiveis: dict[str, str]) -> dict[str, str | None]:
    """Os campos do texto que o portal dá para copiar; ``visiveis`` são os que a página já mostrou.

    No acórdão, o texto é a ementa, com o rótulo no começo e a citação no fim, e ``inteiro_teor`` sai ``None``.
    """
    campos: dict[str, str | None]
    citacao = _CITACAO.search(full_text)
    if visiveis.get("tipo", "").startswith("Acórdão"):
        ementa = full_text[:citacao.start()] if citacao else full_text
        campos = {"ementa": _ROTULO_DA_EMENTA.sub("", ementa.strip()) or None, "inteiro_teor": None}
    else:
        campos = _extrair_campos_inteiro_teor(full_text)
    if citacao:
        campos |= {campo: valor.strip() for campo, valor in citacao.groupdict().items() if valor.strip()}
    return campos


def _parse_item(item_div: HtmlElement) -> dict:
    """Os campos de um resultado da página de busca."""
    result: dict = {}

    badge = next((s for s in item_div.iter("span") if "badge" in (s.get("class") or "")), None)
    if badge is not None:
        result["tipo"] = element_text(badge, strip=True)

    h6 = next(item_div.iter("h6"), None)
    if h6 is not None and (date_match := re.search(r"(\d{2}/\d{2}/\d{4})", element_text(h6, strip=True))):
        result["data_publicacao"] = date_match.group(1)

    summary_div = css_first(item_div, "div.text-justify")
    if summary_div is not None and (resumo := _texto_visivel(summary_div)):
        result["resumo"] = resumo

    hidden_div = css_first(item_div, "div.d-none")
    if hidden_div is not None:
        result |= _campos_do_texto(normalizar_texto(element_text(hidden_div, strip=True)), result)

    # O título traz o assunto e o CNJ; o texto da decisão nem sempre traz "Processo nº", e o
    # número que segue o rótulo pode ser outro (o de origem citado na decisão).
    h5 = next(item_div.iter("h5"), None)
    if h5 is not None and (cnj := CNJ_FORMATADO_RE.search(element_text(h5))):
        result["processo"] = cnj.group()

    return result | _id_documento(item_div)


# As colunas da tabela, com ou sem resultados; a que nenhuma decisão traz sai vazia.
_COLUNAS = [
    "processo", "tipo", "tipo_decisao", "classe", "assunto", "relator", "orgao_julgador", "instancia",
    "data_publicacao", "ementa", "resumo", "inteiro_teor", "id_documento",
]


_TIPO_DO_ROTULO: dict[str, TipoDaDecisao] = {
    "Acórdão": "acordao", "Decisão Terminativa": "monocratica", "Súmula": "sumula", "Tese": "tese",
}


def _tipo_da_decisao(rotulo: str) -> TipoDaDecisao | None:
    """O tipo pelo começo da etiqueta do portal, que segue com o grau ("Acórdão de 2º Grau")."""
    return next((tipo for comeco, tipo in _TIPO_DO_ROTULO.items() if rotulo.startswith(comeco)), None)


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por decisão das páginas HTML.

    Args:
        resultados_brutos: O HTML de cada página da busca.
    """
    registros = []
    for html in resultados_brutos:
        doc = parse_html(html)
        items = css_select(doc, 'div[data-controller="clipboard reveal"]')
        for item in items:
            registro = _parse_item(item)
            if registro:
                # Vazia sem a citação, de onde sai o órgão, como nas súmulas.
                registro["instancia"] = instancia_do_orgao(registro.get("orgao_julgador"))
                registro["tipo_decisao"] = _tipo_da_decisao(registro.get("tipo") or "")
                registros.append(registro)

    df = pd.DataFrame(registros, columns=_COLUNAS)
    acordaos = df["tipo"].str.startswith("Acórdão", na=False)
    if sem_citacao := int((acordaos & df["relator"].isna()).sum()):
        avisar(
            f"TJPI: {sem_citacao} acórdão(s) sem relator nem orgao_julgador: o texto da busca não termina na citação "
            "que o parser lê, e o que houver dela ficou no fim da ementa."
        )
    coerce_br_date_columns(df, ["data_publicacao"])
    return df
