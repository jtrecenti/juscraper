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

from ...common.avisos import avisar
from ...common.contagem_previa import anotar_total, contando
from ...common.selecao import Paginas, maior_pagina, menor_pagina, paginas_no_intervalo
from ...common.sob_demanda import tqdm
from ...core.exceptions import PaginaInesperadaError
from ...core.intervalo import IntervaloEntrePedidos
from .chaves import PaginaGravada
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .contagem import Contagem
from .fim import FimDaBusca, PaginaAlemDaUltima, com_a_seguinte_conhecida, ultima_gravada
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
    ``teto`` de :func:`baixar_paginas_pedidas`). No portal cujo total não dá o número de páginas (TJRJ), só passa
    por aqui a página que o total diz existir, depois de lida a página 1 (``ha_mais``, nas :class:`OpcoesDoLaco`).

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


def _antes_de_abrir(
    opcoes: OpcoesDoLaco[_Pagina], paginas: Paginas | None, repassadas: int
) -> tuple[dict[int, PaginaGravada], int | None]:
    """:func:`_na_pasta`, depois de recusar a página além do teto; com ``ha_mais``, as duas esperam a página 1."""
    if opcoes.ha_mais is not None:
        return ({} if opcoes.retomada is None else opcoes.retomada.gravadas()), None
    recusar_alem_do_teto(paginas, opcoes.teto, tribunal=opcoes.tribunal)
    return _na_pasta(opcoes.retomada, paginas, opcoes.teto, repassadas, opcoes.refazer)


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
        aceita_vazia: Com ``itens_da_pagina``, diz se a página (número e conteúdo) sem item dentro do total é aceita,
            no portal que conta itens que não lista (a última página do TJGO). ``None`` recusa toda página assim.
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
    aceita_vazia: Callable[[int, _Pagina], bool] | None = None
    itens: str = "resultados"
    retomada: Retomada | None = None
    intervalo: IntervaloEntrePedidos | None = None
    repasse: Repasse | None = None
    refazer: Callable[[Retomada, int], bool] | None = None
    ha_mais: Callable[[_Pagina], bool] | None = None

    def __post_init__(self) -> None:
        """Recusa o ``ha_mais`` sem as opções de que ele depende, ou com as que não valem com ele."""
        if self.ha_mais is None:
            return
        if self.teto is None or self.pagina_1 is None or self.itens_da_pagina is None:
            raise TypeError("baixar_paginas_pedidas: 'ha_mais' exige 'teto', 'pagina_1' e 'itens_da_pagina'.")
        if self.repasse is not None or self.refazer is not None:
            raise TypeError("baixar_paginas_pedidas: 'ha_mais' não vale com 'repasse' nem com 'refazer'.")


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

    Sem ``repasse``, a busca inteira que traz o mesmo item em duas páginas emite um ``UserWarning``,
    na sessão que baixa a última página: a pasta já completa volta sem ele.

    Com ``count_only=True`` (:mod:`~juscraper.common.contagem_previa`), a página que abre a busca só dá o total: as
    ``paginas`` não são baixadas, e o retorno é vazio.
    """
    pagina_1, retomada, teto = opcoes.pagina_1, opcoes.retomada, opcoes.teto
    if isinstance(contagem, Contagem) and pagina_1 is None:
        raise TypeError("baixar_paginas_pedidas: a Contagem já lida exige 'pagina_1', a página em que foi lida.")
    repasse = opcoes.repasse if paginas is None and opcoes.itens_da_pagina is not None else None
    gravadas, completa = _antes_de_abrir(opcoes, paginas, repasse.passadas if repasse else 0)
    if retomada is not None and completa is not None:
        paginas_no_intervalo(paginas, completa, tribunal=opcoes.tribunal)  # avisa das pedidas fora do intervalo
        if pagina_1 is not None:
            _avisar_da_completa(retomada, _ler_contagem(contagem, pagina_1))
        return []

    intervalo = opcoes.intervalo or IntervaloEntrePedidos.depois_de(pagina_1)
    laco = _Laco(opcoes, paginas, partial(intervalo.pedir, opcoes.sleep_time, buscar), repasse)
    try:
        laco.baixar(contagem, gravadas)
    except PaginaAlemDaUltima as exc:
        raise TypeError("baixar_paginas_pedidas: 'PaginaAlemDaUltima' só vale com 'ha_mais'.") from exc
    except Exception as exc:
        laco.levantar_parcial(exc)
        raise
    if laco.fim is not None:  # só pelo aviso das páginas de fora: a última só é conhecida depois de lida
        paginas_no_intervalo(paginas, laco.fim.ultima or teto or 0, tribunal=opcoes.tribunal)
    return laco.baixadas


def _ler_contagem(contagem: Contagem | Callable[[_Pagina], Contagem], aberta: _Pagina) -> Contagem:
    return contagem if isinstance(contagem, Contagem) else contagem(aberta)


def _anotar(lida: Contagem, tribunal: str, teto: int | None) -> None:
    """Entrega o total da busca ao ``count_only``, um máximo se ela passa do ``teto``; a página sem total levanta."""
    if lida.n_resultados is None:
        raise PaginaInesperadaError(
            f"{tribunal}: a página de resultados não traz o total da busca, que count_only=True devolve.",
            tribunal=tribunal,
            etapa="contagem",
        )
    if teto is not None and lida.n_pags > teto:
        ressalva = f"O {tribunal} só entrega {_as_primeiras_paginas(teto)} de uma busca, e esta tem {lida.n_pags}."
        anotar_total(lida.n_resultados, "maximo", ressalva)
    else:
        anotar_total(lida.n_resultados)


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
    fim: FimDaBusca[_Pagina] | None = None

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
        if contando():
            _anotar(lida, opcoes.tribunal, opcoes.teto)
            return
        if opcoes.ha_mais is not None:
            self._recusar_as_garantidas_alem_do_teto(lida)
        n_pags = _limitar_ao_teto(self.paginas, lida.n_pags, opcoes.teto, tribunal=opcoes.tribunal)
        # Com ``ha_mais``, as páginas de fora só se conhecem no fim, e o aviso delas sai lá.
        validas = paginas_no_intervalo(self.paginas, n_pags, tribunal=opcoes.tribunal, avisar=opcoes.ha_mais is None)
        if retomada is not None:
            gravadas = _observar(retomada, lida, gravadas)
        if opcoes.ha_mais is not None:
            gravadas = com_a_seguinte_conhecida(gravadas, lida.n_pags)
            self.fim = FimDaBusca(opcoes.ha_mais, ultima_gravada(gravadas))
            validas = self._validas_ate_o_fim(self.fim, aberta)
        if retomada is not None:
            retomada.ordenar(validas)
        repasse, avisa_repetidos = self._repasse_ou_aviso(lida, n_pags)
        self.passadas = PassadasPelasPaginas(
            pedir=self.pedir,
            conferencia=ConferenciaDePaginas(
                opcoes.tribunal, n_pags, lida.n_resultados, opcoes.itens, lida.resultados_por_pagina
            ),
            itens_da_pagina=opcoes.itens_da_pagina,
            aceita_vazia=opcoes.aceita_vazia,
            ler=opcoes.ler_parcial,
            baixadas=self.baixadas,
            retomada=retomada,
            gravadas=gravadas,
            repasse=repasse,
            avisa_repetidos=avisa_repetidos,
            fim=self.fim,
        )
        if inicial not in validas and opcoes.pagina_1 is not None:
            self.passadas.conferir(1, aberta)
        self.faltam = sorted((p for p in validas if p not in gravadas), key=lambda pagina: pagina != inicial)
        try:
            self.passadas.baixar(self.faltam, {inicial: aberta})
        finally:
            if self.baixadas and inicial in validas:  # a que abriu a busca foi conferida antes, e volta ao lugar dela
                antes = self.passadas.feitas.intersection(validas[:validas.index(inicial)])
                self.baixadas.insert(len(antes), self.baixadas.pop(0))

    def _repasse_ou_aviso(self, lida: Contagem, n_pags: int) -> tuple[Repasse | None, bool]:
        """O repasse, que só vale na busca inteira, sem corte no teto e com total, e se cabe avisar dos repetidos.

        Com ``fim``, não cabe: a chave é a da janela de decisões que a página leu, e não a da linha (TJRJ).
        """
        repasse = self.repasse if lida.n_resultados and n_pags == lida.n_pags else None
        return repasse, self.paginas is None and repasse is None and self.fim is None

    def _recusar_as_garantidas_alem_do_teto(self, lida: Contagem) -> None:
        """Com ``ha_mais``, só é recusada a página além do ``teto`` que o total diz existir."""
        tribunal = self.opcoes.tribunal
        garantidas = paginas_no_intervalo(self.paginas, lida.n_pags, tribunal=tribunal, avisar=False)
        if self.paginas is not None and garantidas:
            recusar_alem_do_teto(Paginas(tuple(garantidas)), self.opcoes.teto, tribunal=tribunal)

    def _validas_ate_o_fim(self, fim: FimDaBusca[_Pagina], aberta: _Pagina) -> list[int]:
        """As páginas pedidas até a última, se a página 1 ou a pasta a dizem, ou até o ``teto``."""
        fim.ler(1, aberta)
        limite = fim.ultima or self.opcoes.teto or 0
        return paginas_no_intervalo(self.paginas, limite, tribunal=self.opcoes.tribunal, avisar=False)

    def levantar_parcial(self, exc: Exception) -> None:
        """O ``ColetaParcialError`` da falha ``exc``, com o que está na pasta ou as páginas baixadas antes dela."""
        opcoes = self.opcoes
        if opcoes.retomada is not None:
            opcoes.retomada.levantar_parcial(exc, lambda: opcoes.ler_parcial([]))
        if self.passadas is None:
            return
        n, fim, feitas = len(self.baixadas), self.fim, self.passadas.feitas
        faltando = [p for p in self.faltam if p not in feitas and (fim is None or not fim.passou(p))]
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


def contagem_com_releitura(
    contagem: Callable[[_Pagina], Contagem], buscar: Callable[[int], _Pagina], paginas: Paginas | None
) -> Callable[[_Pagina], Contagem]:
    """A ``contagem`` do portal em que a página além da última vem como a da busca sem resultado, que conta 0.

    Se a menor das ``paginas`` passa de 1 e conta 0, o total sai da página 1, pedida por ``buscar`` só para isso.
    A pausa antes desse pedido é a de ``buscar``.
    """
    def ler(aberta: _Pagina) -> Contagem:
        lida = contagem(aberta)
        return contagem(buscar(1)) if lida.n_resultados == 0 and menor_pagina(paginas) > 1 else lida

    return ler
