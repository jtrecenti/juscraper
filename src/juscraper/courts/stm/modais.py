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

Como a resposta sem texto também pode ser erro passageiro do servidor, ela é
pedida mais uma vez, depois de ``sleep_time``. Se uma das duas veio com corpo
(só espaços ou só tags, sem texto), o modal existe, e a linha sai com
``vazio=True``; se as duas vieram sem corpo, sai com o motivo
``nao_encontrado``.

O texto do modal traz as aspas do windows-1252 como controles C1 (U+0093 e
U+0094 no lugar de ``“l”``), como a ementa do ``cjsg``; ``texto`` sai com os
caracteres, e ``html``, como veio.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Sequence
from typing import Literal, NamedTuple

import pandas as pd
from tqdm import tqdm

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    MOTIVO_NAO_ENCONTRADO,
    ErroComMotivo,
    avisar_falhas,
    consultar_em_lote,
    consultar_processo,
)
from juscraper.core.http import RequestFn
from juscraper.core.parse_utils import html_para_texto, traduzir_c1_cp1252
from juscraper.utils.pagination import Retomada

from .download import conferir_bloqueio

logger = logging.getLogger("juscraper.stm")

MODAL_URL = "https://jurisprudencia.stm.jus.br/modal_jurisprudencia.php"

TipoModal = Literal["referencia_legislativa", "notas", "thesaurus"]
TIPOS_MODAL: tuple[TipoModal, ...] = ("referencia_legislativa", "notas", "thesaurus")
"""Os modais do acórdão, na ordem dos botões do portal: referência legislativa, notas e indexação (tesauro)."""

COLUNAS_MODAIS = ["id_documento", "tipo", "texto", "html", "vazio", "motivo_falha"]

# O fragmento do modal não tem ``<html>`` nem ``<body>``; a página inteira no
# lugar dele (erro do servidor, manutenção) é resposta inesperada.
_PAGINA_INTEIRA = re.compile(r"<\s*(?:!doctype|html|body)\b", re.IGNORECASE)

SINAL_NAO_ENCONTRADO = (
    "o portal respondeu sem corpo duas vezes, como responde ao modal que o acórdão não tem "
    "ou ao id_documento que não existe"
)


class ModalAusenteError(ValueError, ErroComMotivo):
    """O portal respondeu sem corpo ao pedido do modal, também na segunda vez.

    É a resposta ao modal que o acórdão não tem e ao ``id_documento`` que não
    existe; vira o motivo ``nao_encontrado``.
    """

    motivo = MOTIVO_NAO_ENCONTRADO


class PedidoDeModal(NamedTuple):
    """Um modal de um acórdão: o item do lote de :func:`baixar_modais`."""

    id_documento: str
    tipo: str


class ConsultaDeModal(NamedTuple):
    """O fragmento HTML de um modal, ou o motivo da falha."""

    html: str | None
    motivo: str | None


def pedidos_de_modal(
    acordaos: Sequence[tuple[str, Sequence[str] | None]], tipos: Sequence[str] | None = None
) -> list[PedidoDeModal]:
    """Os pares acórdão × tipo a pedir, na ordem dos acórdãos e, em cada um, na de :data:`TIPOS_MODAL`.

    Args:
        acordaos: ``(id_documento, modais)`` de cada acórdão; ``modais`` é a
            coluna de mesmo nome do ``cjsg``, com os tipos cujos botões o
            painel mostra, ou ``None`` quando não se sabe quais o acórdão tem.
        tipos: Os tipos pedidos; ``None`` pede os três.

    Returns:
        Um pedido por tipo de ``tipos`` que o acórdão tem (com ``modais``
            ``None``, todos os de ``tipos``). O tipo de botão desconhecido não
            é pedido.
    """
    pedidos = list(TIPOS_MODAL if tipos is None else (t for t in TIPOS_MODAL if t in tipos))
    return [
        PedidoDeModal(id_documento, tipo)
        for id_documento, modais in acordaos
        for tipo in pedidos
        if modais is None or tipo in modais
    ]


def build_modal_params(id_documento: str, tipo: str) -> dict[str, str]:
    """A query string do modal, como a manda o botão do painel (``carregarModal``)."""
    return {"search_filter_option": "jurisprudencia", "uuid": id_documento, "doc_type": tipo}


