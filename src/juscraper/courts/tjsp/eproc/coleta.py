"""Coleta da busca de jurisprudência do eproc do TJSP em pedaços de até 100 decisões.

O portal entrega 100 decisões por resposta e não tem ordem estável além da
primeira página (:mod:`.busca`), então a coleta integral parte a busca até
cada pedaço caber numa resposta, e essa resposta é o pedaço inteiro. A busca
de vários dias se parte por data. A resposta que não cabe já traz inteiros os
dias mais novos, porque a ordem é da decisão mais recente para a mais antiga:
eles ficam, e só o resto é pedido (:func:`dias_inteiros`). A resposta tomada
por um dia só não traz nenhum inteiro, e a janela se corta em até oito partes
proporcionais ao total (:func:`~juscraper.common.datas.partir_em`), até o dia.
O dia acima de 100 se parte pelas facetas da própria resposta, na ordem de
:data:`~.parse.CAMPOS_DA_DIVISAO` (órgão julgador, classe, assunto, relator):
os valores de até 100 se juntam em lotes de até 100 (o filtro com vários
valores devolve a soma deles), e o valor acima de 100 vira um pedaço só dele,
partido pelo campo seguinte. O campo cujas contagens não somam o total do
pedaço (decisão sem o campo, ou contada em dois valores) é pulado; a escolha
e a conferência do pedaço contra a faceta são as de :mod:`juscraper.utils.facetas`,
comuns com a subdivisão do dia do TJPA. O filtro que quem usa pediu
(``BuscaNoEproc.filtro``) vai em todos os pedidos, e o campo dele também parte
o pedaço quando tem mais de um valor. Por isso a
coleta é própria, e não a divisão por data comum
(:mod:`juscraper.utils.divisao`), que só parte até o dia.

Cada pedaço é conferido: a resposta tem de trazer todas as decisões dele, sem
ID repetido, e o pedaço de faceta tem de trazer o total que a faceta do pai
contou. Com ``retomada``, cada pedaço é uma parte da pasta, como as janelas do
STF (:mod:`juscraper.courts.stf._coleta`): a pasta guarda o total contado, os
pedaços filhos (com os filtros, para refazer a mesma árvore sem contar de novo)
e a tabela da folha, e o pedaço concluído não é pedido de novo.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from ....common.avisos import avisar, listar_com_resto
from ....common.datas import ler_data_br, partir_em
from ....core.download import gravar_arquivo
from ....core.exceptions import PastaRecusadaError
from ....core.failures import descrever_erro
from ....core.tabelas import tabela
from ....utils.divisao import partes_do_corte
from ....utils.facetas import Faceta, PortalDaBusca, conferir_pedaco, escolher_faceta
from ....utils.pagination import baixar_paginas_pedidas, contagem_pelos_resultados, levantar_coleta_parcial
from ....utils.pagination.chaves import chave_da_janela
from ....utils.pagination.laco import OpcoesDoLaco
from .busca import RESULTADOS_POR_PAGINA, URL, BuscaNoEproc, Periodo, corpo_da_busca
from .filtros import conferir_filtro, rotulo_dos_filtros
from .parse import CAMPOS_DA_DIVISAO, COLUNAS, TRIBUNAL, PaginaDoEproc, PaginaDoEprocInesperadaError, ler_pagina

if TYPE_CHECKING:
    import pandas as pd

    from ....utils.pagination import Contagem, Paginas, Retomada

Pedir = Callable[[list[tuple[str, str]]], bytes]
"""Faz o ``POST`` do corpo e devolve a resposta em bytes, já espaçada da anterior."""


def dia_da_pasta(texto: object) -> date:
    """Um dia que a coleta gravou na pasta da retomada (``AAAA-MM-DD``): o limite de um pedaço ou o fim fixado.

    Raises:
        PastaRecusadaError: Quando o texto gravado não é um dia.
    """
    try:
        return date.fromisoformat(str(texto))
    except ValueError as exc:
        raise PastaRecusadaError(
            f"{TRIBUNAL} eproc: a pasta de retomada guarda um dia ilegível ({texto!r}). Use outra pasta."
        ) from exc


def agrupar(contagens: dict[str, int], capacidade: int = RESULTADOS_POR_PAGINA) -> list[tuple[tuple[str, ...], int]]:
    """Os valores de uma faceta em lotes que cabem numa resposta, com o total de cada lote.

    O valor acima de ``capacidade`` fica sozinho, e os demais entram no primeiro
    lote em que cabem, do maior para o menor (*first-fit decreasing*). A ordem é
    a das contagens, com o nome desempatando, e a mesma faceta dá os mesmos lotes.

    Args:
        contagens: Valor da faceta -> número de decisões.
        capacidade: O maior lote.

    Returns:
        ``(valores, total)`` de cada lote, os grandes primeiro.
    """
    ordenados = sorted(((valor, n) for valor, n in contagens.items() if n > 0), key=lambda item: (-item[1], item[0]))
    lotes: list[list[str]] = []
    somas: list[int] = []
    grandes: list[tuple[tuple[str, ...], int]] = []
    for valor, n in ordenados:
        if n > capacidade:
            grandes.append(((valor,), n))
            continue
        lote = next((i for i, soma in enumerate(somas) if soma + n <= capacidade), None)
        if lote is None:
            lotes.append([valor])
            somas.append(n)
        else:
            lotes[lote].append(valor)
            somas[lote] += n
    return grandes + [(tuple(valores), soma) for valores, soma in zip(lotes, somas, strict=True)]


@dataclass(frozen=True)
class Pedaco:
    """Um pedaço da busca: um intervalo de julgamento, com ou sem filtros de faceta.

    Attributes:
        inicio: Primeiro dia, inclusive.
        fim: Último dia, inclusive.
        filtros: ``(campo, valores)`` de cada faceta filtrada, na ordem da divisão.
        esperado: O total que a faceta do pai contou; ``None`` no pedaço de datas.
    """

    inicio: date
    fim: date
    filtros: tuple[tuple[str, tuple[str, ...]], ...] = ()
    esperado: int | None = None

    def descrever(self) -> str:
        """O pedaço em JSON, para a lista de filhos gravada na pasta."""
        return json.dumps(
            {
                "inicio": self.inicio.isoformat(),
                "fim": self.fim.isoformat(),
                "filtros": [[campo, list(valores)] for campo, valores in self.filtros],
                "esperado": self.esperado,
            },
            ensure_ascii=False,
        )

    @classmethod
    def ler(cls, descricao: str | None) -> Pedaco:
        """O pedaço gravado por :meth:`descrever`."""
        try:
            dados = json.loads(descricao or "")
            inicio, fim, esperado = dados["inicio"], dados["fim"], dados["esperado"]
            filtros = tuple((str(campo), tuple(str(valor) for valor in valores)) for campo, valores in dados["filtros"])
        except (TypeError, ValueError, KeyError) as exc:
            raise PastaRecusadaError(
                f"{TRIBUNAL} eproc: a pasta de retomada guarda um pedaço ilegível ({descricao!r}). Use outra pasta."
            ) from exc
        return cls(dia_da_pasta(inicio), dia_da_pasta(fim), filtros, esperado)

    @property
    def periodo(self) -> Periodo:
        """Os dois dias do pedaço, como o corpo da busca os recebe."""
        return Periodo(self.inicio, self.fim)

    @property
    def chave(self) -> str:
        """A parte da pasta: as datas e, com filtros, o resumo deles."""
        datas = chave_da_janela(self.inicio.isoformat(), self.fim.isoformat())
        if not self.filtros:
            return datas
        resumo = hashlib.sha256(json.dumps(self.filtros, ensure_ascii=False).encode()).hexdigest()[:16]
        return f"{datas}_{resumo}"

    @property
    def rotulo(self) -> str:
        """Como as mensagens o chamam."""
        datas = f"de {self.inicio:%d/%m/%Y}"
        if self.fim != self.inicio:
            datas += f" a {self.fim:%d/%m/%Y}"
        return ", ".join(filter(None, [f"o pedaço {datas}", rotulo_dos_filtros(self.filtros)]))


class DiasInteiros(NamedTuple):
    """Os dias que a resposta acima de 100 decisões já trouxe inteiros, e o dia em que o resto acaba."""

    pedaco: Pedaco
    pagina: PaginaDoEproc
    fim_do_resto: date


def dias_inteiros(pedaco: Pedaco, pagina: PaginaDoEproc) -> DiasInteiros | None:
    """Os dias do pedaço que ``pagina``, a resposta com as 100 decisões mais recentes dele, trouxe inteiros.

    O dia mais antigo da resposta pode continuar além da centésima decisão, e
    os mais novos que ele não. ``None`` quando não sobra dia inteiro ou quando
    a resposta não vem como se espera (100 decisões distintas, com data dentro
    do pedaço, da mais nova para a mais antiga): aí nada dela é aproveitado.
    """
    dias = [ler_data_br(linha.get("data_julgamento")) for linha in pagina.linhas]
    lidos = [dia for dia in dias if dia is not None]
    if len(lidos) != len(dias) or len(set(pagina.ids)) != RESULTADOS_POR_PAGINA or lidos != sorted(lidos, reverse=True):
        return None
    novo, antigo = lidos[0], lidos[-1]
    if novo > pedaco.fim or not pedaco.inicio <= antigo < novo:
        return None
    linhas = [linha for linha, dia in zip(pagina.linhas, lidos, strict=True) if dia > antigo]
    return DiasInteiros(Pedaco(antigo + timedelta(days=1), pedaco.fim), PaginaDoEproc(len(linhas), linhas), antigo)


_RESTO_POR_PARTE = 1000
"""Quantas decisões do resto vão numa parte só: cada resposta dela aproveita os dias inteiros e pede o que sobra.

