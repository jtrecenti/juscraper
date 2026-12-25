"""O laço de páginas comum dos raspadores, com coleta parcial, conferência, teto e retomada.

Aqui fica também o teto de páginas, comum a todo portal com teto: a recusa da página além dele e o corte do total
que passa dele (TJBA, TJMT, TJPB, TJRO). O portal cuja contagem para num teto, em que o total real fica
desconhecido (ComunicaCNJ, TJPA, TJPE, e o Falcão, que entrega 200 e conta até 10000), se declara pela
``BuscaComTeto`` (``teto_da_contagem``), de que saem os avisos desse caso
(:meth:`~juscraper.utils.divisao.BuscaComTeto.avisar_contagem_no_teto`).
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import closing
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from ...common.avisos import avisar
from ...common.selecao import Paginas, maior_pagina, menor_pagina, paginas_no_intervalo
from ...core.intervalo import IntervaloEntrePedidos
from .chaves import chaves_canonicas
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
from .fim import FimDaBusca, PaginaAlemDaUltima, com_a_seguinte_conhecida, ultima_gravada
from .parcial import levantar_coleta_parcial, mensagem_de_coleta_parcial
from .repasse import PlanoDeRepasse, Repasse, TarefaDePagina, repasse_pendente
from .retomada import ExtrasDaUnidade

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import PaginaGravada, Retomada

_Pagina = TypeVar("_Pagina")


def _as_primeiras_paginas(teto: int) -> str:
    """As páginas que o portal entrega, no singular com ``teto`` 1 (o eproc do TJSP)."""
    return "a primeira página" if teto == 1 else f"as {teto} primeiras páginas"


def recusar_alem_do_teto(paginas: Paginas | None, teto: int, *, tribunal: str) -> None:
    """Levanta se alguma página pedida passa de ``teto``, a última que o portal entrega.

    É o significado único de "página além do teto do portal" (TJBA, TJMT,
    TJPA, TJPB, TJPE, TJRO e Falcão): erro antes de qualquer requisição, porque o portal
    responde com erro ou repete a última página. ``range`` crescente não é
    percorrido. Com ``paginas=None``, quem baixa avisa e para no teto (ver o
    ``teto`` de :func:`baixar_paginas_pedidas`). No portal cujo total não dá o número de páginas (TJRJ), só passa
    por aqui a página que o total diz existir, depois de lida a página 1 (``ha_mais``, nas :class:`OpcoesDoLaco`).

    Raises:
        ValueError: Quando a maior página pedida passa de ``teto``.
    """
    if paginas is not None and (maior := maior_pagina(paginas)) > teto:
        raise ValueError(
            f"{tribunal}: o portal só entrega {_as_primeiras_paginas(teto)} de uma busca, e foi pedida "
            f"a página {maior}. Restrinja a busca para alcançar os demais resultados."
        )


def _limitar_ao_teto(paginas: Paginas | None, n_pags: int, teto: int | None, *, tribunal: str) -> int:
    """``n_pags`` limitado a ``teto``; com ``paginas=None`` e total acima do teto, ``UserWarning``."""
    if teto is None or n_pags <= teto:
        return n_pags
    if paginas is None:
        avisar(
            f"{tribunal}: a busca tem {n_pags} páginas, e o portal só entrega {_as_primeiras_paginas(teto)}; "
            "as demais não foram baixadas. Restrinja a busca para alcançá-las."
        )
    return teto


def _espacado(
    buscar: Callable[[int], _Pagina], intervalo: IntervaloEntrePedidos, sleep_time: float
) -> Callable[[int], _Pagina]:
    def pedir(pagina: int) -> _Pagina:
        with intervalo.pedido(sleep_time):
            return buscar(pagina)

    return pedir


def _recusar_argumentos(
    paginas: Paginas | None, contagem: object, pagina_1: object, teto: int | None, *, tribunal: str
) -> None:
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    if teto is not None:
        recusar_alem_do_teto(paginas, teto, tribunal=tribunal)


def _ler_contagem(contagem: Contagem | Callable[[_Pagina], Contagem], first: _Pagina) -> Contagem:
    return contagem if isinstance(contagem, Contagem) else contagem(first)


def _nova_conferencia(tribunal: str, lida: Contagem, n_pags: int, itens: str) -> ConferenciaDePaginas:
    return ConferenciaDePaginas(
        tribunal,
        n_pags=n_pags,
        n_resultados=lida.n_resultados,
        itens=itens,
        resultados_por_pagina=lida.resultados_por_pagina,
    )


@dataclass(frozen=True)
class _Previstas:
    """O que a pasta prevê da busca pelos totais gravados: ``n_pags`` (no teto) e as páginas pedidas nele."""

    totais: tuple[int, int | None]
    n_pags: int
    paginas: list[int]


def _previstas(
    retomada: Retomada, paginas: Paginas | None, teto: int | None, *, avisar_fora: bool = True
) -> _Previstas | None:
    if (totais := retomada.totais) is None:
        return None
    n_pags = totais[0] if teto is None else min(totais[0], teto)
    pedidas = paginas_no_intervalo(paginas, n_pags, tribunal=retomada.tribunal, avisar=avisar_fora)
    return _Previstas(totais, n_pags, pedidas)


def _completa(previstas: _Previstas | None, gravadas: dict[int, PaginaGravada], repassadas: int) -> bool:
    """Se a pasta tem as páginas previstas e, na busca inteira com ``repassadas``, as passadas extras que faltavam.

    A busca cortada no teto não tem passada extra.
    """
    if previstas is None or any(pagina not in gravadas for pagina in previstas.paginas):
        return False
    n_pags, total = previstas.totais
    if not repassadas or not total or not n_pags or previstas.n_pags < n_pags:
        return True
    return not repasse_pendente(gravadas, n_pags, total, repassadas)


def _passadas_extras(
    repasse: Repasse | None, paginas: Paginas | None, itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
) -> int:
    """As passadas extras que valem: só na busca inteira, e com os itens da página para contar os distintos."""
    return repasse.passadas if repasse is not None and paginas is None and itens_da_pagina is not None else 0


def _que_valem(retomada: Retomada, refazer: Callable[[Retomada, int], bool] | None) -> dict[int, PaginaGravada]:
    """As páginas gravadas, menos as que ``refazer`` manda pedir de novo, que seguem na pasta até a troca."""
    gravadas = retomada.gravadas()
    if refazer is None:
        return gravadas
    return {numero: gravada for numero, gravada in gravadas.items() if not refazer(retomada, numero)}


def coleta_completa(
    retomada: Retomada | None,
    paginas: Paginas | None,
    teto: int | None,
    *,
    repassadas: int = 0,
    refazer: Callable[[Retomada, int], bool] | None = None,
) -> bool:
    """``True`` se os totais gravados na ``retomada`` indicam que nenhuma das ``paginas`` falta.

    O download que abre a busca antes do laço a confere antes de abri-la: com a pasta completa, volta sem pedir
    nada, como o laço comum faz sozinho (``pagina_1 is None``). Sem ``retomada``, ``False``. Com ``repassadas``,
    a busca inteira (``paginas=None``) só está completa depois das passadas de :func:`baixar_paginas_pedidas`
    (``repasse``). ``refazer`` é o das :class:`OpcoesDoLaco`: a página que ele manda refazer conta como falta.
    """
    if retomada is None:
        return False
    previstas = _previstas(retomada, paginas, teto, avisar_fora=False)
    return _completa(previstas, _que_valem(retomada, refazer), repassadas if paginas is None else 0)


def coleta_completa_ate_o_fim(retomada: Retomada | None, paginas: Paginas | None, teto: int) -> bool:
    """:func:`coleta_completa` da busca com ``ha_mais`` (:class:`OpcoesDoLaco`), cujo total não dá a última página.

    A busca inteira só está completa com todas as páginas até a que disse ser a última, ou até a do ``teto``. A página
    pedida além do ``teto`` que o total gravado diz existir conta como falta: é o laço que a recusa.
    """
    if retomada is None or retomada.totais is None:
        return False
    n_pags = retomada.totais[0]
    gravadas = retomada.gravadas()
    if paginas is None:
        gravadas = com_a_seguinte_conhecida(gravadas, n_pags)
    limite = ultima_gravada(gravadas) or (teto if paginas is None else max(teto, n_pags))
    pedidas = paginas_no_intervalo(paginas, limite, tribunal=retomada.tribunal, avisar=False)
    return all(pagina in gravadas for pagina in pedidas)


def _avisar_da_completa(retomada: Retomada, lida: Contagem) -> None:
    texto = retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
    if texto is not None:
        avisar(
            f"{texto} A coleta em {retomada.pasta} está completa e fica como a sessão que a concluiu; "
            "para a busca de agora, use outra pasta."
        )


def _observar(retomada: Retomada, lida: Contagem) -> bool:
    """Registra os totais lidos na pasta; se mudaram, descarta as páginas gravadas com ``UserWarning`` e diz que sim."""
    texto = retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
    _, n_unidades = retomada.atualizar_total(lida.n_resultados, n_pags=lida.n_pags)
    if texto is not None and n_unidades:
        avisar(
            f"{texto} As {n_unidades} página(s) gravadas em {retomada.pasta} saem do resultado, "
            "e a busca é baixada de novo desde a primeira página pedida."
        )
    return bool(n_unidades)


def _pedir_com_retomada(
    pedir: Callable[[int], _Pagina],
    pagina: int,
    retomada: Retomada | None,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> _Pagina:
    try:
        return pedir(pagina)
    except PaginaAlemDaUltima:
        raise
    except Exception as exc:
        if retomada is not None:
            retomada.levantar_parcial(exc, lambda: ler_parcial([]))
        raise


def _registrar_gravadas(
    conferencia: ConferenciaDePaginas, validas: list[int], gravadas: dict[int, PaginaGravada]
) -> None:
    for pagina in validas:
        if pagina in gravadas:
            conferencia.registrar(pagina, gravadas[pagina].chaves)


def _preparar_intervalo(intervalo: IntervaloEntrePedidos | None, pagina_1: object) -> IntervaloEntrePedidos:
    if intervalo is not None:
        return intervalo
    novo = IntervaloEntrePedidos()
    if pagina_1 is not None:
        novo.marcar_pedido()
    return novo


def _paginas_validas(
    paginas: Paginas | None,
    n_pags: int,
    previstas: _Previstas | None,
    *,
    tribunal: str,
    retomada: Retomada | None,
) -> list[int]:
    if previstas is not None and previstas.n_pags == n_pags:
        validas = previstas.paginas
    else:
        validas = paginas_no_intervalo(paginas, n_pags, tribunal=tribunal)
    if retomada is not None:
        retomada.ordenar(validas)
    return validas


def _conferir_pagina_1_fora_das_pedidas(
    conferencia: ConferenciaDePaginas,
    pagina_1: _Pagina | None,
    validas: list[int],
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None,
    retomada: Retomada | None,
) -> None:
    if pagina_1 is None or 1 in validas or itens_da_pagina is None:
        return
    lidos = itens_da_pagina(pagina_1)
    conferencia.conferir_itens(1, chaves_canonicas(lidos) if retomada is not None else lidos)


@dataclass(frozen=True, kw_only=True)
class OpcoesDoLaco(Generic[_Pagina]):
    """As opções de :func:`baixar_paginas_pedidas`; ``tribunal``, ``ler_parcial`` e ``sleep_time`` são obrigatórias.

    Attributes:
        tribunal: A sigla do tribunal, para as mensagens.
        ler_parcial: Lê a lista de páginas numa tabela; a coleta parcial e a pasta de ``retomada`` a usam.
        sleep_time: A pausa mínima entre pedidos, em segundos.
        teto: O teto de páginas do portal; recusa a página além dele e, com ``paginas=None``, avisa e corta nele.
        pagina_1: A página 1 já baixada por quem abriu a busca (não é pedida de novo).
        mensagem_parcial: O texto da ``ColetaParcialError`` no lugar do comum (páginas baixadas, total, erro).
        itens_da_pagina: Lê ``(n_itens, chaves)`` de uma página, ou ``None`` para a que não é de resultados;
            confere itens e repetição dentro do total.
        itens: O nome do que a busca lista, nas mensagens da conferência.
        retomada: A pasta da coleta retomável; com ela, o retorno é vazio.
        intervalo: O :class:`IntervaloEntrePedidos` de quem já pediu antes do laço; ``None`` abre um novo.
        repasse: O repasse do portal sem ordem estável (ver :func:`baixar_paginas_pedidas`).
        refazer: Com ``retomada``, diz se a página já gravada é pedida de novo (o arquivo que sumiu, a falha
            passageira), como o de :class:`~juscraper.utils.consulta_em_lote.LoteDeItens`. A gravada só sai da
            pasta quando a nova é gravada: se o pedido falha, ela fica. Quem confere :func:`coleta_completa` antes
            passa o mesmo às duas. Não vale com ``repasse``, que tira itens de uma página pelos das outras.
        ha_mais: Diz se vem outra página depois desta, no portal cujo total de resultados não dá o número de páginas
            (o TJRJ, que conta processos e pagina decisões). O total vale como o mínimo de páginas, e a busca vai até
            a página que responde ``False`` ou até o ``teto`` (:mod:`~juscraper.utils.pagination.fim`). A página
            pedida além do mínimo é tentada, e a busca acaba nela se ``buscar`` levanta ``PaginaAlemDaUltima``; a que
            passa do ``teto`` só é recusada se o total diz que ela existe.
            Exige ``teto``, ``pagina_1`` e ``itens_da_pagina``, e não vale com ``repasse`` nem com ``refazer``. Quem
            confere a pasta antes usa :func:`coleta_completa_ate_o_fim`.
    """

    tribunal: str
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame]
    sleep_time: float
    teto: int | None = None
    pagina_1: _Pagina | None = None
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None = None
    itens: str = "resultados"
    retomada: Retomada | None = None
    intervalo: IntervaloEntrePedidos | None = None
    repasse: Repasse | None = None
    refazer: Callable[[Retomada, int], bool] | None = None
    ha_mais: Callable[[_Pagina], bool] | None = None


def baixar_paginas_pedidas(
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    opcoes: OpcoesDoLaco[_Pagina],
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    Com ``retomada``, grava cada página conferida no banco da pasta (como
    ``ler_parcial([pagina])``), pula as já gravadas e devolve ``[]``; sem ela,
    devolve as páginas na ordem pedida.

    As ``opcoes`` são as de :class:`OpcoesDoLaco`.

    Com ``repasse`` e ``paginas=None``, o portal sem ordem estável, que repete um item e deixa
    outro de fora, é compensado: a busca tira os itens repetidos (``itens_da_pagina``) das páginas e, se sobram
    menos itens distintos que o total, pede as páginas de novo, até ``passadas`` vezes, guardando só os que faltam.
    ``lista`` lê a lista mutável dos itens de uma página. Na pasta, as páginas da passada ``k`` ficam numeradas
    depois das da anterior (``k * n_pags + pagina``); a retomada continua da passada em curso.
    """
    tribunal, ler_parcial, teto, pagina_1 = opcoes.tribunal, opcoes.ler_parcial, opcoes.teto, opcoes.pagina_1
    itens_da_pagina, retomada, repasse = opcoes.itens_da_pagina, opcoes.retomada, opcoes.repasse
    if opcoes.ha_mais is not None:
        return _baixar_ate_o_fim(paginas, buscar, contagem, opcoes)
    _recusar_argumentos(paginas, contagem, pagina_1, teto, tribunal=tribunal)
    pedir = _espacado(buscar, _preparar_intervalo(opcoes.intervalo, pagina_1), opcoes.sleep_time)

    gravadas: dict[int, PaginaGravada] = {} if retomada is None else _que_valem(retomada, opcoes.refazer)
    previstas = None if retomada is None else _previstas(retomada, paginas, teto)
    repassadas = _passadas_extras(repasse, paginas, itens_da_pagina)
    completa = _completa(previstas, gravadas, repassadas)
    if completa and pagina_1 is None:
        return []

    inicial = 1 if pagina_1 is not None else menor_pagina(paginas)
    first = pagina_1 if pagina_1 is not None else _pedir_com_retomada(pedir, inicial, retomada, ler_parcial)
    lida = _ler_contagem(contagem, first)
    if completa and retomada is not None:
        _avisar_da_completa(retomada, lida)
        return []

    if retomada is not None and _observar(retomada, lida):
        gravadas = {}

    n_pags = _limitar_ao_teto(paginas, lida.n_pags, teto, tribunal=tribunal)
    validas = _paginas_validas(paginas, n_pags, previstas, tribunal=tribunal, retomada=retomada)
    itens = opcoes.itens
    conferencia = _nova_conferencia(tribunal, lida, n_pags, itens)
    _registrar_gravadas(conferencia, validas, gravadas)
    _conferir_pagina_1_fora_das_pedidas(conferencia, pagina_1, validas, itens_da_pagina, retomada)
    plano = _plano_do_repasse(
        repasse if repassadas else None, validas, lida, n_pags, lambda: _nova_conferencia(tribunal, lida, n_pags, itens)
    )
    laco = _Laco(validas, inicial, first, pedir, conferencia, itens_da_pagina, tribunal, plano)
    return _executar(laco, gravadas, opcoes)


