"""A divisão de uma busca em janelas de data quando o portal corta os resultados num teto.

Para o portal que limita a quantidade de resultados: as janelas saem da
contagem que ele informa. O portal que limita o tamanho do intervalo de datas
(eSAJ, 1 ano) usa janelas fixas, de :func:`juscraper.common.datas.iter_date_windows`.
"""
from __future__ import annotations

import contextlib
import functools
from collections.abc import Callable, Generator, Hashable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Generic, TypeVar

from tqdm import tqdm

from juscraper.common.avisos import avisar
from juscraper.common.datas import IntervaloDeDatas, partir_em
from juscraper.core.failures import descrever_erro
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.utils.pagination import (
    ConferenciaDePaginas,
    ExtrasDaUnidade,
    levantar_coleta_parcial,
    mensagem_de_coleta_parcial,
)
from juscraper.utils.pagination.chaves import ChavesDaDivisao, chave_da_janela, chaves_canonicas
from juscraper.utils.pagination.repasse import (
    PassadasDoRepasse,
    TarefaDePagina,
    avisar_o_que_faltou,
    repassar,
    repasse_pendente,
)

from .avisos import DiaCortado, FaltaNoDia, anunciar_divisao, aviso_dos_dias_cortados, aviso_dos_fora_das_listas
from .busca import BuscaComTeto, ForaDasListas, JanelaDaColeta
from .listas import Anotacao, Lista, ListaEmCurso, listas_do_indice

if TYPE_CHECKING:
    from juscraper.utils.pagination import Retomada
    from juscraper.utils.pagination.retomada import PaginaGravada

_Pagina = TypeVar("_Pagina")


class RespostaInesperadaDaDivisaoError(RuntimeError):
    """As contagens das janelas não condizem com a da busca: o portal ignora ou mudou o filtro de data.

    Sem esta trava, a divisão desceria até cada dia do intervalo, baixando o teto inteiro em todos.
    """


def pedir_com_pausa(
    intervalo: IntervaloEntrePedidos, sleep_time: float, buscar: Callable[[int], _Pagina], pagina: int
) -> _Pagina:
    """A ``pagina`` de ``buscar``, a ``sleep_time`` ou mais do fim do pedido anterior (``PedirDaColeta``)."""
    with intervalo.pedido(sleep_time):
        return buscar(pagina)


def intervalo_com_primeira(primeira: object) -> IntervaloEntrePedidos:
    """O intervalo entre pedidos da coleta; a ``primeira`` já baixada por quem chamou conta como o último pedido."""
    intervalo = IntervaloEntrePedidos()
    if primeira is not None:
        intervalo.marcar_pedido()
    return intervalo


@dataclass
class _Aberta(Generic[_Pagina]):
    """A lista de uma janela em download: o que cada passada dela repete e as chaves que as passadas viram.

    ``repassa`` diz se ela tem passadas extras (:meth:`_Coleta._repassa`), e ``gravadas``, as páginas dela que a
    pasta já tinha ao abri-la: as que as passadas desta sessão gravam têm outros números.
    """

    janela: IntervaloDeDatas
    parte: str
    buscar: Callable[[int], _Pagina]
    total: int
    n_pags: int
    repassa: bool
    gravadas: dict[int, PaginaGravada]
    passadas: PassadasDoRepasse = field(default_factory=PassadasDoRepasse)

    def conferencia(self, busca: BuscaComTeto[_Pagina]) -> ConferenciaDePaginas:
        """A conferência de uma passada pelas páginas da lista."""
        return ConferenciaDePaginas(
            busca.tribunal, n_pags=self.n_pags, n_resultados=self.total, resultados_por_pagina=busca.por_pagina,
        )


@dataclass(frozen=True)
class _Visita(Generic[_Pagina]):
    """A lista que ``_Coleta._visitar_lista`` abre: o pedido, a parte da pasta, o rótulo do aviso e o contexto da falha.

    ``aberta`` é a página 1 já lida da lista com o total dela (a lista direta, que a janela já contou).
    """

    buscar: Callable[[int], _Pagina]
    parte: str
    rotulo: str
    aberta: tuple[_Pagina, int] | None = None
    contexto: ListaEmCurso | None = None


