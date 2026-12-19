"""Popups de seleção do eSAJ: relator e juiz prolator no ``cjsg``, magistrado no ``cjpg``, e a comarca do ``cjsg``.

No formulário, a pessoa é escolhida num popup de seleção múltipla, e o
corpo da busca a leva como os outros campos de seleção múltipla
(:mod:`~juscraper.courts._esaj.selecao`). A comarca usa o mesmo componente
(``searchComarca.jsp``, com a mesma grade), e sua lista sai pelo mesmo
caminho: :class:`PopupDePessoas` com ``classe_pk="comarcaPK"``.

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
from typing import TYPE_CHECKING, ClassVar, cast

import pandas as pd

from ...core.exceptions import PaginaInesperadaError
from ...core.html import element_text, parse_html
from .selecao import SelecaoMultipla

if TYPE_CHECKING:
    import requests

    from .base import EsajSearchScraper


@dataclass(frozen=True)
class PopupDePessoas(SelecaoMultipla):
    """Um campo de pessoa do formulário do eSAJ e o popup que lista as pessoas.

    Os campos do corpo da busca vêm de :class:`~juscraper.courts._esaj.selecao.SelecaoMultipla`;
    aqui ficam só os do popup de listagem.

    Attributes:
        contexto: ``"cjsg"`` ou ``"cjpg"``, o caminho da consulta.
        jsp: Popup de busca, em ``<contexto>/jsp/search/``.
        classe_pk: ``entityPKClass`` do ``spwInputSelect``, que o popup manda
            em ``nomeClassePK`` (``agentePK`` nas pessoas, ``comarcaPK`` na comarca).
    """

    contexto: str
    jsp: str
    classe_pk: str = "agentePK"


RELATORES_CJSG = PopupDePessoas(
    "agente", "dados.agentes", ("codigoCr", "codigoTr"), "nmAgente", contexto="cjsg", jsp="searchAgente.jsp",
)
JUIZES_PROLATORES_CJSG = PopupDePessoas(
    "juizProlator", "dados.juizesProlatores", ("codigoJuizCr", "codigoJuizTr"), "nmJuiz",
    contexto="cjsg", jsp="searchJuizProlator.jsp",
)
MAGISTRADOS_CJPG = PopupDePessoas(
    "agente", "dadosConsulta.agentes", ("cdAgente",), "nmAgente", contexto="cjpg", jsp="searchAgente.jsp",
)
COMARCAS_CJSG = PopupDePessoas(
    "comarca", "dados.comarcas", ("cdComarca",), "nmComarca",
    contexto="cjsg", jsp="searchComarca.jsp", classe_pk="comarcaPK",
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
        ("nomeClassePK", popup.classe_pk),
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
    """Os dois pedidos do popup: registra a busca na sessão e pede todas as pessoas.

    Com os headers do perfil ``arvore`` (``headers_por_perfil``), como as árvores.
    """
    pedir = scraper._request_with_retry  # noqa: SLF001 # pylint: disable=protected-access - API interna do pacote (#201)
    pedir("GET", f"{scraper.BASE_URL}{url_do_registro(popup)}", perfil="arvore")
    return pedir(
        "POST", f"{scraper.BASE_URL}{popup.contexto}/spjGenericSearch.do",
        data=corpo_da_busca(popup), perfil="arvore",
    )


class ListasDosPopupsMixin:
    """As listagens dos popups de seleção do ``cjsg`` (e do ``cjpg``, que acrescenta ``relatores_1``).

    Cada chave de :attr:`POPUPS_DE_PESSOAS` é ``<lista>_<grau>``, no padrão de
    ``TREE_ENDPOINTS``; :func:`listar_pessoas` a lê.
    """

    POPUPS_DE_PESSOAS: ClassVar[dict[str, PopupDePessoas]] = {
        "relatores_2": RELATORES_CJSG,
        "juizes_prolatores_2": JUIZES_PROLATORES_CJSG,
        "comarcas_2": COMARCAS_CJSG,
    }

    def _listar_popup(self, chave: str) -> pd.DataFrame:
        return listar_pessoas(cast("EsajSearchScraper", self), chave)

    def listar_relatores(self, *, grau: str = "2") -> pd.DataFrame:
        """Lista os relatores, com o id aceito pelo filtro ``relator`` de :meth:`cjsg` (popup "Relatores").

        Args:
            grau: ``"2"`` (cjsg, default) ou ``"1"``, os magistrados do ``relator``
                do ``cjpg``, só nos tribunais com ``cjpg`` (TJSP e TJMS).

        Raises:
            ValueError: Quando ``grau`` não está disponível neste tribunal.

        Returns:
            Uma linha por pessoa, colunas ``id`` e ``nome``. No TJSP, o juiz
                do Colégio Recursal tem linha própria ("- Colégio Recursal").

        Examples: Exemplo
            >>> import juscraper as jus
            >>> relatores = jus.scraper("tjsp").listar_relatores()
        """
        return self._listar_popup(f"relatores_{grau}")

    def listar_juizes_prolatores(self) -> pd.DataFrame:
        """Lista os juízes de primeiro grau, com o id aceito pelo filtro ``juiz_prolator`` de :meth:`cjsg`.

        Returns:
            Uma linha por pessoa, colunas ``id`` e ``nome``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> juizes = jus.scraper("tjsp").listar_juizes_prolatores()
        """
        return self._listar_popup("juizes_prolatores_2")

    def listar_comarcas(self) -> pd.DataFrame:
        """Lista as comarcas, com o id aceito pelo filtro ``comarca`` de :meth:`cjsg` (popup "Comarcas").

        Returns:
            Uma linha por comarca, colunas ``id`` (o ``cdComarca``) e ``nome``.
                O id pode repetir: no TJCE, em 19/12/2026, o ``1`` era de
                Acopiara e de "Conversão".

        Examples: Exemplo
            >>> import juscraper as jus
            >>> comarcas = jus.scraper("tjsp").listar_comarcas()
            >>> ids = comarcas.loc[comarcas["nome"].isin(["Campinas", "Jundiaí"]), "id"].tolist()
        """
        return self._listar_popup("comarcas_2")
