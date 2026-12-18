"""Decisões distintas do cjpg do eSAJ contra o total anunciado, com novas passadas (#1089).

A ordem das decisões do cjpg muda entre uma página e outra da mesma busca:
uma decisão aparece em duas páginas vizinhas e outra fica de fora, e o número
de linhas baixadas bate com o total anunciado. Medição de 16/12/2026 (#1089):
numa das três passadas pela mesma busca (ação penal ordinária, 04/09/2023,
531 resultados), 13 decisões ficaram de fora sem erro; a união das passadas
trouxe todas. Depois da primeira passada pelas páginas, :class:`PassadasDoCjpg`
compara as decisões distintas, pela chave do link de inteiro teor
(``cdProcesso-cdForo-nmAlias-cdDocumento``), com o total, abre a busca de novo
e percorre as páginas outra vez, até chegar ao total, até uma passada inteira
não trazer nada novo ou até ``max_passadas`` (:data:`MAX_PASSADAS` por padrão). A ideia e a parada vêm do
``etapa1_cjpg.py`` do tjsp-criminal, de Thaís Lima (``impressao_digital`` e
``baixar_janela``).

A página que falhou em todas as tentativas (erro 500 fixo) não é pedida nas
novas passadas e segue com a marca da não baixada, para a leitura levantar
``ColetaParcialError``. O tjsp-criminal procura as decisões dela na mesma
busca em ordem crescente; na medição de #1089 (28/09/2012, ação penal
ordinária, página 12 com erro 500), a ordem crescente não trouxe nenhuma
decisão nova, e outra página (11) deu erro 500 nela. Numa janela de um dia,
as decisões empatam na data, e a ordem crescente não espelha a decrescente.

Fica no ``_esaj`` porque o ``cjpg`` é um só para TJSP e TJMS.
"""
from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ...core.avisos import avisar
from ...core.download import gravar_arquivo
from ...core.exceptions import PaginaInesperadaError
from ...core.html import HtmlElement, parse_html
from ...utils.pagination import ConferenciaDePaginas
from .cjpg_parse import _CJPG_PAGE_SIZE, cjpg_chaves, cjpg_n_itens, cjpg_n_pags, pagina_baixada

logger = logging.getLogger("juscraper.cjpg_download")

MAX_PASSADAS = 3
"""Passadas pela busca, contando a primeira, por padrão (``max_passadas``).

Na medição de #1089, uma de três perdeu decisões.
"""

PedirPagina = Callable[[int], str]
"""Baixa a página ``n`` da busca aberta na sessão; a falha de todas as tentativas vem com a marca da não baixada."""

AbrirBusca = Callable[[], str]
"""Abre a busca de novo na sessão e devolve a página 1; a falha vem, como em :data:`PedirPagina`, com a marca."""


@dataclass
class DecisoesVistas:
    """As decisões distintas vistas nas passadas, pelo ``name`` do link de inteiro teor (termina no ``cdDocumento``).

    Attributes:
        chaves: As chaves vistas.
        repetidas_na_pagina: Linhas que repetem outra da mesma página, na
            primeira passada. A ordem instável empurra a decisão para a página
            vizinha; a repetida dentro da página é o portal listando a mesma
            decisão duas vezes, e o total anunciado a conta duas vezes.
        sem_chave: Linhas sem o link de inteiro teor, na primeira passada:
            entram no total e não têm chave para contar.
    """

    chaves: set[str] = field(default_factory=set)
    repetidas_na_pagina: int = 0
    sem_chave: int = 0

    def acrescentar(self, chaves: Iterable[str], *, contar_repetidas: bool = False) -> int:
        """Junta as ``chaves`` de uma página e devolve quantas são novas."""
        contagem = Counter(chave for chave in chaves if chave)
        novas = set(contagem) - self.chaves
        if contar_repetidas:
            self.repetidas_na_pagina += sum(vezes - 1 for vezes in contagem.values())
        self.chaves |= novas
        return len(novas)