def baixar_dividindo_por_data(
    busca: BuscaComTeto[_Pagina],
    inicio: str | None,
    fim: str | None,
    *,
    primeira: _Pagina | None = None,
    retomada: Retomada | None = None,
) -> list[_Pagina]:
    """Baixa todas as páginas de uma busca, dividindo-a por data quando ela passa do teto do portal.

    Para o portal que só entrega os ``busca.teto`` primeiros resultados e
    informa o total inteiro em toda página (10.000 no TJBA e no TJRO), ou
    cuja contagem para em ``busca.teto_da_contagem``: no teto (ComunicaCNJ,
    TJPA e TJPE) ou acima dele (Falcão: entrega 200 e conta até 10000). A
    primeira página da busca, pedida com ``inicio`` e ``fim`` como vieram
    (``AAAA-MM-DD`` ou ``None``), diz o total; ``primeira`` é essa página,
    quando quem chama já a baixou. Se ele cabe no teto, as demais
    páginas saem como numa busca comum. Se não cabe, a janela de data é
    cortada e cada parte passa pelo mesmo teste, até caber; a divisão segue a
    contagem que o portal informa, não um tamanho fixo de janela. Com o total
    real, a janela é cortada de uma vez em ``busca.partes_do_corte(total)``
    partes de mesmo tamanho em dias, e a página 1 de cada parte serve para
    contá-la e, se ela cabe, para baixá-la. Com a contagem parada
    (``busca.contagem_parou``), o total real é desconhecido, e a janela é
    partida ao meio.

    * A primeira divisão emite ``UserWarning`` com o total e o número
      aproximado de requisições da coleta que começa, a
      ``busca.nota_da_divisao`` e a dica de ``retomada``, que todo método
      que divide aceita.
    * Ao dividir, o limite aberto vira ``busca.piso`` (início) ou a data de
      hoje (fim), sem novo pedido. O registro sem a data do filtro, ou fora desse intervalo,
      não entra em janela nenhuma: se as janelas somam menos que o total da
      busca original, um ``UserWarning`` ao fim diz os dois números.
    * As janelas saem da mais recente para a mais antiga. Cada uma traz os
      resultados na ordem do portal, mas a ordem entre janelas é a de data.
    * O dia que sozinho passa do teto não se divide por data: com
      ``busca.listas_da_janela``, que o recebe em ``JanelaDaColeta.dia``, é
      baixado pelas listas que o gancho devolve, e só a lista que ainda passa
      do teto é cortada; sem listas, saem os primeiros
      resultados do dia, até o teto (nenhum, sem ``busca.lista_acima_do_teto``).
      Quando ``por_pagina`` não divide o teto, vale a última página inteira
      dentro dele (``busca.alcance``). Um ``UserWarning`` só, ao fim da
      coleta (também da parcial, antes do erro), dá o número desses dias, a
      contagem de cada um (até 10 dias, e "e mais N") e quantos resultados
      ficaram de fora.
    * Cada página baixada é conferida
      (:class:`~juscraper.utils.pagination.ConferenciaDePaginas`): a que não é
      de resultados (``busca.itens`` devolve ``None``), a que vem sem item
      dentro do total da janela e a que repete outra da mesma janela levantam.
    * Com divisão, o item que já veio numa janela anterior, ou numa lista
      anterior da mesma janela (``busca.chave`` igual), é retirado da página
      em que reaparece. A repetição dentro de uma mesma lista é do portal e
      fica como veio, salvo com ``busca.repassadas``: aí a janela sai sem as
      repetidas, e as páginas são pedidas de novo até somarem o total dela. O portal segue indexando
      durante a coleta: a soma das janelas pode passar do total que a
      primeira página informou.
    * Com ``retomada``, o fim da busca sem data final é fixado na primeira
      sessão (:meth:`~juscraper.utils.pagination.Retomada.fixar_fim`), para a
      retomada em outro dia refazer as mesmas janelas; o total de cada janela
      visitada vai para a pasta, e a retomada parte as janelas por ele, sem
      requisitá-las de novo. Cada página conferida vai para a pasta como
      ``busca.parse`` dela, já sem os itens repetidos de janelas anteriores,
      e a página gravada não é pedida de novo. O aviso da primeira divisão
      sai só na sessão que a decide. O retorno é vazio, e a falha com página
      gravada, desta sessão ou de outra, levanta ``ColetaParcialError`` com
      todas elas. Com ``busca.listas_da_janela``, as listas da janela vão
      para a pasta com ela (o nome, a descrição e o que ficou fora), e cada
      lista, com o seu total e as suas páginas: a janela cujas listas estão
      todas completas não é pedida de novo, nem o índice dela, e a lista
      completa também não. O dia subdividido incompleto, com o mesmo total,
      volta ao gancho com as listas anotadas (``JanelaDaColeta.anotada``).

    Raises:
        ColetaParcialError: Quando uma requisição falha depois de alguma
            página baixada, com divisão ou não, como no laço comum. A coleta
            para ali; ``resultado`` traz ``busca.parse`` das baixadas, e a
            mensagem, o intervalo de datas que falta ou, sem divisão, as
            páginas para ``paginas=``.
        RespostaInesperadaDaDivisaoError: Como causa do ``ColetaParcialError``,
            quando as janelas somam mais que o dobro do total da busca (salvo
            quando a contagem da busca parou, ``busca.contagem_parou``), ou quando, com
            ``busca.data_do_item``, a primeira página de uma janela traz um
            resultado de fora dela.
        PaginaInesperadaError: Quando a primeira página de uma janela não traz
            a contagem, ou nos casos de ``ConferenciaDePaginas.conferir``;
            depois de outra página baixada, como causa do
            ``ColetaParcialError``.
        Exception: A falha de ``busca.buscar``, como veio, quando ainda não há
            página baixada.
    """
    fixado = _data(retomada.fixar_fim(fim or hoje().isoformat())) if retomada is not None else None
    coleta = _Coleta(busca, retomada, fixado, intervalo_com_primeira(primeira))
    pendentes: list[IntervaloDeDatas] = [(_data(inicio), _data(fim))]
    with coleta.avisando_dias_cortados():
        while pendentes:
            janela = pendentes.pop()
            try:
                pendentes.extend(coleta.visitar(janela, primeira))
                primeira = None
            except Exception as exc:
                if retomada is not None:
                    retomada.levantar_parcial(
                        exc, lambda: busca.parse([]), f"Parou na janela de {busca.rotulo} de {janela[0]} a {janela[1]}."
                    )
                elif coleta.dividiu:
                    coleta.levantar_parcial(janela, (pendentes[0] if pendentes else janela)[0], exc)
                raise
    _avisar_diferenca(coleta)
    return coleta.baixadas


