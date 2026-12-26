"""Os avisos da divisão por data (:func:`~juscraper.utils.divisao.baixar_dividindo_por_data`).

O da primeira divisão, com o total da busca e as requisições da coleta que
começa, e os do fim da coleta: os dias que sozinhos passam do alcance e o que
ficou fora das listas de um dia subdividido.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date

from juscraper.common.avisos import avisar, listar_com_resto

from .busca import BuscaComTeto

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


# A partir de quantas requisições a divisão em dias da busca que cabe no alcance avisa.
REQUISICOES_SEM_AVISO = 100
# Como dispensar, na busca que cabe no alcance, os pedidos que só servem para dizer a data de cada resultado.
SEM_A_DATA = " Para baixar só as páginas, sem a data de cada resultado, passe auto_chunk=False."


def anunciar_divisao(busca: BuscaComTeto, total: int, dias: int) -> None:
    """Avisa, na primeira divisão, o total da busca e as requisições da coleta que começa.

    A busca que o portal não corta, dividida em dias (``busca.por_dia``) ou para
    o repasse (``busca.acima_do_teto="tudo"``), só avisa acima de
    :data:`REQUISICOES_SEM_AVISO` requisições. ``dias`` é o tamanho
    do intervalo dividido: com ``por_dia``, cada dia ou cada resultado, o que
    for menos, custa até um pedido além das páginas.
    """
    requisicoes = math.ceil(total / busca.por_pagina) + (min(total, dias) if busca.por_dia else 0)
    if not busca.corta(total):
        como = (
            f"um dia por vez, em até {requisicoes} requisições.{SEM_A_DATA}"
            if busca.por_dia
            else f"por períodos de {busca.rotulo}, em {requisicoes} requisições ou mais."
        )
        if requisicoes > REQUISICOES_SEM_AVISO:
            avisar(f"{busca.tribunal}: a busca tem {total} resultados e será baixada {como}{_DICA_DA_RETOMADA}")
        return
    quantas, sem_total = ("pelo menos", _SEM_TOTAL) if busca.contagem_parou(total) else ("cerca de", "")
    if busca.acima_do_teto == "os_primeiros":
        teto = f"o portal só entrega os {busca.alcance} primeiros"
        sem_divisao = "Para baixar só até o teto, passe auto_chunk=False."
    else:
        teto = f"o portal não lista a busca com mais de {busca.alcance}"
        sem_divisao = "Para não dividir, restrinja a busca; com auto_chunk=False, a busca acima do teto levanta."
    avisar(
        f"{busca.tribunal}: a busca tem {busca.descrever(total)} resultados, e {teto}. Ela será dividida por "
        f"{busca.rotulo} e baixada inteira, em {quantas} {requisicoes} requisições."
        f"{sem_total} {sem_divisao}{busca.nota_da_divisao}{_DICA_DA_RETOMADA}"
    )


#: Um dia acima do alcance no aviso: a data, a contagem e, no dia subdividido, o nome da lista que ainda passa dele.
DiaCortado = tuple[date, int, str]


def aviso_dos_dias_cortados(busca: BuscaComTeto, cortes: list[DiaCortado]) -> str:
    """O aviso dos ``cortes`` (em ordem) acima do alcance: até ``_DIAS_NO_AVISO`` e o que faltou.

    O dia baixado em listas (``BuscaComTeto.listas_da_janela``) entra uma vez por lista que ainda passa do alcance.
    """
    listados = listar_com_resto(
        [
            f"{dia}{f', na lista {lista}' if lista else ''} ({busca.descrever(total)})"
            for dia, total, lista in cortes[:_DIAS_NO_AVISO]
        ],
        len(cortes),
        _n_do_resto(cortes[_DIAS_NO_AVISO:]),
    )
    n_dias = len({dia for dia, _, _ in cortes})
    dias = [(dia, total) for dia, total, _ in cortes]
    desses = "desse dia" if n_dias == 1 else "desses dias"
    if busca.contagem_para_no_teto:  # a contagem no teto não diz se o dia tem mais que ele
        abertura = f"a contagem chega aos {busca.alcance} resultados que o portal entrega de uma busca"
        perda = f"Os demais {desses}, se houver, não foram baixados: a contagem parou no teto e não diz quantos são."
    else:
        if busca.acima_do_teto == "os_primeiros":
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


#: O que ficou fora das listas de um dia subdividido: a data, quantos (``None`` se o portal não diz) e onde estavam.
FaltaNoDia = tuple[date, int | None, str]


def aviso_dos_fora_das_listas(busca: BuscaComTeto, faltas: list[FaltaNoDia]) -> str:
    """O aviso das ``faltas`` (em ordem): resultados que nenhuma lista do dia subdividido alcança."""
    listados = listar_com_resto(
        [
            f"{dia} em {onde!r} ({'número desconhecido' if n is None else n})"
            for dia, n, onde in faltas[:_DIAS_NO_AVISO]
        ],
        len(faltas),
        _n_cortes,
    )
    contados = [n for _, n, _ in faltas if n is not None]
    pelo_menos = "pelo menos " if len(contados) < len(faltas) else ""
    soma = sum(contados)
    resultados = "1 resultado não foi baixado" if soma == 1 and not pelo_menos else (
        f"{pelo_menos}{soma} resultados não foram baixados"
    )
    return (
        f"{busca.tribunal}: {resultados} dos dias acima do teto divididos em listas: a contagem do portal "
        f"por um filtro só traz os valores mais frequentes, e os demais ficaram fora das listas: {listados}. "
        "Restrinja a busca por outro filtro para alcançá-los."
    )


def _n_dias(n: int) -> str:
    return "1 dia" if n == 1 else f"{n} dias"


def _n_cortes(n: int) -> str:
    return "1 lista" if n == 1 else f"{n} listas"


def _n_do_resto(resto: list[DiaCortado]) -> Callable[[int], str]:
    """A unidade do "e mais N" dos cortes que não couberam no aviso: dias, listas de um dia subdividido ou ambos."""
    com_lista = {bool(lista) for _, _, lista in resto}
    if com_lista == {True}:
        return _n_cortes
    if com_lista == {False}:
        return _n_dias
    return lambda n: f"{n} dias ou listas"
