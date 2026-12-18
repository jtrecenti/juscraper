"""Filtros de pessoa do eSAJ: relator e juiz prolator no ``cjsg``, magistrado no ``cjpg``.

No formulário, a pessoa é escolhida num popup de seleção múltipla
(``multiplaSelecao="true"``). Cada escolhida vai no corpo como
``<property>[<i>].<campo>``, o nome que ``getColumnId`` do
``spwConcatenado.js`` monta; só esse campo indexado filtra (#1098, a comarca).

O código de uma pessoa é uma lista de ``cdAgente`` unidos por ``-``, que o
servidor trata como OU (17/12/2026, TJSP, "dano moral" em jan/2025:
``14876`` deu 12 acórdãos, ``12181`` deu 19, ``14876-12181`` deu 31). No
``cjsg``, a pessoa tem dois códigos: ``codigoTr`` (o do Tribunal), que filtra
a origem ``T``, e ``codigoCr`` (o do Colégio Recursal), que filtra a origem
``R``. Os dois usam os mesmos ``cdAgente``. O ``id`` que
:func:`ler_pessoas` devolve junta os dois, e o corpo o manda nos dois
campos: o mesmo ``id`` filtra as duas origens. No ``cjpg`` há um código só
(``cdAgente``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import pandas as pd

from ...core.exceptions import PaginaInesperadaError
from ...core.html import element_text, parse_html
from .download import _CHROME_HEADERS, _ESAJ_HEADERS

if TYPE_CHECKING:
    import requests

    from .base import EsajSearchScraper


@dataclass(frozen=True)
class PopupDePessoas:
    """Um campo de pessoa do formulário do eSAJ e o popup que lista as pessoas.

    Attributes:
        contexto: ``"cjsg"`` ou ``"cjpg"``, o caminho da consulta.
        tag: ``id`` do ``spwInputSelect`` no formulário (``agente``, ``juizProlator``).
        jsp: Popup de busca, em ``<contexto>/jsp/search/``.
        propriedade: ``property`` do ``spwInputSelect`` (``dados.agentes``),
            prefixo do campo indexado.
        codigos: Campos do código da pessoa, na ordem do formulário.
        nome: Campo do nome da pessoa.
    """

    contexto: str
    tag: str
    jsp: str
    propriedade: str
    codigos: tuple[str, ...]
    nome: str

    def campos_indexados(self, ids: str | None) -> dict[str, str]:
        """Campos do corpo para os ids escolhidos (CSV de :data:`IdFiltro`), um item por id.

        Cada item leva o id em todos os campos de código (ver o docstring do
        módulo). Sem id, nenhum campo vai, como no navegador.
        """
        return {
            f"{self.propriedade}[{i}].{campo}": id_
            for i, id_ in enumerate(_itens(ids))
            for campo in self.codigos
        }

    def campos_do_formulario(self, ids: str | None) -> dict[str, str]:
        """O bloco do ``spwInputSelect`` no corpo da busca, na ordem do navegador.

        Os contadores dizem quantas pessoas foram escolhidas; as caixas de
        digitação vão vazias, porque o servidor as ignora; depois vêm os campos
        indexados.
        """
        contador = str(len(_itens(ids)))
        caixas = dict.fromkeys(self.campos, "")
        return {
            f"{self.tag}SelectedEntitiesList": "",
            f"contador{self.tag}": contador,
            f"contadorMaior{self.tag}": contador,
            **caixas,
            **self.campos_indexados(ids),
        }

    @property
    def campos(self) -> tuple[str, ...]:
        """Os campos de código e o de nome, na ordem dos ``bind_`` do popup."""
        return (*self.codigos, self.nome)


def _itens(ids: str | None) -> list[str]:
    """Os ids do CSV de :data:`IdFiltro`, sem espaços e sem itens vazios (``"14563, 10145"``)."""
    return [id_.strip() for id_ in (ids or "").split(",") if id_.strip()]


RELATORES_CJSG = PopupDePessoas(
    "cjsg", "agente", "searchAgente.jsp", "dados.agentes", ("codigoCr", "codigoTr"), "nmAgente",
)
JUIZES_PROLATORES_CJSG = PopupDePessoas(
    "cjsg", "juizProlator", "searchJuizProlator.jsp", "dados.juizesProlatores",
    ("codigoJuizCr", "codigoJuizTr"), "nmJuiz",
)
MAGISTRADOS_CJPG = PopupDePessoas(
    "cjpg", "agente", "searchAgente.jsp", "dadosConsulta.agentes", ("cdAgente",), "nmAgente",
)


def _juntar_codigos(*codigos: str) -> str:
    """Une as listas de ``cdAgente`` (``"11398-31745"``, ``"14876-11398"``) sem repetir, na ordem."""
    vistos = dict.fromkeys(c for lista in codigos for c in lista.split("-") if c)
    return "-".join(vistos)


def corpo_da_busca(popup: PopupDePessoas) -> list[tuple[str, str]]:
    """Campos que o popup manda ao clicar em "Procurar" com o nome vazio (todas as pessoas)."""
    binds = [(f"bind_{campo}", campo) for campo in popup.campos]
    referencia = popup.codigos[0]
    entidade = f"entity.{popup.nome}"
    return [
        ("reference", referencia),
        ("idObjRetorno", popup.tag),
        ("multiselection", "true"),
        ("height", "282"),
        ("inputSelectId", popup.tag),
        ("CurrentMultSelecaoId", popup.tag),
        ("multSelecaoProperty", popup.propriedade),
        ("gotInputParam", "true"),
        *binds,
        ("useAction", "false"),
        ("requesterUrl", f"jsp/search/{popup.jsp}?{referencia}="),
        ("SpwInputSelectRequestOrigin", "InputSelectSearchGrid"),
        ("desabilitarSelecionados", "false"),
        ("contador", "0"),
        ("contadorMaior", "0"),
        ("multiselectinputselect", "true"),
        ("nomeClassePK", "agentePK"),
        ("requesterURI", f"/{popup.contexto}/jsp/search/{popup.jsp}"),
        (f"{popup.tag}SelectedEntitiesList", ""),
        (entidade, ""),
        ("filterNames", f"{entidade}={popup.nome};"),
    ]


def ler_pessoas(html: bytes | str, popup: PopupDePessoas, *, tribunal: str) -> pd.DataFrame:
    """Lê a grade de resultados do popup: colunas ``id`` e ``nome``, uma linha por pessoa.

    Cada linha da grade (``tr`` com ``id="linha_<n>"``) traz os códigos em
    células ocultas (atributo ``beanvalue``) e o nome no texto da célula do nome.

    Raises:
        PaginaInesperadaError: A resposta não tem a grade do popup (a página
            "Não foi possível executar esta operação", por exemplo), ou tem
            menos linhas que a contagem dela.
    """
    pagina = parse_html(html)
    contagem = pagina.xpath('string(//*[@id="textQtLinhasRow"])').strip()
    trs = pagina.xpath('//tr[starts-with(@id, "linha_")]')
    if not contagem.isdigit() or int(contagem) != len(trs):
        raise PaginaInesperadaError(
            f"{tribunal} {popup.contexto}: a busca de pessoas ({popup.tag}) não devolveu a grade do popup "
            f"(contagem {contagem or 'ausente'}, {len(trs)} linha(s)).",
            tribunal=tribunal,
            etapa=f"{popup.contexto}: popup {popup.tag}",
        )
    linhas = []
    for tr in trs:
        celulas = {td.get("property"): td for td in tr.xpath("td[@property]")}
        codigos = [celulas[c].get("beanvalue") or "" for c in popup.codigos if c in celulas]
        nome = " ".join(element_text(celulas.get(popup.nome)).split())
        linhas.append({"id": _juntar_codigos(*codigos), "nome": nome})
    return pd.DataFrame(linhas, columns=["id", "nome"])


def url_do_registro(popup: PopupDePessoas) -> str:
    """Caminho do ``AjaxServlet.ajax`` que registra a busca do popup na sessão, relativo a ``BASE_URL``."""
    binds = "".join(f"&bind_{campo}={campo}" for campo in popup.campos)
    return (
        f"{popup.contexto}/AjaxServlet.ajax?tagId={popup.tag}&filtroValue=&component=inputSelect{binds}"
        "&useAction=false&SpwInputSelectRequestOrigin=InputSelectSearchGrid"
    )


def listar_pessoas(scraper: EsajSearchScraper, chave: str) -> pd.DataFrame:
    """Baixa a lista de pessoas do popup ``chave`` de ``scraper.POPUPS_DE_PESSOAS``.

    São dois pedidos, como no navegador: o ``AjaxServlet.ajax`` registra a
    busca do popup na sessão (sem ele, o ``spjGenericSearch.do`` responde
    "Não foi possível executar esta operação"), e o ``spjGenericSearch.do``
    com o nome vazio devolve todas as pessoas numa resposta só (TJSP,
    17/12/2026: 7.044 relatores, 9 MB, em cerca de 1 s).

    Raises:
        ValueError: Quando ``chave`` não existe no tribunal.
        PaginaInesperadaError: Quando a resposta não traz a grade do popup.
    """
    popup = scraper.POPUPS_DE_PESSOAS.get(chave)
    if popup is None:
        disponiveis = ", ".join(sorted(scraper.POPUPS_DE_PESSOAS))
        raise ValueError(f"{scraper.tribunal_name} não expõe a lista '{chave}'. Listas disponíveis: {disponiveis}.")
    return ler_pessoas(buscar_pessoas(scraper, popup).content, popup, tribunal=scraper.tribunal_name)


def buscar_pessoas(scraper: EsajSearchScraper, popup: PopupDePessoas) -> requests.Response:
    """Os dois pedidos do popup: registra a busca na sessão e pede todas as pessoas."""
    headers = _CHROME_HEADERS if scraper.CJSG_CHROME_UA else _ESAJ_HEADERS
    pedir = scraper._request_with_retry  # noqa: SLF001 # pylint: disable=protected-access - API interna do pacote (#201)
    pedir("GET", f"{scraper.BASE_URL}{url_do_registro(popup)}", headers=headers, perfil="arvore")
    return pedir(
        "POST", f"{scraper.BASE_URL}{popup.contexto}/spjGenericSearch.do",
        data=corpo_da_busca(popup), headers=headers, perfil="arvore",
    )
