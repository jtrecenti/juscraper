"""Lê o HTML da pesquisa de jurisprudência do TJPR."""

import json
import re
from collections.abc import Collection, Mapping
from typing import NamedTuple
from urllib.parse import quote, urljoin

import pandas as pd

from juscraper.common.avisos import avisar
from juscraper.common.texto import chave_de_comparacao
from juscraper.core.html import HtmlElement, css_first, element_text, parse_html
from juscraper.core.tabelas import coerce_br_date_columns
from juscraper.utils.pagination import PaginaEsperada, exigir_pagina

from .exceptions import EmentaPendenteWarning

PAGINA_DE_RESULTADOS = PaginaEsperada(
    "TJPR",
    "cjsg",
    lambda html: 'id="navigator"' in html,
    "a página de resultados (#navigator)",
    "o portal devolveu outra página no lugar da busca, como a da intranet ou uma página de erro",
)

#: Texto que o portal mostra no lugar da ementa ainda não liberada ao público.
EMENTA_PENDENTE = "Conteúdo pendente de análise e liberação para consulta pública."
_CHAVE_EMENTA_PENDENTE = chave_de_comparacao(EMENTA_PENDENTE)

_PORTAL = "https://portal.tjpr.jus.br"

# O download acrescenta ao fim de cada página um ``script`` com o que ela não
# traz: as ementas completas das linhas cortadas e, com
# ``incluir_inteiro_teor``, o texto das decisões. Assim a página continua uma
# string, e a retomada grava a tabela já completa.
ID_DOS_TEXTOS = "juscraper-inteiros-teores"
ID_DAS_EMENTAS = "juscraper-ementas-completas"


def anotar(html: str, id_do_script: str, valores: Mapping[str, str | None]) -> str:
    """A página de resultados com o ``script`` que :func:`_anotados` lê."""
    # ``<\/`` mantém o JSON válido e impede que um texto com ``</script>`` feche o elemento.
    dados = json.dumps(valores, ensure_ascii=False).replace("</", "<\\/")
    return f'{html}<script type="application/json" id="{id_do_script}">{dados}</script>'


def _anotados(html: str, id_do_script: str) -> dict[str, str | None] | None:
    """O que :func:`anotar` pôs na página, de um ou mais ``script``; ``None`` sem nenhum."""
    # Lido no texto, e não no HTML montado, que descarta o que vem depois do ``</html>``.
    scripts = re.findall(rf'<script type="application/json" id="{id_do_script}">(.*?)</script>', html, re.DOTALL)
    if not scripts:
        return None
    return {chave: valor for script in scripts for chave, valor in json.loads(script).items()}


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


def _div_por_id(container: HtmlElement, element_id: str) -> HtmlElement | None:
    """Primeiro ``<div>`` descendente com ``id == element_id``, sem compilar seletor CSS dinâmico."""
    for div in container.iter("div"):
        if div is not container and div.get("id") == element_id:
            return div
    return None


class EmentaCortada(NamedTuple):
    """Linha cuja ementa a lista corta em "Leia mais.."."""

    id_registro: str
    corte_idh: bool
    trecho: str
    """O começo da ementa, como a lista o mostra, sem as reticências."""

    @property
    def chave(self) -> str:
        """O nome da ementa em :data:`ID_DAS_EMENTAS`."""
        return _chave_da_ementa(self.id_registro, corte_idh=self.corte_idh)


def _chave_da_ementa(id_registro: str, *, corte_idh: bool) -> str:
    # Os casos da Corte IDH têm numeração própria, que pode repetir a do TJ.
    return f"cidh:{id_registro}" if corte_idh else id_registro


def _ementa_da_lista(ementa_td: HtmlElement, id_registro: str) -> tuple[str, bool]:
    """A ementa como a lista a mostra, e se ela a corta em "Leia mais..".

    O texto sai do ``div#ementa<id>``, sem o link "Leia mais..", sem a nota "A
    expressão foi encontrada..." do TJ e sem a autoria das ementas da Corte
    IDH, e sem separador entre os nós: o destaque do termo buscado pode cair no
    meio da palavra ("<span>DANO</span>S MORAIS").
    """
    cortada = "leia mais" in element_text(ementa_td).lower()
    ementa_el = _div_por_id(ementa_td, f"ementa{id_registro}") if id_registro else None
    alvo = ementa_el if ementa_el is not None else ementa_td
    # Na Corte IDH o link fica dentro do ``div#ementa<id>``; no TJ, fora.
    for link in list(alvo.iter("a")):
        link.drop_tree()
    return element_text(alvo).strip(), cortada


