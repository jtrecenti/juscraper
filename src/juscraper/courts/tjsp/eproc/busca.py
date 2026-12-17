"""O pedido à busca de jurisprudência do eproc do TJSP: endereço, corpo do formulário e origens.

A busca é um ``POST`` do formulário ao ``listar_resultados``, sem login nem
página anterior: a resposta abre a sessão (``PHPSESSID``). O portal recusa a
conexão com o ``User-Agent`` de navegador e responde ao da sessão do
juscraper (conferido em 16/12/2026). Cada resposta traz até 100 decisões
(``selTamanhoPagina``), e só a primeira página é usada: a única ordem é "mais
recentes", que empata as decisões do mesmo dia, e a página 2 repete parte da
página 1 (16 das 100 numa busca de 1.998, em 16/12/2026).
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from .... import __version__
from ....utils.params import to_br_date

URL = (
    "https://eproc-consulta.tjsp.jus.br/consulta_1g/externo_controlador.php"
    "?acao=jurisprudencia@jurisprudencia/listar_resultados"
)

USER_AGENT = f"juscraper/{__version__} (https://github.com/jtrecenti/juscraper)"
"""O ``User-Agent`` da sessão do eproc: o portal fecha a conexão do de navegador sem responder."""

RESULTADOS_POR_PAGINA = 100
"""Decisões por resposta: o maior ``selTamanhoPagina`` do formulário, e o que a coleta pede."""

ORIGEM_PRIMEIRO_GRAU = "4"
ORIGEM_SEGUNDO_GRAU = "5"
ORIGEM_COLEGIO_RECURSAL = "3"

TIPO_ACORDAO = "1"
TIPO_MONOCRATICA = "2"
"""Os ``selTipoDocumento`` do 2º grau e do Colégio Recursal; o 1º grau tem também ``5``, a sentença."""

PISO = date(2025, 1, 1)
"""O início da busca sem data inicial: o eproc do TJSP começou a decidir em 31/03/2025."""


@dataclass(frozen=True)
class BuscaNoEproc:
    """Os critérios da busca que valem para todos os pedidos de uma coleta.

    Attributes:
        origem: ``selOrigem[]``: 1º grau, 2º grau ou Colégio Recursal.
        pesquisa: Termo livre (``txtPesquisa``), buscado em todo o documento.
        processo: Número CNJ, com ou sem máscara (``txtProcesso``).
        tipo_documento: ``selTipoDocumento[]``; ``None`` busca todos os tipos.
    """

    origem: str
    pesquisa: str = ""
    processo: str = ""
    tipo_documento: str | None = None


def _data(dia: date | None) -> str:
    return "" if dia is None else to_br_date(dia.isoformat()) or ""


def corpo_da_busca(  # noqa: PLR0913 - um argumento por parte do formulário
    busca: BuscaNoEproc,
    inicio: date | None,
    fim: date | None,
    filtros: Mapping[str, Sequence[str]] | None = None,
    *,
    pagina: int = 1,
    tamanho: int = RESULTADOS_POR_PAGINA,
) -> list[tuple[str, str]]:
    """O corpo do ``POST``, como pares, porque os filtros repetem o nome (``ckbFiltro<campo>[]``).

    Args:
        busca: Os critérios da coleta.
        inicio: Primeiro dia do julgamento; ``None`` deixa o campo vazio.
        fim: Último dia do julgamento; ``None`` deixa o campo vazio.
        filtros: Valores de faceta por campo (``des_orgao``, ``classe_processo_facet``,
            ``assunto_principal``, ``relator``), como a página os escreve no ``value``.
        pagina: Página pedida (``hdnPaginaAtual``).
        tamanho: Decisões por página (``selTamanhoPagina``).

    Returns:
        Os pares ``(nome, valor)`` do formulário.
    """
    corpo = [
        ("txtPesquisa", busca.pesquisa),
        ("rdoCampo", "I"),
        ("selOrigem[]", busca.origem),
        ("dtDecisaoInicio", _data(inicio)),
        ("hdnDecisaoInicio", _data(inicio)),
        ("dtDecisaoFim", _data(fim)),
        ("hdnDecisaoFim", _data(fim)),
        ("dtPublicacaoInicio", ""),
        ("hdnPublicacaoInicio", ""),
        ("dtPublicacaoFim", ""),
        ("hdnPublicacaoFim", ""),
        ("txtProcesso", busca.processo),
        ("selTamanhoPagina", str(tamanho)),
        ("hdnPaginaAtual", str(pagina)),
        ("selOrdenacao", "1"),
    ]
    if busca.tipo_documento is not None:
        corpo.append(("selTipoDocumento[]", busca.tipo_documento))
    for campo, valores in (filtros or {}).items():
        corpo += [(f"ckbFiltro{campo}[]", valor) for valor in valores]
    return corpo
