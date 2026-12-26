"""A busca por processo referência dividida por data, contra um portal simulado que mostra só parte de cada página."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from juscraper.courts._trf.derivados import LIMITE_DE_BUSCAS, PaginaDeDerivados, dividir_por_data

INICIO, FIM = date(2017, 1, 1), date(2026, 12, 25)


class _Portal:
    """Mostra os ``por_pagina`` primeiros processos do período e conta até ``limite``."""

    def __init__(self, datas: list[date], *, por_pagina: int, limite: int = 30) -> None:
        self.datas = {str(codigo): dia for codigo, dia in enumerate(datas, 1)}
        self.por_pagina, self.limite = por_pagina, limite
        self.periodos: list[tuple[date | None, date | None]] = []

    def pagina(self, inicio: date | None, fim: date | None) -> PaginaDeDerivados:
        codigos = [c for c, dia in self.datas.items() if (inicio or date.min) <= dia <= (fim or date.max)]
        total = None if len(codigos) >= self.limite else len(codigos)
        return PaginaDeDerivados({c: {"id_vinculado": c} for c in codigos[:self.por_pagina]}, total)

    def buscar(self, inicio: date | None, fim: date | None) -> PaginaDeDerivados:
        self.periodos.append((inicio, fim))
        return self.pagina(inicio, fim)


def _dividir(portal: _Portal) -> tuple[set[str], bool]:
    achados, completos = dividir_por_data(portal.pagina(None, None), portal.buscar, INICIO, FIM)
    return set(achados), completos


def test_pagina_completa_nao_pede_nada():
    portal = _Portal([date(2020, 1, 1)] * 29, por_pagina=30)

    assert _dividir(portal) == (set(portal.datas), True)
    assert not portal.periodos


@pytest.mark.parametrize(("quantos", "por_pagina", "buscas"), [(31, 30, 3), (200, 30, 25), (18, 1, 30), (8, 1, 14)])
def test_junta_os_periodos_ate_ter_todos(quantos, por_pagina, buscas):
    portal = _Portal([INICIO + timedelta(days=3650 * i // quantos) for i in range(quantos)], por_pagina=por_pagina)

    assert _dividir(portal) == (set(portal.datas), True)
    assert len(portal.periodos) <= buscas


def test_derivado_fora_do_periodo_previsto_tambem_vem():
    """O autuado antes do ano do principal, ou depois de hoje no relógio da máquina, cai nos lados abertos."""
    portal = _Portal([date(1999, 5, 1), date(2018, 1, 1), FIM + timedelta(days=1)], por_pagina=1)

    assert _dividir(portal) == (set(portal.datas), True)


def test_os_do_mesmo_dia_nao_se_separam_e_os_outros_vem():
    portal = _Portal([date(2018, 11, 6)] * 14 + [date(2026, 5, 1), date(2026, 8, 1)], por_pagina=1)

    achados, completos = _dividir(portal)

    assert (achados, completos) == ({"1", "15", "16"}, False)
    assert len(portal.periodos) < LIMITE_DE_BUSCAS


def test_a_divisao_para_no_limite_e_mantem_o_que_veio():
    portal = _Portal([INICIO + timedelta(days=i) for i in range(500)], por_pagina=1)

    achados, completos = _dividir(portal)

    assert not completos
    assert len(portal.periodos) == LIMITE_DE_BUSCAS
    assert achados


def test_a_falha_para_a_divisao_e_mantem_o_que_veio():
    portal = _Portal([date(2018, 1, 1), date(2019, 1, 1), date(2026, 1, 1)], por_pagina=1)
    pedidos = []

    def buscar(inicio: date | None, fim: date | None) -> PaginaDeDerivados | None:
        pedidos.append((inicio, fim))
        return portal.pagina(inicio, fim) if len(pedidos) == 1 else None

    achados, completos = dividir_por_data(portal.pagina(None, None), buscar, INICIO, FIM)

    assert (set(achados), completos) == ({"1", "3"}, False)
    assert len(pedidos) == 2
