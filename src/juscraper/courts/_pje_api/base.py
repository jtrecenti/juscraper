"""Base dos raspadores da consulta pública do PJe que consome a API JSON ``/v1``.

A subclasse declara as instalações de 1º e 2º grau
(:attr:`PJeAPIScraper.APLICACAO_1G` e :attr:`PJeAPIScraper.APLICACAO_2G`), a
sigla e os schemas de entrada; o ``cpopg``, o ``cposg`` e os pares
``*_download``/``*_parse`` ficam aqui. A instalação que declara
``tls_navegador`` recebe o transporte de :mod:`juscraper.core.tls_navegador`.
"""
from __future__ import annotations

import os
from collections.abc import Iterable
from functools import partial
from pathlib import Path
from typing import Any, ClassVar

import pandas as pd
import requests
from pydantic import ValidationError
from tqdm import tqdm

from ...core.base import recusar_kwargs_sem_efeito
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_RESPOSTA_INESPERADA,
    avisar_falhas_de_processos,
    consultar_em_lote,
    consultar_processo,
    falha_vira_linha,
    linha_com_colunas,
    linhas_de_processos,
)
from ...core.http import HTTPScraper
from ...core.intervalo import IntervaloEntrePedidos
from ...core.pecas import ConsultaComPecas, Peca, avisar_falhas_da_tabela, baixar_pecas
from ...core.tls_navegador import montar_tls_navegador
from ...utils.cnj import cnj_da_entrada, format_cnj, numero_de_processo_valido
from ...utils.pagination.retomada import PastaDeRetomada, Retomada, baixar_com_retomada, tabela_da_retomada
from ...utils.params import raise_on_extra_kwargs
from .download import API_HEADERS, AplicacaoPJe, baixar_documento, baixar_processo, motivo_dos_recursos, token_valido
from .parse import COLUNAS_DETALHE, _itens, parse_processo
from .schemas import CnjInputPJe

_Consulta = ConsultaComPecas[dict[str, Any]]
"""Consulta de um CNJ, com os envelopes JSON em ``bruto``."""


def _id_documento(doc: object) -> object:
    """O ``id`` de um item de ``documentos``, sem validar; ``None`` fora de dicionário."""
    return doc.get("id") if isinstance(doc, dict) else None


