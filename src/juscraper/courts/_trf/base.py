"""Base da consulta pública JSF do PJe (TRF5 e o 1º grau do TJPE).

O tribunal é uma subclasse que define ``BASE_URL`` e ``TRIBUNAL_NAME``; as
diferenças entre instalações ficam em atributos e no gancho
:meth:`TRFConsultaScraper._classe_payload_fields`.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from juscraper.common.sob_demanda import (
    atributo_sob_demanda,
    modulo_sob_demanda,
    np,
    pd,
    pydantic,
    requests,
    valor_sob_demanda,
)

from ...common.avisos import avisar
from ...core.base import PastaDeDownloadMixin, exigir_inteiro_positivo, recusar_kwargs_sem_efeito
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    MOTIVOS_QUE_ENCERRAM,
    avisar_falhas_de_processos,
    exemplos_do_aviso,
    linha_com_colunas,
    motivo_de_varios_pedidos,
)
from ...core.http import HTTPScraper, RequestPolicy
from ...core.pecas import ConsultaComPecas, Peca, avisar_falhas_da_tabela, baixar_pecas, sem_o_processo
from ...utils.pagination._chamada import PastaDeRetomada

if TYPE_CHECKING:
    from ... import schemas as _schemas_gerais
    from ...common import cnj as _cnj
    from ...core import anti_bot as _anti_bot
    from ...core import tabelas as _tabelas
    from ...utils import consulta_em_lote as _consulta_em_lote
    from ...utils import consulta_padrao as _consulta_padrao
    from ...utils import lote as _lote
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils import vinculos as _vinculos_mod
    from ...utils.consulta_padrao import Padronizar
    from ...utils.divisao import coleta as _divisao_coleta
    from ...utils.pagination import Retomada
    from ...utils.vinculos import VinculosLidos
    from . import derivados as _derivados
    from . import download as _download_mod
    from . import parse as _parse_mod
    from . import vinculos_parse as _vinculos_parse
    from .derivados import PaginaDeDerivados
    from .download import FormFieldIds, SessaoRenovadaExpiradaError
    from .schemas import InputCpopgTRF

    build_search_payload = _download_mod.build_search_payload
    ca_da_busca = _download_mod.ca_da_busca
    fetch_detail = _download_mod.fetch_detail
    parse_detail = _parse_mod.parse_detail
    submit_search = _download_mod.submit_search
else:
    _schemas_gerais = modulo_sob_demanda("juscraper.schemas")
    _cnj = modulo_sob_demanda("juscraper.common.cnj")
    _anti_bot = modulo_sob_demanda("juscraper.core.anti_bot")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _consulta_padrao = modulo_sob_demanda("juscraper.utils.consulta_padrao")
    _lote = modulo_sob_demanda("juscraper.utils.lote")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _vinculos_mod = modulo_sob_demanda("juscraper.utils.vinculos")
    _divisao_coleta = modulo_sob_demanda("juscraper.utils.divisao.coleta")
    _derivados = modulo_sob_demanda("juscraper.courts._trf.derivados")
    _download_mod = modulo_sob_demanda("juscraper.courts._trf.download")
    _parse_mod = modulo_sob_demanda("juscraper.courts._trf.parse")
    _vinculos_parse = modulo_sob_demanda("juscraper.courts._trf.vinculos_parse")

    _PATCHAVEIS = {
        "build_search_payload": _download_mod,
        "ca_da_busca": _download_mod,
        "fetch_detail": _download_mod,
        "parse_detail": _parse_mod,
        "submit_search": _download_mod,
    }

    def __getattr__(nome: str) -> object:
        """Mantém símbolos patcháveis em testes acessíveis sem carregar ``download`` nem ``parse`` no import."""
        if nome in _PATCHAVEIS:
            valor = getattr(_PATCHAVEIS[nome], nome)
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

logger = logging.getLogger("juscraper._trf")

_T = TypeVar("_T")

# Peças seguidas redirecionadas ao login depois de uma renovação certa que
# fazem tratar a sessão renovada como expirada de novo (#859). Uma só pode ser
# a própria peça (sob sigilo, por exemplo), e as boas que vêm depois seguem.
_REDIRECIONADAS_QUE_ENCERRAM = 2


def _detalhe_em_dataframe(rows: list[dict[str, Any]], *depois: str) -> pd.DataFrame:
    """DataFrame das linhas, com as colunas de :data:`COLUNAS_DETALHE` em ``None`` onde faltam.

    Sem linha, vazio com as mesmas colunas: as do detalhe, ``id_cnj`` e as de ``depois``.

    ``data_distribuicao`` (``DD/MM/AAAA`` no portal) sai em ``date``.
    """
    colunas = _parse_mod.COLUNAS_DETALHE
    linhas = [linha_com_colunas(row, colunas) for row in rows]
    return _tabelas.coerce_br_date_columns(
        _tabelas.tabela(linhas, [*colunas, "id_cnj", *depois]), ["data_distribuicao"]
    )


_Consulta = ConsultaComPecas[str]
"""Consulta de um CNJ, com o HTML do detalhe em ``bruto``."""


@dataclass
class _SessaoDasPecas:
    """Se a sessão já foi renovada nas peças de um processo, e o ``ca`` de cada peça na sessão nova.

    ``sem_ca`` diz se alguma peça já saiu sem pedido por faltar o ``ca`` na
    sessão nova, para registrar isso no log uma vez só por processo.
    ``redirecionadas`` conta as peças seguidas que voltaram redirecionadas ao
    login depois da renovação; zera a cada peça baixada.
    """

    renovada: bool = False
    tokens: dict[str, str] = field(default_factory=dict)
    sem_ca: bool = False
    redirecionadas: int = 0


class TRFConsultaScraper(PastaDeDownloadMixin, HTTPScraper):
    """Consulta pública JSF do PJe (1º grau); a subclasse define os atributos abaixo."""

    #: Raiz da instalação, ``https://.../consultapublica/`` (com a barra final).
    BASE_URL: str = ""
    #: Sigla (``"TRF5"``): log, barra de progresso e mensagens.
    TRIBUNAL_NAME: str = ""
    #: Schema dos argumentos do ``cpopg`` (``extra="forbid"``).
    if TYPE_CHECKING:
        INPUT_CPOPG: type[InputCpopgTRF]
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
    else:
        INPUT_CPOPG = atributo_sob_demanda("juscraper.courts._trf.schemas:InputCpopgTRF")
        PADRAO_DA_CONSULTA = valor_sob_demanda(lambda: {"cpopg": _consulta_padrao.padronizar_pje})
    #: Campo de classe do formulário (o autocomplete ``classeJudicial``).
    CLASSE_FIELD_NAME: str = "classeJudicial"
    #: Parâmetro do endereço do detalhe que leva o token da busca.
    PARAMETRO_DO_DETALHE: str = "ca"

    perfis_http: ClassVar[Mapping[str, RequestPolicy]] = {
        "cpopg": RequestPolicy(timeout=30),
    }

    def __init__(
        self,
        *,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        max_renovacoes_falhas_seguidas: int | np.integer | None = 2,
        **kwargs: Any,
    ) -> None:
        """Configura a sessão da consulta pública.

        Args:
            download_path: Pasta das peças do :meth:`cpopg` quando ``diretorio``
                é omitido; com ``None``, uma pasta temporária é criada no primeiro uso.
            sleep_time: Intervalo mínimo, em segundos, entre o fim de um
                pedido e o começo do seguinte.
            max_renovacoes_falhas_seguidas: Renovações seguidas da sessão que
                voltam expiradas e encerram o lote; os CNJs restantes saem
                ``resposta_inesperada``. ``None`` não encerra.
            **kwargs: ``politica=``, repassado a
                :class:`~juscraper.core.http.HTTPScraper`.

        Raises:
            TypeError: ``max_renovacoes_falhas_seguidas`` não é ``int`` nem ``None``.
            ValueError: ``max_renovacoes_falhas_seguidas`` menor que 1.
        """
        exigir_inteiro_positivo("max_renovacoes_falhas_seguidas", max_renovacoes_falhas_seguidas, aceita_none=True)
        super().__init__(
            self.TRIBUNAL_NAME,
            sleep_time=sleep_time,
            **kwargs,
        )
        self.set_download_path(download_path)
        self.max_renovacoes_falhas_seguidas = max_renovacoes_falhas_seguidas
        # Ids do formulário da sessão atual; ``None`` pede um novo GET do formulário.
        self._field_ids: FormFieldIds | None = None
        # Renovações seguidas cuja sessão nova voltou expirada, desde a última consulta que deu certo.
        self._renovacoes_falhas = 0

    def _configure_session(self, session: requests.Session) -> None:
        """Cabeçalhos de navegador no lugar do User-Agent do juscraper."""
        session.headers.update(_anti_bot.BROWSER_HEADERS)

    # --- per-tribunal hook ----------------------------------------------

    def _classe_payload_fields(self, field_ids: FormFieldIds) -> dict[str, str]:
        """Campos de classe e de data do payload da busca, vazios; outra instalação sobrescreve."""
        return {
            f"fPP:{field_ids.classe}:classeJudicial": "",
            f"fPP:{field_ids.classe}:sgbClasseJudicial_selection": "",
            "fPP:dataAutuacaoDecoration:dataAutuacaoInicioInputDate": "",
            "fPP:dataAutuacaoDecoration:dataAutuacaoFimInputDate": "",
        }

    def _sinal_nao_encontrado(self, _metodo: str) -> str | None:
        """O que ``nao_encontrado`` quer dizer no aviso de ``_metodo``; ``None`` usa o texto comum."""
        return None

    def _ler_detalhe(self, html: str) -> dict[str, Any]:
        """O detalhe como um registro com as colunas de :data:`COLUNAS_DETALHE`."""
        ler = globals().get("parse_detail") or _parse_mod.parse_detail
        return ler(html)

    def _documentos(self, html: str) -> list[tuple[str, str]]:
        """Os pares ``(token, id)`` das peças do detalhe."""
        return _download_mod.extract_documento_urls(html)

    def _baixar_documento(self, ca: str, doc_id: str) -> bytes:
        """O conteúdo conferido de uma peça de :meth:`_documentos`."""
        return _download_mod.fetch_documento(self, self.BASE_URL, ca, doc_id)

    def _conferir_leitura(self, _df: pd.DataFrame, _metodo: str) -> None:
        """Avisa sobre as linhas lidas da tabela pronta de ``cpopg`` ou ``cpopg_parse``; aqui, nada."""

    def _comecar_lote(self) -> None:
        """Zera as contagens de falhas seguidas, que valem dentro de um lote."""
        self._renovacoes_falhas = 0

    def _bloqueio_e_de_parte(self) -> bool:
        """Se a falha da última consulta, que encerraria o lote, só vale para parte dos números; aqui, nunca."""
        return False

    # --- internal helpers -----------------------------------------------

    def _ensure_field_ids(self) -> FormFieldIds:
        """Os ids do formulário, guardados por sessão; o ``GET`` do formulário abre a sessão do PJe."""
        if self._field_ids is None:
            form_html = _download_mod.fetch_form(self, self.BASE_URL)
            self._field_ids = _download_mod.extract_form_field_ids(
                form_html, self.CLASSE_FIELD_NAME, self.TRIBUNAL_NAME
            )
            logger.debug("%s field IDs: %s", self.TRIBUNAL_NAME, self._field_ids)
        return self._field_ids

    def _renovar_sessao(self) -> None:
        """Esquece os ids do formulário; o próximo :meth:`_ensure_field_ids` abre outra sessão.

        Os cookies ficam, para não perder os de fora do PJe (o ``aws-waf-token`` do TJPE).
        """
        self._field_ids = None

    def _em_sessao_renovada(self, refazer: Callable[[], _T]) -> _T:
        """Renova a sessão e chama ``refazer`` nela, contando a renovação que volta expirada.

        Raises:
            SessaoExpiradaError: A sessão nova também voltou expirada.
        """
        self._renovar_sessao()
        self.intervalo_entre_pedidos.marcar_pedido()  # o pedido que voltou expirado, que acabou de chegar
        try:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                resultado = refazer()
        except _download_mod.SessaoExpiradaError:
            self._renovacoes_falhas += 1
            raise
        self._renovacoes_falhas = 0
        return resultado

    def _sessao_recusada_sempre(self, _consultas: Sequence[object]) -> bool:
        """Se as últimas ``max_renovacoes_falhas_seguidas`` renovações da sessão voltaram expiradas."""
        limite = self.max_renovacoes_falhas_seguidas
        if limite is None or self._renovacoes_falhas < limite:
            return False
        logger.warning(
            "%s: a sessão renovada voltou expirada %d vezes seguidas; os CNJs restantes, se houver, saem "
            "resposta_inesperada sem consulta.",
            self.TRIBUNAL_NAME, self._renovacoes_falhas,
        )
        return True

    def _validar(self, id_cnj: str | Iterable[str], metodo: str, /, **kwargs: Any) -> tuple[InputCpopgTRF, list[str]]:
        """A entrada validada e os CNJs, os válidos sem máscara e os inválidos como vieram."""
        rotulo = self._rotulo(metodo)
        try:
            inp = self.INPUT_CPOPG.model_validate({"id_cnj": id_cnj, **kwargs}, context={"metodo": rotulo})
        except pydantic.ValidationError as exc:
            _params.raise_on_extra_kwargs(exc, rotulo, schema_cls=self.INPUT_CPOPG)
            raise
        return inp, [_cnj.cnj_da_entrada(c) for c in inp.id_cnj]

    def _fetch_one(self, id_cnj_clean: str) -> str | None:
        """HTML do detalhe de um CNJ, com todas as páginas das tabelas; ``None`` se a consulta não o traz."""
        return self._renovando_a_sessao(self._fetch_one_na_sessao, id_cnj_clean)

    def _renovando_a_sessao(self, consultar: Callable[[str], _T], cnj: str) -> _T:
        """``consultar(cnj)``; se a sessão expirou, o que acontece num lote longo, renova e tenta uma vez mais."""
        try:
            resultado = consultar(cnj)
        except _download_mod.SessaoExpiradaError as exc:
            logger.info("%s Renovando a sessão e tentando %s de novo.", exc, cnj)
            return self._em_sessao_renovada(lambda: consultar(cnj))
        self._renovacoes_falhas = 0
        return resultado

    def _fetch_one_na_sessao(self, id_cnj_clean: str) -> str | None:
        """Busca, detalhe e páginas extras de um CNJ na sessão atual (abre a sessão se preciso)."""
        ca_fn = globals().get("ca_da_busca") or _download_mod.ca_da_busca
        detalhe_fn = globals().get("fetch_detail") or _download_mod.fetch_detail
        ca = ca_fn(self._buscar(numero=_cnj.format_cnj(id_cnj_clean)), self.TRIBUNAL_NAME)
        if not ca:
            return None
        detail = detalhe_fn(self, self.BASE_URL, ca)
        # A página 2 das tabelas e a 1ª peça esperam o intervalo desde o detalhe.
        self.intervalo_entre_pedidos.marcar_pedido()
        tabelas = (
            _download_mod.POLO_ATIVO,
            _download_mod.POLO_PASSIVO,
            _download_mod.OUTROS_INTERESSADOS,
            _download_mod.MOVIMENTACOES,
            _download_mod.DOCUMENTOS,
        )
        for tabela_do_detalhe in tabelas:
            detail = _download_mod.com_paginas_extras(self, detail, tabela_do_detalhe, ca)
        return detail

    def _buscar(
        self, *, numero: str = "", referencia: str = "", autuacao: tuple[date | None, date | None] = (None, None),
    ) -> str:
        """A busca pelo número do processo ou pelo do processo referência, no período, na sessão atual."""
        ids = self._ensure_field_ids()
        payload_fn = globals().get("build_search_payload") or _download_mod.build_search_payload
        enviar_fn = globals().get("submit_search") or _download_mod.submit_search
        payload = payload_fn(numero, ids, self._classe_payload_fields(ids), referencia, autuacao)
        return enviar_fn(self, self.BASE_URL, payload)

    def _baixar(
        self, cnjs: list[str], pecas_dir: str | None = None, retomada: Retomada | None = None
    ) -> list[_Consulta]:
        """A consulta de cada CNJ, na ordem da entrada; com ``pecas_dir``, com as peças, na mesma sessão.

        Com ``retomada``, cada CNJ vai para a pasta como a linha de :meth:`_tabela`.
        """
        self._comecar_lote()
        consultar_em_lote = _consulta_em_lote.consultar_em_lote
        return consultar_em_lote(
            cnjs,
            _consulta_em_lote.LoteDeItens[str, _Consulta](
                lambda cnj: self._consultar(cnj, pecas_dir),
                # A renovação que falha nas peças encerra o lote numa linha lida, sem motivo.
                lambda _cnj, motivo: _Consulta(None, motivo or MOTIVO_RESPOSTA_INESPERADA, [], []),
                sleep_time=self.sleep_time,
                encerrar=self._sessao_recusada_sempre,
                segue=self._bloqueio_e_de_parte,
                tabela_do_item=lambda cnj, consulta: self._tabela([consulta], [cnj], pecas=pecas_dir is not None),
                motivo_na_pasta=ConsultaComPecas.motivo_na_pasta,
                # A consulta refeita que não traz o processo não apaga a linha gravada com os dados dele.
                sem_dados=sem_o_processo,
                valido=_cnj.numero_de_processo_valido,
                # O processo cuja peça gravada sumiu do diretório é pedido de novo, e baixar_pecas pede só ela.
                refazer=None if pecas_dir is None else partial(_lote.arquivo_sumiu, "pecas"),
            ),
            retomada=retomada,
            descricao=f"{self.TRIBUNAL_NAME} cpopg",
        )

    def _baixar_na_pasta(self, inp: InputCpopgTRF, cnjs: list[str], pecas_dir: str | None) -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        baixar_com_retomada = _pagination.baixar_com_retomada
        return str(baixar_com_retomada(
            inp,
            tribunal=self.TRIBUNAL_NAME,
            metodo="cpopg",
            opcoes=_pagination.OpcoesDaPasta(unidade="item"),
            baixar=lambda retomada: self._baixar(cnjs, pecas_dir, retomada),
        ))

    def _ler_pasta(self, pasta: PastaDeRetomada, *, pecas: bool = False) -> pd.DataFrame:
        """A tabela da pasta; o processo ausente que a versão 0.7.0 gravou sem motivo sai ``nao_encontrado``."""
        tabela_da_retomada = _pagination.tabela_da_retomada
        return _consulta_padrao.nao_encontrado_na_linha_so_com_numero(tabela_da_retomada(
            pasta, lambda _: self._tabela([], [], pecas=pecas), tribunal=self.TRIBUNAL_NAME, metodo="cpopg",
        ))

    def _tabela(self, consultas: list[_Consulta], cnjs: list[str], *, pecas: bool) -> pd.DataFrame:
        """As linhas das ``consultas``, como no :meth:`cpopg`; com ``pecas``, as colunas das peças."""
        htmls = [c.bruto for c in consultas]
        rows = _consulta_em_lote.linhas_de_processos(
            cnjs, htmls, [c.motivo for c in consultas], parse=self._ler_detalhe, logger=logger
        )
        df = _detalhe_em_dataframe(rows, COLUNA_MOTIVO_FALHA)
        if pecas:
            df["pecas"] = [c.pecas for c in consultas]
            # Os stubs do pandas não aceitam coluna de listas.
            df["pecas_falhas"] = [c.pecas_falhas for c in consultas]  # type: ignore[assignment]
        return df

    def _consultar(self, cnj: str, pecas_dir: str | None) -> _Consulta:
        """A consulta de um CNJ (peças só com ``pecas_dir``)."""
        html, motivo = _consulta_em_lote.consultar_processo(
            self._fetch_one, cnj, tribunal=self.TRIBUNAL_NAME, logger=logger
        )
        if html is None or pecas_dir is None:
            return _Consulta(html, motivo, [], [])
        return self._pecas_do_processo(cnj, html, pecas_dir)

    def _rotulo(self, metodo: str) -> str:
        """``<TRIBUNAL>Scraper.<metodo>``; pela sigla, porque o ``TJPEScraper`` delega a esta classe."""
        return f"{self.TRIBUNAL_NAME}Scraper.{metodo}"

    def _avisar(self, cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
        """Um ``UserWarning`` com os CNJs que falharam, atribuído ao método público ``metodo``."""
        avisar_falhas_de_processos(
            cnjs, motivos, self._rotulo(metodo), sinal_nao_encontrado=self._sinal_nao_encontrado(metodo)
        )

    # --- public API ------------------------------------------------------

    def cpopg_download(
        self,
        id_cnj: str | Iterable[str],
        **kwargs: Any,
    ) -> list[str | None] | str:
        """Baixa o HTML do detalhe de cada ``id_cnj``, sem as peças.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Como em :meth:`cpopg`.

        Returns:
            Lista na ordem da entrada, com o HTML do detalhe de cada CNJ ou
                ``None`` (processo ausente, sob sigilo ou consulta que falhou,
                com o motivo num ``UserWarning``); com ``retomada``, a pasta,
                que :meth:`cpopg_parse` lê.

        Raises:
            TypeError: ``download_pecas=True`` ou ``diretorio``, que só valem no :meth:`cpopg`.
        """
        recusar_kwargs_sem_efeito(
            kwargs, self.INPUT_CPOPG, ("download_pecas", "diretorio"), self._rotulo("cpopg_download"),
            "para baixar as peças, use cpopg(..., download_pecas=True)",
        )
        inp, cnjs = self._validar(id_cnj, "cpopg_download", **kwargs)
        if inp.retomada is not None:
            pasta = self._baixar_na_pasta(inp, cnjs, None)
            avisar_falhas_da_tabela(
                self.cpopg_parse(pasta),
                self._rotulo("cpopg_download"),
                sinal_nao_encontrado=self._sinal_nao_encontrado("cpopg_download"),
            )
            return pasta
        consultas = self._baixar(cnjs)
        self._avisar(cnjs, [c.motivo for c in consultas], "cpopg_download")
        return [c.bruto for c in consultas]

    def cpopg_parse(
        self,
        htmls: list[str | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        O HTML que não é o detalhe do processo (a página "Acesso negado!", o
        desafio do WAF) vira linha só com ``id_cnj``, com ``UserWarning``.

        Args:
            htmls: Lista devolvida por :meth:`cpopg_download` ou a pasta de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``htmls``; dispensado com a pasta.

        Returns:
            As colunas de :meth:`cpopg`; ``motivo_falha`` só com a pasta, porque
                um ``None`` da lista pode ser processo ausente ou consulta que falhou.

        Raises:
            TypeError: Lista sem ``id_cnj_list``.
            ValueError: ``htmls`` e ``id_cnj_list`` de tamanhos diferentes.
        """
        if isinstance(htmls, (str, os.PathLike)):
            df = self._ler_pasta(htmls)
            self._conferir_leitura(df, "cpopg_parse")
            return df
        if id_cnj_list is None:
            raise TypeError(f"{self._rotulo('cpopg_parse')} exige id_cnj_list com a lista de htmls")
        if len(htmls) != len(id_cnj_list):
            raise ValueError(
                "htmls and id_cnj_list must have the same length "
                f"({len(htmls)} != {len(id_cnj_list)})"
            )
        rows = _consulta_em_lote.linhas_de_processos(
            id_cnj_list,
            htmls,
            [None] * len(htmls),
            parse=lambda html: self._ler_detalhe(
                _download_mod.conferir(html, _download_mod.DETALHE, self.TRIBUNAL_NAME)
            ),
            logger=logger,
        )
        self._avisar(id_cnj_list, [r.pop(COLUNA_MOTIVO_FALHA) for r in rows], "cpopg_parse")
        df = _detalhe_em_dataframe(rows)
        self._conferir_leitura(df, "cpopg_parse")
        return df

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        *,
        download_pecas: bool = False,
        diretorio: str | Path | None = None,
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 1º grau na consulta pública do PJe.

        As peças são baixadas na mesma chamada porque o token ``ca`` de cada
        uma só vale na sessão que abriu o detalhe.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            download_pecas: Baixa as peças (o HTML do visualizador do PJe) logo
                depois do detalhe; a peça que já está em ``diretorio`` não é
                pedida de novo. Com ``retomada``, o processo gravado cuja peça
                não está mais em ``diretorio`` é pedido de novo, e só as
                peças que faltam são baixadas se ``diretorio`` (ou
                ``download_path``) for o da coleta: sem nenhum dos dois, cada
                raspador grava numa pasta temporária nova. A consulta refeita
                que falha ou não acha o processo mantém a linha gravada, com
                um ``UserWarning``.
            diretorio: Onde gravar as peças, em ``<diretorio>/<cnj>/<id>.html``;
                omitido, usa ``download_path`` do construtor.
            **kwargs: [Filtros](../filtros.md#InputCpopgTRF) de :class:`InputCpopgTRF`.

        Returns:
            Uma linha por CNJ, com ``id_cnj``, ``processo``, ``classe``,
                ``assunto``, ``data_distribuicao`` (``date``), ``orgao_julgador``,
                ``jurisdicao``, ``endereco_orgao``, ``polo_ativo``,
                ``polo_passivo``, ``outros_interessados``, ``movimentacoes``,
                ``documentos`` (nas duas, ``data`` em ``date`` e ``data_hora`` em ``datetime``) e
                ``motivo_falha``; com ``download_pecas=True``, também ``pecas``
                (caminhos gravados) e ``pecas_falhas`` (``{"id", "motivo_falha"}``
                das que faltam). ``motivo_falha`` é ``None`` no processo
                lido; o ausente ou sob sigilo sai numa linha só com ``id_cnj``
                e ``nao_encontrado``. As falhas saem num ``UserWarning`` ao fim. O
                bloqueio anti-bot, o erro ao gravar uma peça e
                ``max_renovacoes_falhas_seguidas`` sessões renovadas que voltam
                expiradas encerram o lote, sem novos pedidos; no TRF5, o
                bloqueio do PJe 1.x de uma seção judiciária para só ela.

        Avisos:
            ``UserWarning``: ``diretorio`` sem ``download_pecas=True``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf5 = jus.scraper("trf5")
            >>> df = trf5.cpopg("0000000-00.0000.0.00.0000")
        """
        inp, cnjs = self._validar(
            id_cnj,
            "cpopg",
            download_pecas=download_pecas,
            diretorio=diretorio,
            **kwargs,
        )
        pecas_dir = self._pasta_das_pecas(
            diretorio=inp.diretorio, download_pecas=inp.download_pecas, com_retomada=inp.retomada is not None
        )
        if inp.retomada is None:
            df = self._tabela(self._baixar(cnjs, pecas_dir), cnjs, pecas=download_pecas)
        else:
            df = self._ler_pasta(self._baixar_na_pasta(inp, cnjs, pecas_dir), pecas=download_pecas)
        avisar_falhas_da_tabela(df, self._rotulo("cpopg"), sinal_nao_encontrado=self._sinal_nao_encontrado("cpopg"))
        self._conferir_leitura(df, "cpopg")
        return df

    def vinculos(self, processos: str | Iterable[str], *, retomada: str | Path | None = None) -> pd.DataFrame:
        """Lista os processos ligados a cada número pelo campo "Processo referência" do PJe, nos dois sentidos.

        O detalhe do derivado (embargos à execução, cumprimento de sentença)
        mostra o número do principal, e a busca por esse campo lista os
        derivados do número pedido. Só o 1º grau é consultado: a apelação e o
        agravo de instrumento não aparecem. Nada é inferido por partes ou
        assunto. São os pedidos do :meth:`cpopg` sem as páginas extras das
        tabelas, e mais um por número; com muitos derivados, até mais 30, com a
        busca dividida por data de autuação.

        Args:
            processos: Número CNJ ou coleção deles, com ou sem máscara.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                números sem consulta; ``.resultado`` traz a tabela da pasta.

        Returns:
            Uma linha por vínculo, com ``fonte`` ``cpopg``; o número sem vínculo
                a mostrar sai numa linha só, e todo número pedido aparece.
                ``situacao`` é ``vinculado`` ou ``nao_informado``; nunca
                ``sem_vinculo``, porque parte dos derivados não preenche o
                campo. ``motivo_falha`` fica vazio quando a consulta tem o
                processo e não mostra vínculo; sai ``nao_encontrado`` quando
                ela não tem o número (que não existe ou está em segredo de
                justiça; no TRF5, o número é procurado também no PJe 1.x da
                seção judiciária, de onde não vêm vínculos), numa linha a mais
                se ainda assim houver derivados, e o motivo da falha quando não
                respondeu. ``sentido`` é o que o outro processo é para o pedido: ``principal`` ou ``derivado``.
                ``tipo`` é ``cumprimento``, ``recurso`` ou ``outro``, só pelo
                nome da classe, que o PJe não dá para o principal.
                ``id_vinculado`` é o código do derivado no PJe, e ``data`` sai
                vazia. As falhas saem também num ``UserWarning``.

        Avisos:
            ``UserWarning``: a busca não mostrou todos os derivados, nem
                dividida por data de autuação. Cada página mostra até 30
                processos no TJPE e um no TRF5, e a data não separa os
                autuados no mesmo dia. O número sai com os derivados mostrados e mais uma
                linha ``nao_informado``, sem ``motivo_falha``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf5 = jus.scraper("trf5")
            >>> df = trf5.vinculos(["0801032-05.2019.4.05.8103", "0031394-13.2025.4.05.8103"])
            >>> df[["id_cnj", "situacao", "sentido", "processo_vinculado", "classe"]]
        """
        inp = _schemas_gerais.InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        self._comecar_lote()
        incompletos: list[str] = []

        def ler(numero: str) -> VinculosLidos:
            lidos = self._ler_vinculos(numero)
            if lidos.incompletos:
                incompletos.append(numero)
            return lidos

        fonte = _vinculos_mod.FonteDeVinculos(self.TRIBUNAL_NAME, "cpopg", ler, logger)
        tabela = _vinculos_mod.coletar_vinculos(
            inp, fonte, sleep_time=self.sleep_time,
            encerrar=self._sessao_recusada_sempre, segue=self._bloqueio_e_de_parte,
        )
        _vinculos_mod.avisar_falhas_dos_vinculos(
            tabela, self._rotulo("vinculos"), sinal_nao_encontrado=self._sinal_nao_encontrado("vinculos")
        )
        self._avisar_derivados_incompletos(tabela, incompletos)
        return tabela

    def _ler_vinculos(self, numero: str) -> VinculosLidos:
        """O principal, do detalhe, e os derivados, da busca por processo referência; a falha de um mantém o outro.

        A segunda busca é feita também para o número que a primeira não acha: o principal em segredo de justiça
        ou fora do PJe pode ter derivado público.
        """
        do_detalhe, motivo = self._consultar_vinculos(self._principal_na_sessao, numero)
        # Com o bloqueio ou a sessão que não se renova, outro pedido só insiste na recusa.
        if motivo in MOTIVOS_QUE_ENCERRAM or self._renovacoes_falhas:
            return _vinculos_mod.VinculosLidos([], motivo=motivo)
        self.intervalo_entre_pedidos.marcar_pedido()
        principal, lidos = do_detalhe or _vinculos_mod.VinculosLidos([]), self._ler_derivados(numero)
        return _vinculos_mod.VinculosLidos(
            [*principal.vinculos, *lidos.vinculos],
            lidos.incompletos,
            motivo_de_varios_pedidos(motivo, principal.motivo, lidos.motivo),
        )

    def _consultar_vinculos(self, consultar: Callable[[str], _T], numero: str) -> tuple[_T | None, str | None]:
        """``consultar(numero)``, com a sessão renovada se preciso, e o motivo da falha."""
        return _consulta_em_lote.consultar_processo(
            partial(self._renovando_a_sessao, consultar), numero, tribunal=self.TRIBUNAL_NAME, logger=logger
        )

    def _principal_na_sessao(self, numero: str) -> VinculosLidos:
        ca_fn = globals().get("ca_da_busca") or _download_mod.ca_da_busca
        detalhe_fn = globals().get("fetch_detail") or _download_mod.fetch_detail
        ca = ca_fn(self._buscar(numero=numero), self.TRIBUNAL_NAME)
        if not ca:
            return _vinculos_mod.VinculosLidos([], motivo=MOTIVO_NAO_ENCONTRADO)
        return _vinculos_mod.VinculosLidos(
            _vinculos_parse.principal_do_detalhe(detalhe_fn(self, self.BASE_URL, ca), numero)
        )

    def _ler_derivados(self, numero: str) -> VinculosLidos:
        """Os derivados de ``numero``, com a busca dividida por data quando a página não mostra todos.

        A falha no meio da divisão mantém os que já vieram.
        """
        motivos: list[str | None] = []

        def buscar(inicio: date | None, fim: date | None) -> PaginaDeDerivados | None:
            def na_sessao(referencia: str) -> PaginaDeDerivados:
                pagina = self._buscar(referencia=referencia, autuacao=(inicio, fim))
                return _vinculos_parse.derivados_da_busca(pagina, self.TRIBUNAL_NAME)

            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                pagina, motivo = self._consultar_vinculos(na_sessao, numero)
            motivos.append(motivo)
            return pagina

        inteira = buscar(None, None)
        if inteira is None:
            return _vinculos_mod.VinculosLidos([], motivo=motivos[-1])
        fim = _divisao_coleta.hoje()
        # O derivado é autuado depois do principal; os lados abertos da divisão cobrem a exceção.
        inicio = date(min(max(int(_cnj.split_cnj(numero)["ano"]), 1900), fim.year), 1, 1)
        achados, completos = _derivados.dividir_por_data(inteira, buscar, inicio, fim)
        em_ordem = (achados[codigo] for codigo in sorted(achados, key=int))
        return _vinculos_mod.VinculosLidos(
            [derivado for derivado in em_ordem if derivado["processo_vinculado"] != numero],
            # Com a falha, o motivo já diz por que faltam.
            incompletos=not completos and motivos[-1] is None,
            motivo=motivos[-1],
        )

    def _avisar_derivados_incompletos(self, tabela: pd.DataFrame, lidos: list[str]) -> None:
        """Um ``UserWarning`` com os números cuja busca não mostrou todos os derivados.

        São os ``lidos`` nesta chamada e, da pasta de ``retomada``, os que têm vínculo e, ao lado, a linha
        ``nao_informado`` sem motivo.
        """
        com_vinculo = set(tabela.loc[tabela["situacao"] == "vinculado", "id_cnj"])
        sem_informacao = (tabela["situacao"] == "nao_informado") & tabela[COLUNA_MOTIVO_FALHA].isna()
        da_tabela = [numero for numero in tabela.loc[sem_informacao, "id_cnj"] if numero in com_vinculo]
        incompletos = list(dict.fromkeys([*da_tabela, *lidos]))
        if incompletos:
            avisar(
                f"{self._rotulo('vinculos')}: a busca do PJe não mostrou todos os derivados de {len(incompletos)} "
                f"processo(s): {'; '.join(exemplos_do_aviso(incompletos))}. A divisão por data de autuação "
                "não trouxe os que faltam. Eles saem com os derivados mostrados, se houver, e uma linha nao_informado."
            )

    def _pecas_do_processo(
        self, cnj: str, html: str, base_dir: str
    ) -> _Consulta:
        """A consulta de um processo com as peças, em ``<base_dir>/<cnj>/<idProcessoDoc>.html``.

        Segue as regras de :func:`~juscraper.core.pecas.baixar_pecas`; a sessão
        que expira no meio das peças é renovada uma vez por processo (:meth:`_peca`).
        """
        proc_dir = Path(base_dir) / cnj
        sessao = _SessaoDasPecas()

        def pedir(ca: str, doc_id: str) -> bytes | dict[str, Any]:
            content = self._peca(cnj, ca, doc_id, sessao)
            if content is None:
                return {"id": doc_id, COLUNA_MOTIVO_FALHA: MOTIVO_RESPOSTA_INESPERADA}
            return content

        pecas = [
            Peca(doc_id, proc_dir / f"{doc_id}.html", partial(pedir, ca, doc_id))
            for ca, doc_id in self._documentos(html)
        ]
        return baixar_pecas(html, pecas, rotulo=f"{self.TRIBUNAL_NAME}, processo {cnj}", logger=logger)

    def _peca(self, cnj: str, ca: str, doc_id: str, sessao: _SessaoDasPecas) -> bytes | None:
        """O conteúdo da peça ``doc_id``, renovando a sessão uma vez por processo se ela expirou.

        Na sessão nova, a peça só é pedida com o ``ca`` do detalhe refeito;
        sem ele, o retorno é ``None``, sem pedido. Uma peça redirecionada ao
        login depois da renovação pode ser a própria peça (sob sigilo); a 2ª
        seguida indica que a sessão renovada expirou.

        Raises:
            SessaoRenovadaExpiradaError: A 2ª peça seguida voltou
                redirecionada ao login depois da renovação.
            SessaoExpiradaError: A peça voltou redirecionada ao login depois
                da renovação, ou a sessão nova também voltou expirada.
        """
        ca_na_sessao = sessao.tokens.get(doc_id) if sessao.renovada else ca
        if ca_na_sessao is None:
            if not sessao.sem_ca:
                sessao.sem_ca = True
                logger.warning(
                    "%s: sem ca da peça %s do %s depois da tentativa de renovar a sessão (renovação falha, "
                    "processo não achado na busca nova ou peça fora do detalhe refeito); ela e as outras peças "
                    "sem ca na sessão nova vão para pecas_falhas sem ser pedidas.",
                    self.TRIBUNAL_NAME, doc_id, cnj,
                )
            return None
        # O intervalo vale também antes da 1ª peça e da peça refeita na sessão
        # nova, que vêm logo depois de um detalhe (:meth:`_fetch_one_na_sessao`).
        try:
            with self.intervalo_entre_pedidos.pedido(self.sleep_time):
                conteudo = self._baixar_documento(ca_na_sessao, doc_id)
        except _download_mod.SessaoExpiradaError as exc:
            if sessao.renovada:
                sessao.redirecionadas += 1
                if sessao.redirecionadas >= _REDIRECIONADAS_QUE_ENCERRAM:
                    raise self._sessao_renovada_expirada(cnj, doc_id) from exc
                raise
            sessao.renovada = True  # mesmo que a renovação falhe
            logger.info("%s Renovando a sessão e refazendo o detalhe de %s para as peças que faltam.", exc, cnj)
            detalhe = self._em_sessao_renovada(lambda: self._fetch_one_na_sessao(cnj))
        else:
            sessao.redirecionadas = 0
            return conteudo
        sessao.tokens = {d: c for c, d in self._documentos(detalhe or "")}
        return self._peca(cnj, ca, doc_id, sessao)

    def _sessao_renovada_expirada(self, cnj: str, doc_id: str) -> SessaoRenovadaExpiradaError:
        """O erro que encerra as peças de ``cnj``; a mensagem é a linha do log do encerramento."""
        return _download_mod.SessaoRenovadaExpiradaError(
            f"{self.TRIBUNAL_NAME} peça: a peça {doc_id} do {cnj} é a {_REDIRECIONADAS_QUE_ENCERRAM}ª seguida "
            "redirecionada ao login depois da renovação da sessão; a sessão renovada expirou de novo, e as peças "
            "restantes do processo vão para pecas_falhas sem ser pedidas."
        )
