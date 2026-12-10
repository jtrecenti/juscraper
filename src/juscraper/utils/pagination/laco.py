"""O laço de páginas comum dos raspadores, com coleta parcial e conferência."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from ...core.avisos import avisar
from ...core.exceptions import ColetaParcialError
from ...core.failures import descrever_erro, falha_propaga, repetir_resolve
from ...core.intervalo import IntervaloEntrePedidos
from .chaves import chaves_canonicas
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
from .selecao import Paginas, descrever_paginas, menor_pagina, paginas_no_intervalo
from .teto import limitar_ao_teto, recusar_alem_do_teto

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import PaginaGravada, Retomada

_Pagina = TypeVar("_Pagina")


def mensagem_de_coleta_parcial(tribunal: str, faltando: Sequence[int], n_baixadas: int, exc: Exception) -> str:
    """O texto padrão do ``ColetaParcialError`` de :func:`baixar_paginas_pedidas`.

    Diz a página que falhou, quantas vieram e as que faltam num texto que vale
    como ``paginas=`` (:func:`descrever_paginas`). O raspador que precisa de
    mais (o bloqueio do WAF no TJTO) acrescenta ao fim.
    """
    return (
        f"{tribunal}: a página {faltando[0]} falhou ({descrever_erro(exc)}), e a busca parou. "
        f"As {n_baixadas} página(s) baixadas antes estão, já lidas, no atributo .resultado do erro; "
        f"faltam as páginas {descrever_paginas(faltando)}, que podem ser pedidas de novo com paginas=."
    )


def _conferidor(
    conferencia: ConferenciaDePaginas, itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
) -> Callable[[int, _Pagina], None]:
    """A conferência de cada página de :func:`baixar_paginas_pedidas`; sem ``itens_da_pagina``, não confere nada."""

    def conferir(pagina: int, conteudo: _Pagina) -> None:
        if itens_da_pagina is None:
            return
        conferencia.conferir_itens(pagina, itens_da_pagina(conteudo))

    return conferir


def _nova_conferencia(tribunal: str, lida: Contagem, n_pags: int, itens: str) -> ConferenciaDePaginas:
    """A conferência das páginas da sessão, pelo total lido (com e sem retomada)."""
    return ConferenciaDePaginas(
        tribunal,
        n_pags=n_pags,
        n_resultados=lida.n_resultados,
        itens=itens,
        resultados_por_pagina=lida.resultados_por_pagina,
    )


def _conferir_primeira(
    conferir: Callable[[int, _Pagina], None], inicial: int, first: _Pagina, validas: list[int], *, fixa: bool
) -> None:
    """Confere a página da primeira requisição, se ela está entre as ``validas``.

    A página 1 ``fixa`` (a ``pagina_1``) é conferida também quando não foi
    pedida: está sempre dentro do total, e as chaves dela pegam a página que a
    repete.
    """
    if fixa or inicial in validas:
        conferir(inicial, first)


def baixar_paginas_pedidas(  # noqa: PLR0913 - laço comum; ganchos de página fixa, teto, coleta parcial e conferência
    paginas: Paginas | None,
    buscar: Callable[[int], _Pagina],
    contagem: Contagem | Callable[[_Pagina], Contagem],
    *,
    tribunal: str,
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame],
    sleep_time: float,
    teto: int | None = None,
    pagina_1: _Pagina | None = None,
    mensagem_parcial: Callable[[list[int], int, Exception], str] | None = None,
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None = None,
    itens: str = "resultados",
    retomada: Retomada | None = None,
    intervalo: IntervaloEntrePedidos | None = None,
) -> list[_Pagina]:
    """Baixa as ``paginas`` (1-based) de uma busca: o laço de páginas comum dos raspadores.

    A menor página pedida sai primeiro, e ``contagem`` lê nela os totais. As demais saem na ordem pedida, uma vez
    cada, a ``sleep_time`` ou mais do fim da requisição anterior, e as além do total vão
    para o log, sem requisição (ver :func:`paginas_no_intervalo`). O retorno
    traz só as páginas pedidas, na ordem pedida. Toda resposta, inclusive a
    primeira, sai de ``buscar``: é ali que entra a conferência do tipo da
    página (:func:`exigir_pagina`). A exceção é ``pagina_1``, a do portal
    que abre a busca na página 1.

    Com ``itens_da_pagina``, cada página dentro do total passa por
    :meth:`ConferenciaDePaginas.conferir` logo depois de chegar (a primeira,
    antes de qualquer outra requisição): a que não é de resultados, a que vem
    sem item dentro do total e a que repete outra levantam, em vez de virar
    coleta menor sem erro. Com o tamanho de página na ``Contagem``
    (``resultados_por_pagina``, que :func:`contagem_pelos_resultados` guarda),
    a página 1 de uma busca de várias páginas, quando é conferida, tem de vir
    cheia (:func:`exigir_pagina_cheia`). A página reprovada depois da
    primeira é uma falha como a de ``buscar`` (``ler_parcial``).

    Args:
        paginas: A seleção; ``None`` baixa todas.
        buscar: Baixa uma página (1-based).
        contagem: Lê na primeira resposta a :class:`Contagem` (totais de
            páginas e de resultados) e levanta sem a contagem
            (:func:`contagem_pelos_resultados`); com ``pagina_1``, pode ser a
            ``Contagem`` já lida nela.
        tribunal: Sigla, para o log, a barra de progresso e as mensagens.
        ler_parcial: Lê as páginas baixadas no DataFrame que o raspador
            devolveria com elas. A falha de ``buscar`` depois de alguma página
            pedida já baixada levanta
            :class:`~juscraper.core.exceptions.ColetaParcialError` com esse
            DataFrame: o trabalho feito não se perde. Obrigatório, para que
            nenhum portal novo fique sem a coleta parcial.
        sleep_time: O intervalo mínimo, em segundos, entre o fim de uma
            requisição e o começo da seguinte: o tempo de ler e conferir a
            página abate da espera (:class:`~juscraper.core.intervalo.IntervaloEntrePedidos`).
        teto: A última página que o portal entrega. A página pedida além dela
            levanta ``ValueError`` antes de qualquer requisição
            (:func:`recusar_alem_do_teto`); com ``paginas=None`` e total
            acima do teto, ``UserWarning`` e o download para nele.
        pagina_1: A página 1, já baixada por quem abriu a busca nela (TJGO,
            TJMG, TJPE, TJRJ, TJRR e TRF3). O total é lido nela, e ``buscar``
            só é chamado para as demais páginas pedidas dentro do total: a
            menor pedida, se passa do total, vai para o log sem requisição.
            Com ``itens_da_pagina``, ela é conferida mesmo quando não foi
            pedida, para que as chaves dela peguem a página que a repete.
        mensagem_parcial: ``mensagem_parcial(faltando, n_baixadas, exc)``, o
            texto do ``ColetaParcialError``; o padrão é
            :func:`mensagem_de_coleta_parcial`.
        itens_da_pagina: Lê numa página, numa leitura só, quantos itens ela
            traz e o identificador de cada um (``(n_itens, chaves)``, os
            argumentos de :meth:`ConferenciaDePaginas.conferir`); ``None``
            quando ela não é página de resultados nem o aviso de busca vazia,
            que conta ``0``. Chaves ``None`` e ``""`` (item sem o
            identificador) não contam, e ``()`` dispensa a conferência de
            repetição.
        itens: O que ``itens_da_pagina`` conta, para a mensagem.
        retomada: A pasta da coleta retomável (:func:`baixar_com_retomada`). Cada
            página conferida vai para ela como ``ler_parcial([pagina])``, que
            tem de ser a tabela do método público, e a página já gravada numa
            sessão anterior não é pedida de novo nem espera ``sleep_time``;
            as chaves dela entram na conferência de repetição. Quando os
            totais gravados dizem que nenhuma página pedida falta, nada é
            requisitado. Se o total lido na primeira requisição mudou desde a
            sessão anterior, as páginas gravadas saem da leitura, sem apagar
            arquivos, e a busca é baixada de novo, com ``UserWarning``
            (:meth:`Retomada.observar`). Com ela, o retorno é vazio: as tabelas ficam na
            pasta. A falha com página gravada, desta sessão ou de outra,
            levanta ``ColetaParcialError`` com todas elas em ``.resultado`` e a
            mensagem da retomada, sem ``mensagem_parcial``.
        intervalo: O intervalo de quem chama, que separa também os pedidos
            dele (a página 1, as listas de um índice, as tentativas dentro de
            ``buscar``). Sem ele, um novo, em que a ``pagina_1`` conta como
            pedido que acabou de chegar.

    Raises:
        ColetaParcialError: Quando uma página falha depois de outra pedida já
            baixada. ``resultado`` traz as baixadas, lidas
            por ``ler_parcial`` na ordem pedida (a da primeira requisição, se
            ela vinha depois da que falhou, entra no fim); ``falhas`` tem um
            item ``(None, None, exc)``; ``__cause__`` é a falha.
        ValueError: Com ``teto``, quando a maior página pedida passa dele.
        Exception: A falha de ``buscar``, como veio, na primeira requisição
            ou sem página pedida baixada.
        PaginaInesperadaError: Com ``itens_da_pagina``, nos casos de
            :meth:`ConferenciaDePaginas.conferir`.
        TypeError: A ``Contagem`` já lida sem ``pagina_1``.
    """
    _recusar_argumentos(paginas, contagem, pagina_1, teto, tribunal=tribunal)
    if intervalo is None:
        intervalo = IntervaloEntrePedidos()
        if pagina_1 is not None:
            intervalo.marcar_pedido()
    pedir = _espacado(buscar, intervalo, sleep_time)
    if retomada is not None:
        _ColetaRetomavel(
            retomada, paginas, pedir, contagem, tribunal=tribunal, ler_parcial=ler_parcial,
            teto=teto, itens_da_pagina=itens_da_pagina, itens=itens,
        ).baixar(pagina_1)
        return []
    if pagina_1 is None:
        inicial = menor_pagina(paginas)
        first = pedir(inicial)
    else:
        inicial, first = 1, pagina_1
    lida = contagem if isinstance(contagem, Contagem) else contagem(first)
    n_pags = lida.n_pags
    if teto is not None:
        n_pags = limitar_ao_teto(paginas, n_pags, teto, tribunal=tribunal)
    validas = paginas_no_intervalo(paginas, n_pags, tribunal=tribunal)
    conferencia = _nova_conferencia(tribunal, lida, n_pags, itens)
    conferir = _conferidor(conferencia, itens_da_pagina)
    _conferir_primeira(conferir, inicial, first, validas, fixa=pagina_1 is not None)
    parcial = _Parcial(mensagem_parcial or partial(mensagem_de_coleta_parcial, tribunal), ler_parcial, inicial, first)
    resultados: list[_Pagina] = []
    barra = tqdm(validas, desc=f"Baixando páginas {tribunal}", disable=len(validas) <= 1)
    for posicao, pagina in enumerate(barra):
        if pagina == inicial:
            resultados.append(first)
            continue
        try:
            conteudo = pedir(pagina)
            conferir(pagina, conteudo)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            parcial.levantar(resultados, validas[posicao:], exc)
            raise
        resultados.append(conteudo)
    return resultados


def _espacado(
    buscar: Callable[[int], _Pagina], intervalo: IntervaloEntrePedidos, sleep_time: float
) -> Callable[[int], _Pagina]:
    """``buscar`` com cada requisição a ``sleep_time`` ou mais do fim da anterior, pelo ``intervalo``."""

    def pedir(pagina: int) -> _Pagina:
        with intervalo.pedido(sleep_time):
            return buscar(pagina)

    return pedir


def _recusar_argumentos(
    paginas: Paginas | None, contagem: object, pagina_1: object, teto: int | None, *, tribunal: str
) -> None:
    """Levanta, antes de qualquer requisição, a combinação de argumentos que o laço não atende."""
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    if teto is not None:
        recusar_alem_do_teto(paginas, teto, tribunal=tribunal)


@dataclass(frozen=True)
class _Parcial(Generic[_Pagina]):
    """A coleta parcial de :func:`baixar_paginas_pedidas`: a página da primeira requisição e os ganchos."""

    mensagem: Callable[[list[int], int, Exception], str]
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    inicial: int
    first: _Pagina

    def levantar(self, resultados: list[_Pagina], restantes: list[int], exc: Exception) -> None:
        """Levanta o ``ColetaParcialError`` da falha da página ``restantes[0]``, se houver o que guardar.

        A página da primeira requisição, se ainda viria em ``restantes``, entra
        no fim das baixadas e sai das que faltam. O resto é
        :func:`levantar_coleta_parcial`.

        Raises:
            ColetaParcialError: Com alguma página baixada, lida por ``ler``.
        """
        baixadas = [*resultados, self.first] if self.inicial in restantes else resultados
        faltando = [pagina for pagina in restantes if pagina != self.inicial]
        levantar_coleta_parcial(self.ler, baixadas, exc, lambda: self.mensagem(faltando, len(baixadas), exc))


def nota_das_paginas_nao_lidas(n_paginas: int, erro_de_leitura: Exception, quais: str = "baixadas antes") -> str:
    """A nota da falha que sobe quando as ``n_paginas`` já baixadas não puderam ser lidas.

    Diz que essas páginas não entram no resultado, e não que o resultado se
    perdeu: uma camada de fora (a divisão por data, o outro meio do TJPE, a
    pasta da ``retomada``) pode levantar o ``ColetaParcialError`` com outro
    ``.resultado``, e a nota vai para a mensagem dele.
    """
    return (
        f"As {n_paginas} página(s) {quais} não puderam ser lidas ({descrever_erro(erro_de_leitura)}); "
        f"essas {n_paginas} página(s) não entram no resultado."
    )


def levantar_coleta_parcial(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    mensagem: Callable[[], str],
    falhas: Sequence[tuple[str | None, str | None, Exception]] = (),
) -> None:
    """Levanta o ``ColetaParcialError`` da falha ``exc`` com as ``baixadas``, lidas por ``ler``, se houver alguma.

    A regra da coleta parcial, comum ao laço de páginas e à divisão por data:
    sem página baixada, com a falha que repetir não resolve
    (:func:`~juscraper.core.failures.repetir_resolve`), ou quando ``ler``
    falha ao ler as baixadas, volta sem levantar, e quem chamou relança
    ``exc`` (no último caso, com uma nota da falha da leitura): a falha da
    página não fica escondida atrás da do parse.

    Args:
        ler: Lê as páginas baixadas no DataFrame do ``resultado``.
        baixadas: As páginas baixadas antes da falha.
        exc: A falha, ``__cause__`` do erro.
        mensagem: O texto do erro, pedido só quando ele é levantado.
        falhas: O ``falhas`` do erro; vazio, o padrão, vira ``[(None, None, exc)]``.

    Raises:
        ColetaParcialError: Com alguma página baixada, lida por ``ler``.
        Exception: A falha da leitura das baixadas que a matriz de falhas manda propagar, como veio.
    """
    if not baixadas or not repetir_resolve(exc):
        return
    resultado = ler_as_baixadas(ler, baixadas, exc)
    if resultado is None:
        return
    raise ColetaParcialError(mensagem(), resultado=resultado, falhas=list(falhas) or [(None, None, exc)]) from exc


def ler_as_baixadas(
    ler: Callable[[list[_Pagina]], pd.DataFrame],
    baixadas: list[_Pagina],
    exc: Exception,
    quais: str = "baixadas antes",
    contexto: str = "",
) -> pd.DataFrame | None:
    """O que ``ler`` lê das ``baixadas`` para o parcial da falha ``exc``; ``None`` quando a leitura falha.

    A falha da leitura que a matriz de falhas manda propagar sobe; a outra
    vira em ``exc`` a nota de :func:`nota_das_paginas_nao_lidas` (com
    ``quais``), depois de ``contexto``, e quem chamou relança ``exc``: a falha
    da página não fica escondida atrás da do parse.

    Raises:
        Exception: A falha da leitura que a matriz de falhas manda propagar, como veio.
    """
    try:
        return ler(baixadas)
    except Exception as erro_de_leitura:
        if falha_propaga(erro_de_leitura):
            raise
        exc.add_note(f"{contexto}{nota_das_paginas_nao_lidas(len(baixadas), erro_de_leitura, quais)}")
        return None


@dataclass
class _ColetaRetomavel(Generic[_Pagina]):
    """:func:`baixar_paginas_pedidas` com ``retomada``: grava cada página e pula as gravadas."""

    retomada: Retomada
    paginas: Paginas | None
    buscar: Callable[[int], _Pagina]
    contagem: Contagem | Callable[[_Pagina], Contagem]
    tribunal: str
    ler_parcial: Callable[[list[_Pagina]], pd.DataFrame]
    teto: int | None
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    itens: str
    gravadas: dict[int, PaginaGravada] = field(init=False)

    def __post_init__(self) -> None:
        self.gravadas = self.retomada.gravadas()

    def _validas(self, n_pags: int) -> list[int]:
        return paginas_no_intervalo(self.paginas, n_pags, tribunal=self.tribunal)

    def baixar(self, pagina_1: _Pagina | None) -> None:
        """Baixa e grava as páginas que faltam; sem página que falte pelos totais gravados, não requisita nada."""
        previstas = _previstas(self.retomada, self.paginas, self.teto, tribunal=self.tribunal)
        completa = _completa(previstas, self.gravadas)
        if pagina_1 is not None:
            inicial, first = 1, pagina_1
        elif completa:  # nada falta pelos totais gravados: nenhuma requisição
            return
        else:
            # A menor pedida traz o total de agora; a primeira que falta pouparia uma requisição, mas, com o total
            # encolhido, pode estar além do fim, e a coleta falharia em toda retomada.
            inicial = menor_pagina(self.paginas)
            first = self._pedir(inicial)
        lida = self.contagem if isinstance(self.contagem, Contagem) else self.contagem(first)
        if completa:  # só com a ``pagina_1``: o portal abre a busca também com a pasta completa
            self._avisar_da_completa(lida)
            return
        self.retomada.observar(lida.n_pags, lida.n_resultados)
        self.gravadas = self.retomada.gravadas()  # com outro total, as gravadas saíram, e a menor pedida volta
        n_pags = lida.n_pags
        if self.teto is not None:
            n_pags = limitar_ao_teto(self.paginas, n_pags, self.teto, tribunal=self.tribunal)
        validas = previstas[1] if previstas is not None and previstas[0] == n_pags else self._validas(n_pags)
        self.retomada.ordenar(validas)
        conferencia = self._conferencia(lida, n_pags, validas, pagina_1)
        faltam = [pagina for pagina in validas if pagina not in self.gravadas]
        for pagina in tqdm(faltam, desc=f"Baixando páginas {self.tribunal}", disable=len(faltam) <= 1):
            self._gravar(pagina, first if pagina == inicial else self._pedir(pagina), conferencia)

    def _conferencia(
        self, lida: Contagem, n_pags: int, validas: list[int], pagina_1: _Pagina | None
    ) -> ConferenciaDePaginas:
        """A conferência da sessão, já com as chaves das páginas gravadas e da ``pagina_1`` fora da seleção."""
        conferencia = _nova_conferencia(self.tribunal, lida, n_pags, self.itens)
        for pagina in validas:
            if pagina in self.gravadas:
                conferencia.registrar(pagina, self.gravadas[pagina].chaves)
        if pagina_1 is not None and 1 not in validas and self.itens_da_pagina is not None:
            # Como no laço sem retomada: a página 1 fixa pega a página pedida que a repete.
            conferencia.conferir_itens(1, chaves_canonicas(self.itens_da_pagina(pagina_1)))
        return conferencia

    def _avisar_da_completa(self, lida: Contagem) -> None:
        """Avisa se o total da parte completa mudou; ela fica como a sessão que a concluiu, sem o total novo.

        Como a janela completa da divisão, a parte completa não recomeça nem
        recebe páginas novas: as do total novo, misturadas às gravadas,
        repetiriam ou omitiriam itens. O total gravado fica, e a sessão
        seguinte avisa de novo.
        """
        texto = self.retomada.mudanca_de_total(lida.n_pags, lida.n_resultados)
        if texto is not None:
            avisar(
                f"{texto} A coleta em {self.retomada.pasta} está completa e fica como a sessão que a concluiu; "
                "para a busca de agora, use outra pasta."
            )

    def _gravar(self, pagina: int, conteudo: _Pagina, conferencia: ConferenciaDePaginas) -> None:
        try:
            lidos = None if self.itens_da_pagina is None else chaves_canonicas(self.itens_da_pagina(conteudo))
            if self.itens_da_pagina is not None:
                conferencia.conferir_itens(pagina, lidos)
            self.retomada.gravar(pagina, self.ler_parcial([conteudo]), lidos)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            self._levantar(exc)
            raise

    def _pedir(self, pagina: int) -> _Pagina:
        try:
            return self.buscar(pagina)
        except Exception as exc:  # vai para ColetaParcialError, se houver o que guardar
            self._levantar(exc)
            raise

    def _levantar(self, exc: Exception) -> None:
        """Levanta o ``ColetaParcialError`` com as páginas da pasta; sem página gravada, volta, e quem chamou relança.

        A mensagem é a da retomada (repetir a mesma chamada), e não a de
        ``mensagem_parcial``, que lista as páginas para ``paginas=``.
        """
        self.retomada.levantar_parcial(exc, lambda: self.ler_parcial([]))


def _previstas(
    retomada: Retomada, paginas: Paginas | None, teto: int | None, *, tribunal: str, avisar: bool = True
) -> tuple[int, list[int]] | None:
    """O total da sessão anterior e as páginas pedidas dentro dele; ``None`` na primeira sessão."""
    if retomada.totais is None:
        return None
    n_pags = retomada.totais[0]
    if teto is not None:
        n_pags = min(n_pags, teto)
    return n_pags, paginas_no_intervalo(paginas, n_pags, tribunal=tribunal, avisar=avisar)


def _completa(previstas: tuple[int, list[int]] | None, gravadas: dict[int, PaginaGravada]) -> bool:
    return previstas is not None and all(pagina in gravadas for pagina in previstas[1])


def coleta_completa(retomada: Retomada, paginas: Paginas | None, teto: int | None, *, tribunal: str) -> bool:
    """Se os totais gravados na ``retomada`` dizem que nenhuma das ``paginas`` falta, sem requisição.

    É o teste com que :func:`baixar_paginas_pedidas` não pede nada; serve a
    quem precisa de uma requisição antes do laço (a página 1 de uma lista do
    índice) e a pula quando a coleta já está completa.
    """
    previstas = _previstas(retomada, paginas, teto, tribunal=tribunal, avisar=False)  # o laço avisa das de fora
    return _completa(previstas, retomada.gravadas())
