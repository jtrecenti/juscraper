"""Conferência de cada resposta antes da leitura: tipo da página, itens, repetição e avanço do cursor."""
from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, NamedTuple, TypeVar

from ...core.exceptions import HtmlForaDosLimitesError, PaginaInesperadaError
from .contagem import exigir_pagina_cheia

#: O que o gancho ``itens_da_pagina`` lê numa página: quantos itens ela traz e o identificador de cada um.
ItensDaPagina = tuple[int, Iterable[Hashable]]

#: A chave do item sem identificador: não conta como vista nem como repetida (na página, no repasse, na divisão).
SEM_IDENTIFICADOR: frozenset[Hashable] = frozenset({None, ""})

_Resposta = TypeVar("_Resposta")


class PaginaEsperada(NamedTuple):
    """A página que uma etapa espera e o sinal que a reconhece, para :func:`exigir_pagina`.

    Declarada uma vez no módulo do tribunal, como :class:`AvisoVazio`: o
    reconhecimento é do tribunal, nunca de um ``if tribunal == "X"`` no
    helper.

    Attributes:
        tribunal: Sigla do tribunal, que abre a mensagem.
        etapa: Onde a conferência acontece (``"cjsg"``,
            ``"passo 3: escolha do tipo"``).
        reconhece: Diz se a resposta é a página esperada, por um sinal dela
            (um seletor, a URL, uma chave); valor verdadeiro aceita.
        descricao: A página esperada, para a mensagem (``"a lista de
            resultados"``).
        motivo: O que a resposta traz no lugar, ou o que fazer, para a
            mensagem.
    """

    tribunal: str
    etapa: str
    reconhece: Callable[[Any], object]
    descricao: str = "a página esperada"
    motivo: str | None = None


def exigir_pagina(
    resposta: _Resposta, esperada: PaginaEsperada, *, pagina: int | None = None, url: str | None = None
) -> _Resposta:
    """Devolve ``resposta`` se ``esperada`` a reconhece; senão levanta :class:`PaginaInesperadaError`.

    Toda resposta é conferida como a página esperada antes de se ler algo
    dela: o portal responde 200 também com o formulário, a sessão expirada,
    a manutenção ou a etapa anterior do fluxo, e o parser que lê essa página
    não acha linha nenhuma e devolve a mesma tabela vazia de uma busca sem
    resultados. Vale para cada etapa de um fluxo (escolha de tipo, ViewState)
    e para a página de resultados de cada laço.

    Args:
        resposta: O que o tribunal recebeu (HTML, ``Response``, ``Tag``, JSON).
        esperada: A página esperada e o sinal que a reconhece.
        pagina: Página da busca, guardada no erro.
        url: Endereço da resposta, para a mensagem e o erro (``resp.url``).

    Returns:
        A própria ``resposta``, para encadear (``html = exigir_pagina(resp.text, _LISTA)``).

    Raises:
        PaginaInesperadaError: Quando ``esperada.reconhece(resposta)`` é falso.
        HtmlForaDosLimitesError: Quando o HTML passa dos limites da leitura,
            com o contexto da página, que a leitura não conhece.
    """
    origem = f" de {url}" if url else ""
    try:
        reconhecida = esperada.reconhece(resposta)
    except HtmlForaDosLimitesError as exc:
        raise HtmlForaDosLimitesError(
            f"{esperada.tribunal} {esperada.etapa}: a resposta{origem} foi recusada na leitura: {exc}",
            tribunal=esperada.tribunal,
            etapa=esperada.etapa,
            pagina=pagina,
            url=url,
        ) from exc
    if reconhecida:
        return resposta
    detalhe = f": {esperada.motivo}" if esperada.motivo else ""
    raise PaginaInesperadaError(
        f"{esperada.tribunal} {esperada.etapa}: a resposta{origem} não é {esperada.descricao}{detalhe}.",
        tribunal=esperada.tribunal,
        etapa=esperada.etapa,
        pagina=pagina,
        url=url,
    )


