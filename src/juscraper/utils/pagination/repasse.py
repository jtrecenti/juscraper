"""As passadas pelas páginas de uma lista: o motor comum do laço de páginas e da divisão por data.

Cada página é pedida, conferida, perde os itens que já vieram e vai para a memória ou para a pasta de ``retomada=``.
O portal sem ordem estável, que repete um item e deixa outro de fora, entrega numa passada só menos itens distintos
que o total: com :class:`Repasse`, as páginas são pedidas de novo, até ``passadas`` vezes, e só os itens que faltam
ficam. O item que vem duas vezes na mesma página é outra coisa: a cópia que o portal guarda e conta no total, sem tomar
o lugar de nenhum. Ela conta para o total (``ChavesDaDivisao.explicadas_ate``), e não é procurada de novo. A passada
extra para na página que completa o total. Na pasta, as páginas da passada ``k`` ficam numeradas depois das da anterior
(``k * n_pags + pagina``).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Generic, TypeVar

from ...common.avisos import avisar
from ...common.sob_demanda import tqdm
from ...core.failures import descrever_erro
from .chaves import ChavesDaDivisao, PaginaGravada, chaves_canonicas
from .conferencia import ConferenciaDePaginas, ItensDaPagina
from .fim import FimDaBusca, PaginaAlemDaUltima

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

    A coleta está completa quando a passada seguinte não precisa vir (``ChavesDaDivisao.encerra``), quando a passada
    extra parou no meio, com o total explicado, ou quando todas as ``repassadas`` passadas extras estão na pasta.
    """
    vistas = ChavesDaDivisao()
    vistas.semear(gravadas, n_pags)
    for passada in range(repassadas + 1):
        if passada and vistas.explicadas_ate(passada) >= total:
            return False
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
        aceita_vazia: Diz se a página sem item dentro do total é aceita (nas ``OpcoesDoLaco``).
        ler: Lê páginas na tabela que vai para a pasta.
        baixadas: Onde ficam as páginas da coleta sem ``retomada``.
        retomada: A parte da pasta da coleta retomável em que as páginas ficam.
        gravadas: As páginas que a pasta já tem.
        repasse: As passadas extras e a leitura da lista mutável; ``None`` deixa os itens como vieram.
        chaves: As chaves já vistas, comuns às listas da mesma coleta.
        onde: A lista, para o aviso do que faltou.
        datas: O intervalo da lista, para a barra de progresso.
        avisa_repetidos: Avisa do item que veio em mais de uma página; só sem ``repasse``, e não na divisão por data.
        fim: Onde a busca acaba, no portal cujo total não dá a última página (``ha_mais``, nas ``OpcoesDoLaco``).
        em_curso: A passada e a página do pedido em curso; ``None`` fora das passadas.
        feitas: As páginas da primeira passada que estão em ``baixadas``.
    """

    pedir: Callable[[int], _Pagina]
    conferencia: ConferenciaDePaginas
    itens_da_pagina: Callable[[_Pagina], ItensDaPagina | None] | None
    ler: Callable[[list[_Pagina]], pd.DataFrame]
    baixadas: list[_Pagina]
    aceita_vazia: Callable[[int, _Pagina], bool] | None = None
    retomada: Retomada | None = None
    gravadas: Mapping[int, PaginaGravada] = field(default_factory=dict)
    repasse: Repasse | None = None
    chaves: ChavesDaDivisao = field(default_factory=ChavesDaDivisao)
    onde: str = "a busca"
    datas: str = ""
    avisa_repetidos: bool = False
    fim: FimDaBusca[_Pagina] | None = None
    em_curso: tuple[int, int] | None = None
    feitas: set[int] = field(default_factory=set)

    def __post_init__(self) -> None:
        """Conta as chaves das páginas que uma sessão anterior já gravou."""
        n_pags = self.conferencia.n_pags or 0
        if self.repasse is not None or self.avisa_repetidos:  # só eles leem as contagens
            self.chaves.semear(self.gravadas, n_pags)
        for pagina, gravada in self.gravadas.items():
            if pagina <= n_pags or self.fim is not None:
                self.conferencia.registrar(pagina, gravada.chaves)

    def baixar(self, paginas: Sequence[int], abertas: Mapping[int, _Pagina]) -> None:
        """Baixa as ``paginas`` que faltam da primeira passada, menos o pedido das ``abertas``, e as passadas extras."""
        self._passar(0, paginas, abertas)
        if self.avisa_repetidos:
            self._avisar_os_repetidos()
        n_pags, total = self.conferencia.n_pags or 0, self.conferencia.n_resultados or 0
        if self.repasse is None or not self.repasse.passadas or not n_pags:
            return
        passada = 1
        while passada <= self.repasse.passadas and not self.chaves.encerra(passada, total):
            self.conferencia = replace(self.conferencia)
            faltam = [p for p in range(1, n_pags + 1) if passada * n_pags + p not in self.gravadas]
            self._passar(passada, faltam, {})
            passada += 1
        self.em_curso = None
        self._avisar_o_que_faltou(passada, total, self.repasse.aviso)

    def _avisar_os_repetidos(self) -> None:
        """Avisa quantas linhas repetem um item de outra página, que pode ter tomado o lugar de um que ficou de fora.

        Compara os identificadores entre si, e não com o total: o número de linhas bate com ele, e em alguns portais
        ele não conta o que a página lista. A cópia na mesma página não entra na conta: não toma o lugar de nenhum.
        """
        lidas = self.chaves.lidas[0]
        repetidos = lidas - self.chaves.explicadas_ate(0)
        if repetidos:
            avisar(
                f"{self.conferencia.tribunal}: {repetidos} de {lidas} {self.conferencia.itens} d{self.onde} "
                "repetem o de outra página. O portal pode ter mudado a ordem entre um pedido e outro, e outros tantos "
                "podem ter ficado de fora, mesmo que o número de linhas baixadas bata com o total. Para conferir, "
                "repita a busca e junte as duas tabelas sem as repetidas, ou divida-a em períodos menores."
            )

    def _avisar_o_que_faltou(self, feitas: int, total: int, aviso: type[Warning]) -> None:
        """Avisa quantos resultados do ``total`` informado as ``feitas`` passadas não explicam.

        O resto tem duas causas que as páginas não distinguem: a cópia que caiu noutra página e o item que nenhuma
        passada trouxe.
        """
        explicadas, distintas = self.chaves.explicadas_ate(feitas - 1), self.chaves.distintas_ate(feitas - 1)
        if explicadas >= total:
            return
        copias = explicadas - distintas
        tambem = f" e {copias} cópia(s) deles na mesma página" if copias else ""
        avisar(
            f"{self.conferencia.tribunal}: {self.onde} informou {total} resultados, e {feitas} passada(s) pelas "
            f"páginas trouxeram {distintas} distintos{tambem}. Os outros {total - explicadas} podem ser cópias dos que "
            "vieram, que o portal conta no total e separou em páginas diferentes, ou resultados que ficaram de fora, "
            "porque o portal não tem ordem estável. As cópias que caem na mesma página são reconhecidas: se a "
            "busca tem tamanho_pagina e ele ainda pode crescer, páginas maiores separam os dois casos.",
            aviso,
        )

    def _ate_o_fim(self, paginas: Sequence[int]) -> tuple[Iterable[int], int]:
        """As ``paginas``, até a última da busca quando ``fim`` a descobre, e quantas o total garante que existem."""
        fim = self.fim
        if fim is None:
            return paginas, len(paginas)
        garantidas = sum(pagina <= (self.conferencia.n_pags or 0) for pagina in paginas)
        return (pagina for pagina in paginas if not fim.passou(pagina)), garantidas

    def _passar(self, passada: int, paginas: Sequence[int], abertas: Mapping[int, _Pagina]) -> None:
        extra = f" (passada {passada + 1})" if passada else ""
        descricao = f"Baixando páginas {self.conferencia.tribunal}{self.datas}{extra}"
        # A barra conta as garantidas pelo total: o número certo só se sabe na última.
        restantes, garantidas = self._ate_o_fim(paginas)
        with tqdm(restantes, desc=descricao, total=garantidas or None, disable=len(paginas) <= 1) as barra:
            for pagina in barra:
                if passada and self.chaves.explicadas_ate(passada) >= (self.conferencia.n_resultados or 0):
                    break
                self.em_curso = (passada, pagina)
                try:
                    conteudo = abertas[pagina] if pagina in abertas else self.pedir(pagina)
                except PaginaAlemDaUltima:
                    if self.fim is None:
                        raise
                    self.fim.parar_antes_de(pagina)
                    continue
                self._guardar(passada, pagina, conteudo)

    def _guardar(self, passada: int, pagina: int, conteudo: _Pagina) -> None:
        """Confere a página, tira dela os itens que já vieram e a põe na memória ou na pasta."""
        lidos = self.conferir(pagina, conteudo)
        if lidos is not None and self.repasse is not None:
            itens = self.repasse.lista(conteudo) or []
            self.chaves.filtrar(itens, lidos[1], passada, repassa=self.repasse.passadas > 0)
        elif lidos is not None and self.avisa_repetidos:
            self.chaves.registrar(passada, lidos[1])
        cursor = None if self.fim is None else self.fim.ler(pagina, conteudo)
        if self.retomada is None:
            self.baixadas.append(conteudo)
            if not passada:
                self.feitas.add(pagina)
            return
        numero = passada * (self.conferencia.n_pags or 0) + pagina
        self.retomada.gravar(numero, self.ler([conteudo]), lidos, cursor=cursor)

    def conferir(self, pagina: int, conteudo: _Pagina) -> ItensDaPagina | None:
        """Os itens da página, com as chaves como a pasta as guarda, já conferidos."""
        if self.itens_da_pagina is None:
            return None
        lidos = self.itens_da_pagina(conteudo)
        if self.retomada is not None:
            lidos = chaves_canonicas(lidos)
        vazia = lidos is not None and lidos[0] == 0
        if not (vazia and self.aceita_vazia is not None and self.aceita_vazia(pagina, conteudo)):
            self.conferencia.conferir_itens(pagina, lidos)
        return lidos

    def mensagem_da_falha(self, n_baixadas: int, exc: Exception) -> str:
        """O texto da coleta parcial quando a falha vem depois da primeira passada, que está inteira."""
        if self.repasse is None:  # o aviso dos repetidos, que o filtro de avisos de quem usa fez virar erro
            return (
                f"todas as {n_baixadas} página(s) vieram e estão, já lidas, no atributo .resultado do erro; "
                f"o que parou a busca foi um aviso ({descrever_erro(exc)})"
            )
        if self.em_curso is None:  # o aviso do que faltou, que o filtro de avisos de quem usa fez virar erro
            parada = "as passadas pelas páginas acabaram"
        else:
            passada, pagina = self.em_curso
            parada = f"a passada {passada + 1} pelas páginas parou na página {pagina}"
        return (
            f"{parada} ({descrever_erro(exc)}). As "
            f"{n_baixadas} página(s) baixadas estão, já lidas, no atributo .resultado do erro, com todas as "
            "decisões da primeira passada; ela não explicou todo o total do portal, que não tem ordem estável e pode "
            "contar cópias: se faltam decisões, só vêm de passadas seguintes, e repetir a busca as recupera."
        )
