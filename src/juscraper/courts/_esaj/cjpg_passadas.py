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
não trazer nada novo ou até :data:`MAX_PASSADAS`. A página que falhou em todas
as tentativas é procurada na mesma busca em ordem crescente, nas páginas
espelhadas. A ideia e a parada vêm do ``etapa1_cjpg.py`` do tjsp-criminal, de
Thaís Lima (``impressao_digital`` e ``baixar_janela``).

Fica no ``_esaj`` porque o ``cjpg`` é um só para TJSP e TJMS.
"""
from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from ...core.avisos import avisar
from ...core.download import gravar_arquivo
from ...core.exceptions import PaginaInesperadaError
from ...core.html import css_first, parse_html
from ...utils.pagination import ConferenciaDePaginas
from .cjpg_parse import MARCA_PAGINA_NAO_BAIXADA, cjpg_chaves, cjpg_n_itens, cjpg_n_pags

logger = logging.getLogger("juscraper.cjpg_download")

MAX_PASSADAS = 3
"""Passadas pelas páginas da busca, contando a primeira. Na medição de #1089, uma de três perdeu decisões."""

RESULTADOS_POR_PAGINA = 10

PedirPagina = Callable[[int], str]
"""Baixa a página ``n`` da busca aberta na sessão; a falha de todas as tentativas vem com a marca da não baixada."""

AbrirBusca = Callable[[str], str]
"""Abre a busca de novo na sessão, na ordem dada (``"DESC"`` ou ``"ASC"``), e devolve a página 1.

A falha de todas as tentativas vem, como em :data:`PedirPagina`, com a marca da não baixada.
"""


@dataclass
class DecisoesVistas:
    """As decisões distintas vistas nas passadas, pelo ``name`` do link de inteiro teor (termina no ``cdDocumento``).

    Attributes:
        chaves: As chaves vistas.
        repetidas_na_pagina: Linhas que repetem outra da mesma página, na
            primeira passada. A ordem instável empurra a decisão para a página
            vizinha; a repetida dentro da página é o portal listando a mesma
            decisão duas vezes, e o total anunciado a conta duas vezes.
        entre_paginas: Linhas que repetem a de outra página, na primeira
            passada: o sinal da ordem instável.
    """

    chaves: set[str] = field(default_factory=set)
    repetidas_na_pagina: int = 0
    entre_paginas: int = 0

    def acrescentar(self, chaves: Iterable[str], *, contar_repetidas: bool = False) -> int:
        """Junta as ``chaves`` de uma página e devolve quantas são novas."""
        contagem = Counter(chave for chave in chaves if chave)
        novas = set(contagem) - self.chaves
        if contar_repetidas:
            self.repetidas_na_pagina += sum(vezes - 1 for vezes in contagem.values())
            self.entre_paginas += len(set(contagem) & self.chaves)
        self.chaves |= novas
        return len(novas)


def _foi_baixada(html: str) -> bool:
    return css_first(parse_html(html), f"#{MARCA_PAGINA_NAO_BAIXADA}") is None


def pedir_refazendo_a_busca(pagina: int, pedir_pagina: PedirPagina, refazer_busca: Callable[[], str]) -> str:
    """A página; se ela vem sem sentenças ou fora da busca, abre a busca de novo e pede outra vez.

    O eSAJ guarda a busca na sessão e, depois de erros 500, a esquece: a
    página seguinte vem vazia (tjsp-criminal, README, "O que os testes
    mostraram"). Uma nova consulta devolve a busca à sessão. A página que
    ainda vem vazia segue para a conferência, que a recusa.
    """
    html = pedir_pagina(pagina)
    if _foi_baixada(html) and cjpg_n_itens(html) in (None, 0):
        logger.warning("cjpg: página %s veio sem sentenças; abrindo a busca de novo", pagina)
        if _foi_baixada(refazer_busca()):
            html = pedir_pagina(pagina)
    return html


