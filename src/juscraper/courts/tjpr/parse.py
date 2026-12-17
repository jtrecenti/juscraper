"""Functions for parsing specific to TJPR."""
import pandas as pd

from juscraper.core.avisos import avisar
from juscraper.core.failures import falha_vira_linha
from juscraper.core.html import HtmlElement, css_first, element_text, parse_html
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import coerce_br_date_columns
from juscraper.utils.pagination import exigir_pagina
from juscraper.utils.texto import chave_de_comparacao

from .download import _RESULTADOS, get_ementa_completa
from .exceptions import EmentaPendenteWarning

#: Texto que o portal mostra no lugar da ementa ainda não liberada ao público.
EMENTA_PENDENTE = "Conteúdo pendente de análise e liberação para consulta pública."
_CHAVE_EMENTA_PENDENTE = chave_de_comparacao(EMENTA_PENDENTE)


def _ementa_pendente(texto: str) -> bool:
    """Diz se ``texto`` é o aviso do portal de ementa não liberada, e não uma ementa."""
    return chave_de_comparacao(texto) == _CHAVE_EMENTA_PENDENTE


def _extract_processo(dados_td: HtmlElement) -> str:
    processo_a = css_first(dados_td, "a.decisao.negrito")
    if processo_a is not None:
        return element_text(processo_a, strip=True)

    processo = ""
    for div in dados_td.iter("div"):
        if "Processo:" not in element_text(div):
            continue
        processo_div = [filho for filho in div.iter("div") if filho is not div]
        if processo_div:
            processo = element_text(processo_div[0], strip=True)
    return processo


def _valor_do_trecho(texto: str, label: str, proximo: str | None, *, use_text_sibling: bool) -> str:
    value = texto.rsplit(label, maxsplit=1)[-1].strip()
    if value or not use_text_sibling:
        return value
    return (proximo or "").strip()


def _extract_labeled_value(
    dados_td: HtmlElement,
    label: str,
    *,
    use_text_sibling: bool = False,
) -> str:
    for el in dados_td.iter():
        if el.text and label in el.text:
            return _valor_do_trecho(el.text, label, el.tail, use_text_sibling=use_text_sibling)
        if el is not dados_td and el.tail and label in el.tail:
            parent = el.getparent()
            cauda_pai = parent.tail if parent is not None else None
            return _valor_do_trecho(el.tail, label, cauda_pai, use_text_sibling=use_text_sibling)
    return ""


def _extract_ementa(
    ementa_td: HtmlElement,
    id_registro: str,
    criterio: str | None,
    request_fn: RequestFn | None,
    action_type: str = "exibirTextoCompleto",
) -> str | None:
    """Ementa da linha, completa quando o portal a trunca em "Leia mais..".

    O texto sai do ``div#ementa<id>``, sem o link "Leia mais..", sem a nota "A
    expressão foi encontrada..." do TJ e sem a autoria das ementas da Corte
    IDH, e sem separador entre os nós: o destaque do termo buscado pode cair no
    meio da palavra ("<span>DANO</span>S MORAIS"). Sem ``request_fn`` a ementa
    fica truncada; o ``criterio`` vazio não impede a busca da completa. A
    decisão sem ementa (monocrática, em geral) vem com o ``div`` vazio e sai
    ``None``, como a decisão cuja ementa o portal ainda não liberou, que vem
    com o aviso :data:`EMENTA_PENDENTE` no lugar do texto.
    """
    truncada = "leia mais" in element_text(ementa_td).lower()
    ementa_el = css_first(ementa_td, f"div#ementa{id_registro}") if id_registro else None
    alvo = ementa_el if ementa_el is not None else ementa_td
    # Na Corte IDH o link fica dentro do ``div#ementa<id>``; no TJ, fora.
    for link in list(alvo.iter("a")):
        link.drop_tree()
    ementa = element_text(alvo).strip()
    if _ementa_pendente(ementa):
        return None
    if not truncada or not id_registro or request_fn is None:
        return ementa or None

    try:
        return get_ementa_completa(request_fn, action_type, id_registro, criterio or "")
    except Exception as error:
        # A falha de uma ementa completa não invalida os demais resultados da página; a que encerra
        # (bloqueio) ou propaga sobe ao laço de páginas.
        if not falha_vira_linha(error):
            raise
        return f"{ementa}\n[Erro ao buscar ementa completa: {error}]"


def _input_value(td: HtmlElement, name: str) -> str:
    field = css_first(td, f'input[name="{name}"]')
    return str(field.get("value") or "") if field is not None else ""


def _parse_row_corte_idh(
    id_caso: str,
    dados_td: HtmlElement,
    ementa_td: HtmlElement,
    criterio: str | None,
    request_fn: RequestFn | None,
) -> dict[str, str | None]:
    """Linha da Corte IDH: sem processo, órgão nem relator, que o portal não tem.

    Chaves na ordem da linha do TJ.
    """
    caso_a = css_first(dados_td, "a.cidh-text")
    caso = element_text(caso_a, strip=True).removeprefix("Caso:").strip() if caso_a is not None else ""
    return {
        "processo": None,
        "orgao_julgador": None,
        "relator": None,
        "data_julgamento": _extract_labeled_value(dados_td, "Data Julgamento:"),
        "ementa": _extract_ementa(ementa_td, id_caso, criterio, request_fn, "exibirTextoCompletoCidh"),
        "fonte": "Corte IDH",
        "caso": caso,
    }


