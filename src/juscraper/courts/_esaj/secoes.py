"""Blocos da página de processo do eSAJ que trazem uma tabela abaixo do título ``<h2>``.

O ``cpopg`` lê assim as petições diversas, os incidentes, as audiências, o
histórico de classes e os dados da delegacia; o ``cposg``, o histórico
de classes. Onde a página tem um ``id`` (ou âncora) estável junto da tabela,
ele vem antes do título, que fica como alternativa. Os julgamentos do 2º grau,
que o ``cposg`` e o acórdão por processo leem, ficam em
:func:`julgamentos_do_processo`.

Adaptado de ``tabela_da_secao`` (``etapa3_ler.py``) do
`tjsp-criminal <https://github.com/thaislimaf/tjsp-criminal>`_, de Thaís Lima.
"""
from typing import NamedTuple

from ...common.rtf import rtf_para_texto
from ...core.html import HtmlElement, css_first, element_text, find_parent


class Julgamento(NamedTuple):
    """Uma linha da tabela "Julgamentos" da página do processo de 2º grau, com o texto de cada coluna."""

    data: str
    situacao: str
    decisao: str


def tabela_da_secao(doc: HtmlElement, titulo: str) -> HtmlElement | None:
    """A tabela do bloco cujo título ``<h2>`` começa com ``titulo``, ou ``None``.

    É a primeira tabela depois do título, se vier antes do título seguinte: o
    bloco sem tabela não toma a do bloco de baixo.
    """
    titulo_do_bloco = next((h2 for h2 in doc.iter('h2') if element_text(h2, strip=True).startswith(titulo)), None)
    return None if titulo_do_bloco is None else _tabela_do_bloco(titulo_do_bloco)


def _tabela_do_bloco(marco: HtmlElement) -> HtmlElement | None:
    """A primeira tabela depois de ``marco`` (o título ``<h2>`` ou uma âncora do bloco), sem ``<h2>`` no meio."""
    titulo: list[HtmlElement] = [marco] if marco.tag == 'h2' else marco.xpath('preceding::h2[1]')
    seguintes: list[HtmlElement] = marco.xpath('following::table[1]')
    if not seguintes or seguintes[0].xpath('preceding::h2[1]') != titulo:
        return None
    return seguintes[0]


def linhas_da_tabela(tabela: HtmlElement) -> list[tuple[list[str], HtmlElement]]:
    """Cada ``<tr>`` de ``tabela`` com algum texto nas ``<td>``: o texto de cada uma e a própria linha.

    O texto sai sem espaços repetidos nem espaço não separável. A linha só de
    ``<th>`` (o cabeçalho) e a separadora, de ``<td>`` vazias, ficam de fora.
    """
    linhas = []
    for linha in tabela.iter('tr'):
        celulas = [texto_da_celula(celula) for celula in linha.iter('td')]
        if any(celulas):
            linhas.append((celulas, linha))
    return linhas


def cabecalho_da_tabela(tabela: HtmlElement) -> list[str]:
    """O texto de cada ``<th>`` de ``tabela``, na ordem; ``[]`` na tabela sem cabeçalho."""
    return [texto_da_celula(celula) for celula in tabela.iter('th')]


def texto_da_celula(celula: HtmlElement) -> str:
    """O texto de ``celula``, sem espaços repetidos nem espaço não separável."""
    return ' '.join(element_text(celula, ' ').split())


def tabela_do_historico_de_classes(doc: HtmlElement) -> HtmlElement | None:
    """A tabela do histórico de classes: ``#tdHistoricoDeClasses`` (formato antigo) ou a do título.

    A página atual do 1º grau traz o bloco "Histórico de classes" sem ``id``. A
    do 2º grau não mostra o histórico, nem quando a classe foi corrigida (em
    26/11/2026, o 1089223-45.2024.8.26.0053 trazia a movimentação "Realizado
    Correção de Classe" e nenhum bloco de histórico); o ``id`` fica para o
    formato antigo da página.
    """
    antiga = css_first(doc, '#tdHistoricoDeClasses')
    return antiga if antiga is not None else tabela_da_secao(doc, 'Histórico de classes')


def linhas_do_historico_de_classes(doc: HtmlElement) -> list[list[str]]:
    """As linhas do histórico de classes, cada uma com o texto de cada célula; ``[]`` sem o bloco."""
    tabela = tabela_do_historico_de_classes(doc)
    return [] if tabela is None else [celulas for celulas, _ in linhas_da_tabela(tabela)]


def tabela_das_audiencias(doc: HtmlElement) -> HtmlElement | None:
    """A tabela das audiências: a primeira depois da âncora ``audienciasPlaceHolder``, ou a do título.

    Como em :func:`tabela_da_secao`, a tabela vem antes do título seguinte.
    """
    ancora = css_first(doc, 'a[name="audienciasPlaceHolder"]')
    tabela = _tabela_do_bloco(ancora) if ancora is not None else None
    return tabela if tabela is not None else tabela_da_secao(doc, 'Audiências')


def tabela_da_delegacia(doc: HtmlElement) -> HtmlElement | None:
    """A tabela dos dados da delegacia: a que contém ``tbody#dadosDaDelegacia``, ou a do título."""
    corpo = css_first(doc, 'tbody#dadosDaDelegacia')
    tabela = find_parent(corpo, 'table') if corpo is not None else None
    return tabela if tabela is not None else tabela_da_secao(doc, 'Dados da delegacia')


def julgamentos_do_processo(doc: HtmlElement) -> list[Julgamento]:
    """As linhas da tabela "Julgamentos", na ordem da página; ``[]`` no processo ainda não julgado.

    São as de três células depois do cabeçalho ("Situação do julgamento"), que
    a página põe numa tabela à parte. Entram também as de pauta ("Adiado",
    "Retirado de pauta"). No TJMS, a página mostra o código do RTF no lugar do
    texto da decisão (processo 0000070-70.2002.8.12.0023, em 26/12/2026).
    """
    linhas = doc.xpath('(//td[normalize-space() = "Situação do julgamento"])[1]/following::tr[count(td) = 3]')
    textos = ([element_text(celula, strip=True) for celula in linha.iterchildren('td')] for linha in linhas)
    return [
        Julgamento(data, situacao, rtf_para_texto(decisao)) for data, situacao, decisao in textos if data
    ]
