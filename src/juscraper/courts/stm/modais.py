"""Modais de cada acórdão da jurisprudência do STM: referência legislativa, notas e indexação.

No painel de cada acórdão, a página de resultados do ``cjsg`` traz um botão
por modal que o acórdão tem (``data-type``). O botão abre um fragmento HTML
servido por ``modal_jurisprudencia.php``, que este módulo baixa e lê.

O portal responde a esse pedido de três jeitos, sempre com HTTP 200 (medido em
06/12/2026):

* o texto do modal, com as linhas separadas por ``<br/>``;
* só espaços e tabulações: o modal existe, mas está vazio. Na coleta completa
  de 05/12/2026 (71.597 pares acórdão × modal pedidos pelo botão), 340 modais
  de notas e 9 de referência legislativa vieram assim, e continuaram vazios ao
  baixar de novo;
* corpo vazio (0 byte): o acórdão não tem esse modal (o botão não aparece no
  painel) ou o ``id_documento`` não existe. Nenhum dos 71.597 pares pedidos
  pelo botão veio assim.

Como a resposta sem texto também pode ser erro passageiro do servidor, o
lote a pede de novo numa segunda rodada, depois de uma pausa, como as
movimentações e as pautas
(:func:`~juscraper.courts.stm.lote.consultar_em_duas_rodadas`). O modal que
continua sem texto mas com corpo (só espaços ou só tags) existe e está
vazio: a linha sai com ``vazio=True``, sem ``motivo_falha``, e o índice da
pasta de ``retomada`` guarda o motivo interno
:data:`~juscraper.courts.stm.lote.MOTIVO_RESPOSTA_VAZIA`, que faz a retomada
pedi-lo outra vez. O que vem sem corpo nas duas rodadas sai com o motivo
``nao_encontrado``; se uma delas veio com corpo, o modal existe, e a linha
sai ``vazio=True``.

O ``id_documento`` fora da forma do portal (32 dígitos hexadecimais), como a
célula vazia, sai com o motivo ``entrada_invalida``, sem pedido.

O texto do modal traz as aspas do windows-1252 como controles C1 (U+0093 e
U+0094 no lugar de ``“l”``), como a ementa do ``cjsg``; ``texto`` sai com os
caracteres, e ``html``, como veio.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, NamedTuple
from urllib.parse import urlencode

from juscraper.common.avisos import avisar
from juscraper.common.celula import rotulo_da_celula
from juscraper.common.sob_demanda import pd
from juscraper.common.texto import html_para_texto, traduzir_c1_cp1252
from juscraper.core.failures import MOTIVO_NAO_ENCONTRADO, ErroComMotivo, avisar_falhas, exemplos_do_aviso
from juscraper.core.http import RequestFn
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_processo
from juscraper.utils.pagination import Retomada
from juscraper.utils.pagination.conferencia import PaginaEsperada, exigir_pagina

from .download import BASE_URL, baixar_pagina, build_modal_params
from .lote import (
    MOTIVO_RESPOSTA_VAZIA,
    SEGUNDA_RODADA_JA_PEDIU,
    LoteEmDuasRodadas,
    consultar_em_duas_rodadas,
    id_do_portal_valido,
)
from .schemas import TIPOS_MODAL, TipoModal

if TYPE_CHECKING:
    from .schemas import AcordaoComModais

logger = logging.getLogger("juscraper.stm")

MODAL_URL = BASE_URL.replace("consulta.php", "modal_jurisprudencia.php")

COLUNAS_MODAIS = ["id_documento", "tipo", "texto", "html", "vazio", "motivo_falha"]

# O fragmento do modal não tem ``<html>`` nem ``<body>``; a página inteira no
# lugar dele (erro do servidor, manutenção) é resposta inesperada.
_PAGINA_INTEIRA = re.compile(r"<\s*(?:!doctype|html|body)\b", re.IGNORECASE)
_FRAGMENTO = PaginaEsperada(
    tribunal="STM",
    etapa="modal",
    reconhece=lambda html: not _PAGINA_INTEIRA.search(html),
    descricao="o fragmento do modal",
    motivo="veio uma página inteira",
)

SINAL_NAO_ENCONTRADO = (
    "o portal respondeu sem corpo nas duas rodadas, como responde ao modal que o acórdão não tem "
    "ou ao id_documento que não existe"
)


class ModalAusenteError(ValueError, ErroComMotivo):
    """O portal respondeu sem corpo ao pedido do modal, também na segunda rodada: o motivo ``nao_encontrado``."""

    motivo = MOTIVO_NAO_ENCONTRADO


class PedidoDeModal(NamedTuple):
    """Um modal de um acórdão: o item do lote de :func:`baixar_modais`; ``id_documento`` como veio na entrada."""

    id_documento: Any
    tipo: str


class ConsultaDeModal(NamedTuple):
    """O fragmento HTML de um modal, ou o motivo da falha."""

    html: str | None
    motivo: str | None


def pedidos_de_modal(
    acordaos: Sequence[AcordaoComModais], tipos: Sequence[TipoModal] | None = None
) -> list[PedidoDeModal]:
    """Os pares acórdão × tipo a pedir, na ordem dos acórdãos e, em cada um, na de ``tipos``.

    Args:
        acordaos: Os acórdãos; ``modais`` é a coluna de mesmo nome do
            ``cjsg``, com os tipos cujos botões o painel mostra, ou ``None``
            quando não se sabe quais o acórdão tem.
        tipos: Os tipos pedidos, na ordem de :data:`TIPOS_MODAL` (como os
            deixa o schema); ``None`` pede os três.

    Returns:
        Um pedido por tipo de ``tipos`` que o acórdão tem (com ``modais``
            ``None``, todos os de ``tipos``). O tipo de botão desconhecido não
            é pedido.
    """
    return [
        PedidoDeModal(acordao.id_documento, tipo)
        for acordao in acordaos
        for tipo in tipos or TIPOS_MODAL
        if acordao.modais is None or tipo in acordao.modais
    ]


def baixar_modal(request_fn: RequestFn, pedido: PedidoDeModal, anterior: ConsultaDeModal | None = None) -> str:
    """O fragmento HTML de um modal, como veio; ``""`` quando o portal respondeu sem corpo.

    ``anterior`` é a consulta da primeira rodada, na segunda: o modal que já
    veio com corpo existe, e a resposta sem corpo agora devolve aquele corpo.

    Raises:
        ModalAusenteError: Sem corpo também na segunda rodada, depois de uma
            primeira sem corpo.
        PaginaInesperadaError: A resposta é uma página inteira, e não o
            fragmento do modal.
        BotChallengeBlockedError: O WAF recusou o pedido.
    """
    html = _pedir_modal(request_fn, pedido)
    if html or anterior is None:
        return html
    if anterior.html == "":
        raise ModalAusenteError(f"STM: modal {pedido.tipo} de {pedido.id_documento} sem corpo nas duas rodadas.")
    # A primeira rodada falhou (sem resposta) ou veio com corpo: a resposta sem corpo sozinha não decide.
    return anterior.html or ""


def _pedir_modal(request_fn: RequestFn, pedido: PedidoDeModal) -> str:
    params = build_modal_params("jurisprudencia", pedido.id_documento, pedido.tipo)
    html = baixar_pagina(request_fn, params, "modais", url=MODAL_URL)
    return exigir_pagina(html, _FRAGMENTO, url=f"{MODAL_URL}?{urlencode(params)}")


def linha_do_modal(pedido: PedidoDeModal, consulta: ConsultaDeModal) -> dict[str, object]:
    """A linha de um modal: o texto (``None`` no vazio e na falha), o HTML bruto, ``vazio`` e ``motivo_falha``."""
    html = consulta.html
    texto = html_para_texto(traduzir_c1_cp1252(html)) if html is not None else None
    return {
        "id_documento": pedido.id_documento,
        "tipo": pedido.tipo,
        "texto": texto or None,
        "html": html,
        "vazio": None if html is None else not texto,
        # A resposta vazia só vai para o índice da pasta; na tabela, ``vazio`` a mostra.
        "motivo_falha": None if consulta.motivo == MOTIVO_RESPOSTA_VAZIA else consulta.motivo,
    }


def tabela_de_modais(pedidos: Sequence[PedidoDeModal], consultas: Sequence[ConsultaDeModal]) -> pd.DataFrame:
    """Uma linha por pedido, com :data:`COLUNAS_MODAIS`; sem pedido, a tabela vazia com as mesmas colunas."""
    linhas = [linha_do_modal(p, c) for p, c in zip(pedidos, consultas, strict=True)]
    return pd.DataFrame(linhas, columns=COLUNAS_MODAIS)


def baixar_modais(
    pedidos: list[PedidoDeModal],
    *,
    request_fn: RequestFn,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list[ConsultaDeModal]:
    """A consulta de cada pedido, em duas rodadas (:func:`~juscraper.courts.stm.lote.consultar_em_duas_rodadas`).

    O ``id_documento`` fora da forma do portal sai ``entrada_invalida`` no
    laço comum, sem pedido nem espera. O modal sem texto sai com o motivo interno
    :data:`~juscraper.courts.stm.lote.MOTIVO_RESPOSTA_VAZIA`, e a segunda
    rodada o pede de novo; sem corpo nas duas rodadas, sai
    ``nao_encontrado``. A
    falha de um modal fica no motivo dele, e o lote segue; o bloqueio do WAF
    encerra o lote, e os pedidos seguintes saem ``bloqueio_anti_bot``, sem
    requisição. Com ``retomada``, cada modal vai para a pasta na posição dele
    em ``pedidos``.
    """

    def consultar(pedido: PedidoDeModal, anterior: ConsultaDeModal | None) -> ConsultaDeModal:
        rotulo = f"modal {pedido.tipo} de {pedido.id_documento}"
        html, motivo = consultar_processo(
            lambda _: baixar_modal(request_fn, pedido, anterior), rotulo, tribunal="STM", logger=logger
        )
        if motivo is None and not html_para_texto(html):
            return ConsultaDeModal(html, MOTIVO_RESPOSTA_VAZIA)
        return ConsultaDeModal(html, motivo)

    consultas, _ = consultar_em_duas_rodadas(
        pedidos,
        LoteEmDuasRodadas(
            LoteDeItens(
                lambda pedido: consultar(pedido, None),
                lambda _pedido, motivo: ConsultaDeModal(None, motivo),
                sleep_time=sleep_time,
                valido=lambda pedido: id_do_portal_valido(pedido.id_documento),
                tabela_do_item=lambda pedido, consulta: tabela_de_modais([pedido], [consulta]),
            ),
            "STM modais",
            de_novo=consultar,
        ),
        retomada=retomada,
    )
    return consultas


def avisar_falhas_de_modais(tabela: pd.DataFrame) -> None:
    """Um ``UserWarning`` com os modais cuja consulta falhou e outro com os que continuaram vazios."""
    falhas = [
        f"{linha.tipo} de {rotulo_da_celula(linha.id_documento)}: {linha.motivo_falha}"
        for linha in tabela.itertuples()
        if isinstance(linha.motivo_falha, str)
    ]
    avisar_falhas(
        falhas,
        "STMScraper.baixar_modais",
        "consulta(s) de modal",
        "As linhas correspondentes saem com texto e html None.",
        sinal_nao_encontrado=SINAL_NAO_ENCONTRADO,
    )
    vazios = [f"{linha.tipo} de {linha.id_documento}" for linha in tabela.itertuples() if linha.vazio is True]
    if vazios:
        avisar(
            f"STMScraper.baixar_modais: o portal respondeu sem texto a {len(vazios)} modal(is) "
            f"({', '.join(exemplos_do_aviso(vazios))}), e eles saem com vazio=True; {SEGUNDA_RODADA_JA_PEDIU}. "
            "O modal existe, mas está vazio, ou o portal falhou de passagem. Com retomada=, repetir a chamada "
            "com a mesma pasta pede só esses e os que falharam por motivo passageiro."
        )