def pedir_refazendo_a_busca(pagina: int, pedir_pagina: PedirPagina, refazer_busca: AbrirBusca) -> str:
    """A página; se ela vem sem sentenças ou fora da busca, abre a busca de novo e pede outra vez.

    O eSAJ guarda a busca na sessão e, depois de erros 500, a esquece: a
    página seguinte vem vazia (tjsp-criminal, README, "O que os testes
    mostraram"). Uma nova consulta devolve a busca à sessão. A página que
    ainda vem vazia segue para a conferência, que a recusa.
    """
    html = pedir_pagina(pagina)
    doc = parse_html(html)
    if pagina_baixada(doc) and cjpg_n_itens(doc) in (None, 0):
        logger.warning("cjpg: página %s veio sem sentenças; abrindo a busca de novo", pagina)
        if pagina_baixada(refazer_busca()):
            html = pedir_pagina(pagina)
    return html


@dataclass
class PassadasDoCjpg:
    """As passadas de uma busca do cjpg sem ``paginas``, gravadas na pasta do download.

    A primeira passada é a do download
    (:meth:`pagina_da_primeira_passada`); :meth:`completar` faz as demais. A
    página de uma nova passada só é gravada se traz decisão nova, com o nome
    ``cjpg_<página>_passada<k>.html``; a leitura da pasta tira as linhas
    repetidas (``cd_documento``).

    Attributes:
        pasta: A pasta do download.
        tribunal: Sigla, para as mensagens.
        n_resultados: Total anunciado na página 1 da primeira passada.
        abrir_busca: Abre a busca de novo (:data:`AbrirBusca`).
        pedir_pagina: Baixa uma página da busca aberta (:data:`PedirPagina`).
        max_passadas: Passadas pelas páginas, contando a primeira; a nova
            passada só sai quando falta decisão.
    """

    pasta: Path
    tribunal: str
    n_resultados: int
    abrir_busca: AbrirBusca
    pedir_pagina: PedirPagina
    max_passadas: int = MAX_PASSADAS
    vistas: DecisoesVistas = field(default_factory=DecisoesVistas)
    nao_baixadas: list[int] = field(default_factory=list)
    passadas: int = 1

    @property
    def esperadas(self) -> int:
        """As decisões que as passadas podem trazer.

        O total anunciado, menos as linhas que o portal lista duas vezes na
        mesma página, as sem link de inteiro teor e as das páginas não
        baixadas: estas não são pedidas de novo, e a leitura da pasta já as
        cobra no ``ColetaParcialError``; sem descontá-las, cada página com
        erro 500 fixo faria uma passada inteira a mais.
        """
        perdidas = sum(
            min(_CJPG_PAGE_SIZE, self.n_resultados - (pagina - 1) * _CJPG_PAGE_SIZE) for pagina in self.nao_baixadas
        )
        return self.n_resultados - self.vistas.repetidas_na_pagina - self.vistas.sem_chave - perdidas

    def _faltam(self) -> int:
        return max(self.esperadas - len(self.vistas.chaves), 0)

    # --- primeira passada -------------------------------------------------

    def pagina_da_primeira_passada(self, pagina: int, html: str | HtmlElement) -> None:
        """Conta as decisões da página gravada pelo download; a não baixada fica de fora das novas passadas."""
        doc = parse_html(html)
        if not pagina_baixada(doc):
            self.nao_baixadas.append(pagina)
            return
        self.linhas_da_primeira_passada(cjpg_n_itens(doc), cjpg_chaves(doc))

    def linhas_da_primeira_passada(self, n_itens: int | None, chaves: list[str]) -> None:
        """Conta as decisões de uma página baixada da primeira passada, já lida (a página 1 do download)."""
        if n_itens is not None:  # a página baixada passou pela conferência, que recusa a sem contagem
            self.vistas.sem_chave += max(n_itens - len(chaves), 0)
        self.vistas.acrescentar(chaves, contar_repetidas=True)

    # --- demais passadas --------------------------------------------------

    def completar(self) -> None:
        """Novas passadas até chegar ao total; avisa quando ainda faltam decisões.

        Com todas as linhas da primeira passada preenchidas e nenhuma repetida
        entre páginas, não falta nada, e nenhum pedido sai: a repetida dentro
        da página já sai de :attr:`esperadas`.
        """
        while self._faltam() and self.passadas < self.max_passadas:
            self.passadas += 1
            novas, inteira = self._passada(self.passadas)
            logger.info(
                "%s cjpg: passada %s trouxe %s decisão(ões) nova(s); %s de %s",
                self.tribunal, self.passadas, novas, len(self.vistas.chaves), self.esperadas,
            )
            if not novas and inteira:
                break  # passada inteira sem nada novo: o portal lista decisões repetidas
        self._avisar_se_faltam()

    def _abrir(self, rotulo: str) -> tuple[str, int] | None:
        """A página 1 da busca aberta de novo e o total de páginas, ou ``None`` se não deu para abrir."""
        html = self.abrir_busca()
        if not pagina_baixada(html):
            logger.warning("%s cjpg: a busca (%s) não abriu de novo", self.tribunal, rotulo)
            return None
        try:
            n_pags = cjpg_n_pags(html, tribunal=self.tribunal)
        except ValueError as erro:  # inclui PaginaInesperadaError; a primeira passada já está na pasta
            logger.warning("%s cjpg: a busca (%s) não abriu de novo: %s", self.tribunal, rotulo, erro)
            return None
        if not n_pags:
            # A primeira passada achou decisões: o zero é o falso do portal (#1089), e a passada não conta.
            logger.warning("%s cjpg: a busca (%s) voltou sem resultados", self.tribunal, rotulo)
            return None
        return html, n_pags

    def _passada(self, passada: int) -> tuple[int, bool]:
        """Uma nova passada pelas páginas; devolve as decisões novas e se todas as páginas pedidas vieram."""
        sufixo = f"passada{passada}"
        aberta = self._abrir(sufixo)
        if aberta is None:
            return 0, False
        html, n_pags = aberta
        conferencia = ConferenciaDePaginas(self.tribunal, n_pags=n_pags, itens="sentenças")
        trazidas = [self._guardar_se_nova(1, html, conferencia, sufixo=sufixo)]
        # A página que não veio na primeira passada (erro 500 fixo) não é pedida de novo.
        trazidas += [
            self._guardar_se_nova(pagina, pedir_refazendo_a_busca(pagina, self.pedir_pagina, self.abrir_busca),
                                  conferencia, sufixo=sufixo)
            for pagina in range(2, n_pags + 1)
            if pagina not in self.nao_baixadas
        ]
        return sum(n for n in trazidas if n is not None), None not in trazidas

    def _guardar_se_nova(
        self, pagina: int, html: str, conferencia: ConferenciaDePaginas, *, sufixo: str
    ) -> int | None:
        """Grava a página se ela traz decisão nova; devolve quantas, ou ``None`` se ela não passou."""
        doc = parse_html(html)
        if not pagina_baixada(doc):
            return None
        chaves = cjpg_chaves(doc)
        try:
            conferencia.conferir(pagina, cjpg_n_itens(doc), chaves=chaves)
        except PaginaInesperadaError as erro:
            logger.warning("%s cjpg: página %s (%s) recusada: %s", self.tribunal, pagina, sufixo, erro)
            return None
        novas = self.vistas.acrescentar(chaves)
        if novas:
            gravar_arquivo(html.encode("utf-8"), self.pasta / f"cjpg_{pagina:05d}_{sufixo}.html")
        return novas

    def _avisar_se_faltam(self) -> None:
        faltam = self._faltam()
        if not faltam:
            return
        avisar(
            f"{self.tribunal} cjpg: a busca anunciou {self.n_resultados} resultado(s), e "
            f"{len(self.vistas.chaves)} decisão(ões) distinta(s) vieram depois de {self.passadas} passada(s) "
            f"pelas páginas; faltam {faltam}. O portal embaralha a ordem entre as páginas e o total muda "
            "entre pedidos; uma busca com janela de datas menor deixa menos decisões de fora "
            "(docs/condutas-dos-sistemas.qmd, \"Ordem que se embaralha entre as páginas\").",
            UserWarning,
        )


__all__ = ["MAX_PASSADAS", "DecisoesVistas", "PassadasDoCjpg", "pedir_refazendo_a_busca"]
