"""Lê um resultado da pesquisa de jurisprudência do eproc: os rótulos, o número do processo e a classe."""
from __future__ import annotations

import re
from collections.abc import Callable, Collection, Iterable, Iterator

from juscraper.common.avisos import avisar
from juscraper.common.cnj import format_cnj
from juscraper.common.texto import html_para_texto
from juscraper.core.html import (
    HtmlElement,
    css_first,
    css_select,
    element_classes,
    element_text,
    inner_html,
    parse_html,
)

# O número seguido do tribunal ou da UF: ``/TJSC``, ``/SC``, ``/TRF4``, ``/RS``.
_SUFIXO = re.compile(r"/[A-Z]{2,4}[0-9]?$")
# O mesmo, para o texto solto do campo PROCESSO, que também traz a classe; um número antigo pode ter letra.
_NUMERO_COM_SUFIXO = re.compile(r".*[0-9].*/[A-Z]{2,4}[0-9]?")


def resultados(paginas: Iterable[str]) -> Iterator[HtmlElement]:
    """Os resultados de todas as páginas."""
    for html in paginas:
        yield from css_select(parse_html(html), "div.resultadoItem")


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


def _classe(value: HtmlElement) -> str | None:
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


def _numero(value: HtmlElement) -> str | None:
    """O número do processo sem o sufixo do tribunal ou da UF (``/TJSC``, ``/RS``); ``None`` sem ele.

    O número costuma vir no link ``a.numero-processo``; alguns registros (do
    Conselho da Magistratura do TJSC, por exemplo) trazem só o texto
    ``<número>/TJSC``. O sufixo sai antes de formatar, também nos números fora
    do padrão CNJ.
    """
    link = css_first(value, "a.numero-processo")
    if link is not None:
        return _SUFIXO.sub("", element_text(link, strip=True))
    textos = (texto.strip() for texto in value.itertext())
    achado = next((texto for texto in textos if _NUMERO_COM_SUFIXO.fullmatch(texto)), None)
    return achado and _SUFIXO.sub("", achado)


def _processo_e_classe(value: HtmlElement) -> dict[str, str]:
    """O número do processo e a classe do campo PROCESSO."""
    campos = {}
    if numero := _numero(value):
        campos["processo"] = format_cnj(numero, strict=False) or numero
    if (classe := _classe(value)) is not None:
        campos["classe"] = classe
    return campos


def ler_campos(
    item: HtmlElement, coluna_do_rotulo: Callable[[str], str | None], textos_longos: Collection[str]
) -> dict[str, str]:
    r"""Os campos de um ``div.resultadoItem``, pela coluna de cada rótulo.

    Args:
        item: O resultado.
        coluna_do_rotulo: A coluna de um rótulo, que chega em maiúsculas; ``None`` deixa o campo de fora.
        textos_longos: As colunas que o portal mostra com ``white-space: pre-line`` (classe ``quebraLinha``): o
            ``\r\n`` do texto separa os parágrafos.
    """
    campos: dict[str, str] = {}
    for rotulo in css_select(item, "div.resLabel"):
        # O texto direto: no rótulo com botão de copiar, o link traz o nome do ícone ("content_copy").
        coluna = coluna_do_rotulo((rotulo.text or "").strip().upper())
        valor = _valor_do_rotulo(rotulo)
        if not coluna or valor is None:
            continue
        if coluna == "processo":
            campos.update(_processo_e_classe(valor))
        elif coluna in textos_longos:
            campos[coluna] = html_para_texto(inner_html(valor), preservar_quebras=True) or ""
        else:
            campos[coluna] = element_text(valor, strip=True)
    return campos


def id_do_resultado(item: HtmlElement) -> str | None:
    """O código do documento (``id="resultado<código>"``), que o inteiro teor recebe."""
    return (item.get("id") or "").removeprefix("resultado") or None


def tipo_do_resultado(item: HtmlElement) -> str | None:
    """O tipo do documento, que o portal mostra sem rótulo, acima do processo."""
    return element_text(css_first(item, "div.resValueTipoJurisprudencia"), strip=True) or None


def avisar_campos_vazios(busca: str, registros: list[dict]) -> None:
    """Avisa os registros sem número de processo e os com processo e sem classe."""
    vazios = {
        ("número de processo", "processo"): sum("processo" not in r for r in registros),
        ("classe", "classe"): sum("processo" in r and "classe" not in r for r in registros),
    }
    for (descricao, coluna), quantos in vazios.items():
        if quantos:
            avisar(
                f"{busca}: {quantos} registro(s) sem {descricao} reconhecível; "
                f"a coluna '{coluna}' fica vazia nessas linhas."
            )
