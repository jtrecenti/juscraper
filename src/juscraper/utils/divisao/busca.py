"""A busca que o portal corta num teto, como :func:`~juscraper.utils.divisao.baixar_com_teto` a recebe.

O raspador declara aqui a busca (:class:`BuscaComTeto`, com :func:`leitores_json`
no portal JSON, e :class:`ListaDoIndice` no portal que responde com um índice de
listas); a escolha entre a divisão e o laço comum fica em :mod:`.entrada`, e a
divisão por data, em :mod:`.coleta`.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any, Generic, Literal, TypedDict, TypeVar

from juscraper.common.avisos import avisar
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.utils.pagination import Contagem, Paginas, RespostaJson, contagem_pelos_resultados, maior_pagina

if TYPE_CHECKING:
    import pandas as pd

_Pagina = TypeVar("_Pagina")
#: ``pedir(buscar, pagina)``: a página de ``buscar`` pedida com a pausa da coleta (:class:`JanelaDaColeta`).
PedirDaColeta = Callable[[Callable[[int], _Pagina], int], _Pagina]
# O corte proporcional (:func:`partes_do_corte`): cada parte mira 80% do alcance, e um corte faz no máximo 8 partes.
_OCUPACAO_DO_CORTE = 0.8
_MAXIMO_DE_PARTES = 8


def partes_do_corte(total: int, alcance: int) -> int:
    """Em quantas partes o corte proporcional divide a janela de ``total`` resultados acima de ``alcance``.

    Cada parte fica, na distribuição uniforme, com cerca de 80% do
    alcance: a margem absorve a desigualdade entre os dias, e a parte que
    ainda passa dele é cortada de novo. De duas a oito partes: o máximo
    limita as partes vazias quando os resultados ocupam só um trecho da
    janela (a busca sem data inicial, fechada em ``piso``). Serve à
    :class:`BuscaComTeto` e à coleta do eproc do TJSP.
    """
    return min(_MAXIMO_DE_PARTES, max(2, math.ceil(total / (_OCUPACAO_DO_CORTE * alcance))))


@dataclass(frozen=True)
class ForaDasListas:
    """Resultados do dia subdividido que nenhuma lista alcança (:class:`ListasDaJanela`).

    ``nome`` diz o pedaço de onde eles faltam, e ``n``, quantos são (``None`` quando o portal não diz).
    """

    nome: str
    n: int | None


@dataclass(frozen=True)
class ListasDaJanela(Generic[_Pagina]):
    """O que ``BuscaComTeto.listas_da_janela`` devolve: as listas da janela e o que nenhuma delas alcança.

    ``fora`` só no dia subdividido (``JanelaDaColeta.dia``).
    """

    listas: Sequence[Callable[[int], _Pagina]]
    fora: list[ForaDasListas] = field(default_factory=list)


@dataclass(frozen=True)
class SubdivisaoAnotada:
    """A subdivisão do dia como a sessão anterior a gravou na pasta da retomada.

    ``descricoes`` traz a :attr:`ListaDoIndice.descricao` de cada lista, na
    ordem, e ``fora``, o que ficou fora delas.
    """

    descricoes: list[str]
    fora: list[ForaDasListas]


@dataclass(frozen=True)
class JanelaDaColeta(Generic[_Pagina]):
    """A janela cuja página 1 ``BuscaComTeto.listas_da_janela`` lê.

    Attributes:
        dia: O dia que sozinho passa do alcance na divisão, e que só se baixa
            inteiro restrito por outros filtros; ``None`` nas outras janelas e
            na busca sem divisão.
        pedir: ``pedir(buscar, pagina)`` faz, com a pausa da coleta, o pedido
            de que a subdivisão precisa para contar um pedaço.
        anotada: No ``dia`` que a sessão anterior já subdividiu, com o mesmo
            total, as listas que ela gravou (:class:`SubdivisaoAnotada`): o
            gancho que as remonta pelas descrições não conta o dia de novo.
            ``None`` quando não há o que remontar.
    """

    dia: date | None
    pedir: PedirDaColeta[_Pagina]
    anotada: SubdivisaoAnotada | None = None


@dataclass(frozen=True)
class BuscaComTeto(Generic[_Pagina]):
    """O que a divisão por data precisa saber de uma busca e do portal que a corta.

    Recebida por :func:`~juscraper.utils.divisao.baixar_com_teto` e
    :func:`~juscraper.utils.divisao.baixar_dividindo_por_data`.

    Attributes:
        tribunal: Sigla, para os avisos e a barra de progresso.
        rotulo: Nome do filtro de data que divide a busca, sem sufixo (``"data_julgamento"``).
        teto: Quantos resultados o portal entrega de uma busca; com ``acima_do_teto="tudo"``, o tamanho a partir
            do qual dividir a busca custa menos pedidos que repassá-la inteira.
        por_pagina: Resultados por página.
        piso: Início das janelas quando a busca não tem data inicial.
        buscar: ``buscar(inicio, fim, pagina)`` pede a página 1-based da busca
            restrita à janela. As datas vão em ``AAAA-MM-DD``, com os dois
            limites inclusivos; ``None`` é o limite que quem chamou deixou
            aberto, e só aparece na busca original.
        contar_resultados: Lê numa página o total de resultados da busca;
            ``None`` quando a página não o traz (página de erro), e a coleta
            levanta :class:`~juscraper.core.exceptions.PaginaInesperadaError`.
        itens: A lista, mutável, dos resultados de uma página; ``None`` quando
            a página não é de resultados. Cada página baixada passa por
            :class:`~juscraper.utils.pagination.ConferenciaDePaginas`.
        chave: O identificador estável de um resultado; também confere que a
            página não repete outra da mesma janela.
        parse: Transforma páginas em DataFrame, para o resultado parcial.
        sleep_time: Segundos de espera entre requisições.
        teto_da_contagem: Onde a contagem do portal para, quando ela não traz o
            total inteiro: no próprio ``teto`` (ComunicaCNJ, TJPA e TJPE) ou
            acima dele (Falcão: entrega os 200 primeiros e conta até 10000).
            Abaixo dele, a contagem é o total real, e a janela que passa do
            alcance é dividida como no portal que informa o total inteiro.
            Nele, a contagem não diz o total (:meth:`contagem_parou`): a
            janela é dividida, os avisos dizem "pelo menos", e não há a
            conferência de que as janelas somam no máximo o dobro da busca
            (``data_do_item`` faz esse papel). Igual a ``teto``, muda também
            o :attr:`alcance`. ``None`` quando a contagem traz o total inteiro.
        data_do_item: A data do filtro num resultado, ou ``None`` quando ele
            não a traz. Com ela, o item da primeira página de uma janela
            criada pela divisão que cai fora dela interrompe a coleta: o
            portal ignorou o filtro de data.
        nome_dos_itens: O que ``itens`` lista, para as mensagens do laço comum
            (:func:`~juscraper.utils.divisao.baixar_com_teto`).
        paginas_declaradas: Lê numa página os totais de páginas que o portal
            declara, conferidos com a contagem no laço comum (``totais_links``
            de :func:`~juscraper.utils.pagination.contagem_pelos_resultados`).
        nota_da_divisao: Frase do portal acrescentada ao ``UserWarning`` da
            primeira divisão (o total e as requisições da coleta), antes da
            dica de ``retomada``, comum a todo portal (Falcão: o bloqueio de IP
            de horas).
        acima_do_teto: O que o portal lista da busca que passa do teto. ``"os_primeiros"`` é o
            padrão. ``"nada"``, quando ele só dá a contagem (TJMG, "muitos
            resultados (N)"): o dia que sozinho passa do teto não é baixado,
            com ``UserWarning``, e os avisos não falam em baixar até o teto.
            ``"tudo"``, quando o portal não corta a busca, e ela só é dividida
            para o repasse (``repassadas``) pedir de novo o período em que
            falta decisão, e não a busca inteira (TJSC): ``paginas`` não tem
            limite, o dia que passa do teto é baixado inteiro, e os resultados
            que as janelas não alcançam, sem a data ou de antes de ``piso``,
            saem das últimas páginas da busca sem divisão. Exige que o portal
            liste do mais recente ao mais antigo, com os sem data no fim.
        listas_da_janela: Para a janela que vira listas:
            ``listas_da_janela(primeira, janela)`` lê a página 1 da janela (ou
            da busca) e devolve as listas que a cobrem
            (:class:`ListasDaJanela`), cada uma uma função que pede a página
            (1-based) dela, com nome (:class:`ListaDoIndice`) para as
            mensagens; ``None`` quando a página já é a lista. Serve aos dois
            casos, com o mesmo download e a mesma retomada: o portal que
            responde com um índice de listas (a busca categorizada do TJMG,
            em qualquer janela e no laço comum), e o dia que sozinho passa do
            alcance na divisão (:attr:`JanelaDaColeta.dia`), restrito por
            outros filtros (TJPA: origem, relator, órgão julgador e classe,
            pelas contagens das facetas, com o que nenhuma lista alcança em
            ``fora``). ``ListasDaJanela([])`` quando não há lista a pedir, e a
            janela não pede mais nada. Levanta quando a página não é índice
            nem lista (a recusa do portal, no laço comum). A página 1 não
            entra no resultado quando há listas: ``contar_resultados`` lê nela
            o total que decide a divisão, e cada lista é contada e conferida
            na página 1 dela, como uma janela, inclusive pela ``data_do_item``
            nas janelas que a divisão criou. As listas somam o total da
            janela, ou menos quando só parte do que ele conta é pedida. Na
            divisão, o item que reaparece numa lista seguinte da mesma janela
            sai dela, e a lista que ainda passa do alcance é baixada até ele e
            vai, com o nome, para o aviso dos dias cortados; ``fora`` sai
            noutro aviso ao fim da coleta, também na retomada. No laço comum
            (:func:`~juscraper.utils.divisao.baixar_com_teto`), o
            gancho lê a página 1 que quem chamou abriu (``primeira=``), que a
            decisão da divisão pediu ou que a seleção pede, e ``paginas`` vale
            para cada lista: o portal de índice passa ``primeira=``, para a
            seleção sem a página 1. Com ``retomada``, cada lista
            grava na sua parte da pasta, pelo nome da :class:`ListaDoIndice`
            (ou pela posição no índice), a lista completa não é pedida de
            novo, e a :attr:`ListaDoIndice.descricao` volta em
            :attr:`JanelaDaColeta.anotada`.
        repassadas: Quantas vezes, no máximo, as páginas de uma janela são
            pedidas de novo quando o portal, sem ordem estável, entrega menos
            decisões distintas que o total que informa (a decisão repetida em
            outra página toma o lugar de uma que fica de fora; TJBA). A cópia
            na mesma página conta para o total. Duas passadas seguidas sem
            decisão nova encerram o repasse. ``0`` desliga.
        aviso_do_repasse: A classe do ``UserWarning`` de quando o repasse termina sem explicar
            o total (a do tribunal, para o filtro dos testes ao vivo). Com
            ele, a coleta sem ``paginas`` retira da janela as decisões
            repetidas (``chave`` igual) e cada passada guarda só as que ainda
            faltam. Não vale para a janela acima do alcance, cujo total real o
            portal não entrega.
        por_dia: Se a janela que cabe no alcance também é dividida, um dia por
            janela, quando tem ao menos um resultado por dia: o portal filtra
            por uma data que o resultado não traz, e a janela de um dia a diz
            (TJPB). A janela com menos resultados que dias fica inteira.
        recusas: As exceções com que o portal recusa a busca, que no laço
            comum sobem como vieram da página 1 de uma lista, sem virar
            ``ColetaParcialError`` com as listas anteriores: como na página 1
            da busca, quem chamou refaz a busca com outros filtros.
    """

    tribunal: str
    rotulo: str
    teto: int
    por_pagina: int
    piso: date
    buscar: Callable[[str | None, str | None, int], _Pagina]
    contar_resultados: Callable[[_Pagina], int | None]
    itens: Callable[[_Pagina], list | None]
    chave: Callable[[Any], Hashable]
    parse: Callable[[list[_Pagina]], pd.DataFrame]
    sleep_time: float
    teto_da_contagem: int | None = None
    data_do_item: Callable[[Any], date | None] | None = None
    nome_dos_itens: str = "resultados"
    paginas_declaradas: Callable[[_Pagina], Iterable[int]] | None = None
    nota_da_divisao: str = ""
    acima_do_teto: Literal["os_primeiros", "nada", "tudo"] = "os_primeiros"
    listas_da_janela: Callable[[_Pagina, JanelaDaColeta[_Pagina]], ListasDaJanela[_Pagina] | None] | None = None
    recusas: tuple[type[Exception], ...] = ()
    repassadas: int = 0
    aviso_do_repasse: type[Warning] = UserWarning
    por_dia: bool = False

    def __post_init__(self) -> None:
        """Sem total real, a conferência da soma não vale: ``data_do_item`` é a trava contra o filtro ignorado."""
        if self.teto_da_contagem is None:
            return
        if self.teto_da_contagem < self.teto:
            raise ValueError("BuscaComTeto: teto_da_contagem não pode ficar abaixo de teto.")
        if self.data_do_item is None:
            raise TypeError("BuscaComTeto: teto_da_contagem exige data_do_item.")

    @property
    def contagem_para_no_teto(self) -> bool:
        """Se a contagem do portal para no próprio ``teto`` (ComunicaCNJ, TJPA e TJPE)."""
        return self.teto_da_contagem == self.teto

    @property
    def alcance(self) -> int:
        """Quantos resultados as páginas inteiras dentro do teto alcançam (9.990 com 30 por página).

        Com a contagem que para no teto, o portal serve a última página
        parcial (ComunicaCNJ), e o alcance é o teto. Os dois fatos coincidem
        nos portais de hoje (ComunicaCNJ, TJPA e TJPE); o portal que tiver um
        sem o outro precisa de atributo próprio.
        """
        if self.contagem_para_no_teto:
            return self.teto
        return self.teto - self.teto % self.por_pagina

    def passa_do_alcance(self, total: int) -> bool:
        """Se a janela de ``total`` resultados passa do teto e é dividida, também no portal que a entregaria inteira."""
        return total > self.alcance or self.contagem_parou(total)

    def corta(self, total: int) -> bool:
        """Se o portal pode não entregar os ``total`` resultados da janela; nunca, com ``acima_do_teto="tudo"``."""
        return self.acima_do_teto != "tudo" and self.passa_do_alcance(total)

    def divide_em_dias(self, total: int, inicio: date | None, fim: date | None) -> bool:
        """Se a janela de ``total`` resultados, que cabe no alcance, vira uma janela por dia (:attr:`por_dia`)."""
        if not self.por_dia or inicio is None or fim is None or self.passa_do_alcance(total):
            return False
        return inicio < fim and total > (fim - inicio).days

    def contagem_parou(self, total: int) -> bool:
        """Se a contagem ``total`` parou onde o portal deixa de contar, e o total real é desconhecido."""
        return _parou(total, self.teto_da_contagem)

    def descrever(self, total: int) -> str:
        """``total`` para os avisos: "pelo menos 10000" quando a contagem parou."""
        return descrever_contagem(total, self.teto_da_contagem)

    @property
    def ultima_pagina(self) -> int:
        """A última página que o portal entrega de uma busca (100 no TJPE, com 100 por página)."""
        return self.paginas_ao_alcance(self.teto)

    @property
    def teto_do_laco(self) -> int | None:
        """A última página que o laço comum aceita: :attr:`ultima_pagina`, ou ``None`` com outro :attr:`acima_do_teto`.

        O portal que lista tudo ou nada da busca acima do teto não tem página além da qual recusar.
        """
        return self.ultima_pagina if self.acima_do_teto == "os_primeiros" else None

    def exigir_total(self, total: int | None, onde: str) -> int:
        """``total``, lido na primeira página ``onde``; levanta quando ela não o traz."""
        if total is None:
            raise PaginaInesperadaError(
                f"{self.tribunal}: a primeira página {onde} não traz a contagem de resultados; a busca não "
                "pode ser dividida nem baixada sem estimar.",
                tribunal=self.tribunal,
                etapa="contagem",
                pagina=1,
            )
        return total

    def avisar_contagem_no_teto(self, paginas: Paginas | None, n_resultados: int, n_pags: int) -> bool:
        """``UserWarning`` quando a contagem parou no teto e a coleta pode parar antes do fim da busca.

        Só no portal cuja contagem para no próprio teto (:attr:`contagem_para_no_teto`).
        No teto, ela não diz se a busca tem exatamente esse número ou mais, e
        ``n_pags``, lido nela, fecha na última página do teto: o ``teto`` de
        :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`, que avisa
        quando o total passa dele, não dispara. O aviso sai com
        ``paginas=None`` e com a seleção cuja maior página passa de ``n_pags``:
        as duas pedem resultados que a contagem não alcança. A seleção dentro
        de ``n_pags`` não avisa, porque tudo o que ela pediu está ao alcance.
        É o aviso do laço comum de
        :func:`~juscraper.utils.divisao.baixar_com_teto` e do laço
        próprio do raspador que monta esta busca (ComunicaCNJ).

        Returns:
            Se o aviso saiu.

        Avisos:
            ``UserWarning``: com ``n_resultados`` no teto, nos casos acima.
        """
        if not (self.contagem_para_no_teto and self.contagem_parou(n_resultados)):
            return False
        if paginas is not None and maior_pagina(paginas) <= n_pags:
            return False
        avisar(
            f"{self.tribunal}: a contagem parou no teto de {self.teto} resultados, e o portal não informa o "
            f"total real; a coleta para na página {n_pags}, e o resultado pode estar incompleto. Divida a busca em "
            f"janelas de {self.rotulo}_inicio/{self.rotulo}_fim."
        )
        return True

    def partes_do_corte(self, total: int) -> int:
        """Em quantas partes o corte proporcional divide a janela de ``total`` resultados (:func:`partes_do_corte`)."""
        return partes_do_corte(total, self.alcance)

    def paginas_ao_alcance(self, total: int) -> int:
        """Quantas páginas de uma busca de ``total`` resultados o portal entrega."""
        return math.ceil((min(total, self.alcance) if self.corta(total) else total) / self.por_pagina)

    def n_itens(self, pagina: _Pagina) -> int | None:
        """Quantos itens tem a página; ``None`` quando ela não é de resultados."""
        itens = self.itens(pagina)
        return None if itens is None else len(itens)

    def itens_da_pagina(self, pagina: _Pagina) -> tuple[int, list[Hashable]] | None:
        """Quantos itens tem a página e o identificador de cada um, numa leitura só.

        ``None`` quando a página não é de resultados. É o gancho ``itens_da_pagina`` de
        :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`.
        """
        itens = self.itens(pagina)
        return None if itens is None else (len(itens), [self.chave(item) for item in itens])

    def contagem(self, pagina: _Pagina) -> Contagem[int]:
        """Os totais da busca, lidos na primeira página do laço comum e conferidos com os itens dela."""
        return contagem_pelos_resultados(
            self.contar_resultados(pagina),
            resultados_por_pagina=self.por_pagina,
            totais_links=self.paginas_declaradas(pagina) if self.paginas_declaradas else (),
            tribunal=self.tribunal,
            n_linhas=self.n_itens(pagina),
        )


def descrever_contagem(total: int, teto_da_contagem: int | None) -> str:
    """O texto de :meth:`BuscaComTeto.descrever`, para o laço próprio que avisa sem montar a busca.

    O Falcão, sem divisão (``precedentes``, ``auto_chunk=False`` ou a pasta de
    retomada sem divisão), avisa do alcance com o ``teto_da_contagem`` que
    passa à sua ``BuscaComTeto``.
    """
    return f"pelo menos {total}" if _parou(total, teto_da_contagem) else str(total)


def _parou(total: int, teto_da_contagem: int | None) -> bool:
    return teto_da_contagem is not None and total >= teto_da_contagem


@dataclass(frozen=True)
class ListaDoIndice(Generic[_Pagina]):
    """Uma lista da janela (``BuscaComTeto.listas_da_janela``) com nome, para as mensagens da coleta parcial.

    Chamada como a função que embrulha: ``lista(pagina)`` pede a página (1-based) dela.
    ``descricao`` (texto, em geral JSON) é o que o gancho precisa para remontar
    a lista sem contar de novo: a retomada a grava e a devolve em
    :attr:`JanelaDaColeta.anotada`.
    """

    nome: str
    pedir: Callable[[int], _Pagina]
    descricao: str | None = None

    def __call__(self, pagina: int) -> _Pagina:
        """A página (1-based) da lista."""
        return self.pedir(pagina)


class LeitoresJson(TypedDict):
    """Os leitores de :class:`BuscaComTeto` no portal JSON: ``BuscaComTeto(**leitores_json(_RESPOSTA), ...)``."""

    contar_resultados: Callable[[object], int | None]
    itens: Callable[[object], list | None]
    chave: Callable[[dict], Hashable]


def leitores_json(resposta: RespostaJson) -> LeitoresJson:
    """``contar_resultados``, ``itens`` e ``chave`` lidos nos caminhos de ``resposta``, os mesmos do laço comum."""
    return LeitoresJson(contar_resultados=resposta.n_resultados, itens=resposta.lista, chave=resposta.chave_de)
