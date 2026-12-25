"""O laço de páginas do cjpg do eSAJ sem ``retomada``: a primeira passada e as novas, com a mesma conferência (#1089).

A ordem das decisões do cjpg muda entre uma página e outra da mesma busca:
uma decisão aparece em duas páginas vizinhas e outra fica de fora, e o número
de linhas baixadas bate com o total anunciado. Medição de 16/12/2026 (#1089):
numa das três passadas pela mesma busca (ação penal ordinária, 04/09/2023,
531 resultados), 13 decisões ficaram de fora sem erro; a união das passadas
trouxe todas. :class:`PassadasDoCjpg` percorre as páginas uma vez
(:meth:`~PassadasDoCjpg.primeira_passada`) e, na busca inteira, compara as
decisões distintas, pela chave do link de inteiro teor
(``cdProcesso-cdForo-nmAlias-cdDocumento``), com o total, abre a busca de novo
e percorre as páginas outra vez (:meth:`~PassadasDoCjpg.completar`), até chegar
ao total, até uma passada inteira não trazer nada novo ou até ``max_passadas``
(:data:`~juscraper.courts._esaj.schemas.MAX_PASSADAS` por padrão). A ideia e a
parada vêm do ``etapa1_cjpg.py`` do tjsp-criminal, de Thaís Lima
(``impressao_digital`` e ``baixar_janela``). Todas as passadas usam o mesmo laço
(:meth:`~PassadasDoCjpg._percorrer`) e a mesma conferência
(:data:`ITENS_DO_CJPG`, a do laço comum com ``retomada``): a página de erro ou
de captcha com HTTP 200 é recusada em qualquer passada.

A página que falhou em todas as tentativas (erro 500 fixo) não é pedida nas
novas passadas e segue com a marca da não baixada, para a leitura levantar
``ColetaParcialError``. O tjsp-criminal procura as decisões dela na mesma
busca em ordem crescente; na medição de #1089 (28/09/2012, ação penal
ordinária, página 12 com erro 500), a ordem crescente não trouxe nenhuma
decisão nova, e outra página (11) deu erro 500 nela. Numa janela de um dia,
as decisões empatam na data, e a ordem crescente não espelha a decrescente.
A página que chegou e a conferência recusou (vazia, fora da busca, de
captcha, repetindo outra) é passageira: a busca inteira a pede de novo nas
novas passadas, e a que vem certa toma o lugar da marca.

Fica no ``_esaj`` porque o ``cjpg`` é um só para TJSP e TJMS.
"""
from __future__ import annotations

import functools
import html as html_
import logging
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

from juscraper.common.sob_demanda import requests

from ...common.avisos import avisar
from ...core.download import gravar_arquivo
from ...core.exceptions import PaginaInesperadaError
from ...core.failures import descrever_erro
from ...core.html import parse_html
from ...utils.pagination import ConferenciaDePaginas, paginas_restantes
from .cjpg_parse import (
    _CJPG_PAGE_SIZE,
    MARCA_PAGINA_NAO_BAIXADA,
    cjpg_chaves,
    cjpg_n_itens,
    cjpg_n_pags,
    pagina_baixada,
)
from .download import itens_da_pagina_esaj
from .schemas import MAX_PASSADAS

logger = logging.getLogger("juscraper.cjpg_download")

ITENS_DO_CJPG = itens_da_pagina_esaj(cjpg_n_itens, cjpg_chaves)
"""A leitura que confere cada página do cjpg, com e sem ``retomada``: a de erro ou captcha levanta."""

PedirPagina = Callable[[int], str]
"""Baixa a página ``n`` da busca aberta na sessão; levanta :class:`PaginaNaoBaixadaError` se ela falha."""

AbrirBusca = Callable[[], str]
"""Abre a busca de novo na sessão e devolve a página 1; levanta como :data:`PedirPagina`."""

ItensLidos = tuple[int, list[str]] | None
"""O que :data:`ITENS_DO_CJPG` lê numa página: as linhas e as chaves, ou ``None`` se ela não é de resultados."""


class PaginaNaoBaixadaError(requests.RequestException):
    """A página do cjpg que falhou em todos os pedidos (ou na falha que não passa).

    O último erro fica em ``__cause__``.
    """


def marca_nao_baixada(mensagem: str) -> str:
    """A página gravada no lugar da que não veio, com a marca :data:`MARCA_PAGINA_NAO_BAIXADA` e o motivo."""
    return f'<p id="{MARCA_PAGINA_NAO_BAIXADA}">{html_.escape(mensagem)}</p>\n'


