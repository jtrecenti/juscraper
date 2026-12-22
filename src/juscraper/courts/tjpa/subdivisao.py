"""Subdivisão do dia que sozinho passa do teto de 10.000 resultados do BFF do TJPA.

O índice grava a data de julgamento que falta como 01/01/1970, e esse dia
sozinho passa do teto: em 18/12/2026, sem termo, eram 118.505 decisões do
Tribunal de Justiça e 136.100 das turmas recursais. A divisão por data não o
parte; ele é baixado pelas listas de :func:`subdivisor` (o gancho
``listas_da_janela`` da busca), que o restringem por origem, relator, órgão
julgador colegiado e classe até cada pedaço caber. A escolha do critério, o
que fica fora dele e a conferência de cada lista contra a faceta são as de
:mod:`juscraper.utils.facetas`, comuns com o eproc do TJSP.

A contagem de cada pedaço vem das facetas da própria resposta
(``data.facets``), que contam todas as decisões da busca, sem o teto, e pelos
mesmos valores que o filtro compara (``term`` em ``pessoas.keyword``,
``orgaojulgadorcolegiado.nome.keyword`` e ``classe.nome.keyword``, conferido
em ``consultaUtilizada`` em 18/12/2026). As facetas são ``relatores`` (até 100
valores), ``orgaosJulgadores`` (até 250) e ``classes`` (só as 10 mais frequentes,
como ``"198 - apelação cível"``). Cada origem é contada à parte, porque com as
duas juntas a faceta de relatores passa de 100 valores e vem cortada. A ordem
dos critérios (relator, depois órgão, depois classe) saiu das contagens de
18/12/2026: por relator, só 2 dos 77 do Tribunal de Justiça e 3 dos 65 das
turmas passam do teto; por órgão, 4 dos 17 passam, e cada relator aparece em
vários órgãos. O tipo fica de fora: no dia, as decisões do Tribunal de Justiça
são todas monocráticas, e as das turmas, quase todas acórdãos. Classes de
códigos diferentes com o mesmo nome viram um pedaço só, com as contagens
somadas, porque o filtro compara o nome.

O que a subdivisão não alcança: a decisão cuja classe não está entre as 10 da
faceta não entra em lista nenhuma (40 das 254.605 decisões de 01/01/1970 nas
duas origens em 18/12/2026) e sai num ``UserWarning`` ao fim da coleta
(``ForaDasListas``); a decisão sem relator, órgão ou classe não é contada pela
faceta nem alcançada pelo filtro, e a contagem do dia para no teto, sem medir
quantas são. O dia 01/01/1970 tem cerca de 4.800 páginas de 25 decisões no
Tribunal de Justiça e 10.300 nas duas origens; o BFF aceitou ``size=100`` em
18/12/2026.
"""
from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.busca_com_teto import (
    ForaDasListas,
    JanelaDaColeta,
    ListaDoIndice,
    ListasDaJanela,
    SubdivisaoAnotada,
)
from juscraper.utils.facetas import Faceta, PortalDaBusca, conferir_pedaco, escolher_faceta

from .parse import RESPOSTA
from .schemas import ORIGENS, InputCJSGTJPA

#: Pede a página (1-based) da busca com os filtros dados, sem a pausa (``pedir`` da coleta a aplica).
PedirPagina = Callable[[InputCJSGTJPA, int], dict]
#: Pede a página 1 da busca com os filtros dados, para contá-la.
Contar = Callable[[InputCJSGTJPA], dict]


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
#: Os filtros que a subdivisão acrescenta à busca.
_CAMPOS = ("origem", *(criterio.campo for criterio in CRITERIOS))


