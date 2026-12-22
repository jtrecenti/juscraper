"""Registro do gate de comportamento da conferência de páginas.

Cada raspador declara, em ``tests/<sigla>/_conferencia.py``, a tupla ``CASOS``
de :class:`CasoDeConferencia`: um sample real, uma mutação em memória que tira
dele a contagem (ou troca a lista de itens por uma página de erro) e a função
de contagem ou de download que recebe a resposta. O gate
(``tests/test_conferencia_de_paginas_comportamento.py``) roda cada caso duas
vezes: com o sample como veio, sem erro, e com a mutação, que tem de levantar
``PaginaInesperadaError``. O caso ``pagina_cheia`` tira um item da página 1
de uma busca de várias páginas: o sample como veio prova que ela vem cheia no
tamanho de página do raspador, e a mutação, que o raspador confere esse
tamanho (``exigir_pagina_cheia``). Pega o que o gate de AST
(``tests/test_conferencia_de_paginas_gates.py``) não vê: ``max(n, 1)``,
``try/except`` que devolve 1, ``getattr(r, "total", 0)``, ``or default``.

O registro fica na pasta do tribunal para que sessões paralelas acrescentem
entradas sem mexer no mesmo arquivo.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.http import RequestFn
from juscraper.utils.pagination import RespostaJson
from tests._helpers import load_sample, load_sample_bytes, trocar_todas


@dataclass(frozen=True)
class CasoDeConferencia:
    """Um caso do gate de comportamento.

    Attributes:
        nome: O que a mutação tira (``"sem itemCount"``,
            ``"página 2 sem a lista de decisões"``).
        carregar: Lê o sample real (``str``, ``bytes`` ou JSON decodificado).
        mutar: Recebe uma cópia do sample e devolve a resposta sem a contagem,
            ou com a lista de itens trocada por página de erro.
        executar: Passa a resposta pela função de contagem ou pelo download
            (com :func:`responder`); com o sample real, não levanta.
        erro: O que a resposta mutada levanta. ``PaginaInesperadaError`` é a
            regra; ``ValueError`` só para o raspador que ainda levanta o erro
            antigo (pendência registrada no próprio caso).
        pagina_cheia: O caso tira um item da página 1 de uma busca de várias
            páginas (:func:`um_item_a_menos`, :func:`trocar_o_ultimo`), e a
            mutação tem de levantar por ela não vir cheia. Todo raspador que
            divide a contagem por um tamanho de página tem um, salvo em
            ``EXCECOES_PAGINA_CHEIA`` do gate.
    """

    nome: str
    carregar: Callable[[], Any]
    mutar: Callable[[Any], Any]
    executar: Callable[[Any], object]
    erro: type[Exception] = PaginaInesperadaError
    pagina_cheia: bool = False


class RespostaFalsa:
    """O que os downloads leem de ``requests.Response``: corpo, codificação e a detectada, ``json()``, cookies, 200."""

    status_code = 200
    apparent_encoding = "utf-8"

    def __init__(self, corpo: str | bytes | dict | list, headers: dict[str, str] | None = None) -> None:
        if isinstance(corpo, dict | list):
            corpo = json.dumps(corpo, ensure_ascii=False)
        self.content = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.encoding: str | None = "utf-8"
        self.headers: dict[str, str] = dict(headers or {})
        self.cookies = {"XSRF-TOKEN": "token-falso"}
        self.url = "https://portal.invalid/busca"

    @property
    def text(self) -> str:
        """O corpo decodificado na ``encoding`` atual, como em ``requests``."""
        return self.content.decode(self.encoding or "utf-8")

    def json(self) -> Any:
        """O corpo como JSON."""
        return json.loads(self.content)

    def raise_for_status(self) -> None:
        """Sempre 200."""


def responder(*corpos: str | bytes | dict | list | RespostaFalsa) -> RequestFn:
    """Um ``request_fn`` que devolve ``corpos`` em ordem, um por pedido; pedido a mais é erro do caso.

    A ``RespostaFalsa`` já montada (com cabeçalhos, como a contagem do TJPE) vai como está.
    """
    fila = list(corpos)

    def request_fn(_metodo: str, _url: str, **_kwargs: Any) -> RespostaFalsa:
        if not fila:
            raise AssertionError("o download fez mais pedidos que as respostas do caso")
        corpo = fila.pop(0)
        return corpo if isinstance(corpo, RespostaFalsa) else RespostaFalsa(corpo)

    return cast("RequestFn", request_fn)


def json_do_sample(sigla: str, caminho: str) -> Callable[[], Any]:
    """Leitor do sample JSON ``tests/<sigla>/samples/<caminho>``."""
    return lambda: json.loads(load_sample(sigla, caminho))


def bytes_do_sample(sigla: str, caminho: str) -> Callable[[], bytes]:
    """Leitor do sample ``tests/<sigla>/samples/<caminho>`` em bytes (HTML em latin-1, por exemplo)."""
    return lambda: load_sample_bytes(sigla, caminho)


def texto_do_sample(sigla: str, caminho: str) -> Callable[[], str]:
    """Leitor do sample ``tests/<sigla>/samples/<caminho>`` em UTF-8."""
    return lambda: load_sample(sigla, caminho)


def sem_chave(*caminho: str | int) -> Callable[[Any], Any]:
    """Mutação que apaga a última chave do ``caminho`` no JSON (a contagem ou a lista de itens)."""

    def mutar(dados: Any) -> Any:
        alvo = dados
        for passo in caminho[:-1]:
            alvo = alvo[passo]
        del alvo[caminho[-1]]
        return dados

    return mutar


def lista_vazia(*caminho: str | int) -> Callable[[Any], Any]:
    """Mutação que esvazia a lista de itens no fim do ``caminho`` do JSON, mantendo a contagem."""

    def mutar(dados: Any) -> Any:
        alvo = dados
        for passo in caminho[:-1]:
            alvo = alvo[passo]
        alvo[caminho[-1]] = []
        return dados

    return mutar


def um_item_a_menos(*caminho: str | int) -> Callable[[Any], Any]:
    """Mutação que tira o último item da lista no fim do ``caminho`` do JSON, mantendo a contagem."""

    def mutar(dados: Any) -> Any:
        alvo = dados
        for passo in caminho:
            alvo = alvo[passo]
        alvo.pop()
        return dados

    return mutar


def casos_json(
    sigla: str, resposta: RespostaJson, baixar: Callable[..., object]
) -> tuple[CasoDeConferencia, CasoDeConferencia, CasoDeConferencia]:
    """Os três casos de um portal JSON paginado: a página 1 sem a contagem, a 2 sem a lista e a 1 sem um item.

    Os caminhos saem de ``resposta``, o ``_RESPOSTA`` do módulo de download, e
    os samples são ``cjsg/results_normal_page_01.json`` e ``_02.json``.
    ``baixar(*respostas, paginas=)`` roda o download com ``responder(*respostas)``.
    """
    pagina_1 = json_do_sample(sigla, "cjsg/results_normal_page_01.json")
    return (
        CasoDeConferencia(
            f"sem {'.'.join(map(str, resposta.total))}",
            pagina_1,
            sem_chave(*resposta.total),
            lambda resposta_1: baixar(resposta_1, paginas=[1]),
        ),
        CasoDeConferencia(
            f"página 2 sem a lista {'.'.join(map(str, resposta.itens))}",
            json_do_sample(sigla, "cjsg/results_normal_page_02.json"),
            sem_chave(*resposta.itens),
            lambda resposta_2: baixar(pagina_1(), resposta_2, paginas=[1, 2]),
        ),
        CasoDeConferencia(
            f"página 1 com um item a menos em {'.'.join(map(str, resposta.itens))}",
            pagina_1,
            um_item_a_menos(*resposta.itens),
            lambda resposta_1: baixar(resposta_1, paginas=[1]),
            pagina_cheia=True,
        ),
    )


def mutacao_que_troca(antes: str | bytes, depois: str | bytes) -> Callable[[Any], Any]:
    """Mutação que troca um trecho do HTML (o rótulo da contagem, a marca de cada item).

    Devolve a função que o caso aplica ao sample, e não o texto trocado como
    :func:`tests._helpers.trocar`; a troca é a de :func:`tests._helpers.trocar_todas`,
    que reprova se o trecho sumir do sample.
    """

    def mutar(html: Any) -> Any:
        return trocar_todas(html, antes, depois)

    return mutar


def trocar_o_ultimo(antes: str | bytes, depois: str | bytes) -> Callable[[Any], Any]:
    """Mutação que troca só a última ocorrência do trecho: com a marca de cada item, a página fica com um a menos."""

    def mutar(html: Any) -> Any:
        inicio, _, fim = html.rpartition(antes)
        return inicio + depois + fim

    return mutar