def marca_da_recusa(pagina: int, erro: BaseException) -> str:
    """A marca da página que chegou e a conferência recusou, com a falha por ``descrever_erro`` (notas inclusive)."""
    return marca_nao_baixada(f"página {pagina} recusada: {descrever_erro(erro)}")


def ou_marca(pedir: Callable[[], str]) -> str:
    """O HTML de ``pedir()``; a página que falha em todas as tentativas vira a marca da não baixada.

    As demais páginas seguem, e a perdida sobe no ``ColetaParcialError`` do
    parse (#460).
    """
    try:
        return pedir()
    except PaginaNaoBaixadaError as erro:
        falha = descrever_erro(erro)
    logger.error("cjpg: %s", falha)  # a causa já está na mensagem; sem a pilha, como antes
    return marca_nao_baixada(falha)


def pedir_refazendo_a_busca(pagina: int, pedir_pagina: PedirPagina, abrir_busca: AbrirBusca) -> str:
    """A página; se ela vem sem sentenças ou fora da busca, abre a busca de novo e pede outra vez.

    O eSAJ guarda a busca na sessão e, depois de erros 500, a esquece: a
    página seguinte vem vazia (tjsp-criminal, README, "O que os testes
    mostraram"). Uma nova consulta devolve a busca à sessão. A página que
    ainda vem vazia segue para a conferência, que a recusa. Vale com e sem
    ``retomada``.

    Raises:
        PaginaNaoBaixadaError: Do pedido da página; a busca que não abre de
            novo deixa a página vazia seguir para a conferência.
    """
    html = pedir_pagina(pagina)
    if cjpg_n_itens(html) in (None, 0):
        logger.warning("cjpg: página %s veio sem sentenças; abrindo a busca de novo", pagina)
        try:
            abrir_busca()
        except PaginaNaoBaixadaError as erro:
            logger.warning("cjpg: a busca não abriu de novo (%s)", descrever_erro(erro))
            return html
        html = pedir_pagina(pagina)
    return html


def gravar_pagina(pasta: Path, pagina: int, html: str, sufixo: str = "") -> None:
    """Grava ``cjpg_<página>.html`` (ou ``cjpg_<página>_<sufixo>.html``) na pasta do download."""
    nome = f"cjpg_{pagina:05d}_{sufixo}.html" if sufixo else f"cjpg_{pagina:05d}.html"
    gravar_arquivo(html.encode("utf-8"), pasta / nome)