def _baixar_ate_o_fim(
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    opcoes: OpcoesDoLaco[_Pagina],
) -> list[_Pagina]:
    """O laço de :func:`baixar_paginas_pedidas` com ``ha_mais``: o total é o mínimo de páginas, e elas dizem o fim."""
    tribunal, retomada, teto, first = opcoes.tribunal, opcoes.retomada, opcoes.teto, opcoes.pagina_1
    if opcoes.ha_mais is None or teto is None or first is None or opcoes.itens_da_pagina is None:
        raise TypeError("baixar_paginas_pedidas: 'ha_mais' exige 'teto', 'pagina_1' e 'itens_da_pagina'.")
    if opcoes.repasse is not None or opcoes.refazer is not None:
        raise TypeError("baixar_paginas_pedidas: 'ha_mais' não vale com 'repasse' nem com 'refazer'.")
    lida = _ler_contagem(contagem, first)
    existentes = paginas_no_intervalo(paginas, lida.n_pags, tribunal=tribunal, avisar=False)
    if paginas is not None and existentes:
        recusar_alem_do_teto(Paginas(tuple(existentes)), teto, tribunal=tribunal)
    n_pags = _limitar_ao_teto(paginas, lida.n_pags, teto, tribunal=tribunal)
    gravadas: dict[int, PaginaGravada] = {}
    if retomada is not None and not _observar(retomada, lida):
        gravadas = com_a_seguinte_conhecida(retomada.gravadas(), lida.n_pags)
    fim = FimDaBusca(opcoes.ha_mais, ultima_gravada(gravadas))
    fim.ler(1, first)
    validas = paginas_no_intervalo(paginas, fim.ultima or teto, tribunal=tribunal, avisar=False)
    if retomada is not None:
        retomada.ordenar(validas)
    conferencia = _nova_conferencia(tribunal, lida, n_pags, opcoes.itens)
    _registrar_gravadas(conferencia, validas, gravadas)
    _conferir_pagina_1_fora_das_pedidas(conferencia, first, validas, opcoes.itens_da_pagina, retomada)
    pedir = _espacado(buscar, _preparar_intervalo(opcoes.intervalo, first), opcoes.sleep_time)
    laco = _Laco(validas, 1, first, pedir, conferencia, opcoes.itens_da_pagina, tribunal, fim=fim)
    resultados = _executar(laco, gravadas, opcoes)
    # Só pelo aviso das páginas de fora: a última só é conhecida depois de lida.
    paginas_no_intervalo(paginas, fim.ultima or teto, tribunal=tribunal)
    return resultados