def paginas_espelhadas(pagina: int, n_resultados: int) -> list[int]:
    """As páginas da busca em ordem crescente que trazem as decisões da ``pagina`` em ordem decrescente."""
    primeira_linha = max(n_resultados - pagina * RESULTADOS_POR_PAGINA, 0)  # contada do fim, a partir de 0
    ultima_linha = n_resultados - (pagina - 1) * RESULTADOS_POR_PAGINA - 1
    return list(range(primeira_linha // RESULTADOS_POR_PAGINA + 1, ultima_linha // RESULTADOS_POR_PAGINA + 2))


@dataclass
class PassadasDoCjpg:
    """As passadas de uma busca do cjpg sem ``paginas``, gravadas na pasta do download.

    A primeira passada é a do download (:meth:`primeira_pagina` e
    :meth:`pagina_da_primeira_passada`); :meth:`completar` faz as demais. A
    página de uma nova passada só é gravada se traz decisão nova, com o nome
    ``cjpg_<página>_passada<k>.html``; a leitura da pasta tira as linhas
    repetidas (``cd_documento``).

    Attributes:
        pasta: A pasta do download.
        tribunal: Sigla, para as mensagens.
        n_resultados: Total anunciado na página 1 da primeira passada.
        abrir_busca: Abre a busca de novo (:data:`AbrirBusca`).
        pedir_pagina: Baixa uma página da busca aberta (:data:`PedirPagina`).
    """

    pasta: Path
    tribunal: str
    n_resultados: int
    abrir_busca: AbrirBusca
    pedir_pagina: PedirPagina
    vistas: DecisoesVistas = field(default_factory=DecisoesVistas)
    nao_baixadas: list[int] = field(default_factory=list)
    passadas: int = 1

    @property
    def n_pags(self) -> int:
        return math.ceil(self.n_resultados / RESULTADOS_POR_PAGINA)

    @property
    def esperadas(self) -> int:
        """O total anunciado, menos as linhas que o portal lista duas vezes na mesma página."""
        return self.n_resultados - self.vistas.repetidas_na_pagina

    def _faltam(self) -> int:
        return max(self.esperadas - len(self.vistas.chaves), 0)

    # --- primeira passada -------------------------------------------------

    def pagina_da_primeira_passada(self, pagina: int, html: str) -> None:
        """Conta as decisões da página gravada pelo download; a página não baixada fica para a ordem crescente."""
        if not _foi_baixada(html):
            self.nao_baixadas.append(pagina)
            return
        self.vistas.acrescentar(cjpg_chaves(html), contar_repetidas=True)

    # --- demais passadas --------------------------------------------------

    def completar(self) -> None:
        """Novas passadas e a ordem crescente até chegar ao total; avisa quando ainda faltam decisões.

        Com todas as linhas da primeira passada preenchidas e nenhuma repetida
        entre páginas, não falta nada, e nenhum pedido sai: a repetida dentro
        da página já sai de :attr:`esperadas`.
        """
        while self._faltam() and self.passadas < MAX_PASSADAS:
            self.passadas += 1
            novas, inteira = self._passada(self.passadas)
            logger.info(
                "%s cjpg: passada %s trouxe %s decisão(ões) nova(s); %s de %s",
                self.tribunal, self.passadas, novas, len(self.vistas.chaves), self.esperadas,
            )
            if not novas and inteira:
                break  # passada inteira sem nada novo: o portal lista decisões repetidas
        if self._faltam() and self.nao_baixadas:
            self._em_ordem_crescente()
        self._avisar_se_faltam()

    def _abrir(self, ordem: str, rotulo: str) -> tuple[str, int] | None:
        """A página 1 da busca aberta de novo e o total de páginas, ou ``None`` se não deu para abrir."""
        html = self.abrir_busca(ordem)
        if not _foi_baixada(html):
            logger.warning("%s cjpg: a busca (%s) não abriu de novo", self.tribunal, rotulo)
            return None
        try:
            n_pags = cjpg_n_pags(html, tribunal=self.tribunal)
        except ValueError as erro:  # inclui PaginaInesperadaError; a primeira passada já está na pasta
            logger.warning("%s cjpg: a busca (%s) não abriu de novo: %s", self.tribunal, rotulo, erro)
            return None
        return html, n_pags

    def _passada(self, passada: int) -> tuple[int, bool]:
        """Uma nova passada pelas páginas; devolve as decisões novas e se todas as páginas pedidas vieram."""
        sufixo = f"passada{passada}"
        aberta = self._abrir("DESC", sufixo)
        if aberta is None:
            return 0, False
        html, n_pags = aberta
        conferencia = ConferenciaDePaginas(self.tribunal, n_pags=n_pags, itens="sentenças")
        trazidas = [self._guardar_se_nova(1, html, conferencia, sufixo=sufixo)]
        # A página que não veio na primeira passada (erro 500 fixo) fica para a ordem crescente.
        trazidas += [
            self._guardar_se_nova(pagina, self._pedir(pagina, "DESC"), conferencia, sufixo=sufixo)
            for pagina in range(2, n_pags + 1)
            if pagina not in self.nao_baixadas
        ]
        return sum(n for n in trazidas if n is not None), None not in trazidas

    def _pedir(self, pagina: int, ordem: str) -> str:
        return pedir_refazendo_a_busca(pagina, self.pedir_pagina, lambda: self.abrir_busca(ordem))

    def _guardar_se_nova(
        self, pagina: int, html: str, conferencia: ConferenciaDePaginas, *, sufixo: str
    ) -> int | None:
        """Grava a página se ela traz decisão nova; devolve quantas, ou ``None`` se ela não passou."""
        if not _foi_baixada(html):
            return None
        chaves = cjpg_chaves(html)
        try:
            conferencia.conferir(pagina, cjpg_n_itens(html), chaves=chaves)
        except PaginaInesperadaError as erro:
            logger.warning("%s cjpg: página %s (%s) recusada: %s", self.tribunal, pagina, sufixo, erro)
            return None
        novas = self.vistas.acrescentar(chaves)
        if novas:
            gravar_arquivo(html.encode("utf-8"), self.pasta / f"cjpg_{pagina:05d}_{sufixo}.html")
        return novas

    def _em_ordem_crescente(self) -> None:
        """Procura as decisões das páginas não baixadas nas páginas espelhadas da busca em ordem crescente."""
        aberta = self._abrir("ASC", "crescente")
        if aberta is None:
            return
        html, n_pags = aberta
        conferencia = ConferenciaDePaginas(self.tribunal, n_pags=n_pags, itens="sentenças")
        espelhadas = sorted({q for p in self.nao_baixadas for q in paginas_espelhadas(p, self.n_resultados)})
        for pagina in espelhadas:
            if pagina > n_pags:
                continue
            html_q = html if pagina == 1 else self._pedir(pagina, "ASC")
            self._guardar_se_nova(pagina, html_q, conferencia, sufixo="crescente")
        if not self._faltam():
            # As decisões das páginas perdidas estão nas espelhadas: a marca sai, e a leitura não as cobra.
            for pagina in self.nao_baixadas:
                (self.pasta / f"cjpg_{pagina:05d}.html").unlink(missing_ok=True)
            logger.info("%s cjpg: páginas %s recuperadas em ordem crescente", self.tribunal, self.nao_baixadas)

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


__all__ = ["MAX_PASSADAS", "DecisoesVistas", "PassadasDoCjpg", "paginas_espelhadas", "pedir_refazendo_a_busca"]