@dataclass
class ConferenciaDePaginas:
    """Confere as páginas de uma busca: de resultados, com item se estão no total, sem repetir outra.

    É a conferência de :func:`baixar_paginas_pedidas`, para o raspador com
    laço próprio: crie uma por busca, preencha o total quando o ler e chame
    :meth:`conferir` a cada página. O laço mantém o próprio contrato de falha
    (o ``ColetaParcialError`` com as páginas anteriores embrulha o erro daqui
    como embrulha a falha HTTP). Exigir ao menos um item, e não a página
    cheia, mantém válidas a última página e as tabelas que paginam em ritmos
    diferentes; só a página 1 de uma busca de várias páginas, com
    ``resultados_por_pagina``, tem de vir cheia.

    Attributes:
        tribunal: Sigla do tribunal, que abre a mensagem.
        n_pags: Total de páginas da busca, quando conhecido.
        n_resultados: Total de resultados da busca, quando conhecido. Com
            ele, a regra vale também para a página 1 de uma busca de página
            única: ``0`` itens só com ``n_resultados == 0``. Sem ele, a página
            1 de uma busca de página única pode ser a busca vazia, e só
            ``n_pags > 1`` obriga a trazer item.
        itens: O que se conta, para a mensagem (``"documentos"``).
        resultados_por_pagina: O tamanho de página com que ``n_pags`` foi
            calculado. Com ele e ``n_pags``, a página 1 de uma busca de várias
            páginas tem de trazer exatamente esse número de itens
            (:func:`~juscraper.utils.pagination.exigir_pagina_cheia`).
    """

    tribunal: str
    n_pags: int | None = None
    n_resultados: int | None = None
    itens: str = "resultados"
    resultados_por_pagina: int | None = None
    _vistas: dict[frozenset[Hashable], int] = field(default_factory=dict, init=False, repr=False)

    def _dentro_do_total(self, pagina: int) -> bool:
        if self.n_pags is not None and pagina > self.n_pags:
            return False
        if self.n_resultados is not None:
            return self.n_resultados > 0
        return self.n_pags is not None and self.n_pags > 1

    def conferir(
        self, pagina: int, n_itens: int | None, *, chaves: Iterable[Hashable] = (), url: str | None = None
    ) -> None:
        """Levanta se a página não é de resultados, vem sem item dentro do total ou repete outra.

        Args:
            pagina: Número da página (1-based).
            n_itens: Itens que o tribunal contou na página; ``None`` quando a
                resposta não é página de resultados nem o aviso de busca
                vazia, que conta ``0``.
            chaves: Identificadores dos itens da página (número do processo,
                id do documento). A página com o mesmo conjunto de uma já
                conferida levanta; itens em comum, não, porque a ordem instável
                do portal empurra item de uma página para a seguinte. ``None``
                e ``""`` (item sem o identificador) não contam: senão, toda
                página de itens sem id repetiria ``{None}``.
            url: Endereço da resposta, para a mensagem.

        Raises:
            PaginaInesperadaError: ``n_itens`` é ``None``; ``n_itens`` é ``0``
                numa página dentro do total; a página 1 de uma busca de várias
                páginas não traz ``resultados_por_pagina`` itens; ou as
                ``chaves`` são as de uma página anterior.
        """
        origem = f" ({url})" if url else ""
        prefixo = f"{self.tribunal}: a página {pagina} da busca"
        erro: dict[str, Any] = {"tribunal": self.tribunal, "etapa": "paginação", "pagina": pagina, "url": url}
        if n_itens is None:
            raise PaginaInesperadaError(
                f"{prefixo} veio sem {self.itens}{origem}: a resposta não é uma página de resultados.", **erro
            )
        if n_itens == 0 and self._dentro_do_total(pagina):
            dentro = (
                f"a busca tem {self.n_resultados} resultados"
                if self.n_resultados
                else f"está dentro do total de {self.n_pags} páginas"
            )
            raise PaginaInesperadaError(
                f"{prefixo} veio sem {self.itens}{origem}, mas deveria trazer {self.itens}, porque {dentro}.", **erro
            )
        if pagina == 1 and self.resultados_por_pagina is not None and self.n_pags is not None:
            exigir_pagina_cheia(
                self.n_pags, n_itens, resultados_por_pagina=self.resultados_por_pagina, tribunal=self.tribunal, url=url
            )
        conjunto = frozenset(chaves) - SEM_IDENTIFICADOR
        if conjunto and (repetida := self._vistas.setdefault(conjunto, pagina)) != pagina:
            raise PaginaInesperadaError(
                f"{prefixo}{origem} repete os itens da página {repetida}; o portal ignorou o pedido de página.", **erro
            )

    def registrar(self, pagina: int, chaves: Iterable[Hashable]) -> None:
        """Guarda as chaves de uma página conferida antes, sem conferi-la de novo.

        É a página gravada numa sessão anterior da retomada: conferida quando
        chegou, com o total de então, ela entra só na conferência de repetição
        das páginas novas.
        """
        conjunto = frozenset(chaves) - SEM_IDENTIFICADOR
        if conjunto:
            self._vistas.setdefault(conjunto, pagina)

    def conferir_itens(self, pagina: int, lidos: ItensDaPagina | None, *, url: str | None = None) -> None:
        """:meth:`conferir` com o que o gancho ``itens_da_pagina`` leu: ``(n_itens, chaves)``, ou ``None`` sem a lista.

        Raises:
            PaginaInesperadaError: Nos casos de :meth:`conferir`.
        """
        n_itens, chaves = (None, ()) if lidos is None else lidos
        self.conferir(pagina, n_itens, chaves=chaves, url=url)