def _executar(
    laco: _Laco[_Pagina], gravadas: dict[int, PaginaGravada], opcoes: OpcoesDoLaco[_Pagina]
) -> list[_Pagina]:
    """Percorre o ``laco`` na memória ou, com ``retomada``, na pasta, e aí devolve a lista vazia."""
    if opcoes.retomada is None:
        msg = opcoes.mensagem_parcial or partial(mensagem_de_coleta_parcial, laco.tribunal)
        return _executar_em_memoria(laco, _Parcial(msg, opcoes.ler_parcial, laco.inicial, laco.first))
    _executar_na_retomada(laco, gravadas, opcoes.retomada, opcoes.ler_parcial)
    return []


def paginas_restantes(
    validas: list[int], inicial: int, *, descricao: str | None,
) -> Iterator[int]:
    """Páginas do download em arquivos depois da inicial, na ordem pedida e com progresso opcional.

    O eSAJ sempre abre a página 1, mesmo fora da seleção. O Falcão abre
    a menor pedida. Nos dois casos ela já foi tratada antes do laço.
    """
    feitas = int(inicial in validas)
    if feitas == len(validas):
        return
    restantes = (pagina for pagina in validas if pagina != inicial)
    with tqdm(restantes, desc=descricao, total=len(validas), initial=feitas, disable=descricao is None) as barra:
        yield from barra