def _avisar_diferenca(coleta: _Coleta) -> None:
    """Avisa quando as janelas somam menos que o total da busca: a diferença não foi baixada."""
    busca = coleta.busca
    if coleta.soma_das_janelas < coleta.total_da_busca:
        # As duas contagens são as do índice; as listas baixadas dele podem somar menos (``listas_da_janela``).
        listas = (
            f" Essas são as contagens do índice; as listas baixadas das janelas somaram {coleta.soma_das_listas} "
            f"{busca.nome_dos_itens}."
            if coleta.soma_das_listas != coleta.soma_das_janelas
            else ""
        )
        avisar(
            f"{busca.tribunal}: a busca informou {busca.descrever(coleta.total_da_busca)} resultados, e as janelas de "
            f"{busca.rotulo} somaram {coleta.soma_das_janelas}. A diferença não foi baixada: é registro sem essa "
            f"data, com data fora do intervalo dividido, ou que saiu do índice do portal durante a coleta.{listas}"
        )


@dataclass
class _Coleta(Generic[_Pagina]):
    """Visita as janelas da mais recente à mais antiga, guardando as páginas em memória ou na pasta."""

    busca: BuscaComTeto[_Pagina]
    retomada: Retomada | None
    fim: date | None
    intervalo: IntervaloEntrePedidos
    baixadas: list[_Pagina] = field(default_factory=list)
    chaves: ChavesDaDivisao = field(default_factory=ChavesDaDivisao)
    dias_cortados: list[DiaCortado] = field(default_factory=list)
    fora_das_listas: list[FaltaNoDia] = field(default_factory=list)
    total_da_busca: int = 0
    soma_das_janelas: int = 0
    soma_das_listas: int = 0

    @property
    def dividiu(self) -> bool:
        """Se a busca já passou do alcance do portal e foi dividida."""
        return self.total_da_busca > 0

    def levantar_parcial(self, janela: IntervaloDeDatas, mais_antiga: date | None, exc: Exception) -> None:
        """O ``ColetaParcialError`` da falha ``exc`` na ``janela`` da coleta dividida (``levantar_coleta_parcial``).

        A mensagem diz o intervalo que falta, de ``mais_antiga`` ao fim da ``janela``.
        """
        busca = self.busca

        def mensagem() -> str:
            return (
                f"{busca.tribunal}: a coleta dividida por {busca.rotulo} parou na janela de {janela[0]} a "
                f"{janela[1]}: {descrever_erro(exc)}. O atributo .resultado do erro traz o que foi baixado, "
                f"inclusive as páginas já lidas dessa janela. Falta o intervalo de {mais_antiga} a {janela[1]}: "
                f"repita a busca com {busca.rotulo}_inicio e {busca.rotulo}_fim nessas datas e junte os "
                "resultados, retirando as linhas repetidas."
            )

        falhas = [(str(janela[0]), str(janela[1]), exc)]
        levantar_coleta_parcial(busca.parse, self.baixadas, exc, mensagem, falhas=falhas)

    def _pedir(self, buscar: Callable[[int], _Pagina], pagina: int) -> _Pagina:
        return pedir_com_pausa(self.intervalo, self.busca.sleep_time, buscar, pagina)

    def visitar(self, janela: IntervaloDeDatas, primeira: _Pagina | None) -> list[IntervaloDeDatas]:
        """Reaproveita uma janela completa ou partida. Só a nova ou incompleta precisa de contagem."""
        busca = self.busca
        chave = _chave(janela)
        anterior = None if self.retomada is None else self.retomada.total(chave)
        if self.retomada is not None and anterior is not None:
            filhas = self._janelas_filhas(janela, anterior)
            if filhas or self._pular(anterior) or self._restaurar_listas(self.retomada, janela, anterior):
                self._registrar_janela(janela, anterior, filhas, nova=False)
                return filhas

        buscar = functools.partial(busca.buscar, _iso(janela[0]), _iso(janela[1]))
        if primeira is None:
            primeira = self._pedir(buscar, 1)
        total = busca.exigir_total(busca.contar_resultados(primeira), f"da janela de {janela[0]} a {janela[1]}")
        if self.dividiu:
            _conferir_datas(busca, janela, primeira)
        filhas = self._janelas_filhas(janela, total)
        self._registrar_janela(janela, total, filhas, nova=True)
        if not filhas and not self._pular(total):
            self._somar(total)
            self._baixar_janela(janela, buscar, primeira, total, mesmo_total=anterior == total)
            self.chaves.fechar_janela()
        return filhas

    def _pular(self, total: int) -> bool:
        """Pula janelas vazias da divisão e dias acima do teto quando o portal só dá a contagem."""
        return self._sem_lista(total) or (not total and self.dividiu)

    def _sem_lista(self, total: int) -> bool:
        """Se o dia de ``total`` resultados passa do alcance e o portal não lista nada dele."""
        return self.busca.passa_do_alcance(total) and not self.busca.lista_acima_do_teto

    def _registrar_janela(
        self, janela: IntervaloDeDatas, total: int, filhas: list[IntervaloDeDatas], *, nova: bool
    ) -> None:
        """A janela que a divisão parte anuncia a divisão; o dia acima do alcance que não é listado vai para o aviso.

        O dia baixado vai para o aviso pela lista que passa do alcance (:meth:`_cortar_lista`).
        """
        busca = self.busca
        if filhas and not self.dividiu:
            self.total_da_busca = total
            if nova:
                anunciar_divisao(busca, total, _dias_entre(filhas))
        elif not filhas and self._sem_lista(total):
            self.dias_cortados.append((self._dia(janela), total, ""))
        if nova:
            onde = f"da janela de {busca.rotulo} de {janela[0]} a {janela[1]}"
            self._atualizar_total(_chave(janela), onde, total, limpar_subpartes=True)

    def _janelas_filhas(self, janela: IntervaloDeDatas, total: int) -> list[IntervaloDeDatas]:
        """As janelas que substituem ``janela`` se ela passa do alcance, a mais antiga primeiro; vazio se é baixada.

        Com ``busca.por_dia``, a que cabe no alcance também pode ser partida, em dias, salvo se a pasta da
        retomada já tem páginas dela inteira (de uma versão anterior): os dias repetiriam as decisões.

        O limite aberto é fechado em ``self.fim`` (o fixado na retomada) ou
        hoje, e em ``busca.piso``. Com o total real, a janela é cortada de uma
        vez em ``busca.partes_do_corte(total)`` partes; com a contagem parada,
        em duas (:func:`partir_em`). As filhas não têm dia
        em comum. O dia único acima do alcance
        não tem filhas: é baixado até o alcance (nada, sem
        ``busca.lista_acima_do_teto``) e vai para o aviso do fim da coleta
        (:meth:`avisando_dias_cortados`).
        """
        busca = self.busca
        if busca.divide_em_dias(total, *janela) and janela[0] and janela[1] and not self._ja_em_paginas(janela):
            return list(partir_em(janela[0], janela[1], (janela[1] - janela[0]).days + 1))
        if not busca.passa_do_alcance(total):
            return []
        janela = (janela[0], janela[1] or self.fim)
        inicio, fim = fechar_janela(janela, busca.piso)
        if inicio < fim:
            proporcional = not busca.contagem_parou(total)
            return list(partir_em(inicio, fim, busca.partes_do_corte(total) if proporcional else 2))
        return [(inicio, fim)] if None in janela else []

    def _ja_em_paginas(self, janela: IntervaloDeDatas) -> bool:
        return self.retomada is not None and bool(self.retomada.gravadas(_chave(janela)))

    @contextlib.contextmanager
    def avisando_dias_cortados(self) -> Generator[None, None, None]:
        """Ao sair, um ``UserWarning`` só com os dias que passam do alcance (``aviso_dos_dias_cortados``).

        O aviso sai também quando a coleta para, por erro ou interrupção, antes
        de o erro subir; com os avisos virando erro (``-W error``), ele não
        toma o lugar do erro, que traz o resultado parcial.
        """
        try:
            yield
        except BaseException:
            with contextlib.suppress(Warning):
                self._avisar_dias_cortados()
            raise
        self._avisar_dias_cortados()

    def _avisar_dias_cortados(self) -> None:
        if self.dias_cortados:
            avisar(aviso_dos_dias_cortados(self.busca, sorted(self.dias_cortados)))
        if self.fora_das_listas:
            fora = sorted(self.fora_das_listas, key=lambda falta: (falta[0], falta[2]))  # n pode ser None
            avisar(aviso_dos_fora_das_listas(self.busca, fora))

    def _somar(self, total: int) -> None:
        """Soma o total da janela baixada; levanta se as janelas passam do dobro da busca dividida."""
        busca = self.busca
        self.soma_das_janelas += total
        if (
            self.dividiu
            and not busca.contagem_parou(self.total_da_busca)
            and self.soma_das_janelas > 2 * self.total_da_busca
        ):
            raise RespostaInesperadaDaDivisaoError(
                f"{busca.tribunal}: as janelas de {busca.rotulo} já somam {self.soma_das_janelas} resultados, "
                f"mais que o dobro dos {self.total_da_busca} da busca. O portal não está aplicando o filtro "
                "de data como esperado, e a coleta foi interrompida."
            )

    def _atualizar_total(self, chave: str, onde: str, total: int, *, limpar_subpartes: bool = False) -> None:
        if self.retomada is None:
            return
        anterior, n_paginas = self.retomada.atualizar_total(total, janela=chave, limpar_subpartes=limpar_subpartes)
        if n_paginas:
            avisar(
                f"{self.busca.tribunal}: o total {onde} mudou de {anterior} para {total} desde a sessão anterior. "
                f"As {n_paginas} página(s) dela gravadas em {self.retomada.pasta} saem do resultado, e ela é baixada "
                "de novo; as janelas completas foram mantidas. Para a busca de agora inteira, use outra pasta."
            )

    def _completa(self, parte: str) -> tuple[int, set[Hashable]] | None:
        """Total e chaves da lista se todas as páginas ao alcance já estão na pasta."""
        if self.retomada is None or (total := self.retomada.total(parte)) is None:
            return None
        gravadas = self.retomada.gravadas(parte)
        n_pags = self.busca.paginas_ao_alcance(total)
        if any(pagina not in gravadas for pagina in range(1, n_pags + 1)):
            return None
        if self._repassa(total) and repasse_pendente(gravadas, n_pags, total, self.busca.repassadas):
            return None
        return total, {chave for gravada in gravadas.values() for chave in gravada.chaves}

    def _restaurar_listas(self, retomada: Retomada, janela: IntervaloDeDatas, total: int) -> bool:
        """Só incorpora os totais e as chaves se a janela inteira puder ser pulada.

        A janela sem listas registradas é a própria lista (``[None]``).
        """
        chave = _chave(janela)
        nomes = retomada.filhas(chave)
        if nomes is None:
            nomes = [None]
        completas = []
        for nome in nomes:
            completa = self._completa(chave if nome is None else f"{chave}/{nome}")
            if completa is None:
                return False
            completas.append(completa)
        self._somar(total)
        # A janela que é a própria lista não lê a anotação: a de uma sessão em que ela tinha listas ficou na pasta.
        anotacao = Anotacao() if nomes == [None] else Anotacao.ler(retomada, chave)
        self._fora(janela, anotacao.fora)
        for nome, completa in zip(nomes, completas, strict=True):
            self._incorporar(janela, completa, "" if nome is None else anotacao.rotulos.get(nome, repr(nome)))
            self.chaves.fechar_janela()
        return True

    def _incorporar(self, janela: IntervaloDeDatas, completa: tuple[int, set[Hashable]], rotulo: str) -> None:
        """Soma a lista já completa na pasta, com o total e as chaves, como se baixada agora."""
        total, chaves = completa
        self.soma_das_listas += total
        self.chaves.atuais.update(chaves)
        self._cortar_lista(janela, total, rotulo)

    def _fora(self, janela: IntervaloDeDatas, fora: list[ForaDasListas]) -> None:
        """O que nenhuma lista do dia subdividido alcança, para o aviso do fim."""
        self.fora_das_listas.extend((self._dia(janela), item.n, item.nome) for item in fora)

    def _dia(self, janela: IntervaloDeDatas) -> date:
        """O dia da janela de um dia só (a que sozinha passa do alcance)."""
        return fechar_janela(janela, self.busca.piso)[0]

    def _cortar_lista(self, janela: IntervaloDeDatas, total: int, rotulo: str) -> None:
        """A lista que passa do alcance vai, com o ``rotulo`` (vazio na janela que é a lista), para o aviso do fim."""
        if self.busca.passa_do_alcance(total):
            self.dias_cortados.append((self._dia(janela), total, rotulo))

    def _baixar_janela(
        self, janela: IntervaloDeDatas, buscar: Callable[[int], _Pagina], primeira: _Pagina, total: int, *,
        mesmo_total: bool,
    ) -> None:
        """A janela já é a lista, ou ``listas_da_janela`` a troca por listas (índice ou dia subdividido).

        Com ``mesmo_total``, a anotação da sessão anterior volta ao gancho no dia subdividido.
        """
        chave = _chave(janela)
        gancho = self.busca.listas_da_janela
        listas = None
        if gancho is not None:
            dia = self._dia(janela) if self.busca.passa_do_alcance(total) else None
            anotada = Anotacao.ler(self.retomada, chave).subdivisao if dia and mesmo_total else None
            listas = gancho(primeira, JanelaDaColeta(dia, self._pedir, anotada))
        if listas is None:
            if gancho is not None and self.retomada is not None:
                self.retomada.registrar_filhas([None], janela=chave)
            self._visitar_lista(janela, _Visita(buscar, chave, "", (primeira, total)))
            return
        self._fora(janela, listas.fora)
        indice = list(listas_do_indice(self.busca, listas.listas, self.retomada, chave))
        if self.retomada is not None:
            Anotacao.gravar(self.retomada, chave, indice, listas)
        for lista in indice:
            self._lista_do_indice(janela, lista, varias=len(indice) > 1)
            self.chaves.fechar_janela()

    def _lista_do_indice(self, janela: IntervaloDeDatas, lista: Lista[_Pagina], *, varias: bool) -> None:
        """Baixa a lista da janela que falta na pasta, ou incorpora a já completa."""
        parte = f"{_chave(janela)}/{lista.chave}"
        if (completa := self._completa(parte)) is not None:
            self._incorporar(janela, completa, lista.contexto.nome)
            return
        contexto = lista.contexto if varias else None
        self._visitar_lista(janela, _Visita(lista.buscar, parte, lista.contexto.nome, contexto=contexto))

    def _visitar_lista(self, janela: IntervaloDeDatas, visita: _Visita[_Pagina]) -> None:
        """Abre e conta só a lista do índice. A lista direta já foi contada na janela.

        A lista que passa do alcance vai, com o ``rotulo`` da ``visita``, para o aviso do fim antes de baixada.
        """
        antes = len(self.baixadas)
        total = 0
        try:
            if visita.aberta is None:
                primeira = self._pedir(visita.buscar, 1)
                if self.dividiu:
                    _conferir_datas(self.busca, janela, primeira)
                nome = "de uma lista" if self.retomada is None else f"da lista {visita.parte.rsplit('/', 1)[-1]}"
                onde = f"{nome} da janela de {janela[0]} a {janela[1]}"
                total = self.busca.exigir_total(self.busca.contar_resultados(primeira), onde)
                self._atualizar_total(visita.parte, onde, total)
            else:
                primeira, total = visita.aberta
            self._cortar_lista(janela, total, visita.rotulo)
            self._baixar_lista(janela, visita.parte, visita.buscar, primeira, total)
        except Exception as exc:
            if not self.dividiu and self.retomada is None:
                self._levantar_sem_divisao(exc, visita.contexto, len(self.baixadas) - antes, total)
            raise

    def _levantar_sem_divisao(
        self, exc: Exception, contexto: ListaEmCurso | None, n_da_lista: int, total: int
    ) -> None:
        """No dia único acima do alcance, informa as páginas que faltam, como no laço comum."""
        busca = self.busca
        if not n_da_lista and isinstance(exc, busca.recusas):
            return
        faltando = list(range(n_da_lista + 1, busca.paginas_ao_alcance(total) + 1)) or [n_da_lista + 1]
        if contexto is None:
            texto = functools.partial(mensagem_de_coleta_parcial, busca.tribunal, faltando, len(self.baixadas), exc)
        else:
            texto = functools.partial(
                contexto.mensagem, faltando[0], faltando if n_da_lista else None, len(self.baixadas), exc
            )
        levantar_coleta_parcial(busca.parse, self.baixadas, exc, texto)

    def _baixar_lista(
        self, janela: IntervaloDeDatas, parte: str, buscar: Callable[[int], _Pagina], primeira: _Pagina, total: int
    ) -> None:
        """Confere as páginas antes de remover repetições, inclusive contra as já gravadas."""
        busca = self.busca
        self.soma_das_listas += total
        gravadas = {} if self.retomada is None else self.retomada.gravadas(parte)
        n_pags = busca.paginas_ao_alcance(total)
        lista = _Aberta(janela, parte, buscar, total, n_pags, self._repassa(total), gravadas)
        conferencia = lista.conferencia(busca)
        lista.passadas.semear(gravadas, lista.n_pags)
        for pagina, gravada in gravadas.items():
            if pagina <= lista.n_pags:
                conferencia.registrar(pagina, gravada.chaves)
            self.chaves.atuais.update(gravada.chaves)
        # Em memória a página vazia faz parte do resultado. Na pasta basta registrar o total zero.
        ultima = max(1, lista.n_pags) if self.retomada is None else lista.n_pags
        faltam = [pagina for pagina in range(1, ultima + 1) if pagina not in gravadas]
        self._baixar_passada(lista, 0, faltam, conferencia, primeira)
        if lista.repassa and lista.n_pags:
            feitas = repassar(lista.passadas, total, busca.repassadas, functools.partial(self._passar, lista))
            onde = f"{busca.tribunal}: a janela de {janela[0]} a {janela[1]}"
            avisar_o_que_faltou(onde, total, lista.passadas, feitas, busca.aviso_do_repasse)

    def _repassa(self, total: int) -> bool:
        """Se a janela de ``total`` resultados é repassada (``busca.repassadas``, sem listas, dentro do alcance)."""
        busca = self.busca
        return bool(busca.repassadas) and busca.listas_da_janela is None and not busca.passa_do_alcance(total)

    def _passar(self, lista: _Aberta[_Pagina], passada: int) -> None:
        """Uma passada extra da lista (:func:`~juscraper.utils.pagination.repasse.repassar`), sem as já gravadas."""
        faltam = [p for p in range(1, lista.n_pags + 1) if passada * lista.n_pags + p not in lista.gravadas]
        self._baixar_passada(lista, passada, faltam, lista.conferencia(self.busca), None)

    def _baixar_passada(
        self, lista: _Aberta[_Pagina], passada: int, faltam: list[int], conferencia: ConferenciaDePaginas,
        primeira: _Pagina | None,
    ) -> None:
        """Baixa e guarda as páginas ``faltam`` da ``passada``; a página 1 da primeira passada é a ``primeira``.

        As passadas extras pedem a página 1 de novo (``primeira=None``).
        """
        inicio, fim = lista.janela
        datas = "" if inicio is None or fim is None else f" ({inicio} a {fim})"
        descricao = f"Baixando páginas {self.busca.tribunal}{datas}" + (f" (passada {passada + 1})" if passada else "")
        for pagina in tqdm(faltam, desc=descricao, disable=len(faltam) <= 1):
            conteudo = primeira if pagina == 1 and primeira is not None else self._pedir(lista.buscar, pagina)
            tarefa = TarefaDePagina(pagina, passada, conferencia, passada * lista.n_pags + pagina)
            self._guardar_pagina(lista, conteudo, tarefa)

    def _guardar_pagina(self, lista: _Aberta[_Pagina], conteudo: _Pagina, tarefa: TarefaDePagina) -> None:
        busca = self.busca
        lidos = busca.itens_da_pagina(conteudo)
        if self.retomada is not None:
            lidos = chaves_canonicas(lidos)
        tarefa.conferencia.conferir_itens(tarefa.pagina, lidos)
        if lidos is not None:
            manter = lista.passadas.registrar(tarefa.passada, lidos[1])
            if (itens := busca.itens(conteudo)) is not None:
                self.chaves.filtrar(itens, lidos[1], manter if lista.repassa else None)
        if self.retomada is None:
            self.baixadas.append(conteudo)
        else:
            self.retomada.gravar(
                tarefa.numero, busca.parse([conteudo]), lidos, extras=ExtrasDaUnidade(janela=lista.parte)
            )


