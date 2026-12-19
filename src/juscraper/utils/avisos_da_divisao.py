"""Os avisos da divisão por data (:func:`~juscraper.utils.divisao_por_data.baixar_dividindo_por_data`).

O da primeira divisão, com o total da busca e as requisições da coleta que
começa, e o do fim da coleta, com os dias que sozinhos passam do alcance.
"""

from __future__ import annotations

import math
from datetime import date

from juscraper.core.avisos import avisar, listar_com_resto
from juscraper.utils.busca_com_teto import BuscaComTeto

# Acrescentado ao aviso da primeira divisão quando a contagem parou e o total real é desconhecido.
_SEM_TOTAL = (
    " A contagem parou e não diz o total: um termo amplo pode render o teto em cada dia do intervalo,"
    " numa coleta muito longa."
)
# Fim do aviso da primeira divisão. Todo método que divide aceita ``retomada=`` (``tests/test_retomada_gates.py``).
_DICA_DA_RETOMADA = (
    " Com retomada=<pasta>, a coleta interrompida continua na chamada repetida com a mesma pasta, sem pedir de"
    " novo as páginas recebidas."
)
# Quantos dias acima do teto o aviso do fim da coleta lista; dos demais, só o número.
_DIAS_NO_AVISO = 10


def anunciar_divisao(busca: BuscaComTeto, total: int) -> None:
    """Avisa, na primeira divisão, o total da busca e as requisições da coleta que começa."""
    quantas, sem_total = ("pelo menos", _SEM_TOTAL) if busca.contagem_parou(total) else ("cerca de", "")
    if busca.lista_acima_do_teto:
        teto = f"o portal só entrega os {busca.alcance} primeiros"
        sem_divisao = "Para baixar só até o teto, passe auto_chunk=False."
    else:
        teto = f"o portal não lista a busca com mais de {busca.alcance}"
        sem_divisao = "Para não dividir, restrinja a busca; com auto_chunk=False, a busca acima do teto levanta."
    avisar(
        f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e {teto}. Ela será dividida por "
        f"{busca.rotulo} e baixada inteira, em {quantas} {math.ceil(total / busca.por_pagina)} requisições."
        f"{sem_total} {sem_divisao}{busca.nota_da_divisao}{_DICA_DA_RETOMADA}"
    )


#: Um dia acima do alcance no aviso: a data, a contagem e, no dia subdividido, o nome da lista que ainda passa dele.
DiaCortado = tuple[date, int, str]


def aviso_dos_dias_cortados(busca: BuscaComTeto, cortes: list[DiaCortado]) -> str:
    """O aviso dos ``cortes`` (em ordem) acima do alcance: até ``_DIAS_NO_AVISO`` e o que faltou.

    O dia subdividido (``BuscaComTeto.subdividir_dia``) entra uma vez por lista que ainda passa do alcance.
    """
    listados = listar_com_resto(
        [f"{dia}{_da_lista(lista)} ({busca.descrever(total)})" for dia, total, lista in cortes[:_DIAS_NO_AVISO]],
        len(cortes),
        _n_cortes if any(lista for _, _, lista in cortes) else _n_dias,
    )
    n_dias = len({dia for dia, _, _ in cortes})
    dias = [(dia, total) for dia, total, _ in cortes]
    desses = "desse dia" if n_dias == 1 else "desses dias"
    if busca.contagem_para_no_teto:  # a contagem no teto não diz se o dia tem mais que ele
        abertura = f"a contagem chega aos {busca.alcance} resultados que o portal entrega de uma busca"
        perda = f"Os demais {desses}, se houver, não foram baixados: a contagem parou no teto e não diz quantos são."
    else:
        if busca.lista_acima_do_teto:
            passam, entregues = f"dos {busca.alcance} primeiros que o portal entrega de uma busca", busca.alcance
            quais = f"Os demais {desses} não foram baixados"
        else:
            passam, entregues = f"de {busca.alcance}, o máximo com que o portal lista uma busca", 0
            quais = f"Nenhum resultado {desses} foi baixado"
        abertura = f"os resultados passam {passam}"
        pelo_menos = "pelo menos " if any(busca.contagem_parou(total) for _, total in dias) else ""
        perda = f"{quais}: ficaram de fora {pelo_menos}{sum(total - entregues for _, total in dias)} resultados."
    return (
        f"{busca.tribunal}: em {_n_dias(n_dias)}, {abertura}: {listados}. {perda} "
        "Restrinja a busca por outro filtro para alcançá-los."
    )


def _da_lista(lista: str) -> str:
    return f", na lista {lista}" if lista else ""


def _n_dias(n: int) -> str:
    return "1 dia" if n == 1 else f"{n} dias"


def _n_cortes(n: int) -> str:
    return "1 lista" if n == 1 else f"{n} listas"