@dataclass(frozen=True)
class _Laco(Generic[_Pagina]):
    """O que o laço de :func:`baixar_paginas_pedidas` percorre: as páginas válidas e como pedir e conferir cada uma."""

    validas: list[int]
    inicial: int
    first: _Pagina
    pedir: Callable[[int], _Pagina]
    conferencia: ConferenciaDePaginas
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    tribunal: str
    plano: PlanoDeRepasse | None = None
    fim: FimDaBusca[_Pagina] | None = None


def _executar_em_memoria(laco: _Laco[_Pagina], parcial: _Parcial[_Pagina]) -> list[_Pagina]:
    validas, inicial, itens_da_pagina, plano = laco.validas, laco.inicial, laco.itens_da_pagina, laco.plano
    if inicial in validas and itens_da_pagina is not None:
        laco.conferencia.conferir_itens(inicial, itens_da_pagina(laco.first))
    resultados: list[_Pagina] = []
    with closing(_tarefas(laco, validas, {})) as tarefas:
        for posicao, tarefa in enumerate(tarefas):
            try:
                conteudo = _pagina_em_memoria(laco, tarefa)
            except PaginaAlemDaUltima:
                _parar_antes_de(laco, tarefa.pagina)
                continue
            except Exception as exc:
                parcial.levantar(resultados, validas[posicao:] if tarefa.passada == 0 else [], exc, plano)
                raise
            if laco.fim is not None:
                laco.fim.ler(tarefa.pagina, conteudo)
            resultados.append(conteudo)
    return resultados