class PJeAPIScraper(HTTPScraper):
    """Consulta processual de 1º e 2º grau na consulta pública do PJe (API JSON).

    A subclasse define :attr:`TRIBUNAL_NAME`, :attr:`APLICACAO_1G`,
    :attr:`APLICACAO_2G`, :attr:`INPUT_CPOPG`, :attr:`INPUT_CPOSG` e os perfis
    HTTP ``"api"`` (busca e detalhe) e ``"documento"`` (PDF das peças) em
    ``perfis_http``.
    """

    #: Sigla do tribunal: logger ``juscraper.<sigla>``, barra de progresso e mensagens.
    TRIBUNAL_NAME: str = ""
    #: Instalação consultada pelo ``cpopg``.
    APLICACAO_1G: ClassVar[AplicacaoPJe]
    #: Instalação consultada pelo ``cposg``.
    APLICACAO_2G: ClassVar[AplicacaoPJe]
    #: Schema dos argumentos do ``cpopg`` (``extra="forbid"``).
    INPUT_CPOPG: type[CnjInputPJe]
    #: Schema dos argumentos do ``cposg`` (``extra="forbid"``).
    INPUT_CPOSG: type[CnjInputPJe]

    def __init__(
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador; ``kwargs`` seguem para :class:`HTTPScraper` (``politica=``, por exemplo)."""
        super().__init__(
            self.TRIBUNAL_NAME,
            verbose=verbose,
            download_path=download_path,
            sleep_time=sleep_time,
            **kwargs,
        )
        self._logger = self.APLICACAO_1G.logger
        self._intervalo_pecas = IntervaloEntrePedidos()

    def _configure_session(self, session: requests.Session) -> None:
        """Cabeçalhos de uma chamada XHR do Chrome e TLS de navegador nas instalações que o exigem."""
        session.headers.update(API_HEADERS)
        bases = [app.api_url for app in (self.APLICACAO_1G, self.APLICACAO_2G) if app.tls_navegador]
        if bases:
            montar_tls_navegador(session, bases, self.TRIBUNAL_NAME)

    # --- internos -------------------------------------------------------

    def _validar(
        self, schema: type[CnjInputPJe], endpoint: str, id_cnj: str | Iterable[str], **kwargs: Any
    ) -> tuple[CnjInputPJe, list[str]]:
        """Valida pelo schema e devolve a entrada validada e os CNJs, os válidos sem a máscara.

        O item inválido da coleção segue como veio e sai ``entrada_invalida``
        em :meth:`_baixar`, sem pedido.

        O rótulo do método segue no ``context`` da validação, para o aviso do
        schema citá-lo (:class:`~juscraper.schemas.DownloadPecasMixin`).
        """
        rotulo = f"{type(self).__name__}.{endpoint}"
        try:
            inp = schema.model_validate({"id_cnj": id_cnj, **kwargs}, context={"metodo": rotulo})
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, rotulo, schema_cls=schema)
            raise
        return inp, [cnj_da_entrada(c) for c in inp.id_cnj]

    def _alvo(self, endpoint: str) -> tuple[type[CnjInputPJe], AplicacaoPJe]:
        """Schema de entrada e instalação que atendem ``cpopg`` ou ``cposg``."""
        if endpoint == "cposg":
            return self.INPUT_CPOSG, self.APLICACAO_2G
        return self.INPUT_CPOPG, self.APLICACAO_1G

    def _baixar(
        self,
        cnjs: list[str],
        app: AplicacaoPJe,
        endpoint: str,
        pecas_dir: str | None = None,
        retomada: Retomada | None = None,
    ) -> list[_Consulta]:
        """A consulta de cada CNJ, na ordem da entrada; o CNJ que falha sai com ``bruto`` ``None`` e o motivo.

        Com ``pecas_dir``, as peças de cada processo vêm logo depois dos seus
        envelopes. O bloqueio anti-bot encerra o lote: o CNJ bloqueado e os
        seguintes saem ``bloqueio_anti_bot``, sem pedido. Com ``retomada``, cada
        CNJ vai para a pasta como a linha de :meth:`_tabela`.
        """
        return consultar_em_lote(
            tqdm(cnjs, desc=f"{self.TRIBUNAL_NAME} {endpoint}"),
            lambda cnj: self._consultar(cnj, app, pecas_dir),
            lambda motivo: _Consulta(None, motivo, [], []),
            sleep_time=self.sleep_time,
            retomada=retomada,
            tabela_do_item=lambda cnj, consulta: self._tabela([consulta], [cnj], pecas=pecas_dir is not None),
            motivo_na_pasta=ConsultaComPecas.motivo_na_pasta,
            valido=numero_de_processo_valido,
        )

    def _consultar(self, cnj: str, app: AplicacaoPJe, pecas_dir: str | None) -> _Consulta:
        """A consulta de um CNJ (peças só com ``pecas_dir``)."""
        bruto, motivo = consultar_processo(
            lambda c: baixar_processo(self._request_with_retry, app, format_cnj(c), sleep_time=self.sleep_time),
            cnj,
            tribunal=self.TRIBUNAL_NAME,
            logger=self._logger,
        )
        # O processo com recurso paginado que falhou sai com os dados e o motivo dele (baixar_processo).
        motivo = motivo or motivo_dos_recursos(bruto)
        if bruto is None or pecas_dir is None:
            return _Consulta(bruto, motivo, [], [])
        consulta = self._pecas_do_processo(cnj, bruto, app, pecas_dir)
        return consulta._replace(motivo=consulta.motivo or motivo)

    def _linhas(
        self, brutos: list[dict[str, Any] | None], id_cnj_list: list[str], motivos: list[str | None]
    ) -> list[dict[str, Any]]:
        """Uma linha por CNJ, com ``id_cnj`` primeiro e ``motivo_falha`` por último.

        Bruto ``None`` ou recusado pelo parser vira linha com ``id_cnj`` e as
        colunas de :data:`COLUNAS_DETALHE` em ``None``; o recusado ganha
        ``resposta_inesperada`` quando não trazia motivo.
        """
        if len(brutos) != len(id_cnj_list):
            raise ValueError(
                f"brutos e id_cnj_list precisam ter o mesmo tamanho ({len(brutos)} != {len(id_cnj_list)})"
            )
        # O HTML do portal JSF antigo (o que ``cpopg_download`` devolvia antes
        # da API) viraria linha só com ``id_cnj``. Recusar a entrada inteira
        # deixa a migração explícita.
        invalidos = sorted({type(b).__name__ for b in brutos if b is not None and not isinstance(b, dict)})
        if invalidos:
            raise TypeError(
                f"{self.TRIBUNAL_NAME}: os brutos agora são os dicionários com os envelopes JSON da API que "
                f"o *_download devolve, não o HTML do portal antigo (recebido: {', '.join(invalidos)}). "
                "Baixe de novo com o *_download."
            )
        # O motivo do recurso que falhou vem no bruto, também no fluxo em duas etapas.
        motivos = [motivo or motivo_dos_recursos(bruto) for bruto, motivo in zip(brutos, motivos, strict=True)]
        rows = linhas_de_processos(id_cnj_list, brutos, motivos, parse=parse_processo, logger=self._logger)
        return [linha_com_colunas(row, ("id_cnj", *COLUNAS_DETALHE)) for row in rows]

    def _avisar(self, cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
        """Um ``UserWarning`` com os CNJs que falharam, atribuído ao método público ``metodo``."""
        avisar_falhas_de_processos(cnjs, motivos, f"{type(self).__name__}.{metodo}")

    def _parse(
        self,
        brutos: list[dict[str, Any] | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None,
        endpoint: str,
        metodo: str,
    ) -> pd.DataFrame:
        """DataFrame do fluxo em duas etapas, sem a coluna ``motivo_falha``; o da pasta da retomada, com ela.

        Um ``None`` do download pode ser processo ausente ou consulta que
        falhou, e só o método composto sabe qual.
        """
        if isinstance(brutos, (str, os.PathLike)):
            return tabela_da_retomada(
                brutos, lambda _: self._tabela([], [], pecas=False), tribunal=self.TRIBUNAL_NAME, metodo=endpoint,
            )
        if id_cnj_list is None:
            raise TypeError(f"{type(self).__name__}.{metodo} exige id_cnj_list com a lista de brutos")
        rows = self._linhas(brutos, id_cnj_list, [None] * len(brutos))
        self._avisar(id_cnj_list, [row.pop(COLUNA_MOTIVO_FALHA) for row in rows], metodo)
        return pd.DataFrame(rows)

    def _download(
        self, endpoint: str, metodo: str, id_cnj: str | Iterable[str], **kwargs: Any
    ) -> list[dict[str, Any] | None] | str:
        """Os brutos de ``*_download``, com as falhas num aviso; com ``retomada``, a pasta."""
        schema, app = self._alvo(endpoint)
        recusar_kwargs_sem_efeito(
            kwargs, schema, ("download_pecas", "diretorio"), f"{type(self).__name__}.{metodo}",
            f"para baixar as peças, use {endpoint}(..., download_pecas=True)",
        )
        inp, cnjs = self._validar(schema, metodo, id_cnj, **kwargs)
        if inp.retomada is not None:
            pasta = self._baixar_na_pasta(inp, cnjs, app, endpoint, None)
            avisar_falhas_da_tabela(self._parse(pasta, None, endpoint, metodo), f"{type(self).__name__}.{metodo}")
            return pasta
        consultas = self._baixar(cnjs, app, endpoint)
        self._avisar(cnjs, [c.motivo for c in consultas], metodo)
        return [c.bruto for c in consultas]

    def _baixar_na_pasta(
        self, inp: CnjInputPJe, cnjs: list[str], app: AplicacaoPJe, endpoint: str, pecas_dir: str | None
    ) -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        return str(baixar_com_retomada(
            inp,
            tribunal=self.TRIBUNAL_NAME,
            metodo=endpoint,
            unidade="item",
            baixar=lambda retomada: self._baixar(cnjs, app, endpoint, pecas_dir, retomada),
        ))

    def _tabela(self, consultas: list[_Consulta], cnjs: list[str], *, pecas: bool) -> pd.DataFrame:
        """As linhas das ``consultas``, com ``motivo_falha`` por último e, com ``pecas``, as colunas das peças."""
        rows = self._linhas([c.bruto for c in consultas], cnjs, [c.motivo for c in consultas])
        df = pd.DataFrame(rows, columns=None if rows else ["id_cnj", *COLUNAS_DETALHE, COLUNA_MOTIVO_FALHA])
        # Sem isto, o primeiro CNJ que falha põe motivo_falha logo depois de id_cnj.
        df[COLUNA_MOTIVO_FALHA] = df.pop(COLUNA_MOTIVO_FALHA)
        if pecas:
            df["pecas"] = [c.pecas for c in consultas]
            # Os stubs do pandas não aceitam coluna de listas.
            df["pecas_falhas"] = [c.pecas_falhas for c in consultas]  # type: ignore[assignment]
        return df

    def _consulta(
        self,
        endpoint: str,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool,
        diretorio: str | Path | None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        schema, app = self._alvo(endpoint)
        inp, cnjs = self._validar(
            schema, endpoint, id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs
        )
        pecas_dir = self._pasta_das_pecas(diretorio=inp.diretorio, download_pecas=inp.download_pecas)
        if inp.retomada is None:
            df = self._tabela(self._baixar(cnjs, app, endpoint, pecas_dir), cnjs, pecas=download_pecas)
        else:
            pasta = self._baixar_na_pasta(inp, cnjs, app, endpoint, pecas_dir)
            df = tabela_da_retomada(
                pasta,
                lambda _: self._tabela([], [], pecas=download_pecas),
                tribunal=self.TRIBUNAL_NAME,
                metodo=endpoint,
            )
        avisar_falhas_da_tabela(df, f"{type(self).__name__}.{endpoint}")
        return df

    def _pecas_do_processo(self, cnj: str, bruto: dict[str, Any], app: AplicacaoPJe, base_dir: str) -> _Consulta:
        """Grava o PDF de cada documento em ``<base_dir>/<cnj>/<id do documento>.pdf``.

        O PDF que já está lá não é pedido de novo, e a peça que falha vai para
        ``pecas_falhas``. O bloqueio anti-bot e o erro de gravação param as
        peças do processo e o lote (:func:`~juscraper.core.pecas.encerrar_pecas`).
        Lista de documentos fora do formato fica sem peças, com aviso no log.
        """
        # A 1ª peça também espera o intervalo, contado do fim dos envelopes, que acabaram de chegar.
        self._intervalo_pecas.marcar_pedido()
        alvo = self._documentos_do_processo(cnj, bruto)
        if alvo is None:
            return _Consulta(bruto, None, [], [])
        id_processo, documentos = alvo
        proc_dir = Path(base_dir) / cnj
        pecas = [self._peca(cnj, doc, proc_dir, app, id_processo) for doc in documentos]
        return baixar_pecas(bruto, pecas, rotulo=f"{self.TRIBUNAL_NAME}, processo {cnj}", logger=self._logger)

    def _documentos_do_processo(self, cnj: str, bruto: dict[str, Any]) -> tuple[str, list[object]] | None:
        """``idProcesso`` e documentos de um processo; ``None`` quando não há peças a baixar.

        O envelope malformado já virou linha só com ``id_cnj``; sem este
        ``try``, levantaria aqui e derrubaria o lote.
        """
        try:
            id_processo = bruto["busca"]["idProcesso"]
            documentos: list[object] = list(_itens(bruto.get("documentos") or []))
        except Exception as exc:
            if not falha_vira_linha(exc):
                raise
            self._logger.warning("Peças do %s puladas: documentos fora do formato esperado: %s", cnj, exc)
            return None
        return id_processo, documentos

    def _peca(
        self, cnj: str, doc: object, proc_dir: Path, app: AplicacaoPJe, id_processo: str
    ) -> Peca | dict[str, Any]:
        """A peça de um documento (para ``baixar_pecas``), ou a falha da peça pulada.

        O ``id`` do documento vira nome de arquivo: ausente, fora de
        :func:`token_valido` ou fora do diretório do processo, sai
        ``resposta_inesperada`` antes do pedido.
        """
        id_documento = _id_documento(doc)
        falha = {"id": id_documento, COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA}
        if not token_valido(id_documento):
            self._logger.warning("Peça do %s pulada: id de documento inválido %r", cnj, id_documento)
            return falha
        path = proc_dir / f"{id_documento}.pdf"
        if path.resolve().parent != proc_dir.resolve():
            self._logger.warning("Peça do %s pulada: %r sai do diretório do processo", cnj, id_documento)
            return falha
        return Peca(id_documento, path, partial(self._pedir_documento, app, id_documento, id_processo))

    def _pedir_documento(self, app: AplicacaoPJe, id_documento: str, id_processo: str) -> bytes:
        """O PDF do documento, a ``sleep_time`` ou mais do fim do pedido anterior (dos envelopes, na 1ª peça)."""
        with self._intervalo_pecas.pedido(self.sleep_time):
            return baixar_documento(self._request_with_retry, app, id_documento, id_processo)

    # --- API pública ----------------------------------------------------

    def cpopg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict[str, Any] | None] | str:
        """Baixa os envelopes JSON de 1º grau de cada CNJ, com os argumentos de :meth:`cpopg`, sem as peças.

        ``download_pecas=True`` ou ``diretorio`` levantam ``TypeError``. As
        falhas saem num único ``UserWarning`` ao fim, e o bloqueio anti-bot
        encerra o lote.

        Returns:
            Lista alinhada à entrada, com o dicionário de envelopes JSON de
                cada processo ou ``None``; com ``retomada``, a pasta, que
                :meth:`cpopg_parse` lê.
        """
        return self._download("cpopg", "cpopg_download", id_cnj, **kwargs)

    def cpopg_parse(
        self,
        brutos: list[dict[str, Any] | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Lê a saída de :meth:`cpopg_download`, uma linha por CNJ.

        Args:
            brutos: Lista de :meth:`cpopg_download` (``None`` vira linha só com
                ``id_cnj``), ou a pasta de ``retomada``.
            id_cnj_list: CNJs na ordem de ``brutos``; dispensado com a pasta.

        Raises:
            TypeError: Item que não é dicionário nem ``None`` (o HTML do portal
                antigo, por exemplo), ou lista sem ``id_cnj_list``.
            ValueError: ``brutos`` e ``id_cnj_list`` de tamanhos diferentes.

        Returns:
            As colunas de :meth:`cpopg`, sem ``motivo_falha``, que só
                :meth:`cpopg` sabe (a pasta o traz). O bruto que o parser recusa
                entra num ``UserWarning``.
        """
        return self._parse(brutos, id_cnj_list, "cpopg", "cpopg_parse")

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 1º grau na consulta pública do PJe.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Se ``True``, baixa o PDF de cada documento do
                processo, logo depois dos dados; o PDF que já está em
                ``diretorio`` não é pedido de novo. Só por nome.
            diretorio: Pasta das peças, em ``<diretorio>/<cnj>/<id>.pdf``;
                ``None`` usa ``download_path``. Só vale com ``download_pecas=True``.
            **kwargs: [Filtros](../filtros.qmd#InputCpopgTRF1) de :class:`InputCpopgTRF1`.

        Returns:
            Uma linha por CNJ, com ``motivo_falha`` e, com ``download_pecas``,
                ``pecas`` (caminhos gravados) e ``pecas_falhas``
                (``{"id", "motivo_falha"}``). O CNJ que a consulta não devolve
                (inexistente ou em segredo) sai só com ``id_cnj`` e motivo
                ``None``; o que falha, com o motivo de
                :data:`~juscraper.core.failures.MOTIVOS_FALHA`, e o lote segue.
                O bloqueio anti-bot encerra o lote: ele e os seguintes saem
                ``bloqueio_anti_bot``. O erro de gravação de uma peça para as
                peças do processo, com ``erro_de_gravacao``. As falhas saem num
                ``UserWarning`` ao fim.

        Raises:
            TypeError: Argumento desconhecido.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``; a
            consulta segue sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")
            >>> df = trf1.cpopg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cpopg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)

    def cposg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict[str, Any] | None] | str:
        """Baixa os envelopes JSON de 2º grau de cada CNJ, com os argumentos de :meth:`cposg`, sem as peças.

        Mesmo retorno e mesmos avisos de :meth:`cpopg_download`.

        Returns:
            Lista alinhada à entrada, com o dicionário de envelopes JSON de
                cada processo ou ``None``; com ``retomada``, a pasta.
        """
        return self._download("cposg", "cposg_download", id_cnj, **kwargs)

    def cposg_parse(
        self, brutos: list[dict[str, Any] | None] | PastaDeRetomada, id_cnj_list: list[str] | None = None
    ) -> pd.DataFrame:
        """Lê a saída de :meth:`cposg_download`, como :meth:`cpopg_parse`.

        Args:
            brutos: Lista de :meth:`cposg_download`, ou a pasta de ``retomada``.
            id_cnj_list: CNJs na ordem de ``brutos``; dispensado com a pasta.

        Returns:
            As colunas de :meth:`cposg`, sem ``motivo_falha``.

        Raises:
            TypeError: Item que não é dicionário nem ``None``, ou lista sem ``id_cnj_list``.
            ValueError: ``brutos`` e ``id_cnj_list`` de tamanhos diferentes.
        """
        return self._parse(brutos, id_cnj_list, "cposg", "cposg_parse")

    def cposg(
        self,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 2º grau na consulta pública do PJe.

        O CNJ do recurso costuma ser o do processo de origem. Se a busca
        devolver mais de um processo com o número, só o primeiro é consultado,
        com aviso no logger ``juscraper.<sigla>``. No TRF1 e no TRF3, exige o
        extra ``juscraper[tls]``: a API de 2º grau só responde a TLS de
        navegador.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Como em :meth:`cpopg`.
            diretorio: Como em :meth:`cpopg`.
            **kwargs: [Filtros](../filtros.qmd#InputCposgTRF1) de :class:`InputCposgTRF1`.

        Returns:
            As colunas e as falhas de :meth:`cpopg`. ``orgao_julgador_colegiado``
                traz a turma, e o CNJ sem recurso no 2º grau sai só com
                ``id_cnj`` e motivo ``None``.

        Raises:
            TypeError: Argumento desconhecido.
            ExtraAusenteError: O extra ``juscraper[tls]`` não está instalado.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``; a
            consulta segue sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")
            >>> df = trf1.cposg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cposg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)