@dataclass(frozen=True)
class Pedaco:
    """Uma busca do dia: os filtros, a contagem da faceta que a criou (exata; ``None`` sem ela) e a página 1.

    ``pagina`` é a página 1 já baixada para contar o pedaço, que a lista dele reaproveita.
    """

    filtros: InputCJSGTJPA
    contagem: int | None = None
    pagina: dict | None = None

    def descrever(self, inp: InputCJSGTJPA, marca: str) -> str:
        """O pedaço em JSON, para a pasta da retomada: os filtros acrescentados a ``inp``, a contagem e a ``marca``.

        A contagem é a da faceta ou, no pedaço contado pela própria página
        (a origem, o dia sem faceta que o parta), a dessa página: remontada,
        a lista é conferida contra ela. ``marca`` é a das facetas do dia
        (:func:`marca_das_facetas`).
        """
        contagem = self.contagem
        if contagem is None and self.pagina is not None:
            contagem = RESPOSTA.n_resultados(self.pagina)
        dados = {"filtros": _acrescentados(inp, self.filtros), "contagem": contagem, "marca": marca}
        return json.dumps(dados, ensure_ascii=False, sort_keys=True)

    @classmethod
    def ler(cls, do_dia: InputCJSGTJPA, descricao: str, marca: str) -> Pedaco | None:
        """O pedaço gravado por :meth:`descrever`, sobre a busca do dia (``do_dia``).

        ``None`` se a descrição não se lê ou se foi gravada com outra ``marca``: as facetas do dia mudaram, e os
        pedaços de antes podem passar do teto ou deixar de fora relatores e órgãos novos.
        """
        try:
            dados = json.loads(descricao)
            filtros = {campo: valor for campo, valor in dados["filtros"].items() if campo in _CAMPOS}
            contagem, gravada = dados["contagem"], dados["marca"]
        except (TypeError, ValueError, KeyError, AttributeError):
            return None
        if gravada != marca or (contagem is not None and not isinstance(contagem, int)):
            return None
        return cls(do_dia.model_copy(update=filtros), contagem)