def _parar_antes_de(laco: _Laco[_Pagina], pagina: int) -> None:
    if laco.fim is None:
        raise TypeError("baixar_paginas_pedidas: 'PaginaAlemDaUltima' só vale com 'ha_mais'.")
    laco.fim.parar_antes_de(pagina)


def _tarefas(
    laco: _Laco[_Pagina], paginas: list[int], gravadas: dict[int, PaginaGravada]
) -> Generator[TarefaDePagina, None, None]:
    """As tarefas da primeira passada (``paginas``) e as das passadas extras.

    Quem percorre fecha o gerador na saída (``closing``), e com ele as barras, também quando uma falha sobe
    (ver ``tests/test_barras_de_progresso.py``).
    """
    fim, total = laco.fim, len(paginas) or None
    percorridas: Iterable[int] = paginas
    if fim is not None:
        # As garantidas pelo total: o número certo só se sabe na última.
        total = sum(pagina <= (laco.conferencia.n_pags or 0) for pagina in paginas) or None
        percorridas = (pagina for pagina in paginas if not fim.passou(pagina))
    with tqdm(percorridas, desc=f"Baixando páginas {laco.tribunal}", total=total, disable=len(paginas) <= 1) as barra:
        for pagina in barra:
            yield TarefaDePagina(pagina, 0, laco.conferencia, pagina)
    if laco.plano is not None:
        yield from laco.plano.tarefas(gravadas, laco.tribunal)