def _extract_ementa(
    ementa_td: HtmlElement, id_registro: str, completas: Mapping[str, str | None], *, corte_idh: bool = False
) -> str | None:
    """Ementa da linha: a de ``completas``, se a lista a corta e o download a completou, ou a da lista.

    A decisão sem ementa (monocrática, em geral) vem com o ``div`` vazio e sai
    ``None``, como a decisão cuja ementa o portal ainda não liberou, que vem
    com o aviso :data:`EMENTA_PENDENTE` no lugar do texto.
    """
    ementa, cortada = _ementa_da_lista(ementa_td, id_registro)
    if _ementa_pendente(ementa):
        return None
    completa = completas.get(_chave_da_ementa(id_registro, corte_idh=corte_idh)) if cortada else None
    return completa or ementa or None


def _input_value(td: HtmlElement, name: str) -> str:
    field = css_first(td, f'input[name="{name}"]')
    return str(field.get("value") or "") if field is not None else ""


def _tipo_e_url(dados_td: HtmlElement) -> tuple[str | None, str | None]:
    """O tipo da decisão, como o portal o escreve ao lado do número ("(Acórdão)"), e o endereço da página dela."""
    for link in dados_td.iter("a"):
        href = link.get("href") or ""
        if "/jurisprudencia/j/" not in href:
            continue
        rotulo = link.getnext()
        tipo = element_text(rotulo).strip().strip("()") if rotulo is not None else ""
        return tipo or None, urljoin(_PORTAL, quote(href, safe="/%"))
    return None, None


def _parse_row_corte_idh(
    id_caso: str,
    dados_td: HtmlElement,
    ementa_td: HtmlElement,
    completas: Mapping[str, str | None],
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
        "ementa": _extract_ementa(ementa_td, id_caso, completas, corte_idh=True),
        "id_documento": None,
        "tipo_decisao": None,
        "url_documento": None,
        "fonte": "Corte IDH",
        "caso": caso,
    }