def baixar_modal(request_fn: RequestFn, pedido: PedidoDeModal, *, sleep_time: float = 0.0) -> str:
    """O fragmento HTML de um modal; a resposta sem texto é pedida mais uma vez, depois de ``sleep_time``.

    Raises:
        ModalAusenteError: O portal respondeu sem corpo nas duas vezes.
        PaginaInesperadaError: A resposta é uma página inteira, e não o
            fragmento do modal.
        BotChallengeBlockedError: O WAF recusou o pedido.
    """
    html = _pedir_modal(request_fn, pedido)
    if not html_para_texto(html):
        logger.info("STM: modal %s de %s sem texto; pedido mais uma vez.", pedido.tipo, pedido.id_documento)
        if sleep_time:
            time.sleep(sleep_time)
        # A segunda resposta vale, salvo se vier sem corpo depois de uma com corpo: o modal existe.
        html = _pedir_modal(request_fn, pedido) or html
    if not html:
        raise ModalAusenteError(f"STM: modal {pedido.tipo} de {pedido.id_documento} sem corpo nas duas tentativas.")
    return html


def _pedir_modal(request_fn: RequestFn, pedido: PedidoDeModal) -> str:
    resp = request_fn(
        "GET",
        MODAL_URL,
        params=build_modal_params(*pedido),
        perfil="modais",
        on_response=conferir_bloqueio,
    )
    resp.encoding = "utf-8"
    html = resp.text
    if _PAGINA_INTEIRA.search(html):
        raise PaginaInesperadaError(
            f"STM: o modal {pedido.tipo} de {pedido.id_documento} veio como página inteira, e não como o fragmento "
            "do modal.",
            tribunal="STM",
            etapa="modal",
            url=resp.url,
        )
    return html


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
        "motivo_falha": consulta.motivo,
    }


def tabela_de_modais(pedidos: Sequence[PedidoDeModal], consultas: Sequence[ConsultaDeModal]) -> pd.DataFrame:
    """Uma linha por pedido, com :data:`COLUNAS_MODAIS`; sem pedido, a tabela vazia com as mesmas colunas."""
    linhas = [linha_do_modal(p, c) for p, c in zip(pedidos, consultas, strict=True)]
    return pd.DataFrame(linhas, columns=COLUNAS_MODAIS)


def tabela_vazia(_consultas: list[object]) -> pd.DataFrame:
    """A tabela sem modal, com :data:`COLUNAS_MODAIS`: a da pasta de retomada sem item gravado."""
    return pd.DataFrame(columns=COLUNAS_MODAIS)


def baixar_modais(
    pedidos: list[PedidoDeModal],
    *,
    request_fn: RequestFn,
    sleep_time: float,
    retomada: Retomada | None = None,
) -> list[ConsultaDeModal]:
    """A consulta de cada pedido, pelo laço de itens comum (``consultar_em_lote``).

    A falha de um modal fica no motivo dele, e o lote segue; o bloqueio do WAF
    encerra o lote, e os pedidos seguintes saem ``bloqueio_anti_bot``, sem
    requisição. Com ``retomada``, cada modal vai para a pasta na posição dele
    em ``pedidos``.
    """

    def consultar(pedido: PedidoDeModal) -> ConsultaDeModal:
        def buscar(_rotulo: str) -> str:
            return baixar_modal(request_fn, pedido, sleep_time=sleep_time)

        rotulo = f"modal {pedido.tipo} de {pedido.id_documento}"
        return ConsultaDeModal(*consultar_processo(buscar, rotulo, tribunal="STM", logger=logger))

    return consultar_em_lote(
        tqdm(pedidos, desc="STM modais"),
        consultar,
        lambda motivo: ConsultaDeModal(None, motivo),
        sleep_time=sleep_time,
        retomada=retomada,
        tabela_do_item=lambda pedido, consulta: tabela_de_modais([pedido], [consulta]),
    )


def avisar_falhas_de_modais(tabela: pd.DataFrame, metodo: str) -> None:
    """Um ``UserWarning`` com os modais cuja consulta falhou."""
    falhas = [
        f"{linha.tipo} de {linha.id_documento}: {linha.motivo_falha}"
        for linha in tabela.itertuples()
        if isinstance(linha.motivo_falha, str)
    ]
    avisar_falhas(
        falhas,
        metodo,
        "consulta(s) de modal",
        "As linhas correspondentes saem com texto e html None.",
        sinal_nao_encontrado=SINAL_NAO_ENCONTRADO,
    )
