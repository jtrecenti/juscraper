"""O nome que o usuário digita levado à opção do formulário ou do catálogo do portal, com uma regra só.

Todo filtro que recebe o nome de uma opção (o relator, a classe, o órgão, o
valor de um catálogo) e manda ao portal o valor dela (o código, o bean, o
nome como o portal o escreve) passa por :class:`Opcoes`.
``tests/test_filtros_pelo_nome_gates.py`` reprova resolvedor fora daqui.
"""
from __future__ import annotations

import dataclasses
import difflib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Generic, TypeVar

from .texto import chave_de_comparacao

_V = TypeVar("_V")

#: Remissão à regra, para a ``Field(description=...)`` do filtro que passa por :class:`Opcoes` (a página de filtros
#: fica na raiz de ``docs/``, ao lado de ``api-conventions.md``).
PELO_NOME_DA_OPCAO = "[pelo nome da opção](api-conventions.md#filtros-pelo-nome-da-opcao)"

#: O limite declarado na ``Field(description=...)`` do filtro que vai ao portal como foi escrito, sem lista em que o
#: conferir. ``tests/test_filtros_pelo_nome_gates.py`` cobra um dos dois em todo filtro de texto.
SEM_CONFERENCIA = "[sem conferência do nome](api-conventions.md#filtros-sem-conferencia-do-nome)"

#: Quantos nomes parecidos a mensagem do nome desconhecido sugere.
SUGESTOES = 5
#: Semelhança mínima (:meth:`difflib.SequenceMatcher.ratio`) do nome sugerido.
SEMELHANCA_MINIMA = 0.6


