"""O nome que o usuário digita levado à opção do formulário ou do catálogo do portal, com uma regra só.

Todo filtro que recebe o nome de uma opção (o relator, a classe, o órgão, o
valor de um catálogo) e manda ao portal o valor dela (o código, o bean, o
nome como o portal o escreve) passa por :class:`Opcoes`. A regra está em
``docs/_dev/schemas.md`` > **Filtros pelo nome da opção**, e
``tests/test_filtros_pelo_nome_gates.py`` reprova resolvedor fora daqui.
"""
from __future__ import annotations

import difflib
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from .texto import chave_de_comparacao

_V = TypeVar("_V")

#: Quantos nomes parecidos a mensagem do nome desconhecido sugere.
SUGESTOES = 5
#: Semelhança mínima (:meth:`difflib.SequenceMatcher.ratio`) do nome sugerido.
SEMELHANCA_MINIMA = 0.6


def _semelhanca(chave: str, outra: str) -> float:
    """A maior semelhança de ``chave`` com ``outra`` inteira ou com um trecho dela de tantas palavras quantas ``chave``.

    O trecho acha ``"CORTE IDH - CASO LA CANTUTA VS. PERU"`` para ``"cantuta vs peru"``,
    que contra o nome inteiro fica abaixo de :data:`SEMELHANCA_MINIMA`.
    """
    n, palavras = len(chave.split()), outra.split()
    trechos = (" ".join(palavras[i : i + n]) for i in range(max(len(palavras) - n + 1, 1)))
    return max(difflib.SequenceMatcher(None, chave, trecho).ratio() for trecho in (outra, *trechos))


@dataclass(frozen=True)
class Opcao(Generic[_V]):
    """Uma opção da lista: o nome que o portal mostra e o valor que vai na busca.

    Attributes:
        nome: O nome como o portal o escreve.
        valor: O que vai ao portal (o código da opção, o nome como o portal o
            filtra).
        apelidos: Outros nomes da mesma opção, que casam como o próprio nome
            (o nome indexado do órgão do TRF3, o relator do TJMG sem o
            ``"(JD Convocado)"``): o apelido de uma opção igual ao nome de
            outra leva as duas.
        atalhos: Formas curtas, que só valem quando apontam para um nome só (o
            último nível do caminho do assunto do TJMG).
    """

    nome: str
    valor: _V
    apelidos: tuple[str, ...] = ()
    atalhos: tuple[str, ...] = ()


