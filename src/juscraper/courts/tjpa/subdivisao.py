"""Subdivisão do dia que sozinho passa do teto de 10.000 resultados do BFF do TJPA.

O índice grava a data de julgamento que falta como 01/01/1970, e esse dia
sozinho passa do teto: em 18/12/2026, sem termo, eram 118.505 decisões do
Tribunal de Justiça e 136.100 das turmas recursais. A divisão por data não o
parte; ele é baixado pelas listas de :func:`subdivisor`, que o restringem
por origem, relator, órgão julgador colegiado e classe até cada pedaço caber.

A contagem de cada pedaço vem das facetas da própria resposta
(``data.facets``), que contam todas as decisões da busca, sem o teto, e pelos
mesmos valores que o filtro compara (``term`` em ``pessoas.keyword``,
``orgaojulgadorcolegiado.nome.keyword`` e ``classe.nome.keyword``, conferido
em ``consultaUtilizada`` em 18/12/2026).
"""
from __future__ import annotations

import functools
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date

from juscraper.core.avisos import avisar
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.busca_com_teto import ListaDoIndice, PedirDaColeta

from .schemas import ORIGENS, InputCJSGTJPA

#: Pede a página (1-based) da busca com os filtros dados, sem a pausa (``pedir`` da coleta a aplica).
PedirPagina = Callable[[InputCJSGTJPA, int], dict]


def _nome_da_classe(valor: str) -> str:
    """A faceta traz a classe como ``"198 - apelação cível"``; o filtro ``classe`` compara só o nome."""
    return valor.split(" - ", 1)[-1]


@dataclass(frozen=True)
class _Criterio:
    """Um filtro da subdivisão e a faceta que o conta."""

    campo: str
    faceta: str
    #: Quantos valores a faceta traz no máximo (``size`` da agregação em ``consultaUtilizada``): com esse
    #: número de valores, ela pode ter deixado outros de fora.
    limite: int
    valor: Callable[[str], str] = str


#: A ordem dos critérios saiu das contagens do dia 01/01/1970 (18/12/2026). Por relator, só 2 dos 77 do
#: Tribunal de Justiça e 3 dos 65 das turmas recursais passam do teto (o maior, 16.842), e a faceta traz
#: todos; por órgão, 4 dos 17 passam, e cada relator aparece em vários órgãos, o que multiplica as listas.
#: Dentro do relator, o órgão resolve quase tudo (LUIZ GONZAGA DA COSTA NETO, 10.948: 10.055 na 2ª Turma de
#: Direito Público); o que sobra, como os 13.000 de CONSTANTINO AUGUSTO GUERREIRO na 1ª Turma de Direito
#: Privado, a classe parte (7.659 apelações e 5.248 agravos de instrumento). O tipo fica de fora: no dia,
#: as decisões do Tribunal de Justiça são todas monocráticas, e as das turmas, quase todas acórdãos.
CRITERIOS = (
    _Criterio("relator", "relatores", 100),
    _Criterio("orgao_julgador_colegiado", "orgaosJulgadores", 250),
    _Criterio("classe", "classes", 10, _nome_da_classe),
)


@dataclass(frozen=True)
class Pedaco:
    """Uma busca do dia: os filtros, a contagem da faceta que a criou (exata; ``None`` sem ela) e a página 1.

    ``pagina`` é a página 1 já baixada para contar o pedaço, que a lista dele reaproveita.
    """

    filtros: InputCJSGTJPA
    contagem: int | None = None
    pagina: dict | None = None


def pedacos_do_dia(
    inp: InputCJSGTJPA, dia: date, primeira: dict, *, pedir: Callable[[InputCJSGTJPA], dict], teto: int
) -> list[Pedaco]:
    """Os pedaços que cobrem o ``dia`` de ``inp`` que sozinho passa do ``teto``, cada um abaixo dele se possível.

    Com mais de uma origem pedida, cada origem é contada à parte: a faceta de
    relatores das duas juntas passa de 100 valores e vem cortada. Cada pedaço
    acima do teto é partido pelo primeiro critério de :data:`CRITERIOS` ainda
    livre cuja faceta traz dois valores ou mais, de preferência uma que não
    chegou ao limite. O pedaço que nenhum critério parte fica como está: a
    coleta o baixa até o teto e o põe no aviso dos dias cortados.

    Args:
        inp: Os filtros da busca.
        dia: O dia acima do teto.
        primeira: A página 1 do dia, já baixada, com as facetas.
        pedir: Pede a página 1 de uma busca de :class:`InputCJSGTJPA`, para contá-la.
        teto: Quantos resultados o portal entrega de uma busca.

    Returns:
        Os pedaços, na ordem das facetas.

    Avisos:
        ``UserWarning``: Quando a faceta do critério soma menos que o pedaço
        que ela parte (a de classes traz só as 10 mais frequentes): as
        decisões dos outros valores não entram em pedaço nenhum.
    """
    data = dia.isoformat()
    base = inp.model_copy(update={"data_julgamento_inicio": data, "data_julgamento_fim": data})
    origens = base.origem or [ORIGENS[0]]
    if len(origens) == 1:
        raizes = [Pedaco(base, pagina=primeira)]
    else:
        raizes = [Pedaco(base.model_copy(update={"origem": [origem]})) for origem in origens]
    subdivisao = _Subdivisao(inp, dia, pedir, teto)
    return [item for raiz in raizes for item in subdivisao.dividir(raiz)]