def _pagina_em_memoria(laco: _Laco[_Pagina], tarefa: TarefaDePagina) -> _Pagina:
    """Pede e confere a página (a inicial já está em ``first`` e conferida) e tira os itens que já vieram."""
    itens_da_pagina, plano = laco.itens_da_pagina, laco.plano
    primeira = tarefa.passada == 0 and tarefa.pagina == laco.inicial
    conteudo = laco.first if primeira else laco.pedir(tarefa.pagina)
    lidos = None if itens_da_pagina is None or (primeira and plano is None) else itens_da_pagina(conteudo)
    _conferir_e_tirar_repetidos(laco, tarefa, conteudo, lidos, conferir=not primeira)
    return conteudo


def _conferir_e_tirar_repetidos(
    laco: _Laco[_Pagina], tarefa: TarefaDePagina, conteudo: _Pagina, lidos: ItensDaPagina | None, *, conferir: bool
) -> None:
    """Confere os itens ``lidos`` da página (se ``conferir``) e tira dela os que uma passada anterior já trouxe."""
    if laco.itens_da_pagina is not None and conferir:
        tarefa.conferencia.conferir_itens(tarefa.pagina, lidos)
    if laco.plano is not None:
        laco.plano.tirar_repetidos(conteudo, lidos)


def _gravar_pagina(
    laco: _Laco[_Pagina],
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    tarefa: TarefaDePagina,
    conteudo: _Pagina,
) -> None:
    itens_da_pagina = laco.itens_da_pagina
    lidos = None if itens_da_pagina is None else chaves_canonicas(itens_da_pagina(conteudo))
    _conferir_e_tirar_repetidos(laco, tarefa, conteudo, lidos, conferir=True)
    extras = None if laco.fim is None else ExtrasDaUnidade(cursor=laco.fim.ler(tarefa.pagina, conteudo))
    retomada.gravar(tarefa.numero, ler_parcial([conteudo]), lidos, extras)


