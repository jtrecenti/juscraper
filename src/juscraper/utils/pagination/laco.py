"""O laço de páginas comum dos raspadores, com coleta parcial, conferência, teto e retomada.

Aqui fica também o teto de páginas, comum a todo portal com teto: a recusa da página além dele e o corte do total
que passa dele (TJBA, TJMT, TJPB, TJRO). O portal cuja contagem para num teto, em que o total real fica
desconhecido (ComunicaCNJ, TJPA, TJPE, e o Falcão, que entrega 200 e conta até 10000), se declara pela
``BuscaComTeto`` (``teto_da_contagem``), de que saem os avisos desse caso
(:meth:`~juscraper.utils.divisao.BuscaComTeto.avisar_contagem_no_teto`).
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from ...common.avisos import avisar
from ...common.selecao import Paginas, maior_pagina, menor_pagina, paginas_no_intervalo
from ...core.intervalo import IntervaloEntrePedidos
from .chaves import PaginaGravada
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
from .parcial import levantar_coleta_parcial, mensagem_de_coleta_parcial
from .repasse import PassadasPelasPaginas, Repasse, repasse_pendente

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import Retomada

_Pagina = TypeVar("_Pagina")


def _as_primeiras_paginas(teto: int) -> str:
    """As páginas que o portal entrega, no singular com ``teto`` 1 (o eproc do TJSP)."""
    return "a primeira página" if teto == 1 else f"as {teto} primeiras páginas"


def recusar_alem_do_teto(paginas: Paginas | None, teto: int | None, *, tribunal: str) -> None:
    """Levanta se alguma página pedida passa de ``teto``, a última que o portal entrega.

    É o significado único de "página além do teto do portal" (TJBA, TJMT,
    TJPA, TJPB, TJPE, TJRO e Falcão): erro antes de qualquer requisição, porque o portal
    responde com erro ou repete a última página. ``range`` crescente não é
    percorrido. ``teto=None`` é o portal sem teto. Com ``paginas=None``, quem baixa avisa e para no teto (ver o
    ``teto`` de :func:`baixar_paginas_pedidas`).

    Raises:
        ValueError: Quando a maior página pedida passa de ``teto``.
    """
    if paginas is not None and teto is not None and (maior := maior_pagina(paginas)) > teto:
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


def _na_pasta(
    retomada: Retomada | None, paginas: Paginas | None, teto: int | None, repassadas: int,
    refazer: Callable[[Retomada, int], bool] | None,
) -> tuple[dict[int, PaginaGravada], int | None]:
    """As páginas gravadas e, se nenhuma das pedidas falta pelos totais gravados, quantas páginas a busca entrega.

    As que ``refazer`` manda pedir de novo ficam de fora, e seguem na pasta até a troca. A busca cortada no teto não
    tem passada extra.
    """
    if retomada is None:
        return {}, None
    gravadas = {n: gravada for n, gravada in retomada.gravadas().items() if refazer is None or not refazer(retomada, n)}
    if (totais := retomada.totais) is None:
        return gravadas, None
    n_pags, total = totais
    no_teto = n_pags if teto is None else min(n_pags, teto)
    if not gravadas.keys() >= set(paginas_no_intervalo(paginas, no_teto, tribunal=retomada.tribunal, avisar=False)):
        return gravadas, None
    repassa = repassadas and total and n_pags and paginas is None and no_teto == n_pags
    if repassa and repasse_pendente(gravadas, n_pags, total or 0, repassadas):
        return gravadas, None
    return gravadas, no_teto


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
    return _na_pasta(retomada, paginas, teto, repassadas, refazer)[1] is not None


def _observar(
    retomada: Retomada, lida: Contagem, gravadas: dict[int, PaginaGravada]
) -> dict[int, PaginaGravada]:
    """Registra os totais lidos na pasta e devolve as ``gravadas``; se mudaram, descarta-as com ``UserWarning``."""
    texto = retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
    _, n_unidades = retomada.atualizar_total(lida.n_resultados, n_pags=lida.n_pags)
    if texto is not None and n_unidades:
        avisar(
            f"{texto} As {n_unidades} página(s) gravadas em {retomada.pasta} saem do resultado, "
            "e a busca é baixada de novo desde a primeira página pedida."
        )
    return {} if n_unidades else gravadas


def _avisar_da_completa(retomada: Retomada, lida: Contagem) -> None:
    texto = retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
    if texto is not None:
        avisar(
            f"{texto} A coleta em {retomada.pasta} está completa e fica como a sessão que a concluiu; "
            "para a busca de agora, use outra pasta."
        )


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
    pagina_1, retomada, teto = opcoes.pagina_1, opcoes.retomada, opcoes.teto
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    recusar_alem_do_teto(paginas, teto, tribunal=opcoes.tribunal)
    repasse = opcoes.repasse if paginas is None and opcoes.itens_da_pagina is not None else None
    gravadas, completa = _na_pasta(retomada, paginas, teto, repasse.passadas if repasse else 0, opcoes.refazer)
    if retomada is not None and completa is not None:
        paginas_no_intervalo(paginas, completa, tribunal=opcoes.tribunal)  # avisa das pedidas fora do intervalo
        if pagina_1 is not None:
            _avisar_da_completa(retomada, _ler_contagem(contagem, pagina_1))
        return []

    intervalo = opcoes.intervalo or IntervaloEntrePedidos.depois_de(pagina_1)
    laco = _Laco(opcoes, paginas, partial(intervalo.pedir, opcoes.sleep_time, buscar), repasse)
    try:
        laco.baixar(contagem, gravadas)
    except Exception as exc:
        laco.levantar_parcial(exc)
        raise
    return laco.baixadas


def _ler_contagem(contagem: Contagem | Callable[[_Pagina], Contagem], aberta: _Pagina) -> Contagem:
    return contagem if isinstance(contagem, Contagem) else contagem(aberta)


@dataclass
class _Laco(Generic[_Pagina]):
    """Uma chamada de :func:`baixar_paginas_pedidas`: as páginas que faltam, na ordem do pedido, e as baixadas."""

    opcoes: OpcoesDoLaco[_Pagina]
    paginas: Paginas | None
    pedir: Callable[[int], _Pagina]
    repasse: Repasse | None
    faltam: list[int] = field(default_factory=list)
    baixadas: list[_Pagina] = field(default_factory=list)
    passadas: PassadasPelasPaginas[_Pagina] | None = None

    def baixar(
        self, contagem: Contagem | Callable[[_Pagina], Contagem], gravadas: dict[int, PaginaGravada]
    ) -> None:
        """Abre a busca, lê os totais e baixa o que falta, a começar pela página que a abriu."""
        opcoes, retomada = self.opcoes, self.opcoes.retomada
        inicial, aberta = 1, opcoes.pagina_1
        if aberta is None:
            inicial = menor_pagina(self.paginas)
            aberta = self.pedir(inicial)
        lida = _ler_contagem(contagem, aberta)
        n_pags = _limitar_ao_teto(self.paginas, lida.n_pags, opcoes.teto, tribunal=opcoes.tribunal)
        validas = paginas_no_intervalo(self.paginas, n_pags, tribunal=opcoes.tribunal)
        if retomada is not None:
            gravadas = _observar(retomada, lida, gravadas)
            retomada.ordenar(validas)
        self.passadas = PassadasPelasPaginas(
            pedir=self.pedir,
            conferencia=ConferenciaDePaginas(
                opcoes.tribunal, n_pags, lida.n_resultados, opcoes.itens, lida.resultados_por_pagina
            ),
            itens_da_pagina=opcoes.itens_da_pagina,
            ler=opcoes.ler_parcial,
            baixadas=self.baixadas,
            retomada=retomada,
            gravadas=gravadas,
            # O repasse só vale na busca inteira, sem corte no teto, e com o total que o portal informa.
            repasse=self.repasse if lida.n_resultados and n_pags == lida.n_pags else None,
        )
        if inicial not in validas and opcoes.pagina_1 is not None:
            self.passadas.conferir(1, aberta)
        self.faltam = sorted((p for p in validas if p not in gravadas), key=lambda pagina: pagina != inicial)
        try:
            self.passadas.baixar(self.faltam, {inicial: aberta})
        finally:
            if self.baixadas and inicial in validas:  # a que abriu a busca foi conferida antes, e volta ao lugar dela
                self.baixadas.insert(validas.index(inicial), self.baixadas.pop(0))

    def levantar_parcial(self, exc: Exception) -> None:
        """O ``ColetaParcialError`` da falha ``exc``, com o que está na pasta ou as páginas baixadas antes dela."""
        opcoes = self.opcoes
        if opcoes.retomada is not None:
            opcoes.retomada.levantar_parcial(exc, lambda: opcoes.ler_parcial([]))
        if self.passadas is None:
            return
        n, faltando = len(self.baixadas), self.faltam[len(self.baixadas):]
        mensagem = opcoes.mensagem_parcial or partial(mensagem_de_coleta_parcial, opcoes.tribunal)
        texto = partial(mensagem, faltando, n, exc) if faltando else partial(self.passadas.mensagem_da_falha, n, exc)
        levantar_coleta_parcial(opcoes.ler_parcial, self.baixadas, exc, texto)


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