O resto maior se corta em até oito partes: a sequência de pedaços, um dentro do outro, não cresce com a busca."""


def partir_resto(inicio: date, fim: date, total: int) -> list[Pedaco]:
    """O que sobra depois dos dias inteiros, em uma parte ou, acima de :data:`_RESTO_POR_PARTE`, em até oito."""
    partes = min(8, math.ceil(total / _RESTO_POR_PARTE))
    if partes < 2 or inicio == fim:
        return [Pedaco(inicio, fim)]
    return [Pedaco(*datas) for datas in partir_em(inicio, fim, partes)]


def _total_gravado(pedaco: Pedaco, parte: Retomada) -> int:
    """O total do pedaço gravado na pasta, que o grava antes de parti-lo ou concluí-lo."""
    total = parte.total()
    if total is None:
        raise PastaRecusadaError(
            f"{TRIBUNAL} eproc: a pasta de retomada {parte.pasta} está corrompida: {pedaco.rotulo} foi partido "
            "ou concluído sem contagem. Use outra pasta."
        )
    return total


@dataclass
class ColetaNoEproc:
    """A coleta integral de uma busca, partida em pedaços de até 100 decisões.

    Attributes:
        pedir: O ``POST`` da busca (:data:`Pedir`).
        busca: Os critérios comuns a todos os pedidos.
        inicio: Primeiro dia do julgamento da busca.
        fim: Último dia do julgamento da busca.
        pasta_bruta: Sem ``retomada``, a pasta em que cada resposta de folha é
            gravada como veio (o ``*_download``); ``None`` guarda as linhas. A
            resposta de que só os dias inteiros se aproveitam traz também parte
            do dia seguinte, que a leitura da pasta não repete.
    """

    pedir: Pedir
    busca: BuscaNoEproc
    inicio: date
    fim: date
    pasta_bruta: Path | None = None
    linhas: list[dict[str, str | None]] = field(default_factory=list, init=False)
    _cortados: list[str] = field(default_factory=list, init=False)
    _divergentes: list[str] = field(default_factory=list, init=False)
    _n_folhas: int = field(default=0, init=False)

    def coletar(self, retomada: Retomada | None, ler: Callable[[list[dict]], pd.DataFrame]) -> list[dict]:
        """Coleta a busca inteira; sem ``retomada``, devolve as linhas (vazio com :attr:`pasta_bruta`).

        Sem ``retomada``, a falha depois de alguma folha levanta
        ``ColetaParcialError`` com ``ler(linhas)`` das folhas já baixadas.
        """
        try:
            self._coletar(Pedaco(self.inicio, self.fim), retomada, contado_agora=False)
        except Exception as exc:
            if retomada is None and self.pasta_bruta is None:
                mensagem = (
                    f"{TRIBUNAL} eproc: a coleta parou ({descrever_erro(exc)}). As decisões dos {self._n_folhas} "
                    "pedaços já baixados vão no atributo .resultado; com retomada=, a repetição baixa só o que falta."
                )
                levantar_coleta_parcial(ler, self.linhas, exc, lambda: mensagem)
            raise
        finally:
            self._avisar()  # o corte e a divergência das folhas baixadas valem também na coleta parcial
        return self.linhas

    # ------------------------------------------------------------------ árvore

    def _coletar(self, pedaco: Pedaco, parte: Retomada | None, *, contado_agora: bool) -> int:
        """Coleta o pedaço, ou o lê da ``parte`` da pasta se concluído; devolve o total dele.

        ``contado_agora`` diz se o :attr:`Pedaco.esperado` foi contado nesta
        sessão: aí o total diferente levanta; o da sessão anterior só avisa.
        """
        if parte is not None and parte.concluida:
            return _total_gravado(pedaco, parte)
        if parte is not None and (filhas := parte.filhas()) is not None:
            soma = self._coletar_filhos(parte, [Pedaco.ler(filha) for filha in filhas], contado_agora=False)
            return self._concluir_dividido(pedaco, parte, _total_gravado(pedaco, parte), soma)
        bruto = self.pedir(corpo_da_busca(self.busca, pedaco.periodo, dict(pedaco.filtros)))
        pagina = ler_pagina(bruto, url=URL)
        self._conferir_esperado(pedaco, pagina.total, contado_agora=contado_agora)
        if parte is not None:
            _, n_descartadas = parte.atualizar_total(pagina.total)
            if n_descartadas:
                avisar(
                    f"{TRIBUNAL} eproc: o total d{pedaco.rotulo[1:]} mudou desde a sessão anterior; ele é baixado "
                    "de novo."
                )
        if pagina.total <= RESULTADOS_POR_PAGINA:
            return self._folha(pedaco, parte, pagina, bruto)
        filhos, ja_veio = self._partir(pedaco, parte, pagina, bruto)
        if not filhos:
            self._cortados.append(f"{pedaco.rotulo} ({pagina.total} decisões)")
            return self._folha(pedaco, parte, pagina, bruto)
        total = pagina.total
        del bruto, pagina  # a resposta (até 3 MB) não fica viva durante a coleta dos filhos
        soma = ja_veio + self._coletar_filhos(parte, filhos, contado_agora=True)
        return self._concluir_dividido(pedaco, parte, total, soma)

    def _partir(
        self, pedaco: Pedaco, parte: Retomada | None, pagina: PaginaDoEproc, bruto: bytes
    ) -> tuple[list[Pedaco], int]:
        """Os pedaços que faltam pedir do que passa de 100, e quantas decisões a resposta dele já trouxe.

        Os dias inteiros da resposta são guardados aqui, como a folha que
        seriam, antes do pedido do resto: a falha dele não os perde. Sem
        pedaço nenhum, a busca não se divide mais.
        """
        inteiros = dias_inteiros(pedaco, pagina)
        if inteiros is None:
            filhos = self._dividir(pedaco, pagina)
            if parte is not None and filhos:
                parte.registrar_filhas([filho.descrever() for filho in filhos])
            return filhos, 0
        filhos = partir_resto(pedaco.inicio, inteiros.fim_do_resto, pagina.total - inteiros.pagina.total)
        parte_deles = None
        if parte is not None:
            parte.registrar_filhas([filho.descrever() for filho in (inteiros.pedaco, *filhos)])
            parte_deles = parte.parte(inteiros.pedaco.chave)
            parte_deles.atualizar_total(inteiros.pagina.total)
        return filhos, self._folha(inteiros.pedaco, parte_deles, inteiros.pagina, bruto)

    def _conferir_esperado(self, pedaco: Pedaco, total: int, *, contado_agora: bool) -> None:
        if pedaco == Pedaco(self.inicio, self.fim):
            conferir_filtro(self.busca.filtro, total)
        if pedaco.esperado is None:
            return
        if contado_agora:
            conferir_pedaco(
                pedaco.rotulo, pedaco.esperado, total, PortalDaBusca(f"{TRIBUNAL} eproc", "decisões", URL)
            )
        elif total != pedaco.esperado:
            self._divergentes.append(f"{pedaco.rotulo}: {pedaco.esperado} na sessão anterior, {total} agora")

    def _coletar_filhos(self, parte: Retomada | None, filhos: list[Pedaco], *, contado_agora: bool) -> int:
        """Coleta os ``filhos`` do pedaço da ``parte`` e devolve a soma dos totais deles."""
        return sum(
            self._coletar(filho, None if parte is None else parte.parte(filho.chave), contado_agora=contado_agora)
            for filho in filhos
        )

    def _concluir_dividido(self, pedaco: Pedaco, parte: Retomada | None, total: int, soma: int) -> int:
        """Confere contra o ``total`` a ``soma`` das partes do pedaço dividido, que fica concluído; devolve o total."""
        if soma != total:
            self._divergentes.append(f"{pedaco.rotulo}: {total} decisões, e as partes somam {soma}")
        if parte is not None:
            parte.concluir()
        return total

    def _dividir(self, pedaco: Pedaco, pagina: PaginaDoEproc) -> list[Pedaco]:
        """Os filhos do pedaço acima de 100: por data, ou pela primeira faceta que soma o total; vazio sem divisão."""
        if not pedaco.filtros and pedaco.inicio < pedaco.fim:
            partes = partir_em(pedaco.inicio, pedaco.fim, partes_do_corte(pagina.total, RESULTADOS_POR_PAGINA))
            return [Pedaco(inicio, fim) for inicio, fim in partes]
        # A faceta que não soma o total (decisão sem o campo, ou contada em dois valores) não parte o pedaço.
        facetas = (
            Faceta(campo, contagens, completa=True)
            for campo in CAMPOS_DA_DIVISAO
            if (contagens := self._contagens(campo, pagina)) and sum(contagens.values()) == pagina.total
        )
        faceta = escolher_faceta(facetas, {campo for campo, _ in pedaco.filtros})
        if faceta is None:
            return []
        return [
            Pedaco(pedaco.inicio, pedaco.fim, (*pedaco.filtros, (faceta.campo, valores)), esperado=soma)
            for valores, soma in agrupar(faceta.valores)
        ]

    def _contagens(self, campo: str, pagina: PaginaDoEproc) -> dict[str, int]:
        """A faceta do campo; a do campo já filtrado ignora o próprio filtro, e fica só com os valores dele."""
        contagens = pagina.facetas.get(campo, {})
        pedidos = self.busca.filtro.valores.get(campo)
        return contagens if pedidos is None else {valor: contagens.get(valor, 0) for valor in pedidos}

    # ------------------------------------------------------------------ folhas

    def _folha(self, pedaco: Pedaco, parte: Retomada | None, pagina: PaginaDoEproc, bruto: bytes) -> int:
        """Confere a resposta da folha e guarda as decisões dela."""
        esperadas = min(pagina.total, RESULTADOS_POR_PAGINA)
        ids = pagina.ids
        if len(ids) != esperadas or len(set(ids)) != len(ids):
            raise PaginaDoEprocInesperadaError(
                f"{TRIBUNAL} eproc: {pedaco.rotulo} tem {pagina.total} decisões, e a resposta trouxe {len(ids)} "
                f"({len(set(ids))} distintas), não {esperadas}.",
                tribunal=TRIBUNAL, etapa="eproc", pagina=1, url=URL,
            )
        self._n_folhas += 1
        if parte is not None:
            parte.gravar(1, tabela(pagina.linhas, COLUNAS), (len(ids), ids))
            parte.concluir()
        elif self.pasta_bruta is not None:
            gravar_arquivo(bruto, self.pasta_bruta / f"{pedaco.chave}.html")
        else:
            self.linhas += pagina.linhas
        return pagina.total

    def _avisar(self) -> None:
        if self._cortados:
            avisar(
                f"{TRIBUNAL} eproc: {len(self._cortados)} pedaço(s) passam de {RESULTADOS_POR_PAGINA} decisões "
                "mesmo depois de partidos pelo dia, pelo órgão julgador, pela classe, pelo assunto e pelo relator, "
                f"e deles vieram só as {RESULTADOS_POR_PAGINA} primeiras: "
                f"{listar_com_resto(self._cortados[:5], len(self._cortados))}."
            )
        if self._divergentes:
            avisar(
                f"{TRIBUNAL} eproc: a soma das partes não fecha com o total em {len(self._divergentes)} pedaço(s), "
                "porque o índice do portal mudou durante a coleta (decisões publicadas ou retiradas): "
                f"{listar_com_resto(self._divergentes[:5], len(self._divergentes))}. As decisões que entraram "
                "depois de o pedaço ser baixado ficam de fora; repita a busca, numa pasta nova, para pegá-las."
            )


def pagina_do_eproc(
    pedir: Pedir, busca: BuscaNoEproc, periodo: Periodo, numero: int, pasta_bruta: Path | None = None
) -> PaginaDoEproc:
    """A página ``numero`` da busca, pedida e lida; com ``pasta_bruta``, a resposta vai também para ela."""
    bruto = pedir(corpo_da_busca(busca, periodo, pagina=numero))
    if pasta_bruta is not None:
        gravar_arquivo(bruto, pasta_bruta / f"pagina_{numero}.html")
    pagina = ler_pagina(bruto, pagina=numero, url=URL)
    conferir_filtro(busca.filtro, pagina.total)
    return pagina


def baixar_paginas_do_eproc(
    buscar: Callable[[int], PaginaDoEproc],
    paginas: Paginas | None,
    *,
    ler: Callable[[list[dict]], pd.DataFrame],
    retomada: Retomada | None,
) -> list[dict]:
    """A busca sem divisão (``paginas`` explícito ou ``auto_chunk=False``), pelo laço de páginas comum.

    O teto é a página 1: a página pedida além dela levanta ``ValueError``
    antes do pedido, e com ``paginas=None`` a busca acima de 100 decisões
    traz as 100 primeiras, com ``UserWarning``
    (:func:`~juscraper.utils.pagination.baixar_paginas_pedidas`).

    Args:
        buscar: Pede e lê uma página pelo número, como :func:`pagina_do_eproc`
            (com ``pasta_bruta``, o ``*_download`` grava cada resposta).
        paginas: As páginas pedidas; ``None``, todas até o teto.
        ler: Lê as linhas na tabela, para a coleta parcial.
        retomada: A pasta da coleta retomável, ou ``None``.

    Returns:
        As linhas das páginas, na ordem pedida; vazio com ``retomada``, que as grava.
    """

    def contagem(pagina: PaginaDoEproc) -> Contagem:
        return contagem_pelos_resultados(
            pagina.total, resultados_por_pagina=RESULTADOS_POR_PAGINA, tribunal=f"{TRIBUNAL} eproc",
            n_linhas=len(pagina.linhas),
        )

    paginas_lidas = baixar_paginas_pedidas(
        paginas,
        buscar,
        contagem,
        OpcoesDoLaco(
            tribunal=f"{TRIBUNAL} eproc",
            teto=1,
            sleep_time=0,
            itens_da_pagina=PaginaDoEproc.itens_da_pagina,
            itens="decisões",
            ler_parcial=lambda lidas: ler([linha for pagina in lidas for linha in pagina.linhas]),
            retomada=retomada,
        ),
    )
    return [linha for pagina in paginas_lidas for linha in pagina.linhas]