@dataclass
class DecisoesVistas:
    """As decisões distintas vistas nas passadas, pelo ``name`` do link de inteiro teor (termina no ``cdDocumento``).

    Attributes:
        chaves: As chaves vistas.
        repetidas_na_pagina: Linhas que repetem outra da mesma página, nas
            páginas gravadas com o nome principal. A ordem instável empurra a
            decisão para a página vizinha; a repetida dentro da página é o
            portal listando a mesma decisão duas vezes, e o total anunciado a
            conta duas vezes.
        sem_chave: Linhas sem o link de inteiro teor, nas mesmas páginas:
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


@dataclass
class PassadasDoCjpg:
    """As passadas de uma busca do cjpg sem ``retomada``, gravadas na pasta do download.

    :meth:`primeira_passada` percorre as páginas pedidas; :meth:`completar`,
    só na busca inteira, faz as demais. Cada página passa pelo mesmo laço e
    pela mesma conferência (:meth:`_guardar`). A página principal
    (``cjpg_<página>.html``) é a da primeira passada; a que a conferência
    recusou nela fica com a marca até uma nova passada trazê-la certa. A
    página de uma nova passada que traz decisão nova é gravada com o nome
    ``cjpg_<página>_passada<k>.html``; a leitura da pasta tira as linhas
    repetidas (``cd_documento``).

    Attributes:
        pasta: A pasta do download.
        tribunal: Sigla, para as mensagens.
        n_resultados: Total anunciado na página 1 da primeira passada.
        abrir_busca: Abre a busca de novo (:data:`AbrirBusca`).
        pedir_pagina: Baixa uma página da busca aberta (:data:`PedirPagina`).
        max_passadas: Passadas pelas páginas, contando a primeira; a nova
            passada só sai quando falta decisão ou página recusada.
        nao_baixadas: Páginas que falharam em todas as tentativas na primeira
            passada; não são pedidas de novo.
        recusadas: Páginas que chegaram e a conferência recusou; as novas
            passadas as pedem de novo.
    """

    pasta: Path
    tribunal: str
    n_resultados: int
    abrir_busca: AbrirBusca
    pedir_pagina: PedirPagina
    max_passadas: int = MAX_PASSADAS
    vistas: DecisoesVistas = field(default_factory=DecisoesVistas)
    nao_baixadas: set[int] = field(default_factory=set)
    recusadas: set[int] = field(default_factory=set)
    passadas: int = 1

    @property
    def esperadas(self) -> int:
        """As decisões que as passadas podem trazer.

        O total anunciado, menos as linhas que o portal lista duas vezes na
        mesma página, as sem link de inteiro teor e as das páginas que ainda
        faltam (não baixadas e recusadas): a leitura da pasta já as cobra no
        ``ColetaParcialError``; sem descontá-las, cada página com erro 500
        fixo faria uma passada inteira a mais.
        """
        perdidas = sum(
            min(_CJPG_PAGE_SIZE, self.n_resultados - (pagina - 1) * _CJPG_PAGE_SIZE)
            for pagina in self.nao_baixadas | self.recusadas
        )
        return self.n_resultados - self.vistas.repetidas_na_pagina - self.vistas.sem_chave - perdidas

    def _faltam(self) -> int:
        return max(self.esperadas - len(self.vistas.chaves), 0)

    def primeira_passada(self, pagina_1: str, lidos_1: ItensLidos, n_pags: int, paginas: list[int]) -> None:
        """Percorre as ``paginas`` da busca aberta e grava cada uma na pasta.

        A página 1 já veio (``pagina_1``), lida antes da contagem, que tira
        as linhas da árvore e já recusa a página de erro ou captcha
        (``lidos_1``).
        """
        self._percorrer(pagina_1, lidos_1, n_pags, paginas)

    def completar(self) -> None:
        """Novas passadas até chegar ao total; avisa quando ainda faltam decisões.

        Com todas as linhas da primeira passada preenchidas, nenhuma repetida
        entre páginas e nenhuma página recusada, não falta nada, e nenhum
        pedido sai: a repetida dentro da página já sai de :attr:`esperadas`.
        """
        while (self._faltam() or self.recusadas) and self.passadas < self.max_passadas:
            self.passadas += 1
            novas, inteira = self._passada()
            logger.info(
                "%s cjpg: passada %s trouxe %s decisão(ões) nova(s); %s de %s",
                self.tribunal, self.passadas, novas, len(self.vistas.chaves), self.esperadas,
            )
            # Passada inteira sem nada novo: o portal lista decisões repetidas. A recusada que a busca
            # reaberta não alcançou (com menos páginas) não foi pedida, e fica para a passada seguinte.
            if not novas and inteira and not self.recusadas:
                break
        self._avisar_se_faltam()

    def _abrir(self, rotulo: str) -> tuple[str, ItensLidos, int] | None:
        """A página 1 da busca aberta de novo, já lida, e o total de páginas, ou ``None`` se não deu para abrir."""
        try:
            html = self.abrir_busca()
            doc = parse_html(html)
            lidos = ITENS_DO_CJPG(doc)  # antes da contagem, que tira as linhas da árvore
            n_pags = cjpg_n_pags(doc, tribunal=self.tribunal)
        except (PaginaNaoBaixadaError, ValueError) as erro:  # inclui PaginaInesperadaError
            # A primeira passada já está na pasta, e o aviso das decisões que faltam cobra a diferença.
            logger.warning("%s cjpg: a busca (%s) não abriu de novo: %s", self.tribunal, rotulo, erro)
            return None
        if not n_pags:
            # A primeira passada achou decisões: o zero é o falso do portal (#1089), e a passada não conta.
            logger.warning("%s cjpg: a busca (%s) voltou sem resultados", self.tribunal, rotulo)
            return None
        return html, lidos, n_pags

    def _passada(self) -> tuple[int, bool]:
        """Uma nova passada pelas páginas; devolve as decisões novas e se todas as páginas pedidas vieram."""
        aberta = self._abrir(f"passada{self.passadas}")
        if aberta is None:
            return 0, False
        html_1, lidos_1, n_pags = aberta
        # A página que não veio na primeira passada (erro 500 fixo) não é pedida de novo.
        paginas = [pagina for pagina in range(1, n_pags + 1) if pagina not in self.nao_baixadas]
        return self._percorrer(html_1, lidos_1, n_pags, paginas)

    def _percorrer(self, html_1: str, lidos_1: ItensLidos, n_pags: int, paginas: list[int]) -> tuple[int, bool]:
        """O laço de páginas da passada :attr:`passadas`: devolve as decisões novas e se todas as pedidas vieram.

        ``html_1`` é a página 1 da busca aberta, e ``lidos_1``, o que :data:`ITENS_DO_CJPG` leu nela.
        """
        conferencia = ConferenciaDePaginas(self.tribunal, n_pags=n_pags, itens="sentenças")
        trazidas = [self._guardar_lida(1, html_1, lidos_1, conferencia)] if 1 in paginas else []
        descricao = "Baixando documentos" if self.passadas == 1 else None
        for pagina in paginas_restantes(paginas, 1, descricao=descricao):
            html = ou_marca(functools.partial(pedir_refazendo_a_busca, pagina, self.pedir_pagina, self.abrir_busca))
            trazidas.append(self._guardar(pagina, html, conferencia))
        return sum(n for n in trazidas if n is not None), None not in trazidas

    def _guardar(self, pagina: int, html: str, conferencia: ConferenciaDePaginas) -> int | None:
        """Lê, confere e grava a página; devolve as decisões novas, ou ``None`` se ela não veio ou não passou.

        Na primeira passada, a página que não veio fica com a marca dela.
        """
        doc = parse_html(html)
        if not pagina_baixada(doc):
            if self.passadas == 1:
                self.nao_baixadas.add(pagina)
                gravar_pagina(self.pasta, pagina, html)
            return None
        try:
            lidos = ITENS_DO_CJPG(doc)
        except ValueError as erro:  # a página de erro ou captcha
            self._recusar(pagina, erro)
            return None
        return self._guardar_lida(pagina, html, lidos, conferencia)

    def _guardar_lida(self, pagina: int, html: str, lidos: ItensLidos, conferencia: ConferenciaDePaginas) -> int | None:
        """Confere e grava a página já lida; devolve as decisões novas, ou ``None`` se ela não passou.

        Na primeira passada, a página vai para o nome principal. Nas novas, a
        página recusada na primeira que vem certa toma o lugar da marca; a
        demais é gravada à parte só se traz decisão nova.
        """
        try:
            conferencia.conferir_itens(pagina, lidos)
        except PaginaInesperadaError as erro:
            self._recusar(pagina, erro)
            return None
        n_itens, chaves = cast("tuple[int, list[str]]", lidos)  # sem itens, a conferência já levantou
        if self.passadas > 1 and pagina not in self.recusadas:
            novas = self.vistas.acrescentar(chaves)
            if novas:
                gravar_pagina(self.pasta, pagina, html, sufixo=f"passada{self.passadas}")
            return novas
        self.recusadas.discard(pagina)
        self.vistas.sem_chave += max(n_itens - len(chaves), 0)
        gravar_pagina(self.pasta, pagina, html)
        return self.vistas.acrescentar(chaves, contar_repetidas=True)

    def _recusar(self, pagina: int, erro: ValueError) -> None:
        """A página que a conferência recusou: na primeira passada, a marca com o motivo, pedida de novo nas novas."""
        logger.warning("%s cjpg: página %s (passada %s) recusada: %s", self.tribunal, pagina, self.passadas, erro)
        if self.passadas == 1:
            self.recusadas.add(pagina)
            gravar_pagina(self.pasta, pagina, marca_da_recusa(pagina, erro))

    def _avisar_se_faltam(self) -> None:
        faltam = self._faltam()
        if not faltam:
            return
        avisar(
            f"{self.tribunal} cjpg: a busca anunciou {self.n_resultados} resultado(s), e "
            f"{len(self.vistas.chaves)} decisão(ões) distinta(s) vieram depois de {self.passadas} passada(s) "
            f"pelas páginas; faltam {faltam}. O portal embaralha a ordem entre as páginas e o total muda "
            "entre pedidos; uma busca com janela de datas menor deixa menos decisões de fora "
            "(docs/condutas-dos-sistemas.md, \"Ordem que se embaralha entre as páginas\").",
            UserWarning,
        )


__all__ = [
    "ITENS_DO_CJPG",
    "DecisoesVistas",
    "PaginaNaoBaixadaError",
    "PassadasDoCjpg",
    "gravar_pagina",
    "ou_marca",
    "pedir_refazendo_a_busca",
]
