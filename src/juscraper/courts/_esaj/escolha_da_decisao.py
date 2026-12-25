"""Qual documento do processo é o da linha do cjsg, no eSAJ.

A linha do cjsg não traz o código do documento, e a ``data_julgamento`` dela não
basta: nas monocráticas dadas depois de um julgamento, ou de outra monocrática, o
portal repete a data da primeira decisão. A ``data_publicacao`` é a data em que o
documento entrou no processo. Na sonda de 24/12/2026 (TJAC, TJAL, TJAM e TJSP,
decisões de 2014 a 2026), o documento estava nesse dia ou até
:data:`DIAS_ANTES_DA_PUBLICACAO` dias antes; a exceção são acórdãos de 2014, cuja
``data_publicacao`` é a de uma carga posterior, meses depois. Os números estão em
``docs/condutas-dos-sistemas.md``.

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
"""Quantos dias antes da ``data_publicacao`` o documento ainda é o da linha: o fim de semana, no TJAC de 2014."""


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

    def dias_do_documento(self) -> list[date]:
        """Os dias em que o documento da linha deve estar, do mais provável ao menos.

        Sem ``publicacao``, a monocrática só pode estar no dia do julgamento, e
        o acórdão não tem dia certo (o documento sai até meses depois).
        """
        if self.publicacao is None or self.publicacao < self.julgamento:
            return [self.julgamento] if self.monocratica else []
        dias = (self.publicacao - timedelta(days=antes) for antes in range(DIAS_ANTES_DA_PUBLICACAO + 1))
        return [dia for dia in dias if dia >= self.julgamento]


def por_que_nao_e_o_acordao(
    linha: DecisaoDaLinha, documento: date, julgados: Collection[date], monocraticas: Collection[date]
) -> str | None:
    """Por que o primeiro acórdão depois do julgamento não é o da ``linha``; ``None`` quando pode ser.

    Só serve ao acórdão fora dos :meth:`DecisaoDaLinha.dias_do_documento`.

    Args:
        linha: A decisão procurada.
        documento: Data da movimentação do acórdão achado.
        julgados: As datas dos julgamentos do processo, da tabela "Julgamentos".
        monocraticas: As datas dos documentos de monocrática já vistos.
    """
    if linha.tipo is None:
        # A monocrática com a data de um julgamento anterior está no dia da publicação.
        if linha.publicacao in monocraticas:
            return f"em {linha.publicacao:%d/%m/%Y}, a data de publicação da linha, há uma decisão monocrática"
        if linha.julgamento in monocraticas and linha.julgamento not in julgados:
            return f"em {linha.julgamento:%d/%m/%Y} há uma decisão monocrática, e nenhum julgamento"
    depois = sorted({dia for dia in julgados if linha.julgamento < dia <= documento})
    # O cjsg às vezes traz data anterior à do único julgamento do processo; sem a
    # publicação para conferir, um julgamento só no intervalo ainda pode ser o da linha.
    if not depois or (len(depois) == 1 and linha.publicacao is None and linha.julgamento not in julgados):
        return None
    datas = ", ".join(f"{dia:%d/%m/%Y}" for dia in depois)
    return f"o primeiro acórdão, de {documento:%d/%m/%Y}, vem depois de outro julgamento do processo ({datas})"
