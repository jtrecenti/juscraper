"""Leitura da página de resultados da busca de jurisprudência do eproc do TJSP.

Uma resposta traz, além das decisões da página, o total da busca e as
facetas da barra lateral (órgão julgador, classe, assunto, relator), cada
valor com a sua contagem. As facetas vêm inteiras em toda página, também
acima de dez mil resultados, e a do campo já filtrado ignora o próprio filtro
(conferido ao vivo em 16/12/2026). A coleta (:mod:`.coleta`) as usa para
partir a busca em pedaços de até 100 decisões.

As respostas vêm em ISO-8859-1, declarado no ``Content-Type`` e no ``<meta>``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from juscraper.common.sob_demanda import pd

from ....common.avisos import avisar
from ....core.exceptions import PaginaInesperadaError
from ....core.html import HtmlElement, css_first, css_select, element_text, parse_html
from ....core.tabelas import coerce_br_date_columns, sem_repetidos, tabela
from ....schemas.cjsg import Instancia, TipoDaDecisao
from ....utils.pagination import PaginaEsperada, exigir_pagina

Endpoint = Literal["cjpg", "cjsg"]

TRIBUNAL = "TJSP"

_TOTAL_NO_TITULO = re.compile(r"(\d+) documentos? encontrados?")
_CONTAGEM_DA_FACETA = re.compile(r"\((\d+)\)\s*$")

_RESULTADOS = PaginaEsperada(
    TRIBUNAL,
    "eproc",
    lambda doc: _titulo_da_contagem(doc) is not None,
    'a página de resultados do eproc ("N documentos encontrados")',
    "o portal devolveu outra página no lugar da busca, como o formulário ou uma página de erro",
)

CAMPOS_DA_DIVISAO = ("des_orgao", "classe_processo_facet", "assunto_principal", "relator")
"""As facetas que partem a busca, na ordem em que a coleta as tenta."""

# Rótulo da página -> coluna. O juiz de 1º grau vem como "MAGISTRADO(A)"; no 2º grau, "RELATOR(A)".
_ROTULOS = {
    "ÓRGÃO JULGADOR": "orgao_julgador",
    "DATA DO JULGAMENTO": "data_julgamento",
    "DATA DA PUBLICAÇÃO": "data_publicacao",
    "MAGISTRADO": "relator",
    "MAGISTRADA": "relator",
    "RELATOR": "relator",
    "RELATORA": "relator",
    "RELATOR PARA ACÓRDÃO": "relator_para_acordao",
    "RELATORA PARA ACÓRDÃO": "relator_para_acordao",
    "DECISÃO": "decisao",
    "EMENTA": "ementa",
}
# Rótulos lidos por outro caminho (``PROCESSO``) ou que não viram coluna (``UF``, sempre SP).
_ROTULOS_SEM_COLUNA = frozenset({"PROCESSO", "UF"})

COLUNAS = [
    "id_jurisprudencia", "processo", "classe", "tipo_documento", "orgao_julgador", "sufixo", "relator",
    "relator_para_acordao", "data_julgamento", "data_publicacao", "ementa", "decisao",
]
"""As colunas que a página pode trazer, na ordem da tabela; a busca vazia sai com elas.