def pedacos_do_dia(
    inp: InputCJSGTJPA, dia: date, primeira: dict, *, pedir: Contar, teto: int
) -> list[Pedaco | ForaDasListas]:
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
        Os pedaços, na ordem das facetas, e um :class:`ForaDasListas` por
            pedaço cuja faceta soma menos que ele (a de classes traz só as 10
            mais frequentes): as decisões dos outros valores não entram em
            pedaço nenhum, e a coleta as põe no aviso do fim.
    """
    base = _do_dia(inp, dia)
    origens = base.origem or [ORIGENS[0]]
    if len(origens) == 1:
        raizes = [Pedaco(base, pagina=primeira)]
    else:
        raizes = [Pedaco(base.model_copy(update={"origem": [origem]})) for origem in origens]
    subdivisao = _Subdivisao(inp, pedir, teto)
    return [item for raiz in raizes for item in subdivisao.dividir(raiz)]


@dataclass(frozen=True)
class _Subdivisao:
    """Parte os pedaços acima do ``teto``, contando com ``pedir`` o que a faceta de cima não contou."""

    inp: InputCJSGTJPA
    pedir: Contar
    teto: int

    def dividir(self, pedaco: Pedaco) -> Iterator[Pedaco | ForaDasListas]:
        if pedaco.contagem is not None and pedaco.contagem < self.teto:
            yield pedaco
            return
        pagina = pedaco.pagina if pedaco.pagina is not None else self.pedir(pedaco.filtros)
        faceta = _faceta_que_parte(pedaco.filtros, (pagina.get("data") or {}).get("facets"))
        if _contagem(pagina) < self.teto or faceta is None:
            yield dataclasses.replace(pedaco, pagina=pagina)
            return
        if (fora := faceta.fora(pedaco.contagem)) != 0:
            yield ForaDasListas(_nome(self.inp, pedaco.filtros), fora)
        for valor, contagem in faceta.valores.items():
            yield from self.dividir(Pedaco(pedaco.filtros.model_copy(update={faceta.campo: valor}), contagem))


def subdivisor(
    inp: InputCJSGTJPA, pedir_pagina: PedirPagina, teto: int
) -> Callable[[dict, JanelaDaColeta[dict]], ListasDaJanela[dict] | None]:
    """O gancho ``listas_da_janela`` da busca do TJPA: as listas dos :func:`pedacos_do_dia`.

    Args:
        inp: Os filtros da busca.
        pedir_pagina: Pede a página (1-based) de uma busca de :class:`InputCJSGTJPA`, sem pausa.
        teto: Quantos resultados o portal entrega de uma busca.

    Returns:
        ``listas_da_janela(primeira, janela)``: ``None`` fora do dia que
            sozinho passa do teto (``janela.dia``); nele, uma lista por pedaço
            (:class:`ListaDoIndice`), com o nome dos filtros que a subdivisão
            acrescentou e a descrição (:meth:`Pedaco.descrever`), e o que ficou
            fora delas (:class:`ForaDasListas`). A página 1 já baixada para
            contar o pedaço não é pedida de novo, e ``janela.pedir`` faz a
            contagem com a pausa da coleta. Com ``janela.anotada`` (a
            retomada do dia já subdividido), as listas saem das descrições,
            sem contar de novo.

    Raises:
        FacetaQueNaoFechaError: Quando a página 1 de uma lista contada pela
            faceta vem vazia ou no teto: o portal ignorou o filtro, e a lista
            repetiria o dia inteiro.
    """
    def listas_da_janela(primeira: dict, janela: JanelaDaColeta[dict]) -> ListasDaJanela[dict] | None:
        if janela.dia is None:
            return None
        marca = marca_das_facetas(primeira)
        lista = functools.partial(_lista, inp, pedir_pagina, teto, marca)
        anotada = janela.anotada
        if anotada is not None and (remontada := _remontar(inp, janela.dia, anotada, marca)) is not None:
            return ListasDaJanela([lista(pedaco) for pedaco in remontada], anotada.fora)

        def contar(filtros: InputCJSGTJPA) -> dict:
            return janela.pedir(functools.partial(pedir_pagina, filtros), 1)

        itens = pedacos_do_dia(inp, janela.dia, primeira, pedir=contar, teto=teto)
        return ListasDaJanela(
            [lista(item) for item in itens if isinstance(item, Pedaco)],
            [item for item in itens if isinstance(item, ForaDasListas)],
        )

    return listas_da_janela


def _lista(
    inp: InputCJSGTJPA, pedir_pagina: PedirPagina, teto: int, marca: str, pedaco: Pedaco
) -> ListaDoIndice[dict]:
    """A lista do ``pedaco``, com o nome dos filtros que a subdivisão acrescentou a ``inp`` e a descrição.

    A página 1 guardada no pedaço é devolvida uma vez, sem pedido; a pedida na
    lista contada pela faceta abaixo do ``teto`` é conferida contra a contagem.
    O pedaço que nenhum critério parte, contado no teto ou acima, volta no teto
    (a contagem do portal para nele): remontado na retomada, sem a página
    guardada, ele não é conferido.
    """
    # Só os campos do pedaço: a página guardada sai da closure no primeiro pedido.
    filtros, contagem, guardada = pedaco.filtros, pedaco.contagem, pedaco.pagina
    nome = _nome(inp, filtros)

    def buscar(pagina: int) -> dict:
        nonlocal guardada
        if pagina == 1 and guardada is not None:
            resposta, guardada = guardada, None
            return resposta
        resposta = pedir_pagina(filtros, pagina)
        if pagina == 1 and contagem is not None and contagem < teto:
            conferir_pedaco(repr(nome), contagem, _contagem(resposta), PortalDaBusca("TJPA", "decisões"), teto=teto)
        return resposta

    return ListaDoIndice(nome, buscar, pedaco.descrever(inp, marca))


def _remontar(inp: InputCJSGTJPA, dia: date, anotada: SubdivisaoAnotada, marca: str) -> list[Pedaco] | None:
    """Os pedaços que a sessão anterior gravou; ``None`` (e o dia é contado de novo) se algum não se remonta.

    A contagem do dia para no teto e não muda entre as sessões: a ``marca`` das facetas é o que mostra se o
    índice do dia mudou.
    """
    do_dia = _do_dia(inp, dia)
    pedacos = []
    for descricao in anotada.descricoes:
        if (pedaco := Pedaco.ler(do_dia, descricao, marca)) is None:
            return None
        pedacos.append(pedaco)
    return pedacos


def marca_das_facetas(primeira: dict) -> str:
    """O resumo das facetas de :data:`CRITERIOS` na página 1 do dia: muda quando o índice do dia muda.

    A contagem do dia para no teto; as facetas que partem o dia, não. As que não o partem ficam de fora: mudadas
    sozinhas, elas não tornam velhos os pedaços gravados.
    """
    facetas = (primeira.get("data") or {}).get("facets")
    if isinstance(facetas, dict):
        facetas = {criterio.faceta: facetas.get(criterio.faceta) for criterio in CRITERIOS}
    texto = json.dumps(facetas, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def _do_dia(inp: InputCJSGTJPA, dia: date) -> InputCJSGTJPA:
    """A busca de ``inp`` restrita ao ``dia``."""
    data = dia.isoformat()
    return inp.model_copy(update={"data_julgamento_inicio": data, "data_julgamento_fim": data})


def _contagem(pagina: dict) -> int:
    """O ``totalElements`` da página que conta um pedaço; levanta sem ele, como a página 1 da divisão."""
    total = RESPOSTA.n_resultados(pagina)
    if total is None:
        raise PaginaInesperadaError(
            "TJPA: a página que conta um pedaço do dia subdividido não traz a contagem de resultados.",
            tribunal="TJPA",
            etapa="contagem",
            pagina=1,
        )
    return total


def _faceta_que_parte(filtros: InputCJSGTJPA, facetas: object) -> Faceta | None:
    """A faceta de :data:`CRITERIOS` que parte o pedaço (:func:`~juscraper.utils.facetas.escolher_faceta`).

    A completa é a que não chegou ao limite de valores; sem ela, vale a
    primeira cheia, e o que ela não alcança vai para o aviso. ``None`` sem
    faceta que parta.
    """
    if not isinstance(facetas, dict):
        return None
    lidas = []
    for criterio in CRITERIOS:
        itens = [valor for valor in facetas.get(criterio.faceta) or [] if _valor_contado(valor)]
        valores: dict[str, int] = {}
        for item in itens:  # classes de códigos diferentes podem ter o mesmo nome, que é o que o filtro compara
            chave = criterio.valor(str(item["value"]))
            valores[chave] = valores.get(chave, 0) + item["count"]
        lidas.append(Faceta(criterio.campo, valores, completa=len(itens) < criterio.limite))
    usados = {criterio.campo for criterio in CRITERIOS if getattr(filtros, criterio.campo) is not None}
    return escolher_faceta(lidas, usados)


def _valor_contado(valor: object) -> bool:
    """Se o item da faceta tem valor e contagem positiva (``{"value": ..., "count": N}``)."""
    return isinstance(valor, dict) and bool(valor.get("value")) and isinstance(valor.get("count"), int) and (
        valor["count"] > 0
    )


def _nome(inp: InputCJSGTJPA, filtros: InputCJSGTJPA) -> str:
    """Os filtros que a subdivisão acrescentou a ``inp``, como ``relator=X, classe=Y``; sem eles, o dia inteiro."""
    partes = [
        f"{campo}={valor[0] if isinstance(valor, list) else valor}"
        for campo, valor in _acrescentados(inp, filtros).items()
    ]
    return ", ".join(partes) or "o dia inteiro"


def _acrescentados(inp: InputCJSGTJPA, filtros: InputCJSGTJPA) -> dict[str, object]:
    """Os campos de :data:`_CAMPOS` em que ``filtros`` difere de ``inp``: os que a subdivisão acrescentou."""
    return {campo: getattr(filtros, campo) for campo in _CAMPOS if getattr(filtros, campo) != getattr(inp, campo)}
