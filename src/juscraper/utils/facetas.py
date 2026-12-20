"""Partição de uma busca pelas facetas que o portal devolve: as contagens por valor de outro filtro.

Quando a busca de um dia passa do que o portal entrega, a coleta a restringe
por outro filtro (relator, órgão, classe...) até cada pedaço caber, com as
contagens que a própria resposta traz. Dois portais fazem isso: o eproc do
TJSP (``courts/tjsp/eproc/coleta.py``), que parte o dia acima de 100, e o TJPA
(``courts/tjpa/subdivisao.py``), que parte o dia acima de 10.000 (01/01/1970).
Cada um lê as facetas da sua resposta e escolhe, aqui, o critério que parte o
pedaço, o que fica fora dele e a conferência do pedaço filtrado contra a
faceta (``paginacao.md`` > **Subdivisão do dia em listas**).
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from juscraper.core.exceptions import PaginaInesperadaError


class FacetaQueNaoFechaError(PaginaInesperadaError):
    """O pedaço filtrado por uma faceta trouxe outro total que o dela: o portal deixou de aplicar o filtro."""


@dataclass(frozen=True)
class Faceta:
    """As contagens de um filtro no pedaço: quantos resultados dele tem cada valor.

    Attributes:
        campo: O filtro que o valor restringe, como o pedaço o guarda.
        contagens: Valor do filtro -> resultados do pedaço com ele.
        completa: Se a faceta cobre o pedaço inteiro. ``False`` quando ela pode
            ter deixado resultados de fora: valores cortados no limite da
            faceta (TJPA) ou contagens que não somam o total (eproc).
    """

    campo: str
    contagens: dict[str, int]
    completa: bool

    @property
    def valores(self) -> dict[str, int]:
        """Os valores com algum resultado: os que viram pedaço."""
        return {valor: n for valor, n in self.contagens.items() if n > 0}

    def fora(self, total: int | None) -> int | None:
        """Quantos dos ``total`` resultados do pedaço nenhum valor alcança; ``None`` quando não se sabe.

        Sem ``total``, a faceta completa não deixa nada de fora, e a
        incompleta deixa um número desconhecido.
        """
        if total is not None:
            return max(total - sum(self.valores.values()), 0)
        return 0 if self.completa else None


def escolher_faceta(facetas: Iterable[Faceta], usados: Collection[str], *, aceitar_incompleta: bool) -> Faceta | None:
    """A faceta que parte o pedaço, ou ``None`` quando nenhuma parte.

    Candidata é a faceta de um campo que o pedaço ainda não filtra
    (``usados``) com dois valores ou mais. Vence a primeira completa, na ordem
    de ``facetas``; sem ela, a primeira candidata, se ``aceitar_incompleta``
    (o que ela não alcança vai para o aviso, por :meth:`Faceta.fora`).

    Args:
        facetas: As facetas do pedaço, na ordem em que a coleta as tenta.
        usados: Os campos que o pedaço já filtra.
        aceitar_incompleta: Se a faceta incompleta parte o pedaço quando não há completa.
    """
    candidatas = [faceta for faceta in facetas if faceta.campo not in usados and len(faceta.valores) > 1]
    completa = next((faceta for faceta in candidatas if faceta.completa), None)
    if completa is not None or not aceitar_incompleta:
        return completa
    return candidatas[0] if candidatas else None


def conferir_pedaco(  # noqa: PLR0913 - o pedaço, as duas contagens, a tolerância e o contexto do erro
    pedaco: str,
    esperado: int,
    total: int,
    *,
    tribunal: str,
    itens: str,
    teto: int | None = None,
    url: str | None = None,
) -> None:
    """Levanta :class:`FacetaQueNaoFechaError` se o pedaço filtrado pela faceta não trouxe o que ela contou.

    Sem ``teto``, o total tem de ser o da faceta: os dois foram contados no
    mesmo momento (eproc). Com ``teto``, a faceta foi contada antes de uma
    coleta longa, e o índice muda nesse meio: levanta só quando o pedaço
    chega ao teto ou volta vazio com a faceta contando algum, os dois sinais
    de que o filtro deixou de valer (TJPA).

    Args:
        pedaco: O pedaço, como as mensagens o chamam.
        esperado: O que a faceta contou.
        total: O que a busca filtrada trouxe.
        tribunal: Sigla, para a mensagem e o erro.
        itens: O que a busca lista ("decisões").
        teto: Quantos resultados o portal entrega de uma busca; ``None`` exige a igualdade.
        url: Endereço da busca, para o erro.
    """
    fecha = total == esperado if teto is None else total < teto and not (total == 0 and esperado > 0)
    if not fecha:
        raise FacetaQueNaoFechaError(
            f"{tribunal}: a faceta contou {esperado} {itens} para {pedaco}, e a busca filtrada por ela trouxe "
            f"{total}: o portal pode ter deixado de aplicar o filtro. Repita a chamada.",
            tribunal=tribunal, etapa="divisão por faceta", pagina=1, url=url,
        )