@dataclass(frozen=True)
class _Subdivisao:
    """Parte os pedaços do ``dia`` acima do ``teto``, contando com ``pedir`` o que a faceta de cima não contou."""

    inp: InputCJSGTJPA
    dia: date
    pedir: Callable[[InputCJSGTJPA], dict]
    teto: int

    def dividir(self, pedaco: Pedaco) -> Iterator[Pedaco]:
        if pedaco.contagem is not None and pedaco.contagem < self.teto:
            yield pedaco
            return
        pagina = pedaco.pagina if pedaco.pagina is not None else self.pedir(pedaco.filtros)
        corpo = pagina.get("data") or {}
        escolha = _criterio(pedaco.filtros, corpo.get("facets"))
        if _contagem(corpo) < self.teto or escolha is None:
            yield Pedaco(pedaco.filtros, pedaco.contagem, pagina)
            return
        criterio, valores = escolha
        _avisar_do_que_sobra(self.inp, self.dia, pedaco, criterio, valores)
        for valor in valores:
            filtros = pedaco.filtros.model_copy(update={criterio.campo: criterio.valor(str(valor["value"]))})
            yield from self.dividir(Pedaco(filtros, valor["count"]))


def subdivisor(
    inp: InputCJSGTJPA, pedir_pagina: PedirPagina, teto: int
) -> Callable[[date, dict, PedirDaColeta[dict]], list[Callable[[int], dict]]]:
    """O gancho ``subdividir_dia`` da busca do TJPA: as listas dos :func:`pedacos_do_dia`.

    Args:
        inp: Os filtros da busca.
        pedir_pagina: Pede a página (1-based) de uma busca de :class:`InputCJSGTJPA`, sem pausa.
        teto: Quantos resultados o portal entrega de uma busca.

    Returns:
        ``subdividir_dia(dia, primeira, pedir)``, que devolve uma lista por
            pedaço (:class:`ListaDoIndice`), com o nome dos filtros que a
            subdivisão acrescentou; a página 1 já baixada para contar o pedaço
            não é pedida de novo, e ``pedir`` faz a contagem com a pausa da coleta.
    """

    def lista(pedaco: Pedaco) -> ListaDoIndice[dict]:
        aberta = [pedaco.pagina]

        def buscar(pagina: int) -> dict:
            if pagina == 1 and aberta and (guardada := aberta.pop()) is not None:
                return guardada
            return pedir_pagina(pedaco.filtros, pagina)

        return ListaDoIndice(_nome(inp, pedaco.filtros) or "o dia inteiro", buscar)

    def subdividir_dia(dia: date, primeira: dict, pedir: PedirDaColeta[dict]) -> list[Callable[[int], dict]]:
        def contar(filtros: InputCJSGTJPA) -> dict:
            return pedir(functools.partial(pedir_pagina, filtros), 1)

        return [lista(pedaco) for pedaco in pedacos_do_dia(inp, dia, primeira, pedir=contar, teto=teto)]

    return subdividir_dia


def _contagem(corpo: dict) -> int:
    """O ``totalElements`` da página que conta um pedaço; levanta sem ele, como a página 1 da divisão."""
    total = corpo.get("totalElements")
    if not isinstance(total, int):
        raise PaginaInesperadaError(
            "TJPA: a página que conta um pedaço do dia subdividido não traz a contagem de resultados.",
            tribunal="TJPA",
            etapa="contagem",
            pagina=1,
        )
    return total


def _criterio(filtros: InputCJSGTJPA, facetas: object) -> tuple[_Criterio, list[dict]] | None:
    """O critério que parte o pedaço e os valores da faceta dele; ``None`` sem faceta que parta."""
    if not isinstance(facetas, dict):
        return None
    candidatos = []
    for criterio in CRITERIOS:
        valores = [valor for valor in facetas.get(criterio.faceta) or [] if _valor_contado(valor)]
        if getattr(filtros, criterio.campo) is None and len(valores) > 1:
            candidatos.append((criterio, valores))
    inteiros = [(criterio, valores) for criterio, valores in candidatos if len(valores) < criterio.limite]
    escolhidos = inteiros or candidatos
    return escolhidos[0] if escolhidos else None


def _valor_contado(valor: object) -> bool:
    """Se o item da faceta tem valor e contagem positiva (``{"value": ..., "count": N}``)."""
    return isinstance(valor, dict) and bool(valor.get("value")) and isinstance(valor.get("count"), int) and (
        valor["count"] > 0
    )


def _avisar_do_que_sobra(
    inp: InputCJSGTJPA, dia: date, pedaco: Pedaco, criterio: _Criterio, valores: list[dict]
) -> None:
    """Avisa das decisões do pedaço que os valores da faceta não cobrem."""
    soma = sum(valor["count"] for valor in valores)
    if pedaco.contagem is not None and soma < pedaco.contagem:
        quantas = str(pedaco.contagem - soma)
    elif pedaco.contagem is None and len(valores) >= criterio.limite:
        quantas = "algumas"
    else:
        return
    onde = _nome(inp, pedaco.filtros) or "a busca"
    avisar(
        f"TJPA: no dia {dia}, que sozinho passa do teto de resultados do portal e foi subdividido, {quantas} "
        f"decisões de {onde} não foram baixadas: a contagem por {criterio.campo} do portal não traz todos os "
        "valores, só os mais frequentes. Restrinja a busca por outro filtro para alcançá-las."
    )


def _nome(inp: InputCJSGTJPA, filtros: InputCJSGTJPA) -> str:
    """Os filtros que a subdivisão acrescentou a ``inp``, como ``relator=X, classe=Y``."""
    campos = ("origem", *(criterio.campo for criterio in CRITERIOS))
    partes = []
    for campo in campos:
        valor = getattr(filtros, campo)
        if valor != getattr(inp, campo):
            partes.append(f"{campo}={valor[0] if isinstance(valor, list) else valor}")
    return ", ".join(partes)
