"""Base dos raspadores da consulta pública do PJe pela API JSON ``/v1`` (TRF1 e TRF3)."""
from __future__ import annotations

import contextlib
import os
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from juscraper.common.sob_demanda import modulo_sob_demanda, pd, pydantic, requests, valor_sob_demanda

from ...common.avisos import avisar
from ...core.base import PastaDeDownloadMixin, recusar_kwargs_sem_efeito
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    avisar_falhas_de_processos,
    exemplos_do_aviso,
    linha_com_colunas,
)
from ...core.http import HTTPScraper
from ...core.intervalo import IntervaloEntrePedidos
from ...core.pecas import ConsultaComPecas, Peca, avisar_falhas_da_tabela, baixar_pecas, sem_o_processo
from ...utils.pagination._chamada import PastaDeRetomada
from .aplicacao import AplicacaoPJe

if TYPE_CHECKING:
    from ... import schemas as _schemas_gerais
    from ...common import cnj as _cnj
    from ...core import tls as _tls
    from ...schemas import InputVinculos
    from ...utils import consulta_em_lote as _consulta_em_lote
    from ...utils import consulta_padrao as _consulta_padrao
    from ...utils import lote as _lote
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils import vinculos as _vinculos_mod
    from ...utils.consulta_padrao import Padronizar
    from ...utils.pagination import Retomada
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import vinculos as _pje_vinculos
    from .schemas import CnjInputPJe

    baixar_dados_do_numero = _download_mod.baixar_dados_do_numero
    baixar_documento = _download_mod.baixar_documento
    parse_processo = _parse_mod.parse_processo
    token_valido = _download_mod.token_valido
