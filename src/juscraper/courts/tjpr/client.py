"""Raspador do Tribunal de Justiça do Paraná (TJPR)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar

import requests

from juscraper.common.sob_demanda import np, pd
from juscraper.core.base import PastaDeDownloadMixin
from juscraper.core.download import arquivo_no_destino, gravar_arquivo
from juscraper.core.failures import descrever_erro
from juscraper.core.http import RequestPolicy
from juscraper.courts._cjsg import CjsgDownloadScraper, sem_cpopg, sem_cposg
from juscraper.utils.lote import baixar_em_lote
from juscraper.utils.pagination import (
    Chamada,
    PastaDeRetomada,
    Retomada,
    exigir_pagina,
    levantar_coleta_parcial,
    tabela_da_retomada,
)
from juscraper.utils.params import normalize_pesquisa

from .download import baixar_paginas, completar_pagina
from .inteiro_teor import (
    LOTE_ACORDAOS,
    conferir_bloqueio,
    extensao_do_arquivo,
    id_da_linha,
    url_da_decisao,
    url_do_arquivo,
)
from .parse import PAGINA_DE_RESULTADOS, ajustar_tabela_gravada, cjsg_parse
from .schemas import InputBaixarAcordaosTJPR, InputCJSGTJPR, exigir_bool_incluir_corte_idh


class TJPRScraper(PastaDeDownloadMixin, CjsgDownloadScraper[InputCJSGTJPR]):
    """Raspador do Tribunal de Justiça do Paraná."""

    cpopg = sem_cpopg
    cposg = sem_cposg
    INPUT_CJSG = InputCJSGTJPR

    USER_AGENT = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36 Edg/135.0.0.0"
    )

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cjsg": RequestPolicy(timeout=60),
        "ementa": RequestPolicy(timeout=30),
        "inteiro_teor": RequestPolicy(timeout=60),
    }

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        download_path: str | None = None,
        politica: Mapping[str, Mapping[str, Any]] | None = None,
    ) -> None:
        """Cria o raspador do TJPR.

        Args:
            sleep_time: Pausa, em segundos, entre um pedido e outro ao
                portal. São 2 por página de resultados. O padrão, 1 s, trouxe
                300 páginas seguidas sem bloqueio em 24/12/2026.
            download_path: Pasta de :meth:`baixar_acordaos`. ``None`` usa um
                diretório temporário.
            politica: Ajuste dos perfis HTTP ``"cjsg"`` (home e busca),
                ``"inteiro_teor"`` (ementas completas, texto e arquivo da
                decisão) e ``"ementa"`` (a ementa pedida sozinha), como ``{"cjsg": {"timeout": 120}}``.
        """
        super().__init__("TJPR", sleep_time=sleep_time, politica=politica)
        self.set_download_path(download_path)

    def _configure_session(self, session: requests.Session) -> None:
        """O portal recusa pedidos sem o User-Agent do Chrome."""
        session.headers.update({"User-Agent": self.USER_AGENT})

    def cjsg_download(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> list | str:
        """Baixa o HTML das páginas de :meth:`cjsg`, sem ``incluir_corte_idh``.

        Returns:
            Um HTML por página, que :meth:`cjsg_parse` lê, com as ementas
                completas anexadas e, se ``incluir_inteiro_teor``, o texto das
                decisões; com ``retomada``,
                a pasta, gravada sem as linhas da Corte IDH.

        Raises:
            TypeError: Com ``incluir_corte_idh``: as páginas sempre trazem a Corte
                IDH; para mantê-la, passe a opção a :meth:`cjsg_parse`.
        """
        if "incluir_corte_idh" in kwargs:
            raise TypeError(
                "TJPRScraper.cjsg_download() não usa incluir_corte_idh: as páginas "
                "brutas sempre trazem as linhas da Corte IDH. Passe "
                "incluir_corte_idh a cjsg_parse()."
            )
        return super().cjsg_download(pesquisa, paginas, **kwargs)

    def _baixar_cjsg(self, inp: InputCJSGTJPR, retomada: Retomada | None) -> list:
        return baixar_paginas(
            inp,
            request_fn=self._pedir,
            ler_parcial=lambda paginas: cjsg_parse(
                paginas,
                incluir_corte_idh=inp.incluir_corte_idh,
                incluir_inteiro_teor=inp.incluir_inteiro_teor,
            ),
            retomada=retomada,
        )

    def _pedir(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        """Todo pedido ao portal: a ``sleep_time`` do anterior, com o bloqueio do CloudFront conferido."""
        with self.intervalo_entre_pedidos.pedido(self.sleep_time):
            return self._request_with_retry(method, url, on_response=conferir_bloqueio, **kwargs)

    def cjsg_parse(
        self,
        resultados_brutos: list | PastaDeRetomada,
        criterio: str | None = None,
        *,
        incluir_corte_idh: bool = False,
    ) -> pd.DataFrame:
        """Lê as páginas de :meth:`cjsg_download`.

        As ementas já vêm completas de lá. Só pede ao portal as que faltam: as
        da Corte IDH, com ``incluir_corte_idh``, e as das páginas baixadas por
        uma versão anterior.

        Args:
            resultados_brutos: HTMLs de :meth:`cjsg_download`, ou a pasta de
                ``retomada``, já com as ementas completas.
            criterio: Termo da busca, repassado ao portal ao buscar a ementa
                completa; só muda o destaque, que o texto descarta.
            incluir_corte_idh: Mantém os precedentes da Corte IDH, como em
                :meth:`cjsg`.

        Returns:
            Uma linha por decisão, como em :meth:`cjsg`; ``inteiro_teor`` só
                das páginas baixadas com ``incluir_inteiro_teor``.

        Raises:
            TypeError: ``incluir_corte_idh`` que não é ``bool``.
            PaginaInesperadaError: HTML que não é página de resultados, ou
                página do portal no lugar de uma ementa.
            BotChallengeBlockedError: O CloudFront do portal bloqueou o pedido
                de uma ementa da primeira página da lista.
            ColetaParcialError: Um pedido de ementa falhou depois de outras
                páginas completadas, que estão em ``.resultado``; a mensagem
                diz de onde continuar.
            ValueError: ``incluir_corte_idh=True`` com uma pasta de ``retomada``
                coletada sem a Corte IDH.
        """
        exigir_bool_incluir_corte_idh(incluir_corte_idh)
        if not isinstance(resultados_brutos, (str, os.PathLike)):
            resultados_brutos = self._completar_paginas(
                list(resultados_brutos), criterio or "", incluir_corte_idh=incluir_corte_idh
            )
        return self._ler_paginas(resultados_brutos, incluir_corte_idh=incluir_corte_idh)

    def _completar_paginas(self, brutas: list[str], criterio: str, *, incluir_corte_idh: bool) -> list[str]:
        """As páginas de :meth:`cjsg_parse` com as ementas que faltam."""
        for html in brutas:  # antes do primeiro pedido
            exigir_pagina(html, PAGINA_DE_RESULTADOS)
        completas: list[str] = []
        try:
            # Na falha, ``extend`` já pôs na lista as anteriores.
            completas.extend(
                completar_pagina(html, self._pedir, criterio, incluir_corte_idh=incluir_corte_idh) for html in brutas
            )
        except Exception as exc:
            n = len(completas)
            mensagem = (
                f"TJPR: a leitura parou na {n + 1}ª de {len(brutas)} páginas, ao pedir uma ementa "
                f"({descrever_erro(exc)}). As anteriores estão, já lidas, no atributo .resultado do erro; para "
                f"continuar, leia resultados_brutos[{n}:]."
            )
            levantar_coleta_parcial(
                lambda paginas: self._ler_paginas(paginas, incluir_corte_idh=incluir_corte_idh),
                completas,
                exc,
                lambda: mensagem,
            )
            raise
        return completas

    def _ler_paginas(
        self,
        resultados_brutos: list | PastaDeRetomada,
        *,
        incluir_corte_idh: bool,
        incluir_inteiro_teor: bool = False,
    ) -> pd.DataFrame:
        tabela = tabela_da_retomada(
            resultados_brutos,
            lambda paginas: cjsg_parse(
                paginas,
                incluir_corte_idh=incluir_corte_idh,
                incluir_inteiro_teor=incluir_inteiro_teor,
            ),
            tribunal="TJPR",
            metodo="cjsg",
        )
        if isinstance(resultados_brutos, list):
            return tabela
        return ajustar_tabela_gravada(tabela, incluir_corte_idh=incluir_corte_idh)

    def cjsg(
        self,
        pesquisa: str | None = None,
        paginas: int | np.integer | list | range | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Pesquisa jurisprudência do TJPR.

        Args:
            pesquisa: Termo de busca livre.
            paginas: Páginas 1-based; ``None`` busca todas.
            **kwargs: [Filtros](../filtros.md#InputCJSGTJPR) de :class:`InputCJSGTJPR`.

        O portal mistura à tabela até 10 precedentes da Corte IDH por página.
        Por padrão eles ficam de fora, e a página rende menos de 50 linhas: a
        contagem do portal soma as duas fontes. Com ``retomada``, a pasta só
        tem a Corte IDH se ``incluir_corte_idh`` estava ligado; a mesma pasta
        não serve às duas opções.

        São 2 pedidos por página: a lista, que corta as ementas longas, e a
        página que traz todas elas inteiras. As da Corte IDH vêm uma por
        pedido, até 10 por página.

        A busca não traz o texto das decisões. Com ``incluir_inteiro_teor``,
        ele vem na coluna ``inteiro_teor``, em texto puro e um parágrafo por
        linha, no mesmo pedido das ementas (cerca de 1 MB por página), também
        nas monocráticas, que o portal publica sem ementa. É a
        transcrição que o portal mostra, sem as imagens e sem o voto vencido;
        o documento original é o de :meth:`baixar_acordaos`. Na busca de
        muitas páginas, use ``retomada``, que não guarda as páginas na memória.

        Raises:
            TypeError: Filtro desconhecido, ou ``incluir_corte_idh`` que não é ``bool``.
            ValidationError: Filtro inválido.
            ValueError: A primeira página baixada não permite fixar o total de
                páginas (:func:`juscraper.utils.pagination.resolve_total_pages`).
            PaginaInesperadaError: Resposta que não é a página de resultados (a
                da intranet, uma página de erro), ou página dentro do total vazia
                ou repetida, ou ementas e textos de outras decisões que não as
                da página.
            BotChallengeBlockedError: O CloudFront do portal bloqueou os
                pedidos na primeira página.
            ColetaParcialError: Falha, inclusive o bloqueio, depois de outras
                páginas baixadas. ``resultado`` traz as anteriores, completas,
                e a mensagem diz as que faltam. Com ``retomada``, repetir a
                chamada continua de onde parou.

        Avisos:
            ``EmentaPendenteWarning``: Decisões cuja ementa o portal ainda não
            liberou ("Conteúdo pendente de análise e liberação para consulta
            pública."), com a contagem; é comum (79 das 100 primeiras linhas de
            ``cjsg('"apostas online"')`` em 30/11/2026). Subclasse de
            ``UserWarning``, em ``juscraper.courts.tjpr.exceptions``.

        Returns:
            Uma linha por decisão, sem ``data_publicacao``, mais ``fonte`` e
                ``caso`` com ``incluir_corte_idh=True``; nas linhas da Corte IDH, ``processo``,
                ``orgao_julgador``, ``relator``, ``id_documento``,
                ``tipo_decisao`` e ``url_documento`` vêm vazios. ``ementa`` é ``None``
                na decisão monocrática, que o portal publica sem ementa, e na que
                tem a ementa pendente. ``tipo_decisao`` é ``"Acórdão"`` ou
                ``"Decisão monocrática"``, ``id_documento`` serve a
                :meth:`baixar_acordaos` e ``url_documento`` abre a decisão no
                portal. ``inteiro_teor``, só com ``incluir_inteiro_teor=True``,
                é ``None`` nas decisões em segredo de justiça e em parte das de
                1998, que o portal publica sem o texto.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpr = jus.scraper("tjpr")
            >>> df = tjpr.cjsg("dano moral", paginas=1, incluir_corte_idh=True)
            >>> corte_idh = df[df["fonte"] == "Corte IDH"]
            >>> df = tjpr.cjsg("dano moral", paginas=1, incluir_inteiro_teor=True)
        """
        pesquisa = normalize_pesquisa(pesquisa)
        brutos = super().cjsg_download(pesquisa, paginas, **kwargs)
        return self._ler_paginas(
            brutos,
            incluir_corte_idh=kwargs.get("incluir_corte_idh", False),
            incluir_inteiro_teor=kwargs.get("incluir_inteiro_teor", False),
        )

    def baixar_acordao(self, id_documento: str, diretorio: str | Path | None = None) -> str:
        """Baixa o arquivo de uma decisão da busca, acórdão ou monocrática, como o portal o serve.

        É um PDF ou, nas decisões mais novas, um ZIP com um ou mais PDFs (o
        acórdão e os votos vencidos), que fica como veio. São dois pedidos por
        decisão, a ``sleep_time`` um do outro: a página dela e o arquivo, cujo
        endereço o portal gera na página. O arquivo que já está no destino
        volta sem pedido.

        As decisões em segredo de justiça e as antigas não têm arquivo (em
        24/12/2026, tinham as de 2012 em diante, e não as de 2008 para trás);
        o texto das antigas vem no :meth:`cjsg` com ``incluir_inteiro_teor``.

        Args:
            id_documento: Coluna ``id_documento`` do :meth:`cjsg`.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`. O
                arquivo vai para ``<diretorio>/acordaos/<id_documento>.pdf`` ou
                ``.zip``.

        Raises:
            IdDocumentoInvalidoError: ``id_documento`` que não é só dígitos,
                como a célula vazia; antes do pedido. Subclasse de ``ValueError``.
            ArquivoIndisponivelError: O portal não oferece o arquivo da decisão.
            ArquivoInesperadoError: O arquivo não é PDF nem ZIP; nada é gravado.
            PaginaInesperadaError: O portal respondeu com outra página.
            BotChallengeBlockedError: O CloudFront do portal bloqueou o pedido.

        Returns:
            Caminho do arquivo gravado.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpr = jus.scraper("tjpr")
            >>> df = tjpr.cjsg("dano moral", paginas=1)
            >>> caminho = tjpr.baixar_acordao(df["id_documento"].iloc[0])
        """
        codigo = id_da_linha(id_documento)
        pasta = Path(diretorio if diretorio is not None else self.download_path) / "acordaos"
        baixado = arquivo_no_destino(pasta, codigo, (".pdf", ".zip"))
        if baixado is not None:
            return str(baixado)
        pagina = self._pedir("GET", url_da_decisao(codigo), perfil="inteiro_teor")
        arquivo = self._pedir("GET", url_do_arquivo(pagina, codigo), perfil="inteiro_teor")
        return str(gravar_arquivo(arquivo.content, pasta / f"{codigo}{extensao_do_arquivo(arquivo)}"))

    def baixar_acordaos(
        self, cjsg: pd.DataFrame, diretorio: str | Path | None = None, *, retomada: str | Path | None = None
    ) -> pd.DataFrame:
        """Baixa o arquivo de cada linha do cjsg, acórdão ou monocrática; ver :meth:`baixar_acordao`.

        Dois pedidos por linha, na ordem da tabela; a linha cujo arquivo já
        está em ``diretorio`` não faz pedido, e a falha de uma linha não
        interrompe o lote. Para só o texto,
        ``cjsg(..., incluir_inteiro_teor=True)`` faz 2 pedidos por página
        de até 50 decisões.

        Args:
            cjsg: Saída de :meth:`cjsg`, ou tabela com a coluna ``id_documento``.
            diretorio: Pasta de destino; ``None`` usa :attr:`download_path`.
            retomada: Pasta da coleta retomável: cada linha vai para ela assim
                que baixada, e repetir a chamada pede só as que faltam, que
                falharam por motivo passageiro ou cujo arquivo não está mais no
                caminho gravado.

        Raises:
            pydantic.ValidationError: ``cjsg`` que não é ``DataFrame``, ou
                ``diretorio`` ou ``retomada`` de tipo errado; nada é pedido.
            PastaRecusadaError: Pasta de ``retomada`` de outra tabela.

        Returns:
            As linhas da entrada com ``caminho_acordao`` (``None`` na falha) e
                ``motivo_falha``: ``entrada_invalida`` (também nas linhas da
                Corte IDH), ``nao_encontrado`` (sem arquivo no portal),
                ``nao_pdf``, ``resposta_inesperada`` ou um motivo de rede de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, num
                ``UserWarning`` ao fim. O primeiro ``bloqueio_anti_bot`` ou
                ``erro_de_gravacao`` encerra o lote, e as linhas seguintes saem
                com ele, sem pedido.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> tjpr = jus.scraper("tjpr")
            >>> df = tjpr.cjsg("dano moral", paginas=1)
            >>> df = tjpr.baixar_acordaos(df.head(5), diretorio="tjpr")
        """
        inp = InputBaixarAcordaosTJPR(cjsg=cjsg, diretorio=diretorio, retomada=retomada)
        return baixar_em_lote(
            inp.cjsg,
            lambda linha: self.baixar_acordao(linha.id_documento, inp.diretorio),
            LOTE_ACORDAOS,
            Chamada("TJPR", "TJPRScraper.baixar_acordaos"),
            inp=inp,
        )