O ``sufixo`` do número do processo só vai à pasta de ``retomada``: na saída do ``cjsg``, ele vira ``instancia``.
"""


class PaginaDoEprocInesperadaError(PaginaInesperadaError):
    """A página de resultados do eproc contradiz a si mesma ou a busca: contagem, itens ou ID repetido."""


@dataclass(frozen=True)
class PaginaDoEproc:
    """O que uma resposta da busca traz: o total, as decisões da página e as facetas.

    Attributes:
        total: Total de decisões da busca, não só da página.
        linhas: Uma por decisão da página, com as chaves de :data:`COLUNAS`
            que a decisão traz.
        facetas: Para cada campo de :data:`CAMPOS_DA_DIVISAO` presente, a
            contagem de cada valor, na ordem da página.
    """

    total: int
    linhas: list[dict[str, str | None]]
    facetas: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def ids(self) -> list[str]:
        """Os ``id_jurisprudencia`` da página, na ordem."""
        return [str(linha["id_jurisprudencia"]) for linha in self.linhas]

    def itens_da_pagina(self) -> tuple[int, list[str]]:
        """Quantas decisões a página traz e os IDs delas, para a conferência do laço de páginas."""
        return len(self.ids), self.ids


def _titulo_da_contagem(doc: HtmlElement) -> int | None:
    titulo = css_first(doc, "h2.mb-0.mr-3")
    if titulo is None:
        return None
    achado = _TOTAL_NO_TITULO.fullmatch(" ".join(element_text(titulo).split()))
    return int(achado.group(1)) if achado else None


def _texto(no: HtmlElement | None) -> str | None:
    """O texto de ``no`` com os espaços juntados; ``None`` sem nó ou sem texto."""
    if no is None:
        return None
    return " ".join(element_text(no).split()) or None


def _texto_longo(no: HtmlElement | None) -> str | None:
    """O texto de ``no`` com as quebras de linha, sem os espaços das pontas; ``None`` sem nó ou sem texto."""
    if no is None:
        return None
    return element_text(no).strip() or None


def _valor_do_rotulo(rotulo: HtmlElement) -> HtmlElement | None:
    """O ``resValue`` que segue o rótulo: o ``completo``, quando a página mostra antes o texto cortado."""
    valores = [irmao for irmao in rotulo.itersiblings() if "resValue" in (irmao.get("class") or "").split()]
    completos = [valor for valor in valores if "completo" in (valor.get("class") or "").split()]
    escolhidos = completos or valores
    return escolhidos[0] if escolhidos else None


# O sufixo do número diz o eproc em que o processo corre: o do 2º grau (``TJSP``) ou um dos do 1º, onde ficam as turmas
# do Colégio Recursal: ``SP`` e, nas da Fazenda Pública, ``EF``. O nome do órgão não basta: a "7ª Turma do Núcleo 4.0"
# é do 2º grau. Em 26/12/2026, uma origem por vez: 210 decisões do 2º grau, 110 delas do direito público, com ``TJSP``;
# do Colégio Recursal, 110 com ``SP`` e as 63 das turmas da Fazenda com ``EF``.
_INSTANCIA_DO_SUFIXO: dict[str, Instancia] = {
    "TJSP": "segundo_grau", "SP": "turma_recursal", "EF": "turma_recursal",
}


def _processo(valor: HtmlElement, pagina: int | None) -> dict[str, str | None]:
    # O número vem como link para a consulta processual ou, em parte das decisões, como texto solto.
    numero = _texto(css_first(valor, "a.numero-processo")) or _texto(css_first(valor, "div.col-md-auto"))
    if numero is None:
        raise PaginaDoEprocInesperadaError(
            f"{TRIBUNAL} eproc: uma decisão da página veio sem o número do processo.",
            tribunal=TRIBUNAL, etapa="eproc", pagina=pagina,
        )
    # "4000033-53.2026.8.26.0375/TJSP" (2º grau), ".../SP" ou ".../EF" (1º grau); a classe vem "ApCiv - Apelação".
    classe = _texto(css_first(valor, "span"))
    processo, _, sufixo = numero.partition("/")
    return {
        "processo": processo,
        "sufixo": sufixo.strip() or None,
        "classe": classe.split(" - ", 1)[-1].strip() if classe else None,
    }


def _linha(card: HtmlElement, pagina: int | None) -> dict[str, str | None]:
    id_doc = (card.get("id") or "").removeprefix("resultado")
    if not id_doc:
        raise PaginaDoEprocInesperadaError(
            f"{TRIBUNAL} eproc: uma decisão da página veio sem o ID do documento.",
            tribunal=TRIBUNAL, etapa="eproc", pagina=pagina,
        )
    linha: dict[str, str | None] = dict.fromkeys(COLUNAS)
    linha["id_jurisprudencia"] = id_doc
    linha["tipo_documento"] = _texto(css_first(card, ".resValueTipoJurisprudencia"))
    for rotulo in css_select(card, ".resLabel"):
        nome = _texto(rotulo) or ""
        valor = _valor_do_rotulo(rotulo)
        if nome == "PROCESSO" and valor is not None:
            linha.update(_processo(valor, pagina))
        elif (coluna := _ROTULOS.get(nome)) is not None:
            linha[coluna] = _texto_longo(valor) if coluna in ("decisao", "ementa") else _texto(valor)
        elif nome not in _ROTULOS_SEM_COLUNA:
            raise PaginaDoEprocInesperadaError(
                f"{TRIBUNAL} eproc: a decisão {id_doc} traz o campo {nome!r}, que o juscraper não conhece.",
                tribunal=TRIBUNAL, etapa="eproc", pagina=pagina,
            )
    if linha["processo"] is None:
        raise PaginaDoEprocInesperadaError(
            f"{TRIBUNAL} eproc: a decisão {id_doc} veio sem o número do processo.",
            tribunal=TRIBUNAL, etapa="eproc", pagina=pagina,
        )
    return linha


def _facetas(doc: HtmlElement) -> dict[str, dict[str, int]]:
    facetas: dict[str, dict[str, int]] = {}
    for campo in CAMPOS_DA_DIVISAO:
        valores: dict[str, int] = {}
        for caixa in css_select(doc, f'input[name="ckbFiltro{campo}[]"]'):
            rotulo = caixa.getnext()
            achado = _CONTAGEM_DA_FACETA.search(element_text(rotulo)) if rotulo is not None else None
            if achado is None:
                continue
            valor = caixa.get("value") or ""
            valores[valor] = valores.get(valor, 0) + int(achado.group(1))
        if valores:
            facetas[campo] = valores
    return facetas


def _total(doc: HtmlElement, pagina: int | None) -> int:
    """O total da busca: o ``hdnTotalResultado`` e o título "N documentos encontrados", que têm de bater."""
    no_titulo = _titulo_da_contagem(doc)
    campo = css_first(doc, "input#hdnTotalResultado")
    valor = "" if campo is None else (campo.get("value") or "").strip()
    if not valor and no_titulo == 0:
        # A busca vazia traz o campo vazio, ou nem o traz, e o título "0 documentos encontrados".
        return 0
    if not valor.isdigit() or int(valor) != no_titulo:
        raise PaginaDoEprocInesperadaError(
            f"{TRIBUNAL} eproc: o total da busca ({valor!r}) não bate com o título da página ({no_titulo}).",
            tribunal=TRIBUNAL, etapa="contagem", pagina=pagina,
        )
    return int(valor)


def ler_pagina(conteudo: str | bytes, *, pagina: int | None = None, url: str | None = None) -> PaginaDoEproc:
    """Lê uma resposta da busca, depois de conferir que é a página de resultados.

    Args:
        conteudo: A resposta, em bytes (como o portal manda, em ISO-8859-1) ou texto.
        pagina: Página da busca, para o erro.
        url: Endereço da resposta, para o erro.

    Returns:
        O total, as decisões da página e as facetas.

    Raises:
        PaginaInesperadaError: Quando a resposta não é a página de resultados,
            ou o total dela não se lê ou se contradiz.
        PaginaDoEprocInesperadaError: Quando uma decisão vem sem ID, sem
            processo ou com campo desconhecido. Subclasse de
            ``PaginaInesperadaError``.
    """
    doc = exigir_pagina(parse_html(conteudo), _RESULTADOS, pagina=pagina, url=url)
    total = _total(doc, pagina)
    linhas = [_linha(card, pagina) for card in css_select(doc, "div.resultadoItem")]
    return PaginaDoEproc(total=total, linhas=linhas, facetas=_facetas(doc))


_SEM_USO_NO_CJPG = ["ementa", "relator_para_acordao", "sufixo"]
# No 1º grau, "DECISÃO" traz a sentença inteira, do cabeçalho à assinatura (100 sentenças conferidas ao vivo
# em 24/12/2026, #1373): sai em ``inteiro_teor``, como no eSAJ e nos demais ``cjpg``.
_TEXTO_NO_CJPG = {"decisao": "inteiro_teor"}


def ler_tabela(linhas: list[dict]) -> pd.DataFrame:
    """As linhas de :func:`ler_pagina` numa tabela; sem linha, vazia com :data:`COLUNAS`."""
    return tabela(linhas, COLUNAS)


_TIPO_DO_ROTULO: dict[object, TipoDaDecisao] = {"Acórdão": "acordao", "Decisão monocrática": "monocratica"}


def com_fonte(resultado: pd.DataFrame, fonte: str) -> pd.DataFrame:
    """A tabela com a coluna ``"fonte"``, a última: ``"esaj"`` ou ``"eproc"``."""
    return resultado.assign(**{"fonte": fonte})


def tabela_do_eproc(endpoint: Endpoint, linhas: pd.DataFrame) -> pd.DataFrame:
    """As linhas lidas do eproc com as colunas do endpoint, sem a decisão repetida e com ``fonte``.

    ``data_julgamento`` e ``data_publicacao`` saem em ``date`` (``NaT`` a que falta). No ``cjpg``,
    a ementa e o relator para o acórdão, que o 1º grau não tem, saem, e a decisão vai para ``inteiro_teor``.
    No ``cjsg``, o sufixo do número vira ``instancia``, e a linha que fica sem ela é avisada.
    """
    linhas = coerce_br_date_columns(sem_repetidos(linhas, "id_jurisprudencia"), ["data_julgamento", "data_publicacao"])
    if endpoint == "cjpg":
        linhas = linhas.drop(columns=_SEM_USO_NO_CJPG, errors="ignore").rename(columns=_TEXTO_NO_CJPG)
        return com_fonte(linhas, "eproc")
    # A pasta de ``retomada`` da 0.7.0 não tem o sufixo.
    linhas = linhas.reindex(columns=[*linhas.columns, *({"sufixo"} - set(linhas.columns))])
    linhas = linhas.rename(columns={"sufixo": "instancia"})
    linhas["instancia"] = linhas["instancia"].map(_INSTANCIA_DO_SUFIXO.get)
    linhas["tipo_decisao"] = linhas["tipo_documento"].map(_TIPO_DO_ROTULO.get).astype(object)
    if sem_instancia := int(linhas["instancia"].isna().sum()):
        avisar(
            f"{TRIBUNAL} eproc: {sem_instancia} de {len(linhas)} decisões saem com 'instancia' vazia, porque o número "
            "do processo na página tem um sufixo desconhecido ou a página foi gravada por uma versão anterior."
        )
    return com_fonte(linhas, "eproc")
