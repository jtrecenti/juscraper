"""Qual documento do processo é o da linha do cjsg, no eSAJ.

A linha do cjsg não traz o código do documento, e a ``data_julgamento`` dela não
basta: nas monocráticas dadas depois de um julgamento, ou de outra monocrática, o
portal repete a data da primeira decisão. A ``data_publicacao`` é a data em que o
documento entrou no processo. Na sonda de 24/12/2026 (TJAC, TJAL, TJAM e TJSP,
decisões de 2014 a 2026), a monocrática estava nesse dia ou até
:data:`DIAS_ANTES_DA_PUBLICACAO` dias antes, e o acórdão, nesse dia; a exceção são
acórdãos de 2014, em que ela é a véspera, o dia seguinte ou a data de uma carga
feita meses depois. Os números estão em
``docs/condutas-dos-sistemas.md``.

O acórdão que não está no dia da publicação é o primeiro a partir da
``data_julgamento``, se nenhum outro julgamento do processo vier entre os dois: a
movimentação sai no dia do julgamento ou depois (TJAC: julgado em 27/10,
movimentação de 28/10; TJSP: cjsg com 28/10, acórdão registrado em 30/10), e o
acórdão seguinte (embargos) tem o próprio julgamento.

O módulo só decide, sem pedido ao portal: quem abre os documentos é
:mod:`.acordao`.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal, get_args

TipoDecisao = Literal["acordao", "monocratica"]

TIPOS_DECISAO: frozenset[str] = frozenset(get_args(TipoDecisao))

DIAS_ANTES_DA_PUBLICACAO = 3
"""Até quantos dias antes da ``data_publicacao`` a monocrática é a da linha: o fim de semana, no TJAC de 2014."""

SINAL_NAO_ENCONTRADO = "a consulta pública não mostra o número, que pode não existir ou estar em segredo de justiça"
"""Sinal do ``nao_encontrado`` no aviso agregado, para ``sinal_nao_encontrado`` de ``avisar_falhas``.

O eSAJ responde igual ao número inexistente e ao processo em segredo de
justiça, que a consulta pública não mostra. Serve ao cpopg do eSAJ, ao cposg do TJSP
e ao acórdão por processo.
"""


@dataclass(frozen=True)
class DecisaoDaLinha:
    """O que a linha do cjsg diz da decisão: o processo, as duas datas e a aba de onde veio.

    ``publicacao`` e ``tipo`` são ``None`` quando quem chama não os informa.
    """

    cnj: str
    julgamento: date
    publicacao: date | None = None
    tipo: TipoDecisao | None = None

    @property
    def monocratica(self) -> bool:
        """``True`` só quando a linha diz que é monocrática."""
        return self.tipo == "monocratica"

    @property
    def dia_da_publicacao(self) -> date | None:
        """A ``publicacao``, ou ``None`` se ela não serve: ausente, ou anterior ao julgamento."""
        return None if self.publicacao is None or self.publicacao < self.julgamento else self.publicacao

    def dias_da_monocratica(self) -> list[date]:
        """Os dias em que a monocrática da linha pode estar, do mais provável ao menos.

        Sem a publicação, só o dia do julgamento.
        """
        if (publicacao := self.dia_da_publicacao) is None:
            return [self.julgamento]
        dias = (publicacao - timedelta(days=antes) for antes in range(DIAS_ANTES_DA_PUBLICACAO + 1))
        return [dia for dia in dias if dia >= self.julgamento]


def por_que_nao_e_o_acordao(
    linha: DecisaoDaLinha, documento: date, julgados: Collection[date], monocraticas: Collection[date]
) -> str | None:
    """Por que o primeiro acórdão depois do julgamento não é o da ``linha``; ``None`` quando pode ser.

    O acórdão do :attr:`DecisaoDaLinha.dia_da_publicacao` é o da linha e não passa por aqui.

    Args:
        linha: A decisão procurada.
        documento: Data da movimentação do acórdão achado.
        julgados: As datas dos julgamentos do processo, da tabela "Julgamentos".
        monocraticas: As datas dos documentos de monocrática já vistos.
    """
    if linha.tipo is None:
        # A monocrática com a data de um julgamento anterior está no dia da publicação.
        if (publicacao := linha.dia_da_publicacao) in monocraticas:
            return f"em {publicacao:%d/%m/%Y}, a data de publicação da linha, há uma decisão monocrática"
        if linha.julgamento in monocraticas and linha.julgamento not in julgados:
            return f"em {linha.julgamento:%d/%m/%Y} há uma decisão monocrática, e nenhum julgamento"
    depois = sorted({dia for dia in julgados if linha.julgamento < dia <= documento})
    # O cjsg às vezes traz data anterior à do único julgamento do processo; sem a
    # publicação para conferir, um julgamento só no intervalo ainda pode ser o da linha.
    if not depois or (len(depois) == 1 and linha.dia_da_publicacao is None and linha.julgamento not in julgados):
        return None
    datas = ", ".join(f"{dia:%d/%m/%Y}" for dia in depois)
    return f"o primeiro acórdão, de {documento:%d/%m/%Y}, vem depois de outro julgamento do processo ({datas})"