def _semelhanca(chave: str, outra: str, comparar: difflib.SequenceMatcher[str], notas: dict[str, float]) -> float:
    """A maior semelhança de ``chave`` com ``outra`` inteira ou com um trecho dela de tantas palavras quantas ``chave``.

    Abaixo de :data:`SEMELHANCA_MINIMA`, devolve ``0.0``: o nome não é sugerido. ``comparar`` tem ``chave`` como a
    segunda sequência, e ``notas`` guarda a semelhança dos trechos já comparados com ela.

    O trecho acha ``"CORTE IDH - CASO LA CANTUTA VS. PERU"`` para ``"cantuta vs peru"``,
    que contra o nome inteiro fica abaixo de :data:`SEMELHANCA_MINIMA`.
    """
    n, palavras = len(chave.split()), outra.split()
    trechos = (" ".join(palavras[i : i + n]) for i in range(len(palavras) - n + 1)) if len(palavras) > n else ()
    melhor = 0.0
    for trecho in (outra, *trechos):
        if trecho not in notas:
            comparar.set_seq1(trecho)
            # As cotas rápidas descartam o trecho distante sem o ratio, que é caro
            # nos 4 mil caminhos do assunto do TJMG.
            perto = comparar.real_quick_ratio() >= SEMELHANCA_MINIMA and comparar.quick_ratio() >= SEMELHANCA_MINIMA
            notas[trecho] = comparar.ratio() if perto else 0.0
        melhor = max(melhor, notas[trecho])
    return melhor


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

    O nome casa com a opção pela :func:`~juscraper.common.texto.chave_de_comparacao`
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
        com_valor: As mensagens mostram o valor ao lado do nome, quando ele
            também vale como entrada (o ID do Sistema Interamericano do TRF3).
        completa: ``False`` quando o portal também filtra por nomes que não
            estão na lista (as facetas do TJES param em 100 nomes): o nome fora
            dela não é erro, e :meth:`grafias` diz o que dela mandar junto.
        ignora_espaco: As opções que só diferem por espaço sobrando não são
            ambíguas em :meth:`valor`: vale a sem ele. Quem liga avisa das
            demais (:meth:`com_outro_espaco`), que trazem outros documentos.
    """

    opcoes: list[Opcao[_V]]
    rotulo: str
    filtro: str
    onde: str
    chave: Callable[[str], str] = chave_de_comparacao
    por_trecho: bool = False
    dica: str = ""
    com_valor: bool = False
    completa: bool = True
    ignora_espaco: bool = False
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

        A opção alcançada por dois nomes (``"X"`` e ``"X (JD Convocado)"`` no
        TJMG) vai uma vez só.

        Raises:
            ValueError: Os nomes que não casam com opção nenhuma, todos numa
                mensagem, com os mais parecidos de cada um, ou atalho que
                alcança nomes diferentes, com eles.
        """
        nomes = [nomes] if isinstance(nomes, str) else nomes
        por_nome = [(nome, self._candidatas(nome)) for nome in nomes]
        if faltam := [nome for nome, candidatas in por_nome if not candidatas]:
            raise self._desconhecidos(faltam)
        unicas = {id(op): op for _, candidatas in por_nome for op in candidatas}
        return [op.valor for op in unicas.values()]

    def valor(self, nome: str) -> _V:
        """O valor da opção de ``nome``, para o filtro que aceita um só.

        Raises:
            ValueError: Como em :meth:`valores`, e também quando ``nome``
                casa com mais de uma opção e não é exatamente o nome de uma
                delas.
        """
        if not (candidatas := self._candidatas(nome)):
            raise self._desconhecidos([nome])
        return self._uma(nome, candidatas)

    def procurar(self, nome: str) -> _V | None:
        """O valor da opção de ``nome``, ou ``None`` quando ele não casa com nenhuma.

        Para o filtro em que o portal também aceita o texto livre (o órgão do
        TRF3): o nome fora da lista vai como veio.

        Raises:
            ValueError: ``nome`` casa com mais de uma opção, como em :meth:`valor`.
        """
        candidatas = self._candidatas(nome)
        return self._uma(nome, candidatas) if candidatas else None

    def grafias(self, nome: str) -> list[_V]:
        """Os valores de toda opção que casa com ``nome``, ou só o da que o escreve exatamente assim; vazia sem nenhuma.

        Para o portal que aceita vários nomes: a ambiguidade não recusa ``nome``.
        """
        candidatas = self._candidatas(nome)
        return [op.valor for op in candidatas if op.nome == nome] or [op.valor for op in candidatas]

    def com_outro_espaco(self, nome: str) -> list[str]:
        """Os nomes da lista que só diferem de ``nome`` por espaço sobrando (o ``"X "`` ao lado do ``"X"`` do STM)."""
        return [op.nome for op in self.opcoes if op.nome != nome and op.nome.split() == nome.split()]

    def aviso_de_busca_vazia(self, nome: str) -> str:
        """O aviso da busca que deu zero com ``nome`` fora de uma lista que não é ``completa``."""
        return (
            f"{self.rotulo}: a busca não trouxe nada, e {self.filtro} {nome!r} não está {self.onde}, que não tem "
            "todos os nomes: ele foi ao portal como veio, e pode não existir. "
            f"Os nomes mais parecidos: {self._parecidos(nome) or '(nenhum)'}."
        )

    def aviso_entre_varios(self, nome: str) -> str:
        """O aviso de ``nome`` fora de uma lista que não é ``completa``, pedido junto de outros nomes.

        Se ele não existir, a busca traz só as decisões dos outros, e o total não mostra a falta.
        """
        return (
            f"{self.rotulo}: {self.filtro} {nome!r} não está {self.onde}, que não tem todos os nomes: ele foi ao "
            "portal como veio e, se não existir, o resultado só tem os dos outros nomes pedidos. "
            f"Os nomes mais parecidos: {self._parecidos(nome) or '(nenhum)'}."
        )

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

    def _parecidos(self, nome: str) -> list[str]:
        """Até :data:`SUGESTOES` nomes parecidos com ``nome``; nenhum para o nome vazio."""
        if not (chave := self.chave(nome)):
            return []
        comparar = difflib.SequenceMatcher(None, b=chave)
        dos_trechos: dict[str, float] = {}
        notas = sorted(
            (-_semelhanca(chave, c, comparar, dos_trechos), c)
            for c in dict.fromkeys((*self._por_nome, *self._por_atalho))
        )
        parecidas = [c for nota, c in notas if -nota >= SEMELHANCA_MINIMA]
        opcoes = (op for c in parecidas for op in self._por_nome.get(c) or self._por_atalho[c])
        return list(dict.fromkeys(map(self._mostrar, opcoes)))[:SUGESTOES]

    def _desconhecidos(self, nomes: list[str]) -> ValueError:
        dica = f" {self.dica}" if self.dica else ""
        total = f"{self.onde} ({len(self.opcoes)} opções)"
        if len(nomes) == 1:
            nome, parecidos = nomes[0], self._parecidos(nomes[0])
            return ValueError(
                f"{self.rotulo}: {self.filtro} {nome!r} não está {total}. "
                f"Os nomes mais parecidos: {parecidos or '(nenhum)'}.{dica}"
            )
        cada = "; ".join(f"{nome!r}: {self._parecidos(nome) or '(nenhum)'}" for nome in nomes)
        return ValueError(
            f"{self.rotulo}: {self.filtro} {nomes!r} não estão {total}. "
            f"Os nomes mais parecidos de cada um: {cada}.{dica}"
        )

    def _uma(self, nome: str, candidatas: list[Opcao[_V]]) -> _V:
        if all(op.valor == candidatas[0].valor for op in candidatas):
            return candidatas[0].valor
        exatas = [op for op in candidatas if op.nome == nome]
        if self.ignora_espaco and not exatas and len({tuple(op.nome.split()) for op in candidatas}) == 1:
            exatas = [op for op in candidatas if op.nome == " ".join(op.nome.split())]
        if exatas and all(op.valor == exatas[0].valor for op in exatas):
            return exatas[0].valor
        raise self._ambiguo(nome, candidatas)

    def _mostrar(self, opcao: Opcao[_V]) -> str:
        return f"{opcao.valor}: {opcao.nome}" if self.com_valor else opcao.nome

    def _ambiguo(self, nome: str, candidatas: list[Opcao[_V]]) -> ValueError:
        entrada = "o nome inteiro ou o valor (antes dos dois-pontos)" if self.com_valor else "o nome inteiro"
        return ValueError(
            f"{self.rotulo}: {self.filtro} {nome!r} casa com mais de uma opção {self.onde}: "
            f"{sorted(dict.fromkeys(map(self._mostrar, candidatas)))}. Passe {entrada} de uma delas, "
            "exatamente como está lá."
        )