def _parse_row(
    row: HtmlElement,
    completas: Mapping[str, str | None],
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
        return _parse_row_corte_idh(id_caso, dados_td, ementa_td, completas)

    id_documento = _input_value(dados_td, "idsSelecionados")
    tipo, url = _tipo_e_url(dados_td)
    resultado: dict[str, str | None] = {
        "processo": _extract_processo(dados_td),
        "orgao_julgador": _extract_labeled_value(dados_td, "Órgão Julgador:"),
        "relator": _extract_labeled_value(dados_td, "Relator:", use_text_sibling=True),
        "data_julgamento": _extract_labeled_value(dados_td, "Data Julgamento:", use_text_sibling=True),
        "ementa": _extract_ementa(ementa_td, id_documento, completas),
        "id_documento": id_documento or None,
        "tipo_decisao": tipo,
        "url_documento": url,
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
_COLUNAS = [
    "processo", "orgao_julgador", "relator", "data_julgamento", "ementa",
    "id_documento", "tipo_decisao", "url_documento",
]
_COLUNA_INTEIRO_TEOR = "inteiro_teor"
_COLUNAS_CORTE_IDH = ["fonte", "caso"]


def _colunas(*, com_inteiro_teor: bool, incluir_corte_idh: bool) -> list[str]:
    """As colunas da tabela, com ``inteiro_teor`` logo depois de ``ementa``."""
    colunas = list(_COLUNAS)
    if com_inteiro_teor:
        colunas.insert(colunas.index("ementa") + 1, _COLUNA_INTEIRO_TEOR)
    return colunas + (_COLUNAS_CORTE_IDH if incluir_corte_idh else [])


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
    return tabela[tabela["fonte"] != "Corte IDH"].drop(columns=_COLUNAS_CORTE_IDH).reset_index(drop=True)


def _linhas_da_tabela(html: str) -> list[HtmlElement]:
    tabela = css_first(parse_html(html), "table.resultTable.jurisprudencia")
    return [] if tabela is None else list(tabela.iter("tr"))[1:]  # pula o cabeçalho


def ementas_cortadas(html: str, *, incluir_corte_idh: bool) -> list[EmentaCortada]:
    """As ementas que a página corta e que nenhum :func:`anotar` completou."""
    anotadas: Collection[str] = _anotados(html, ID_DAS_EMENTAS) or ()
    cortadas = []
    for row in _linhas_da_tabela(html):
        cols = list(row.iter("td"))
        id_caso = _input_value(row, "idsSelecionadosCidh")
        id_registro = id_caso or _input_value(row, "idsSelecionados")
        if len(cols) < 2 or not id_registro or (id_caso and not incluir_corte_idh):
            continue
        texto, cortada = _ementa_da_lista(cols[1], id_registro)
        if cortada:
            cortadas.append(EmentaCortada(id_registro, bool(id_caso), texto.removesuffix("...").rstrip()))
    return [ementa for ementa in cortadas if ementa.chave not in anotadas]


def _ler_linhas(
    html: str, completas: Mapping[str, str | None], *, incluir_corte_idh: bool
) -> tuple[list[dict[str, str | None]], int]:
    """As decisões da página e quantas delas têm a ementa pendente de liberação."""
    linhas: list[dict[str, str | None]] = []
    n_pendentes = 0
    for row in _linhas_da_tabela(html):
        linha = _parse_row(row, completas, incluir_corte_idh=incluir_corte_idh)
        if linha is not None:
            linhas.append(linha)
            if linha["ementa"] is None and _linha_com_ementa_pendente(row):
                n_pendentes += 1
    return linhas, n_pendentes


def _avisar_sem_texto(textos_das_paginas: list[dict[str, str | None]]) -> None:
    """Avisa das decisões públicas sem o texto na página do portal, sinal de que ela mudou."""
    sem_texto = [id_ for textos in textos_das_paginas for id_, texto in textos.items() if texto is None]
    if sem_texto:
        avisar(
            f"TJPR: {len(sem_texto)} decisão(ões) fora de segredo de justiça sem o inteiro teor na página do portal, "
            f"que pode ter mudado; nessas linhas, inteiro_teor sai None. A primeira: id_documento {sem_texto[0]}."
        )


def _avisar_ementa_cortada(completas_das_paginas: list[dict[str, str | None]]) -> None:
    """Avisa das ementas que ficaram cortadas porque o portal respondeu sem o texto."""
    sem_texto = [chave for completas in completas_das_paginas for chave, texto in completas.items() if texto is None]
    if sem_texto:
        avisar(
            f"TJPR: {len(sem_texto)} ementa(s) saem cortadas, com \"...\" no fim: o portal não trouxe o texto "
            f"completo delas. A primeira: {sem_texto[0]}."
        )


def cjsg_parse(
    htmls: list[str],
    *,
    incluir_corte_idh: bool = False,
    incluir_inteiro_teor: bool = False,
) -> pd.DataFrame:
    """O DataFrame do ``cjsg``, uma linha por decisão das páginas HTML.

    Não faz pedido: a ementa que a lista corta em "Leia mais.." sai completa
    da página que ``download.completar_ementas`` anotou, e cortada das outras.
    A ementa que o portal não liberou (:data:`EMENTA_PENDENTE`) sai ``None``,
    contada num :class:`~juscraper.courts.tjpr.exceptions.EmentaPendenteWarning`.
    Das páginas baixadas com ``incluir_inteiro_teor``, sai também ``inteiro_teor``;
    a opção aqui garante a coluna quando não há página nenhuma.

    Raises:
        PaginaInesperadaError: Um HTML não é página de resultados
            (``#navigator``), como a da intranet ou de erro; o download
            levanta o mesmo erro.
    """
    resultados = []
    n_pendentes = 0
    textos_das_paginas = []
    completas_das_paginas = []
    for html in htmls:
        # A página da intranet ou de erro no lugar dos resultados, que o
        # download também levanta, não é busca sem resultado.
        exigir_pagina(html, PAGINA_DE_RESULTADOS)
        completas = _anotados(html, ID_DAS_EMENTAS) or {}
        completas_das_paginas.append(completas)
        linhas, pendentes = _ler_linhas(html, completas, incluir_corte_idh=incluir_corte_idh)
        textos = _anotados(html, ID_DOS_TEXTOS)
        if textos is not None:
            textos_das_paginas.append(textos)
            for linha in linhas:
                linha[_COLUNA_INTEIRO_TEOR] = textos.get(linha["id_documento"] or "") or None
        resultados += linhas
        n_pendentes += pendentes
    if n_pendentes:
        avisar(
            f"TJPR: {n_pendentes} de {len(resultados)} decisão(ões) sem ementa liberada pelo portal "
            f"(\"{EMENTA_PENDENTE}\"); nessas linhas, ementa sai None.",
            EmentaPendenteWarning,
        )
    _avisar_sem_texto(textos_das_paginas)
    _avisar_ementa_cortada(completas_das_paginas)
    com_inteiro_teor = incluir_inteiro_teor or bool(textos_das_paginas)
    colunas = _colunas(com_inteiro_teor=com_inteiro_teor, incluir_corte_idh=incluir_corte_idh)
    df = pd.DataFrame(resultados, columns=colunas)
    coerce_br_date_columns(df, ["data_julgamento"])
    return df
