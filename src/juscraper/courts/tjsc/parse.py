"""Lê o HTML da pesquisa de jurisprudência do TJSC."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date

from juscraper.common.avisos import avisar
from juscraper.common.cnj import format_cnj
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto, sem_acento
from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    element_classes,
    element_text,
    inner_html,
    parse_html,
)
from juscraper.core.tabelas import coerce_br_date_columns, esvaziar_data_ausente

_FIELD_MAP = {
    "PROCESSO": "processo",
    "UF": "uf",
    "ORGAO JULGADOR": "orgao_julgador",
    "DATA DO JULGAMENTO": "data_julgamento",
    "DATA DA PUBLICACAO": "data_publicacao",
    "RELATOR": "relator",
    "RELATORA": "relator",
    # Nas sentenças, nos despachos e nos termos de audiência do primeiro grau.
    "MAGISTRADO": "relator",
    "MAGISTRADA": "relator",
    "EMENTA": "ementa",
    "DECISAO": "decisao",
}

# Campos de texto longo. O portal os mostra com ``white-space: pre-line``
# (classe ``quebraLinha``): o ``\r\n`` do texto separa os parágrafos.
_CAMPOS_TEXTO_LONGO = frozenset({"ementa", "decisao"})


def _valor_do_rotulo(rotulo: HtmlElement) -> HtmlElement | None:
    """O ``resValue`` que segue ``rotulo``, antes do próximo rótulo.

    A DECISÃO vem em dois: o ``limitado``, que o portal recorta na tela, e o
    ``completo``, com o mesmo texto; vale o ``completo``. Parear rótulos e
    valores pela posição deslocaria os campos seguintes.
    """
    valores: list[HtmlElement] = []
    for irmao in rotulo.itersiblings("div"):
        classes = element_classes(irmao)
        if "resLabel" in classes:
            break
        if "resValue" in classes:
            valores.append(irmao)
    completos = [valor for valor in valores if "completo" in element_classes(valor)]
    return next(iter(completos or valores), None)


def _resolve_field(label: str) -> str | None:
    """O campo do rótulo, sem acento, pelo nome exato ou por parte dele."""
    normalized_label = sem_acento(label)
    direct_match = _FIELD_MAP.get(normalized_label)
    if direct_match:
        return direct_match

    for field_label, field_key in _FIELD_MAP.items():
        if field_label in normalized_label:
            return field_key
    return None


def _extract_class(value: HtmlElement) -> str | None:
    """Classe do campo PROCESSO, lida do ``<span>`` da segunda coluna do ``div.row``.

    O ``<span>`` traz ``<código> - <classe>`` (``ApCiv - Apelação``, ``HC TR -
    Habeas Corpus Criminal TR``, ``422070 - Recurso Administrativo``). A classe é
    o texto depois do primeiro `` - ``, como o portal a escreve, ou o texto
    inteiro sem `` - ``. Sem a segunda coluna ou sem o ``<span>``, não há classe.
    """
    linha = css_first(value, "div.row")
    colunas = [filho for filho in linha if filho.tag == "div"] if linha is not None else []
    span = colunas[1].find(".//span") if len(colunas) > 1 else None
    if span is None:
        return None
    texto = " ".join(element_text(span, " ").split())
    return texto.partition(" - ")[2] or texto or None


def _raw_process_number(value: HtmlElement) -> str | None:
    """O número do processo sem o sufixo ``/TJSC`` ou ``/SC``; ``None`` sem ele.

    O número costuma vir no link ``a.numero-processo``; alguns registros (do
    Conselho da Magistratura, por exemplo) trazem só o texto ``<número>/TJSC``.
    O sufixo sai antes de formatar, também nos números fora do padrão CNJ.
    """
    link = css_first(value, "a.numero-processo")
    if link is not None:
        return element_text(link, strip=True).removesuffix("/TJSC").removesuffix("/SC")
    for raw in value.itertext():
        text = raw.strip()
        if text.endswith("/TJSC"):
            return text.removesuffix("/TJSC")
    return None


def _extract_process_fields(value: HtmlElement) -> dict[str, str]:
    """O número do processo e a classe do campo PROCESSO."""
    fields = {}
    raw_process = _raw_process_number(value)
    if raw_process:
        fields["processo"] = format_cnj(raw_process, strict=False) or raw_process
    process_class = _extract_class(value)
    if process_class is not None:
        fields["classe"] = process_class
    return fields


def _parse_result_item(item: HtmlElement) -> dict:
    """Os campos de um ``div.resultadoItem``."""
    result = {}
    for label in css_select(item, "div.resLabel"):
        key = _resolve_field(element_text(label, strip=True).upper())
        value = _valor_do_rotulo(label)
        if not key or value is None:
            continue

        if key == "processo":
            result.update(_extract_process_fields(value))
            continue
        if key in _CAMPOS_TEXTO_LONGO:
            result[key] = html_para_texto(inner_html(value), preservar_quebras=True) or ""
        else:
            result[key] = element_text(value, strip=True)

    if "decisao" in result:
        result.setdefault("ementa", result["decisao"])

    return result


def _id_e_tipo(item: HtmlElement) -> dict[str, str | None]:
    """O código do documento (``id="resultado<código>"``) e o tipo dele, que vem sem rótulo, acima do processo."""
    tipo = css_first(item, "div.resValueTipoJurisprudencia")
    return {
        "id_jurisprudencia": (item.get("id") or "").removeprefix("resultado") or None,
        "tipo_documento": None if tipo is None else element_text(tipo, strip=True) or None,
    }


def _iter_result_items(resultados_brutos: list) -> Iterator[HtmlElement]:
    """Os resultados de todas as páginas."""
    for html in resultados_brutos:
        doc = parse_html(html)
        yield from css_select(doc, "div.resultadoItem")


def _avisar_campos_vazios(registros: list[dict]) -> None:
    """Avisa os registros sem número de processo e os com processo e sem classe."""
    vazios = {
        ("número de processo", "processo"): sum("processo" not in r for r in registros),
        ("classe", "classe"): sum("processo" in r and "classe" not in r for r in registros),
    }
    for (descricao, coluna), quantos in vazios.items():
        if quantos:
            avisar(
                f"TJSC cjsg: {quantos} registro(s) sem {descricao} reconhecível; "
                f"a coluna '{coluna}' fica vazia nessas linhas."
            )


#: Como o portal grava a data de julgamento que falta: 01/01/1900, o "zero" de data do SQL Server.
#: Em 20/12/2026, sem termo, 29 decisões tinham esse dia, de turmas recursais (criadas nos anos
#: 1990) e de processos de 2009 a 2013; nenhuma tinha 30/12/1899, 01/01/1970 ou 01/01/0001, e a
#: publicação dessas decisões vinha vazia.
DATA_AUSENTE = date(1900, 1, 1)

# Colunas da busca sem resultado, as mesmas da busca com resultados. Com
# resultados, as colunas saem dos rótulos que cada decisão traz.
_COLUNAS = [
    "processo", "classe", "orgao_julgador", "relator", "data_julgamento",
    "data_publicacao", "ementa", "uf", "decisao", "id_jurisprudencia", "tipo_documento",
]


def cjsg_parse_manager(resultados_brutos: list) -> pd.DataFrame:
    """Uma linha por decisão das páginas HTML.

    As datas vêm vazias quando o portal grava 01/01/1900 (:data:`DATA_AUSENTE`).

    Args:
        resultados_brutos: Páginas HTML, uma string por página.
    """
    registros = []
    for item in _iter_result_items(resultados_brutos):
        registro = _parse_result_item(item)
        if registro and ("ementa" in registro or "processo" in registro):
            registros.append({**registro, **_id_e_tipo(item)})

    _avisar_campos_vazios(registros)

    if not registros:
        return pd.DataFrame(columns=_COLUNAS)
    df = pd.DataFrame(registros)

    esvaziar_data_ausente(df, ["data_julgamento", "data_publicacao"], DATA_AUSENTE)
    coerce_br_date_columns(df, ["data_julgamento", "data_publicacao"])

    principais = [
        "processo", "classe", "orgao_julgador", "relator",
        "data_julgamento", "data_publicacao", "ementa",
    ]
    cols_principais = [c for c in principais if c in df.columns]
    do_documento = ["id_jurisprudencia", "tipo_documento"]
    cols_restantes = [c for c in df.columns if c not in principais + do_documento]
    df = df[cols_principais + cols_restantes + do_documento]
    return df