#: Acrescentada à ``dica`` da lista guardada em :class:`CatalogosLidos`: o nome que entrou no portal depois da
#: leitura não está nela.
_DICA_DA_LISTA_GUARDADA = "A lista é a lida na primeira busca deste raspador; para ler a atual, crie outro raspador."


class CatalogosLidos:
    """As listas de opções que um raspador lê do portal, guardadas na instância dele.

    Cada lista é lida na primeira busca que precisa dela e serve às buscas
    seguintes da mesma instância, sem outro pedido. Ela fica guardada enquanto a
    instância existir, sem validade e sem jeito de limpar: para a lista nova,
    crie outro raspador, como diz a ``dica`` da lista guardada. A leitura que
    falha não fica guardada; a busca seguinte a repete.
    """

    def __init__(self) -> None:
        """Começa sem nenhuma lista lida."""
        self._lidas: dict[str | tuple[str, str], Opcoes] = {}

    def ler(self, chave: str, ler: Callable[[], Opcoes[_V]]) -> Opcoes[_V]:
        """A lista guardada em ``chave``; na primeira vez, a que ``ler()`` devolve, guardada com a dica dela."""
        if chave not in self._lidas:
            self._guardar(chave, ler())
        return self._lidas[chave]

    def ler_do_conjunto(self, conjunto: str, filtro: str, ler: Callable[[], Mapping[str, Opcoes]]) -> Opcoes:
        """A lista de ``filtro`` no ``conjunto`` que o portal manda numa resposta só.

        Na primeira vez, ``ler()`` devolve as listas de todos os filtros, e todas ficam guardadas: a busca seguinte
        com outro filtro do conjunto não a pede de novo. A que vier vazia não fica guardada, e só interessa a quem a
        pediu: a de outro filtro não derruba a busca.
        """
        if (conjunto, filtro) not in self._lidas:
            listas = ler()
            for nome, opcoes in listas.items():
                if opcoes.opcoes:
                    self._guardar((conjunto, nome), opcoes)
            if not listas[filtro].opcoes:
                return listas[filtro]
        return self._lidas[conjunto, filtro]

    def _guardar(self, chave: str | tuple[str, str], opcoes: Opcoes) -> None:
        self._lidas[chave] = dataclasses.replace(opcoes, dica=f"{opcoes.dica} {_DICA_DA_LISTA_GUARDADA}".strip())