def _executar_na_retomada(
    laco: _Laco[_Pagina],
    gravadas: dict[int, PaginaGravada],
    retomada: Retomada,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
) -> None:
    plano = laco.plano
    faltam = [pagina for pagina in laco.validas if pagina not in gravadas]
    if plano is not None:
        plano.semear(gravadas)
    with closing(_tarefas(laco, faltam, gravadas)) as tarefas:
        for tarefa in tarefas:
            if tarefa.passada == 0 and tarefa.pagina == laco.inicial:
                conteudo = laco.first
            else:
                try:
                    conteudo = _pedir_com_retomada(laco.pedir, tarefa.pagina, retomada, ler_parcial)
                except PaginaAlemDaUltima:
                    _parar_antes_de(laco, tarefa.pagina)
                    continue
            try:
                _gravar_pagina(laco, retomada, ler_parcial, tarefa, conteudo)
            except Exception as exc:
                retomada.levantar_parcial(exc, lambda: ler_parcial([]))
                raise


def _plano_do_repasse(
    repasse: Repasse | None,
    validas: list[int],
    lida: Contagem,
    n_pags: int,
    nova_conferencia: Callable[[], ConferenciaDePaginas],
) -> PlanoDeRepasse | None:
    """O repasse só vale na busca inteira, sem corte no teto, e com o total que o portal informa."""
    if repasse is None or not repasse.passadas or not lida.n_resultados or not n_pags:
        return None
    if n_pags != lida.n_pags or validas != list(range(1, n_pags + 1)):
        return None
    return PlanoDeRepasse(repasse.passadas, n_pags, lida.n_resultados, repasse.lista, repasse.aviso, nova_conferencia)


@dataclass(frozen=True)
class _Parcial(Generic[_Pagina]):
    """A coleta parcial em memória de :func:`baixar_paginas_pedidas`."""

    mensagem: Callable[[list[int], int, Exception], str]
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    inicial: int
    first: _Pagina

    def levantar(
        self, resultados: list[_Pagina], restantes: list[int], exc: Exception, plano: PlanoDeRepasse | None = None
    ) -> None:
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        texto = plano.mensagem_da_falha(len(baixadas), exc) if plano is not None and not restantes else None
        levantar_coleta_parcial(self.ler, baixadas, exc, lambda: texto or self.mensagem(faltando, len(baixadas), exc))