def _conferir_datas(busca: BuscaComTeto[_Pagina], janela: IntervaloDeDatas, primeira: _Pagina) -> None:
    """Levanta se um item da primeira página de uma janela fechada tem data fora dela (``busca.data_do_item``)."""
    inicio, fim = janela
    if busca.data_do_item is None or inicio is None or fim is None:
        return
    for item in busca.itens(primeira) or ():
        if (data := busca.data_do_item(item)) is not None and not inicio <= data <= fim:
            raise RespostaInesperadaDaDivisaoError(
                f"{busca.tribunal}: a janela de {inicio} a {fim} trouxe um resultado de {data}. O portal não está "
                f"aplicando o filtro de {busca.rotulo} como esperado, e a coleta foi interrompida."
            )


def hoje() -> date:
    """A data de hoje no fuso da máquina, fim da janela quando a busca não tem data final.

    Fonte única da data de hoje da divisão: os testes a trocam num lugar só.
    """
    return datetime.now().astimezone().date()


def fechar_janela(janela: IntervaloDeDatas, piso: date) -> tuple[date, date]:
    """A janela com o limite aberto fechado em ``piso`` (início) e hoje (fim), como a divisão a parte.

    A divisão só parte a janela fechada cujo início vem antes do fim; a de
    um dia é baixada como está.
    """
    fim = janela[1] or hoje()
    # Só o fim pedido, antes do piso: a janela começa nele, em vez de inverter.
    return janela[0] or min(piso, fim), fim


def _dias_entre(janelas: list[IntervaloDeDatas]) -> int:
    """Os dias que as ``janelas`` fechadas cobrem, da primeira (a mais antiga) à última."""
    inicio, fim = janelas[0][0], janelas[-1][1]
    return 0 if inicio is None or fim is None else (fim - inicio).days + 1


def _data(valor: str | None) -> date | None:
    return date.fromisoformat(valor) if valor else None


def _iso(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None


def _chave(janela: IntervaloDeDatas) -> str:
    """A janela como chave do índice e nome de pasta na retomada."""
    return chave_da_janela(_iso(janela[0]), _iso(janela[1]))