def _parse_row(
    row: HtmlElement,
    criterio: str | None,
    request_fn: RequestFn | None,
    *,
    incluir_corte_idh: bool = False,
) -> dict[str, str | None] | None:
    # O portal mistura precedentes da Corte IDH na tabela de jurisprudência
    # (ver a divisão das 50 linhas em ``download.py``).
    corte_idh = css_first(row, 'input[name="idsSelecionadosCidh"]')
    if corte_idh is not None and not incluir_corte_idh:
        return None

    cols = list(row.iter("td"))
    if len(cols) < 2:
        return None

    dados_td, ementa_td = cols[:2]
    if corte_idh is not None:
        id_caso = corte_idh.get("value") or ""
        return _parse_row_corte_idh(id_caso, dados_td, ementa_td, criterio, request_fn)

    resultado: dict[str, str | None] = {
        "processo": _extract_processo(dados_td),
        "orgao_julgador": _extract_labeled_value(dados_td, "Órgão Julgador:"),
        "relator": _extract_labeled_value(dados_td, "Relator:", use_text_sibling=True),
        "data_julgamento": _extract_labeled_value(dados_td, "Data Julgamento:", use_text_sibling=True),
        "ementa": _extract_ementa(
            ementa_td, _input_value(dados_td, "idsSelecionados"), criterio, request_fn
        ),
    }
    if incluir_corte_idh:
        resultado["fonte"] = "TJPR"
        resultado["caso"] = None
    return resultado


def _linha_com_ementa_pendente(row: HtmlElement) -> bool:
    cols = list(row.iter("td"))
    return len(cols) >= 2 and _ementa_pendente(element_text(cols[1]))


# Colunas na ordem do DataFrame, para a busca sem resultado também as trazer;
# com ``incluir_corte_idh``, toda linha (do TJ e da Corte IDH) traz ``fonte`` e ``caso``.
_COLUNAS = ["processo", "orgao_julgador", "relator", "data_julgamento", "ementa"]
_COLUNAS_CORTE_IDH = ["fonte", "caso"]


def ajustar_tabela_gravada(tabela: pd.DataFrame, *, incluir_corte_idh: bool) -> pd.DataFrame:
    """A tabela de uma pasta de ``retomada`` como :func:`cjsg_parse` a daria com ``incluir_corte_idh``.

    A pasta guarda as páginas lidas como a coleta as leu: com as linhas da
    Corte IDH e as colunas ``fonte`` e ``caso`` só quando a coleta foi feita
    com ``incluir_corte_idh=True``. Dessa tabela sai também a sem a Corte IDH;
    o contrário não tem como.

    Raises:
        ValueError: Com ``incluir_corte_idh=True`` e a pasta coletada sem a
            Corte IDH.
    """
    gravada_com_corte_idh = "fonte" in tabela.columns
    if incluir_corte_idh == gravada_com_corte_idh:
        return tabela
    if incluir_corte_idh:
        raise ValueError(
            "TJPR: a pasta de retomada foi coletada sem as linhas da Corte IDH. Para tê-las, colete em outra "
            "pasta com cjsg(..., incluir_corte_idh=True)."
        )
    return tabela.loc[tabela["fonte"] != "Corte IDH", _COLUNAS].reset_index(drop=True)


def cjsg_parse(
    htmls: list[str],
    criterio: str | None = None,
    *,
    request_fn: RequestFn | None = None,
    incluir_corte_idh: bool = False,
) -> pd.DataFrame:
    """Extracts relevant data from the HTMLs returned by TJPR.

    Returns a DataFrame with the decisions.

    ``request_fn`` busca a ementa completa das linhas truncadas em "Leia
    mais..", com ou sem ``criterio``. Sem ele a ementa fica truncada, o que
    serve ao parse offline de páginas já baixadas.

    ``incluir_corte_idh``: ver :meth:`TJPRScraper.cjsg`.

    A decisão cuja ementa o portal ainda não liberou ao público (ele mostra
    :data:`EMENTA_PENDENTE` no lugar do texto) sai com ``ementa`` ``None``, e
    um :class:`~juscraper.courts.tjpr.exceptions.EmentaPendenteWarning` diz
    quantas linhas ficaram assim.

    Raises:
        PaginaInesperadaError: Um HTML não é página de resultados
            (``#navigator``), como a da intranet ou de erro; o download
            levanta o mesmo erro.
    """
    resultados = []
    n_pendentes = 0
    for html in htmls:
        # A página da intranet ou de erro no lugar dos resultados, que o
        # download também levanta, não é busca sem resultado.
        exigir_pagina(html, _RESULTADOS)
        doc = parse_html(html)
        tabela = css_first(doc, "table.resultTable.jurisprudencia")
        if tabela is None:
            continue
        for row in list(tabela.iter("tr"))[1:]:  # pula o cabeçalho
            result = _parse_row(row, criterio, request_fn, incluir_corte_idh=incluir_corte_idh)
            if result is not None:
                resultados.append(result)
                n_pendentes += _linha_com_ementa_pendente(row)
    if n_pendentes:
        avisar(
            f"TJPR: {n_pendentes} de {len(resultados)} decisão(ões) sem ementa liberada pelo portal "
            f"(\"{EMENTA_PENDENTE}\"); nessas linhas, ementa sai None.",
            EmentaPendenteWarning,
        )
    df = pd.DataFrame(resultados, columns=_COLUNAS + (_COLUNAS_CORTE_IDH if incluir_corte_idh else []))
    coerce_br_date_columns(df, ["data_julgamento"])
    return df