def exigir_avanco_do_cursor(
    atual: Sequence[Any] | None,
    seguinte: Sequence[Any] | None,
    *,
    tribunal: str,
    pagina: int,
    crescente: bool = False,
) -> None:
    """Levanta se a página pedida com o cursor ``atual`` devolve um cursor ``seguinte`` que não avança.

    É a conferência do laço de cursor (``search_after``, ``searchAfter``): o
    portal que ignora o cursor devolve a mesma página, com o cursor enviado,
    e sem ``paginas`` o laço a pediria sem fim. Comparar só com o cursor da
    requisição não guarda nada da coleta. Chame a cada resposta, antes de
    guardar as linhas dela.

    Args:
        atual: O cursor enviado; ``None`` na primeira requisição, que não é
            conferida.
        seguinte: O cursor devolvido para a página seguinte; ``None`` no fim
            da busca e na página vazia, que encerra o laço e não é conferida.
        tribunal: Sigla do tribunal ou agregador, que abre a mensagem.
        pagina: Número da página da busca (1-based), guardado no erro.
        crescente: O raspador manda ordenar pelo próprio cursor, em ordem
            crescente, e ``seguinte`` tem de vir depois de ``atual``: pega
            também a requisição de ``size`` menor que recomeça do início.
            Valores que não se comparam (``None`` ao lado de ``str``) ficam
            só com a igualdade.

    Raises:
        PaginaInesperadaError: Quando ``seguinte`` é igual a ``atual`` ou, com
            ``crescente``, vem antes dele.
    """
    if atual is None or seguinte is None:
        return
    atual, seguinte = list(atual), list(seguinte)
    if seguinte == atual:
        problema = "devolveu o mesmo cursor da requisição"
    elif crescente and _vem_antes(seguinte, atual):
        problema = f"devolveu um cursor anterior ao da requisição ({atual!r})"
    else:
        return
    raise PaginaInesperadaError(
        f"{tribunal}: a página {pagina} da busca {problema}: {seguinte!r}; "
        "o portal ignorou o cursor, e a página repetiria uma anterior.",
        tribunal=tribunal,
        etapa="paginação",
        pagina=pagina,
    )


def _vem_antes(seguinte: list[Any], atual: list[Any]) -> bool:
    """``seguinte < atual``; ``False`` quando os valores não se comparam."""
    try:
        return seguinte < atual
    except TypeError:
        return False
