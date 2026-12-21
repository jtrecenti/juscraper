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
        """A consulta de cada CNJ, na ordem da entrada.

        Com ``pecas_dir``, as peças de cada processo são baixadas logo depois
        dos seus envelopes. Um CNJ que falha sai com ``bruto`` ``None`` e o
        motivo, e o lote segue. O bloqueio anti-bot vale para a sessão inteira:
        ele encerra o lote, e o CNJ bloqueado (nos envelopes ou nas peças) e os
        seguintes saem com ``bloqueio_anti_bot`` sem novos pedidos. Processo
        que a busca não acha sai com ``bruto`` ``None`` sem motivo.
        ``ExtraAusenteError`` (o ``juscraper[tls]`` do TRF3 e do 2º grau do TRF1) propaga.
        Com ``retomada``, cada CNJ vai para a pasta como a linha que
        :meth:`_tabela` dá a ele (unidade ``item``), e o processo com peça que
        falhou por motivo passageiro é pedido de novo na retomada
        (:meth:`~juscraper.core.pecas.ConsultaComPecas.motivo_na_pasta`).
        """
        return consultar_em_lote(
            tqdm(cnjs, desc=f"{self.TRIBUNAL_NAME} {endpoint}"),
            lambda cnj: self._consultar(cnj, app, pecas_dir),
            lambda _cnj, motivo: _Consulta(None, motivo, [], []),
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

        Um ``None`` vindo do download pode ser processo ausente ou consulta que
        falhou, e só o método composto sabe qual. O bruto que o parser recusa
        entra no aviso. A pasta (o retorno do ``*_download`` com
        ``retomada``) guarda as linhas do método composto, com o motivo, e
        só se lê pelo ``endpoint`` que a gravou.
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

        O PDF que já está lá não é pedido de novo
        (:func:`~juscraper.core.pecas.baixar_pecas`). A peça que falha vai
        para ``pecas_falhas`` com o motivo, e as demais seguem. O bloqueio
        anti-bot e o erro ao gravar no disco (cheio, sem permissão) param as
        peças do processo (:func:`~juscraper.core.pecas.encerrar_pecas`): a da vez e as
        seguintes, que não são pedidas, entram em ``pecas_falhas`` com
        ``bloqueio_anti_bot`` ou ``erro_de_gravacao``, e a consulta sai com
        esse motivo, que encerra também o lote
        (:data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM`), como na
        família ``_trf``. Lista de documentos fora do formato
        esperado vira aviso no log e o processo fica sem peças, sem derrubar o
        lote.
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

        ``linhas_de_processos`` já transformou o processo com envelope
        malformado em linha só com ``id_cnj``; sem este ``try`` o mesmo
        envelope levantaria aqui e a chamada perderia o DataFrame do lote
        inteiro. ``baixar_processo`` já recusou ``idProcesso`` inválido, e
        ``baixar_documento`` confere de novo antes de montar a URL.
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

        O ``id`` do documento vem do servidor e vira nome de arquivo: ``id``
        ausente ou recusado por :func:`token_valido` (alfabeto ou comprimento)
        sai ``resposta_inesperada`` antes de qualquer requisição, e o caminho
        final ainda é conferido contra o diretório do processo, antes de
        ``baixar_pecas`` olhar o destino. Os erros do pedido sobem para
        ``baixar_pecas``, que dá o motivo da peça e grava o conteúdo com
        :func:`~juscraper.core.download.gravar_arquivo`.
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
        """Baixa os envelopes JSON de 1º grau de cada CNJ, sem parsear.

        Aceita os argumentos de :meth:`cpopg`, mas não baixa peças:
        ``download_pecas=True`` ou um ``diretorio`` levantam ``TypeError``.
        Devolve uma lista alinhada à entrada: um
        dicionário por processo (chaves ``busca``, ``dados`` e uma por recurso
        paginado) ou ``None`` para o CNJ que a consulta pública não devolveu
        ou cuja consulta falhou. As falhas entram num único ``UserWarning`` ao
        fim; :meth:`cpopg` traz o motivo de cada uma em ``motivo_falha``. Um
        bloqueio anti-bot encerra o lote, e os CNJs restantes saem ``None``.

        Com ``retomada``, cada CNJ vai para a pasta como a linha de
        :meth:`cpopg` (com ``motivo_falha``), e o retorno é a pasta, que
        :meth:`cpopg_parse` lê.

        Returns:
            Lista alinhada à entrada, com o dicionário de envelopes JSON de
                cada processo ou ``None``; com ``retomada``, a pasta.
        """
        return self._download("cpopg", "cpopg_download", id_cnj, **kwargs)

    def cpopg_parse(
        self,
        brutos: list[dict[str, Any] | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        Sem a coluna ``motivo_falha``: um ``None`` vindo de
        :meth:`cpopg_download` pode ser processo ausente ou consulta que
        falhou, e só :meth:`cpopg` sabe qual. O bruto que o parser recusa vira
        linha só com ``id_cnj`` e entra num ``UserWarning``. A pasta de
        ``retomada`` sai como em :meth:`cpopg`, com ``motivo_falha``.

        Args:
            brutos: Lista devolvida por :meth:`cpopg_download`, com um
                dicionário de envelopes JSON ou ``None`` por CNJ (entradas
                ``None`` viram linha só com ``id_cnj``), ou a pasta de
                ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``brutos``; obrigatório com a
                lista, dispensado com a pasta.

        Raises:
            TypeError: Item de ``brutos`` que não é dicionário nem ``None``
                (o HTML do portal antigo, por exemplo), ou lista sem
                ``id_cnj_list``.
            ValueError: ``brutos`` e ``id_cnj_list`` de tamanhos diferentes.

        Returns:
            Uma linha por CNJ, com as colunas de :meth:`cpopg`, exceto
                ``motivo_falha`` (que vem com a pasta).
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
            download_pecas: Se ``True``, baixa o PDF de cada documento listado
                no processo, logo depois dos dados do processo; o PDF que já
                está em ``diretorio`` não é pedido de novo. Só por nome.
                Default ``False``.
            diretorio: Onde gravar as peças, em ``<diretorio>/<cnj>/<id>.pdf``.
                Quando omitido, usa ``download_path`` do construtor. Só tem
                efeito com ``download_pecas=True``.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e
                  repetir a chamada com os mesmos CNJs e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro, também numa peça (e aí só as peças que
                  faltam); a tabela devolvida é a da pasta. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            DataFrame com uma linha por CNJ e as colunas ``id_cnj``,
                ``processo``, ``classe``, ``assunto``, ``data_distribuicao``
                (``DD/MM/AAAA``), ``orgao_julgador``, ``orgao_julgador_colegiado``,
                ``jurisdicao``, ``endereco_orgao``, ``polo_ativo``,
                ``polo_passivo``, ``outros_interessados``, ``movimentacoes``,
                ``documentos`` e ``motivo_falha``. Com ``download_pecas=True``,
                ganha ``pecas``, a lista de caminhos gravados, e
                ``pecas_falhas``, as peças que não puderam ser baixadas, cada
                uma como ``{"id": <id da peça>, "motivo_falha": <motivo>}``; as
                falhas de peça saem num ``UserWarning`` próprio ao fim e não
                mudam ``motivo_falha`` do processo, salvo o bloqueio anti-bot
                (abaixo).

                ``motivo_falha`` é ``None`` quando a consulta respondeu,
                inclusive para o CNJ que a consulta pública não devolve
                (inexistente ou em segredo de justiça), que sai como linha só
                com ``id_cnj``. Quando a consulta de um CNJ falha, a linha sai
                só com ``id_cnj`` e o motivo, no vocabulário de
                :data:`juscraper.core.failures.MOTIVOS_FALHA` (erro HTTP ou de
                rede na busca ou em ``/dados`` depois das tentativas;
                ``resposta_inesperada`` para resposta fora do formato
                esperado), e o lote segue. As falhas entram num único
                ``UserWarning`` ao fim
                (:class:`~juscraper.core.exceptions.BloqueioAntiBotWarning`
                quando há bloqueio anti-bot).

                Um bloqueio anti-bot vale para a sessão inteira: o lote para
                no CNJ bloqueado, sem novos pedidos, e ele e os seguintes saem
                com ``bloqueio_anti_bot``. As linhas anteriores são
                preservadas, com as peças já gravadas. O processo bloqueado
                nas peças sai com os dados lidos, as peças já gravadas e
                ``bloqueio_anti_bot``; a bloqueada e as seguintes entram em
                ``pecas_falhas``. Aguarde alguns minutos ou troque de IP e peça
                de novo só as linhas com ``motivo_falha``. Um erro ao gravar
                uma peça (disco cheio, sem permissão) para as peças daquele
                processo do mesmo jeito, com ``erro_de_gravacao``, e o lote
                segue.

        Raises:
            TypeError: Kwarg desconhecido.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``. A
            consulta segue, sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")
            >>> df = trf1.cpopg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cpopg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)

    def cposg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict[str, Any] | None] | str:
        """Baixa os envelopes JSON de 2º grau de cada CNJ, sem parsear.

        Mesmo retorno e mesmos avisos de :meth:`cpopg_download`, consultando a
        aplicação de 2º grau. Os argumentos são os de :meth:`cposg`, mas não
        baixa peças: ``download_pecas=True`` ou um ``diretorio`` levantam
        ``TypeError``.

        Returns:
            Lista alinhada à entrada, com o dicionário de envelopes JSON de
                cada processo ou ``None``; com ``retomada``, a pasta.
        """
        return self._download("cposg", "cposg_download", id_cnj, **kwargs)

    def cposg_parse(
        self, brutos: list[dict[str, Any] | None] | PastaDeRetomada, id_cnj_list: list[str] | None = None
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cposg_download` num DataFrame, uma linha por CNJ.

        Como :meth:`cpopg_parse`, sem a coluna ``motivo_falha`` (que vem com a pasta).

        Args:
            brutos: Lista devolvida por :meth:`cposg_download`, com um
                dicionário de envelopes JSON ou ``None`` por CNJ, ou a pasta
                de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``brutos``; obrigatório com a
                lista, dispensado com a pasta.

        Returns:
            Uma linha por CNJ, com as colunas de :meth:`cposg`, exceto
                ``motivo_falha``.

        Raises:
            TypeError: Item de ``brutos`` que não é dicionário nem ``None``,
                ou lista sem ``id_cnj_list``.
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

        O CNJ do recurso costuma ser o mesmo do processo de origem; a consulta
        de 2º grau devolve o recurso (apelação, agravo, remessa) que tramita
        no tribunal com esse número. Se a busca devolver mais de um processo
        com o número pedido, só o primeiro é consultado, e o logger
        ``juscraper.<sigla>`` (``juscraper.trf1``, ``juscraper.trf3``) avisa
        quantos a busca devolveu; nas consultas observadas a busca devolveu
        no máximo um.

        No TRF1 e no TRF3, exige o extra ``juscraper[tls]``: a API de 2º grau
        só responde a clientes com TLS de navegador (Cloudflare no TRF1,
        Akamai no TRF3).

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Se ``True``, baixa o PDF de cada documento listado
                no processo, logo depois dos dados do processo; o PDF que já
                está em ``diretorio`` não é pedido de novo. Só por nome.
                Default ``False``.
            diretorio: Onde gravar as peças, em ``<diretorio>/<cnj>/<id>.pdf``.
                Quando omitido, usa ``download_path`` do construtor. Só tem
                efeito com ``download_pecas=True``.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e
                  repetir a chamada com os mesmos CNJs e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro, também numa peça (e aí só as peças que
                  faltam); a tabela devolvida é a da pasta. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Returns:
            DataFrame com as mesmas colunas e o mesmo tratamento de falhas de
                :meth:`cpopg`. No 2º grau, ``orgao_julgador_colegiado`` traz a
                turma, e o CNJ sem recurso no 2º grau sai como linha só com
                ``id_cnj`` e ``motivo_falha`` ``None``.

        Raises:
            TypeError: Kwarg desconhecido.
            ExtraAusenteError: O extra ``juscraper[tls]`` (``curl_cffi``) não
                está instalado (subclasse de ``ImportError``).

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``. A
            consulta segue, sem as peças.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")
            >>> df = trf1.cposg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cposg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)
