"""As passadas pelas páginas de uma lista: o motor comum do laço de páginas e da divisão por data.

Cada página é pedida, conferida, perde os itens que já vieram e vai para a memória ou para a pasta de ``retomada=``.
O portal sem ordem estável, que repete um item e deixa outro de fora, entrega numa passada só menos itens distintos
que o total: com :class:`Repasse`, as páginas são pedidas de novo, até ``passadas`` vezes, e só os itens que faltam
ficam. Na pasta, as páginas da passada ``k`` ficam numeradas depois das da anterior (``k * n_pags + pagina``).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from tqdm import tqdm

from ...common.avisos import avisar
from ...core.failures import descrever_erro
from .chaves import ChavesDaDivisao, PaginaGravada, chaves_canonicas
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .retomada import ExtrasDaUnidade

if TYPE_CHECKING:
    import pandas as pd

    from .retomada import Retomada

_Pagina = TypeVar("_Pagina")


@dataclass(frozen=True)
class Repasse:
    """O repasse de :func:`~juscraper.utils.pagination.baixar_paginas_pedidas`: até ``passadas`` passadas extras.

    Attributes:
        passadas: O máximo de passadas extras; ``0`` só tira os itens que uma lista anterior já trouxe.
        lista: Lê a lista, mutável, dos itens de uma página.
        aviso: A classe do aviso de quando faltam itens depois das passadas.
    """

    passadas: int
    lista: Callable[[Any], list | None]
    aviso: type[Warning] = UserWarning


def repasse_pendente(gravadas: Mapping[int, PaginaGravada], n_pags: int, total: int, repassadas: int) -> bool:
    """Se falta passada extra: as páginas da passada ``k`` ficam gravadas de ``k * n_pags + 1`` a ``(k + 1) * n_pags``.

    A coleta está completa quando a passada seguinte não precisa vir (``ChavesDaDivisao.encerra``) ou quando todas
    as ``repassadas`` passadas extras estão na pasta.
    """
    vistas = ChavesDaDivisao()
    vistas.semear(gravadas, n_pags)
    for passada in range(repassadas + 1):
        if any(passada * n_pags + pagina not in gravadas for pagina in range(1, n_pags + 1)):
            return True
        if vistas.encerra(passada + 1, total):
            return False
    return False


@dataclass(kw_only=True)
class PassadasPelasPaginas(Generic[_Pagina]):
    """Uma lista de ``conferencia.n_pags`` páginas em download.

    Attributes:
        pedir: Pede a página, com a pausa da coleta.
        conferencia: A conferência da passada em curso; cada passada extra começa uma, sem as páginas vistas.
        itens_da_pagina: Lê ``(n_itens, chaves)`` de uma página; ``None`` não confere nem tira itens.
        ler: Lê páginas na tabela que vai para a pasta.
        baixadas: Onde ficam as páginas da coleta sem ``retomada``.
        retomada: A pasta da coleta retomável.
        parte: A parte da pasta em que as páginas ficam.
        gravadas: As páginas que a pasta já tem.
        repasse: As passadas extras e a leitura da lista mutável; ``None`` deixa os itens como vieram.
        chaves: As chaves já vistas, comuns às listas da mesma coleta.
        onde: A lista, para o aviso do que faltou.
        datas: O intervalo da lista, para a barra de progresso.
        em_curso: A passada e a página do último pedido.
    """

    pedir: Callable[[int], _Pagina]
    conferencia: ConferenciaDePaginas
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    baixadas: list[_Pagina]
    retomada: Retomada | None = None
    parte: str | None = None
    gravadas: Mapping[int, PaginaGravada] = field(default_factory=dict)
    repasse: Repasse | None = None
    chaves: ChavesDaDivisao = field(default_factory=ChavesDaDivisao)
    onde: str = "a busca"
    datas: str = ""
    em_curso: tuple[int, int] = (0, 0)

    def __post_init__(self) -> None:
        """Conta as chaves das páginas que uma sessão anterior já gravou."""
        n_pags = self.conferencia.n_pags or 0
        self.chaves.semear(self.gravadas, n_pags)
        for pagina, gravada in self.gravadas.items():
            if pagina <= n_pags:
                self.conferencia.registrar(pagina, gravada.chaves)

    def baixar(self, paginas: Sequence[int], abertas: Mapping[int, _Pagina]) -> None:
        """Baixa as ``paginas`` que faltam da primeira passada, menos o pedido das ``abertas``, e as passadas extras."""
        self._passar(0, paginas, abertas)
        n_pags, total = self.conferencia.n_pags or 0, self.conferencia.n_resultados or 0
        if self.repasse is None or not self.repasse.passadas or not n_pags:
            return
        passada = 1
        while passada <= self.repasse.passadas and not self.chaves.encerra(passada, total):
            self.conferencia = replace(self.conferencia)
            faltam = [p for p in range(1, n_pags + 1) if passada * n_pags + p not in self.gravadas]
            self._passar(passada, faltam, {})
            passada += 1
        if (distintas := self.chaves.distintas_ate(passada - 1)) < total:
            avisar(
                f"{self.conferencia.tribunal}: {self.onde} informou {total} resultados, e {passada} passada(s) pelas "
                f"páginas trouxeram {distintas} distintos. O portal não tem ordem estável, e o que faltou não veio em "
                "nenhuma passada: ficou de fora.",
                self.repasse.aviso,
            )

    def _passar(self, passada: int, paginas: Sequence[int], abertas: Mapping[int, _Pagina]) -> None:
        extra = f" (passada {passada + 1})" if passada else ""
        descricao = f"Baixando páginas {self.conferencia.tribunal}{self.datas}{extra}"
        with tqdm(paginas, desc=descricao, disable=len(paginas) <= 1) as barra:
            for pagina in barra:
                self.em_curso = (passada, pagina)
                conteudo = abertas[pagina] if pagina in abertas else self.pedir(pagina)
                lidos = self.conferir(pagina, conteudo)
                if lidos is not None and self.repasse is not None:
                    itens = self.repasse.lista(conteudo) or []
                    self.chaves.filtrar(itens, lidos[1], passada, repassa=self.repasse.passadas > 0)
                if self.retomada is None:
                    self.baixadas.append(conteudo)
                else:
                    numero = passada * (self.conferencia.n_pags or 0) + pagina
                    self.retomada.gravar(numero, self.ler([conteudo]), lidos, ExtrasDaUnidade(janela=self.parte))

    def conferir(self, pagina: int, conteudo: _Pagina) -> ItensDaPagina | None:
        """Os itens da página, com as chaves como a pasta as guarda, já conferidos."""
        if self.itens_da_pagina is None:
            return None
        lidos = self.itens_da_pagina(conteudo)
        if self.retomada is not None:
            lidos = chaves_canonicas(lidos)
        self.conferencia.conferir_itens(pagina, lidos)
        return lidos

    def mensagem_da_falha(self, n_baixadas: int, exc: Exception) -> str:
        """O texto da coleta parcial quando a falha é numa passada extra: a primeira passada está inteira."""
        passada, pagina = self.em_curso
        return (
            f"a passada {passada + 1} pelas páginas parou na página {pagina} ({descrever_erro(exc)}). As "
            f"{n_baixadas} página(s) baixadas estão, já lidas, no atributo .resultado do erro, com todas as "
            "decisões da primeira passada; o portal não tem ordem estável, e as que faltam só vêm de passadas "
            "seguintes: repita a busca para recuperá-las."
        )