@dataclass
class Opcoes(Generic[_V]):
    """As opções de um filtro e a regra que leva o nome digitado ao valor de cada uma.

    O nome casa com a opção pela :func:`~juscraper.utils.texto.chave_de_comparacao`
    (sem acento, sem caixa e com os espaços juntados), na ordem:

    1. o nome ou um apelido da opção: as opções com a mesma chave vão juntas
       (as grafias ``"Responsabilidade Fiscal"`` e ``"Responsabilidade
       fiscal"``, o relator ``"X"`` e ``"X (JD Convocado)"``);
    2. um atalho, ou, com ``por_trecho``, um trecho do nome: vale quando as
       opções que ele alcança têm um nome só; com nomes diferentes, levanta
       ``ValueError`` com eles.

    O nome que não casa levanta ``ValueError`` com os nomes mais parecidos
    (:data:`SUGESTOES`). Quem resolve o nome lê as opções antes de qualquer
    pedido caro (o captcha do TJMG) ou no schema, quando o catálogo é fixo.

    Attributes:
        opcoes: As opções da lista.
        rotulo: Quem fala na mensagem (``"TJMG cjsg"``).
        filtro: O nome do filtro (``"relator"``).
        onde: Onde estão as opções, com a preposição (``"no formulário"``,
            ``"no catálogo do portal"``).
        chave: A chave de comparação; outra que não a comum só quando o
            portal escreve o mesmo nome de dois jeitos (o ``"1a. seção"`` do
            órgão do TRF3).
        por_trecho: Aceita trecho do nome (o caso do Sistema Interamericano
            do TRF3), com a regra do atalho.
        dica: Frase que fecha a mensagem do nome desconhecido (o que fazer
            quando o valor não está na lista).
    """

    opcoes: list[Opcao[_V]]
    rotulo: str
    filtro: str
    onde: str
    chave: Callable[[str], str] = chave_de_comparacao
    por_trecho: bool = False
    dica: str = ""
    _por_nome: dict[str, list[Opcao[_V]]] = field(init=False, repr=False, default_factory=dict)
    _por_atalho: dict[str, list[Opcao[_V]]] = field(init=False, repr=False, default_factory=dict)

    def __post_init__(self) -> None:
        """Indexa as opções pela chave do nome e dos apelidos, e pela dos atalhos."""
        for opcao in self.opcoes:
            for nome in dict.fromkeys(self.chave(n) for n in (opcao.nome, *opcao.apelidos)):
                self._por_nome.setdefault(nome, []).append(opcao)
            for atalho in dict.fromkeys(self.chave(a) for a in opcao.atalhos):
                self._por_atalho.setdefault(atalho, []).append(opcao)

    def valores(self, nomes: str | Sequence[str]) -> list[_V]:
        """Os valores das opções de cada nome, na ordem dos nomes, para o filtro que aceita vários.

        Raises:
            ValueError: Um nome que não casa com opção nenhuma, com os mais
                parecidos, ou atalho que alcança nomes diferentes, com eles.
        """
        nomes = [nomes] if isinstance(nomes, str) else nomes
        return [opcao.valor for nome in nomes for opcao in self._exigir(nome)]

    def valor(self, nome: str) -> _V:
        """O valor da opção de ``nome``, para o filtro que aceita um só.

        Raises:
            ValueError: Como em :meth:`valores`, e também quando ``nome``
                casa com mais de uma opção e não é exatamente o nome de uma
                delas.
        """
        return self._uma(nome, self._exigir(nome))

    def procurar(self, nome: str) -> _V | None:
        """O valor da opção de ``nome``, ou ``None`` quando ele não casa com nenhuma.

        Para o filtro em que o portal também aceita o texto livre (o órgão do
        TRF3): o nome fora da lista vai como veio.

        Raises:
            ValueError: ``nome`` casa com mais de uma opção, como em :meth:`valor`.
        """
        candidatas = self._candidatas(nome)
        return self._uma(nome, candidatas) if candidatas else None

    def _candidatas(self, nome: str) -> list[Opcao[_V]]:
        chave = self.chave(nome)
        if pelo_nome := self._por_nome.get(chave):
            return pelo_nome
        curtas = self._por_atalho.get(chave, [])
        if not curtas and self.por_trecho and chave:
            curtas = [op for op in self.opcoes if any(chave in self.chave(n) for n in (op.nome, *op.apelidos))]
        if len({self.chave(op.nome) for op in curtas}) > 1:
            raise self._ambiguo(nome, curtas)
        return curtas

    def _exigir(self, nome: str) -> list[Opcao[_V]]:
        if candidatas := self._candidatas(nome):
            return candidatas
        chave = self.chave(nome)
        notas = sorted((-_semelhanca(chave, c), c) for c in (*self._por_nome, *self._por_atalho))
        parecidas = [c for nota, c in notas if -nota >= SEMELHANCA_MINIMA]
        nomes = dict.fromkeys(op.nome for c in parecidas for op in self._por_nome.get(c) or self._por_atalho[c])
        dica = f" {self.dica}" if self.dica else ""
        raise ValueError(
            f"{self.rotulo}: {self.filtro} {nome!r} não está {self.onde} ({len(self.opcoes)} opções). "
            f"Os nomes mais parecidos: {list(nomes)[:SUGESTOES] or '(nenhum)'}.{dica}"
        )

    def _uma(self, nome: str, candidatas: list[Opcao[_V]]) -> _V:
        if len(candidatas) == 1:
            return candidatas[0].valor
        exatas = [op for op in candidatas if op.nome == nome]
        if len(exatas) == 1:
            return exatas[0].valor
        raise self._ambiguo(nome, candidatas)

    def _ambiguo(self, nome: str, candidatas: list[Opcao[_V]]) -> ValueError:
        return ValueError(
            f"{self.rotulo}: {self.filtro} {nome!r} casa com mais de uma opção {self.onde}: "
            f"{sorted(dict.fromkeys(op.nome for op in candidatas))}. Passe o nome inteiro de uma delas, "
            "exatamente como está lá."
        )