else:
    _schemas_gerais = modulo_sob_demanda("juscraper.schemas")
    _cnj = modulo_sob_demanda("juscraper.common.cnj")
    _tls = modulo_sob_demanda("juscraper.core.tls")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _consulta_padrao = modulo_sob_demanda("juscraper.utils.consulta_padrao")
    _lote = modulo_sob_demanda("juscraper.utils.lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _vinculos_mod = modulo_sob_demanda("juscraper.utils.vinculos")
    _download_mod = modulo_sob_demanda("juscraper.courts._pje_api.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts._pje_api.parse")
    _pje_vinculos = modulo_sob_demanda("juscraper.courts._pje_api.vinculos")

    _PATCHAVEIS = {
        "baixar_dados_do_numero": _download_mod,
        "baixar_documento": _download_mod,
        "parse_processo": _parse_mod,
        "token_valido": _download_mod,
    }

    def __getattr__(nome: str) -> object:
        """Mantém símbolos patcháveis em testes acessíveis sem carregar ``download`` nem ``parse`` no import."""
        if nome in _PATCHAVEIS:
            valor = getattr(_PATCHAVEIS[nome], nome)
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

_Consulta = ConsultaComPecas[dict[str, Any]]
"""Consulta de um CNJ, com os envelopes JSON em ``bruto``."""


def _id_documento(doc: object) -> object:
    """O ``id`` de um item de ``documentos``, sem validar; ``None`` fora de dicionário."""
    return doc.get("id") if isinstance(doc, dict) else None


@contextlib.contextmanager
def _avisando_mesmo_numero(repetidos: dict[str, int], rotulo: str) -> Iterator[None]:
    """Um ``UserWarning`` com os números que a busca deu a mais de um processo; no lote que para, uma nota do erro.

    Com a pasta de ``retomada``, a chamada repetida não consulta o número de novo: sem a nota, o aviso se perderia.
    """
    def mensagem() -> str:
        exemplos = "; ".join(exemplos_do_aviso([f"{numero}: {n} processos" for numero, n in repetidos.items()]))
        return (
            f"{rotulo}: a busca devolveu mais de um processo com o mesmo número ({exemplos}). Só o primeiro de "
            "cada número foi consultado; os outros não saem no resultado."
        )

    try:
        yield
    except BaseException as exc:
        if repetidos:
            exc.add_note(mensagem())
        raise
    if repetidos:
        avisar(mensagem())


class PJeAPIScraper(PastaDeDownloadMixin, HTTPScraper):
    """Consulta processual de 1º e 2º grau na consulta pública do PJe (API JSON).

    A subclasse define os atributos abaixo e os perfis HTTP ``"api"`` (busca e
    detalhe) e ``"documento"`` (PDF das peças).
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
    #: Leva a saída do ``cpopg`` e do ``cposg`` ao formato comum de ``jus.cpopg`` e ``jus.cposg``.
    if TYPE_CHECKING:
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
    else:
        PADRAO_DA_CONSULTA = valor_sob_demanda(
            lambda: {"cpopg": _consulta_padrao.padronizar_pje, "cposg": _consulta_padrao.padronizar_pje}
        )

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        **kwargs: Any,
    ) -> None:
        """Cria o raspador; ``kwargs`` seguem para :class:`HTTPScraper` (``politica=``, por exemplo)."""
        super().__init__(
            self.TRIBUNAL_NAME,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.set_download_path(download_path)
        self._logger = self.APLICACAO_1G.logger
        self._intervalo_pecas = IntervaloEntrePedidos()

    def _configure_session(self, session: requests.Session) -> None:
        """Cabeçalhos de uma chamada XHR do Chrome e TLS de navegador nas instalações que o exigem."""
        session.headers.update(_download_mod.API_HEADERS)
        bases = [app.api_url for app in (self.APLICACAO_1G, self.APLICACAO_2G) if app.tls_navegador]
        if bases:
            _tls.montar_tls_navegador(session, bases, self.TRIBUNAL_NAME)

    # --- internos -------------------------------------------------------

    def _validar(
        self, schema: type[CnjInputPJe], endpoint: str, id_cnj: str | Iterable[str], **kwargs: Any
    ) -> tuple[CnjInputPJe, list[str]]:
        """A entrada validada e os CNJs, os válidos sem máscara e os inválidos como vieram."""
        rotulo = f"{type(self).__name__}.{endpoint}"
        try:
            inp = schema.model_validate({"id_cnj": id_cnj, **kwargs}, context={"metodo": rotulo})
        except pydantic.ValidationError as exc:
            _params.raise_on_extra_kwargs(exc, rotulo, schema_cls=schema)
            raise
        return inp, [_cnj.cnj_da_entrada(c) for c in inp.id_cnj]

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
        """A consulta de cada CNJ, na ordem da entrada; com ``pecas_dir``, com as peças.

        Com ``retomada``, cada CNJ vai para a pasta como a linha de :meth:`_tabela`.
        """
        repetidos: dict[str, int] = {}

        def consultar(cnj: str) -> _Consulta:
            consulta = self._consultar(cnj, app, pecas_dir)
            if consulta.bruto is not None and _download_mod.PROCESSOS_COM_O_NUMERO in consulta.bruto:
                repetidos[_cnj.format_cnj(cnj)] = consulta.bruto[_download_mod.PROCESSOS_COM_O_NUMERO]
            return consulta

        consultar_em_lote = _consulta_em_lote.consultar_em_lote
        with _avisando_mesmo_numero(repetidos, f"{type(self).__name__}.{endpoint}"):
            return consultar_em_lote(
                cnjs,
                _consulta_em_lote.LoteDeItens[str, _Consulta](
                    consultar,
                    lambda _cnj, motivo: _Consulta(None, motivo, [], []),
                    sleep_time=self.sleep_time,
                    tabela_do_item=lambda cnj, consulta: self._tabela([consulta], [cnj], pecas=pecas_dir is not None),
                    motivo_na_pasta=ConsultaComPecas.motivo_na_pasta,
                    # A consulta refeita que não traz o processo não apaga a linha gravada com os dados dele.
                    sem_dados=sem_o_processo,
                    valido=_cnj.numero_de_processo_valido,
                    # O processo cuja peça gravada sumiu do diretório é pedido de novo, e baixar_pecas pede só ela.
                    refazer=None if pecas_dir is None else partial(_lote.arquivo_sumiu, "pecas"),
                ),
                retomada=retomada,
                descricao=f"{self.TRIBUNAL_NAME} {endpoint}",
            )

    def _consultar(self, cnj: str, app: AplicacaoPJe, pecas_dir: str | None) -> _Consulta:
        """A consulta de um CNJ (peças só com ``pecas_dir``)."""
        bruto, motivo = _consulta_em_lote.consultar_processo(
            lambda c: _download_mod.baixar_processo(
                self._request_with_retry, app, _cnj.format_cnj(c), sleep_time=self.sleep_time
            ),
            cnj,
            tribunal=self.TRIBUNAL_NAME,
            logger=self._logger,
        )
        # O processo com recurso paginado que falhou sai com os dados e o motivo dele (baixar_processo).
        motivo = motivo or _download_mod.motivo_dos_recursos(bruto)
        if bruto is None or pecas_dir is None:
            return _Consulta(bruto, motivo, [], [])
        consulta = self._pecas_do_processo(cnj, bruto, app, pecas_dir)
        return consulta._replace(motivo=consulta.motivo or motivo)

    def _linhas(
        self, brutos: list[dict[str, Any] | None], id_cnj_list: list[str], motivos: list[str | None]
    ) -> list[dict[str, Any]]:
        """Uma linha por CNJ, com ``id_cnj`` primeiro e ``motivo_falha`` por último."""
        if len(brutos) != len(id_cnj_list):
            raise ValueError(
                f"brutos e id_cnj_list precisam ter o mesmo tamanho ({len(brutos)} != {len(id_cnj_list)})"
            )
        # O HTML do portal JSF antigo viraria linha só com ``id_cnj``.
        invalidos = sorted({type(b).__name__ for b in brutos if b is not None and not isinstance(b, dict)})
        if invalidos:
            raise TypeError(
                f"{self.TRIBUNAL_NAME}: os brutos agora são os dicionários com os envelopes JSON da API que "
                f"o *_download devolve, não o HTML do portal antigo (recebido: {', '.join(invalidos)}). "
                "Baixe de novo com o *_download."
            )
        # O motivo do recurso que falhou vem no bruto, também no fluxo em duas etapas.
        motivos = [
            motivo or _download_mod.motivo_dos_recursos(bruto)
            for bruto, motivo in zip(brutos, motivos, strict=True)
        ]
        ler = globals().get("parse_processo") or _parse_mod.parse_processo
        rows = _consulta_em_lote.linhas_de_processos(id_cnj_list, brutos, motivos, parse=ler, logger=self._logger)
        return [linha_com_colunas(row, ("id_cnj", *_parse_mod.COLUNAS_DETALHE)) for row in rows]

    def _avisar_dos_numeros(self, cnjs: Sequence[object], metodo: str) -> None:
        """Gancho do tribunal, antes dos pedidos: avisa do número que deve estar em outro lugar. Aqui, nada."""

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
        """DataFrame do fluxo em duas etapas, sem ``motivo_falha``; o da pasta da retomada, com ela."""
        if isinstance(brutos, (str, os.PathLike)):
            return self._ler_pasta(brutos, endpoint)
        if id_cnj_list is None:
            raise TypeError(f"{type(self).__name__}.{metodo} exige id_cnj_list com a lista de brutos")
        rows = self._linhas(brutos, id_cnj_list, [None] * len(brutos))
        self._avisar(id_cnj_list, [row.pop(COLUNA_MOTIVO_FALHA) for row in rows], metodo)
        return _parse_mod.tabela_de_processos(rows, ["id_cnj", *_parse_mod.COLUNAS_DETALHE])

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
        self._avisar_dos_numeros(cnjs, metodo)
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
        baixar_com_retomada = _pagination.baixar_com_retomada
        return str(baixar_com_retomada(
            inp,
            tribunal=self.TRIBUNAL_NAME,
            metodo=endpoint,
            opcoes=_pagination.OpcoesDaPasta(unidade="item"),
            baixar=lambda retomada: self._baixar(cnjs, app, endpoint, pecas_dir, retomada),
        ))

    def _ler_pasta(self, pasta: PastaDeRetomada, endpoint: str, *, pecas: bool = False) -> pd.DataFrame:
        """A tabela da pasta; o processo ausente que a versão 0.7.0 gravou sem motivo sai ``nao_encontrado``."""
        tabela_da_retomada = _pagination.tabela_da_retomada
        return _consulta_padrao.nao_encontrado_na_linha_so_com_numero(tabela_da_retomada(
            pasta, lambda _: self._tabela([], [], pecas=pecas), tribunal=self.TRIBUNAL_NAME, metodo=endpoint,
        ))

    def _tabela(self, consultas: list[_Consulta], cnjs: list[str], *, pecas: bool) -> pd.DataFrame:
        """As linhas das ``consultas``, com ``motivo_falha`` por último e, com ``pecas``, as colunas das peças."""
        rows = self._linhas([c.bruto for c in consultas], cnjs, [c.motivo for c in consultas])
        df = _parse_mod.tabela_de_processos(rows, ["id_cnj", *_parse_mod.COLUNAS_DETALHE, COLUNA_MOTIVO_FALHA])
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
        self._avisar_dos_numeros(cnjs, endpoint)
        pecas_dir = self._pasta_das_pecas(
            diretorio=inp.diretorio, download_pecas=inp.download_pecas, com_retomada=inp.retomada is not None
        )
        if inp.retomada is None:
            df = self._tabela(self._baixar(cnjs, app, endpoint, pecas_dir), cnjs, pecas=download_pecas)
        else:
            pasta = self._baixar_na_pasta(inp, cnjs, app, endpoint, pecas_dir)
            df = self._ler_pasta(pasta, endpoint, pecas=download_pecas)
        avisar_falhas_da_tabela(df, f"{type(self).__name__}.{endpoint}")
        return df

    def _pecas_do_processo(self, cnj: str, bruto: dict[str, Any], app: AplicacaoPJe, base_dir: str) -> _Consulta:
        """Grava o PDF de cada documento em ``<base_dir>/<cnj>/<id do documento>.pdf``.

        Segue as regras de :func:`~juscraper.core.pecas.baixar_pecas`. O
        ``bruto`` vem de :func:`baixar_processo`, que já validou o
        ``idProcesso`` e conferiu a lista ``result`` de cada página de
        ``documentos``.
        """
        # A 1ª peça também espera o intervalo, contado do fim dos envelopes, que acabaram de chegar.
        self._intervalo_pecas.marcar_pedido()
        id_processo = bruto["busca"]["idProcesso"]
        proc_dir = Path(base_dir) / cnj
        pecas = [
            self._peca(cnj, doc, proc_dir, app, id_processo)
            for doc in _parse_mod.itens_das_paginas(bruto.get("documentos") or [])
        ]
        return baixar_pecas(bruto, pecas, rotulo=f"{self.TRIBUNAL_NAME}, processo {cnj}", logger=self._logger)

    def _peca(
        self, cnj: str, doc: object, proc_dir: Path, app: AplicacaoPJe, id_processo: str
    ) -> Peca | dict[str, Any]:
        """A peça de um documento (para ``baixar_pecas``), ou a falha da peça pulada.

        O ``id`` vem do servidor e vira nome de arquivo: o recusado por
        :func:`token_valido` ou que sai do diretório do processo não é pedido.
        """
        id_documento = _id_documento(doc)
        falha = {"id": id_documento, COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA}
        validar_token = globals().get("token_valido") or _download_mod.token_valido
        if not isinstance(id_documento, str) or not validar_token(id_documento):
            self._logger.warning("Peça do %s pulada: id de documento inválido %r", cnj, id_documento)
            return falha
        path = proc_dir / f"{id_documento}.pdf"
        if path.resolve().parent != proc_dir.resolve():
            self._logger.warning("Peça do %s pulada: %r sai do diretório do processo", cnj, id_documento)
            return falha
        return Peca(id_documento, path, partial(self._pedir_documento, app, id_documento, id_processo))

    def _pedir_documento(self, app: AplicacaoPJe, id_documento: str, id_processo: str) -> bytes:
        """O PDF do documento, a ``sleep_time`` ou mais do fim do pedido anterior (dos envelopes, na 1ª peça)."""
        baixar = globals().get("baixar_documento") or _download_mod.baixar_documento
        with self._intervalo_pecas.pedido(self.sleep_time):
            return baixar(self._request_with_retry, app, id_documento, id_processo)

    # --- API pública ----------------------------------------------------

    def cpopg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict[str, Any] | None] | str:
        """Baixa os envelopes JSON de 1º grau de cada CNJ, sem parsear.

        Aceita os argumentos de :meth:`cpopg`, menos ``download_pecas`` e
        ``diretorio``, que levantam ``TypeError``.

        Returns:
            Lista alinhada à entrada, com um dicionário por processo (chaves
                ``busca``, ``dados`` e uma por recurso paginado) ou ``None``
                para o CNJ ausente ou cuja consulta falhou, com o motivo num
                ``UserWarning``; com ``retomada``, a pasta.
        """
        return self._download("cpopg", "cpopg_download", id_cnj, **kwargs)

    def cpopg_parse(
        self,
        brutos: list[dict[str, Any] | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        Args:
            brutos: Lista devolvida por :meth:`cpopg_download` ou a pasta de
                ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``brutos``; dispensado com a pasta.

        Returns:
            As colunas de :meth:`cpopg`; ``motivo_falha`` só com a pasta, porque
                um ``None`` da lista pode ser processo ausente ou consulta que falhou.

        Raises:
            TypeError: Item que não é dicionário nem ``None``, ou lista sem ``id_cnj_list``.
            ValueError: ``brutos`` e ``id_cnj_list`` de tamanhos diferentes.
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

        Se a busca devolver mais de um processo com o número pedido, só o
        primeiro é consultado, e um ``UserWarning`` ao fim diz quantos são.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Baixa o PDF de cada documento do processo, logo
                depois dos dados; o PDF que já está em ``diretorio`` não é
                pedido de novo. Com ``retomada``, o processo gravado cujo PDF
                não está mais em ``diretorio`` é pedido de novo, e só os PDFs
                que faltam são baixados se ``diretorio`` (ou
                ``download_path``) for o da coleta: sem nenhum dos dois, cada
                raspador grava numa pasta temporária nova. A consulta refeita
                que falha ou não acha o processo mantém a linha gravada, com
                um ``UserWarning``.
            diretorio: Onde gravar as peças, em ``<diretorio>/<cnj>/<id>.pdf``;
                omitido, usa ``download_path`` do construtor.
            **kwargs: Filtros de :class:`InputCpopgTRF1`
                ([TRF1](../filtros.md#InputCpopgTRF1)) e de
                :class:`InputCpopgTRF3` ([TRF3](../filtros.md#InputCpopgTRF3)).

        Returns:
            Uma linha por CNJ, com ``id_cnj``, ``processo``, ``classe``,
                ``assunto``, ``data_distribuicao`` (``date``),
                ``data_hora_distribuicao`` (``datetime``), ``orgao_julgador``,
                ``orgao_julgador_colegiado``, ``jurisdicao``, ``endereco_orgao``, ``polo_ativo``,
                ``polo_passivo``, ``outros_interessados``, ``movimentacoes``,
                ``documentos`` (nas duas, ``data`` em ``date`` e ``data_hora``
                em ``datetime``) e ``motivo_falha``; com ``download_pecas=True``,
                também ``pecas`` (caminhos gravados) e ``pecas_falhas``
                (``{"id", "motivo_falha"}`` das que faltam).
                ``motivo_falha`` é ``None`` no processo lido; o CNJ ausente ou
                em segredo de justiça sai numa linha só com ``id_cnj`` e
                ``nao_encontrado``. As falhas saem num ``UserWarning`` ao fim.
                O bloqueio anti-bot e o erro ao gravar uma peça encerram o
                lote, sem novos pedidos.

        Raises:
            ExtraAusenteError: A instalação exige TLS de navegador e o extra
                ``juscraper[tls]`` não está instalado.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf = jus.scraper("trf1")  # ou "trf3"
            >>> df = trf.cpopg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cpopg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)

    def cposg_download(self, id_cnj: str | Iterable[str], **kwargs: Any) -> list[dict[str, Any] | None] | str:
        """Baixa os envelopes JSON de 2º grau de cada CNJ, sem parsear.

        Como :meth:`cpopg_download`, com os argumentos de :meth:`cposg`.

        Returns:
            Lista alinhada à entrada, com o dicionário de envelopes JSON de
                cada processo ou ``None``; com ``retomada``, a pasta.
        """
        return self._download("cposg", "cposg_download", id_cnj, **kwargs)

    def cposg_parse(
        self, brutos: list[dict[str, Any] | None] | PastaDeRetomada, id_cnj_list: list[str] | None = None
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cposg_download` num DataFrame, como :meth:`cpopg_parse`.

        Args:
            brutos: Lista devolvida por :meth:`cposg_download` ou a pasta de
                ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``brutos``; dispensado com a pasta.

        Returns:
            As colunas de :meth:`cposg`; ``motivo_falha`` só com a pasta.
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
        com ``UserWarning``, como em :meth:`cpopg`.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Como em :meth:`cpopg`.
            diretorio: Como em :meth:`cpopg`.
            **kwargs: Filtros de :class:`InputCposgTRF1`
                ([TRF1](../filtros.md#InputCposgTRF1)) e de
                :class:`InputCposgTRF3` ([TRF3](../filtros.md#InputCposgTRF3)).

        Returns:
            As colunas de :meth:`cpopg`, com a turma em
                ``orgao_julgador_colegiado`` e o gabinete do relator em
                ``orgao_julgador``. O CNJ sem recurso no 2º grau sai
                como linha só com ``id_cnj``, com ``motivo_falha``
                ``nao_encontrado``.

        Raises:
            ExtraAusenteError: A instalação exige TLS de navegador e o extra
                ``juscraper[tls]`` não está instalado.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf = jus.scraper("trf1")  # ou "trf3"
            >>> df = trf.cposg("0000000-00.0000.0.00.0000")
        """
        return self._consulta("cposg", id_cnj, download_pecas=download_pecas, diretorio=diretorio, **kwargs)

    def vinculos(self, processos: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista os processos ligados a cada número: o recurso com o mesmo número e o processo principal.

        Consulta cada número nos dois graus, e ``fonte`` diz de qual veio a
        linha. A busca no 2º grau (``cposg``) traz a apelação e o outro recurso
        que mantém o número do 1º grau; o "processo referência" dos dois graus
        leva do derivado ao principal (dos embargos à execução fiscal, por
        exemplo). O caminho de volta não existe nesta API: o principal não
        lista os embargos, os cumprimentos nem os agravos de instrumento, que
        têm número próprio. Nada é inferido por partes ou assunto. São dois
        pedidos por número em cada grau.

        Args:
            processos: Número CNJ ou coleção deles, com ou sem máscara.
            retomada: Pasta da coleta retomável, com uma subpasta por grau,
                ``cpopg`` e ``cposg``: a chamada repetida consulta de novo só
                o que falhou em cada um.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando o lote de um grau para
                com números sem consulta (o bloqueio anti-bot), depois de
                consultado o outro grau; ``.resultado`` traz as linhas dos dois.
            ExtraAusenteError: Sem o extra ``juscraper[tls]``, que o 2º grau do
                TRF1 e os dois do TRF3 exigem.

        Returns:
            Uma linha por vínculo em cada ``fonte``, na ordem de ``processos``;
                o grau sem vínculo a mostrar sai numa linha só, e todo número
                pedido aparece nos dois. ``situacao`` é ``vinculado`` ou
                ``nao_informado``; nunca ``sem_vinculo``, porque a API não
                declara que não há. ``motivo_falha`` fica vazio quando o grau
                tem o processo e não mostra vínculo; sai ``nao_encontrado``
                quando ele não tem o número (que não existe, está em segredo de
                justiça ou só corre no outro grau), e o motivo da falha quando
                a consulta não respondeu. ``sentido`` é o que o outro processo
                é para o pedido: ``derivado`` (o recurso) ou ``principal`` (o
                processo referência). ``tipo`` é ``cumprimento``, ``recurso``
                ou ``outro``, só pelo nome da classe, que a API não dá para o
                principal.
                ``processo_vinculado`` do recurso é o próprio número pedido.
                ``id_vinculado`` sai vazio: o código da API muda a cada busca.
                ``data`` é a da distribuição do recurso. As falhas saem também
                num ``UserWarning``, menos o ``nao_encontrado`` num grau só.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf1 = jus.scraper("trf1")
            >>> df = trf1.vinculos(["1008828-35.2021.4.01.3502", "1014683-55.2022.4.01.3600"])
            >>> df[["id_cnj", "fonte", "situacao", "sentido", "processo_vinculado", "classe"]]
        """
        inp = _schemas_gerais.InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        self._avisar_dos_numeros(inp.processos, "vinculos")
        tabela = _vinculos_mod.coletar_nos_graus(inp, self._vinculos_do_grau)
        _vinculos_mod.avisar_falhas_dos_vinculos(tabela, f"{type(self).__name__}.vinculos")
        return tabela

    def _vinculos_do_grau(self, inp: InputVinculos, grau: str) -> pd.DataFrame:
        """A tabela do :meth:`vinculos` com o que a consulta de ``grau`` diz."""
        _, app = self._alvo(grau)
        baixar_dados = globals().get("baixar_dados_do_numero") or _download_mod.baixar_dados_do_numero

        def ler(numero: str) -> _vinculos_mod.VinculosLidos:
            brutos = baixar_dados(self._request_with_retry, app, numero, sleep_time=self.sleep_time)
            motivo = None if brutos else MOTIVO_NAO_ENCONTRADO
            return _vinculos_mod.VinculosLidos(_pje_vinculos.vinculos_dos_dados(brutos, numero, grau), motivo=motivo)

        fonte = _vinculos_mod.FonteDeVinculos(self.TRIBUNAL_NAME, grau, ler, self._logger)
        return _vinculos_mod.coletar_vinculos(inp, fonte, sleep_time=self.sleep_time)
