"""Raspador do Tribunal Regional Federal da 6ª Região (TRF6).

Consulta pública do eproc em ``eproc1g.trf6.jus.br/eproc/``. A busca exige um
captcha de imagem, resolvido pelo :mod:`txtcaptcha`; cada tentativa pede um
captcha novo, preso à sessão.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, NamedTuple

from juscraper.common.sob_demanda import modulo_sob_demanda, np, pd, requests, valor_sob_demanda

from ...common.avisos import avisar
from ...core.base import BaseScraper, exigir_inteiro_positivo, recusar_argumentos_desconhecidos
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_RESPOSTA_PARCIAL,
    avisar_falhas,
    avisar_falhas_de_processos,
    exemplos_do_aviso,
    falhas_de_processos,
    linha_com_colunas,
)
from ...core.pecas import avisar_falhas_da_tabela, sem_o_processo
from ...core.prazos import timeout_em_tupla, timeout_valido
from ...utils.pagination._chamada import PastaDeRetomada

if TYPE_CHECKING:
    from ... import schemas as _schemas_gerais
    from ...common import cnj as _cnj
    from ...core import sessao as _sessao_mod
    from ...core import tabelas as _tabelas
    from ...schemas import InputVinculos
    from ...utils import consulta_em_lote as _consulta_em_lote
    from ...utils import consulta_padrao as _consulta_padrao
    from ...utils import pagination as _pagination
    from ...utils import params as _params
    from ...utils import vinculos as _vinculos_mod
    from ...utils.consulta_padrao import Padronizar
    from ...utils.pagination import Retomada
    from . import download as _download_mod
    from . import padrao as _padrao_mod
    from . import parse as _parse_mod
    from . import schemas as _schemas_mod
    from .schemas import InputCpopgTRF6

    parse_detail = _parse_mod.parse_detail
else:
    _schemas_gerais = modulo_sob_demanda("juscraper.schemas")
    _cnj = modulo_sob_demanda("juscraper.common.cnj")
    _sessao_mod = modulo_sob_demanda("juscraper.core.sessao")
    _tabelas = modulo_sob_demanda("juscraper.core.tabelas")
    _consulta_em_lote = modulo_sob_demanda("juscraper.utils.consulta_em_lote")
    _consulta_padrao = modulo_sob_demanda("juscraper.utils.consulta_padrao")
    _pagination = modulo_sob_demanda("juscraper.utils.pagination")
    _params = modulo_sob_demanda("juscraper.utils.params")
    _vinculos_mod = modulo_sob_demanda("juscraper.utils.vinculos")
    _download_mod = modulo_sob_demanda("juscraper.courts.trf6.download")
    _padrao_mod = modulo_sob_demanda("juscraper.courts.trf6.padrao")
    _parse_mod = modulo_sob_demanda("juscraper.courts.trf6.parse")
    _schemas_mod = modulo_sob_demanda("juscraper.courts.trf6.schemas")

    def __getattr__(nome: str) -> object:
        """Mantém ``parse_detail`` acessível para patches em testes sem carregar ``parse`` no import."""
        if nome == "parse_detail":
            valor = _parse_mod.parse_detail
            globals()[nome] = valor
            return valor
        raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")

logger = logging.getLogger("juscraper.trf6")


def _detalhe_em_dataframe(rows: list[dict[str, Any]], *depois: str) -> pd.DataFrame:
    """DataFrame das linhas, com as colunas de :data:`COLUNAS_DETALHE` em ``None`` onde faltam.

    Sem linha, vazio com as mesmas colunas: as do detalhe, ``id_cnj`` e as de ``depois``.

    ``data_autuacao`` sai em ``date``, e ``data_hora_autuacao``, em ``datetime``.
    """
    colunas = _parse_mod.COLUNAS_DETALHE
    linhas = [linha_com_colunas(row, colunas) for row in rows]
    df = _tabelas.tabela(linhas, [*colunas, "id_cnj", *depois])
    return _tabelas.coerce_br_date_and_datetime_columns(df, ["data_autuacao"])


def _detalhe_conferido(html: str) -> dict[str, Any]:
    """:func:`parse_detail` do HTML conferido; outra página no lugar do detalhe levanta ``PaginaInesperadaError``."""
    ler = globals().get("parse_detail") or _parse_mod.parse_detail
    return ler(_pagination.exigir_pagina(html, _download_mod.DETALHE))


class _Consulta(NamedTuple):
    """Resultado da consulta de um CNJ."""

    html: str | None
    motivo: str | None


class TRF6Scraper(BaseScraper):
    """Raspador do TRF6: consulta pública do eproc (1º grau)."""

    BASE_URL = "https://eproc1g.trf6.jus.br/eproc/"
    #: Leva a saída do ``cpopg`` ao formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`).
    if TYPE_CHECKING:
        PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]]
    else:
        PADRAO_DA_CONSULTA = valor_sob_demanda(lambda: {"cpopg": _padrao_mod.padronizar_cpopg})
    _session: requests.Session | None = None

    def __init__(
        self,
        *,
        sleep_time: float = 1.0,
        max_captcha_attempts: int | np.integer = 3,
        max_captcha_esgotado_seguidos: int | np.integer | None = 3,
        timeout: float | tuple[float, float] | list[float] = 30.0,
        **kwargs: Any,
    ) -> None:
        """Configura a sessão da consulta pública.

        Args:
            sleep_time: Pausa entre CNJs, em segundos.
            max_captcha_attempts: Captchas tentados por CNJ antes de ele sair
                com ``captcha_esgotado``.
            max_captcha_esgotado_seguidos: CNJs seguidos com
                ``captcha_esgotado`` que encerram o lote; os restantes saem com
                o mesmo motivo, sem consulta. ``None`` não encerra.
            timeout: Prazo, em segundos, de cada requisição: um número ou o par
                ``(conexão, leitura)``.
            **kwargs: Recusados: o raspador não tem outra opção.

        Raises:
            TypeError: Contador que não é ``int``, ``politica=`` ou argumento desconhecido.
            ValueError: Contador menor que 1 ou ``timeout`` que não é número
                positivo e finito nem par deles.
        """
        exigir_inteiro_positivo("max_captcha_attempts", max_captcha_attempts)
        exigir_inteiro_positivo("max_captcha_esgotado_seguidos", max_captcha_esgotado_seguidos, aceita_none=True)
        if "politica" in kwargs:
            raise TypeError(
                "TRF6Scraper não tem perfis HTTP e não aceita politica=; "
                "ajuste o prazo das requisições com timeout=."
            )
        recusar_argumentos_desconhecidos(type(self), kwargs)
        if not timeout_valido(timeout, aceita_none=False):
            raise ValueError(
                "timeout deve ser um número positivo e finito de segundos ou o par (conexão, leitura), "
                f"recebido {timeout!r}"
            )
        super().__init__("TRF6")
        self._session = None
        self.sleep_time = sleep_time
        self.max_captcha_attempts = max_captcha_attempts
        self.max_captcha_esgotado_seguidos = max_captcha_esgotado_seguidos
        self.timeout: float | tuple[float, float] = timeout_em_tupla(timeout)

    @property
    def session(self) -> requests.Session:
        """Sessão HTTP do raspador, criada por ``nova_sessao`` na primeira leitura."""
        if self._session is None:
            sessao = _sessao_mod.nova_sessao()
            sessao.headers.update(_download_mod.HEADERS)
            self._session = sessao
        return self._session

    @session.setter
    def session(self, valor: requests.Session) -> None:
        self._session = valor

    # --- internal helpers -----------------------------------------------

    def _validar(self, id_cnj: str | Iterable[str], metodo: str, /, **kwargs: Any) -> tuple[InputCpopgTRF6, list[str]]:
        """A entrada validada e os CNJs, os válidos sem máscara e os inválidos como vieram."""
        inp = _params.validar_entrada(
            _schemas_mod.InputCpopgTRF6, f"TRF6Scraper.{metodo}", {"id_cnj": id_cnj, **kwargs}
        )
        return inp, [_cnj.cnj_da_entrada(c) for c in inp.id_cnj]

    def _fetch_one(self, id_cnj_clean: str) -> str | None:
        """HTML do detalhe de um CNJ; ``None`` se a consulta não o traz."""
        formatted = _cnj.format_cnj(id_cnj_clean)
        return _download_mod.fetch_detail(
            self.session,
            formatted,
            max_captcha_attempts=self.max_captcha_attempts,
            timeout=self.timeout,
        )

    def _baixar(self, cnjs: list[str], retomada: Retomada | None = None, metodo: str = "cpopg") -> list[_Consulta]:
        """Detalhe HTML e motivo de falha de cada CNJ, na ordem da entrada; com ``retomada``, na pasta de ``metodo``."""
        if retomada is not None and metodo == "cpopg":
            _marcar_eventos_cortados(retomada)
        consultar_em_lote = _consulta_em_lote.consultar_em_lote
        return consultar_em_lote(
            cnjs,
            _consulta_em_lote.LoteDeItens[str, _Consulta](
                self._consultar,
                lambda _cnj, motivo: _Consulta(None, motivo),
                sleep_time=self.sleep_time,
                encerrar=self._captcha_errando_sempre,
                tabela_do_item=lambda cnj, consulta: _TABELAS[metodo]([consulta], [cnj]),
                # A consulta refeita que não traz o processo não apaga a linha gravada com os dados dele.
                sem_dados=sem_o_processo,
                valido=_cnj.numero_de_processo_valido,
            ),
            retomada=retomada,
            descricao=f"TRF6 {metodo}",
        )

    def _baixar_na_pasta(self, inp: InputCpopgTRF6 | InputVinculos, cnjs: list[str], metodo: str = "cpopg") -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        baixar_com_retomada = _pagination.baixar_com_retomada
        return str(baixar_com_retomada(
            inp,
            tribunal="TRF6",
            metodo=metodo,
            opcoes=_pagination.OpcoesDaPasta(unidade="item"),
            baixar=lambda retomada: self._baixar(cnjs, retomada, metodo),
        ))

    def _coletar(self, inp: InputCpopgTRF6 | InputVinculos, cnjs: list[str], metodo: str) -> pd.DataFrame:
        """A tabela de ``metodo`` (:data:`_TABELAS`) dos CNJs, pela pasta de ``inp.retomada``, se houver."""
        montar = _TABELAS[metodo]
        if inp.retomada is None:
            return montar(self._baixar(cnjs, metodo=metodo), cnjs)
        pasta = self._baixar_na_pasta(inp, cnjs, metodo)
        if metodo == "cpopg":
            return self.cpopg_parse(pasta)
        tabela_da_retomada = _pagination.tabela_da_retomada
        return tabela_da_retomada(pasta, lambda _: montar([], []), tribunal="TRF6", metodo=metodo)

    def _captcha_errando_sempre(self, consultas: list[_Consulta]) -> bool:
        """Se as últimas ``max_captcha_esgotado_seguidos`` consultas esgotaram o captcha."""
        limite = self.max_captcha_esgotado_seguidos
        if limite is None or not _consulta_em_lote.seguidos(MOTIVO_CAPTCHA_ESGOTADO, int(limite))(consultas):
            return False
        logger.warning(
            "TRF6: captcha recusado em %d CNJs seguidos; os CNJs restantes, se houver, saem captcha_esgotado "
            "sem consulta.",
            limite,
        )
        return True

    def _consultar(self, cnj: str) -> _Consulta:
        """A consulta de um CNJ; a falha vem no motivo, e não como exceção."""
        return _Consulta(*_consulta_em_lote.consultar_processo(self._fetch_one, cnj, tribunal="TRF6", logger=logger))

    @staticmethod
    def _avisar(cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
        """Um ``UserWarning`` com os CNJs cuja consulta falhou."""
        avisar_falhas_de_processos(cnjs, motivos, f"TRF6Scraper.{metodo}")

    # --- public API ------------------------------------------------------

    def cpopg_download(
        self,
        id_cnj: str | Iterable[str],
        **kwargs: Any,
    ) -> list[str | None] | str:
        """Baixa o HTML do detalhe de cada ``id_cnj``.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Como em :meth:`cpopg`.

        Returns:
            Lista na ordem da entrada, com o HTML do detalhe de cada CNJ, com
                todos os eventos, ou ``None`` (processo ausente, sob sigilo ou
                consulta que falhou, com o motivo num ``UserWarning``); com
                ``retomada``, a pasta, que :meth:`cpopg_parse` lê.
        """
        inp, cnjs = self._validar(id_cnj, "cpopg_download", **kwargs)
        if inp.retomada is not None:
            pasta = self._baixar_na_pasta(inp, cnjs)
            _avisar_tabela(self.cpopg_parse(pasta), "cpopg_download")
            return pasta
        consultas = self._baixar(cnjs)
        self._avisar(cnjs, [c.motivo for c in consultas], "cpopg_download")
        return [c.html for c in consultas]

    def cpopg_parse(
        self,
        htmls: list[str | None] | PastaDeRetomada,
        id_cnj_list: list[str] | None = None,
    ) -> pd.DataFrame:
        """Transforma a saída de :meth:`cpopg_download` num DataFrame, uma linha por CNJ.

        O HTML que não é o detalhe do processo (o formulário, o captcha
        recusado, o desafio do F5) vira linha só com ``id_cnj``, com
        ``UserWarning``. O que só tem os 10 últimos eventos, baixado por uma
        versão anterior, é lido, também com ``UserWarning``.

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
            tabela_da_retomada = _pagination.tabela_da_retomada
            df = tabela_da_retomada(htmls, lambda _: _tabela([], []), tribunal="TRF6", metodo="cpopg")
            # O processo ausente que a versão 0.7.0 gravou não tem motivo.
            df = _consulta_padrao.nao_encontrado_na_linha_so_com_numero(df)
            antiga = _pagination.anotacao_da_pasta(htmls) != _PASTA_COM_TODOS_OS_EVENTOS
            return _com_motivo_nos_cortados(df) if antiga else df
        if id_cnj_list is None:
            raise TypeError("TRF6Scraper.cpopg_parse exige id_cnj_list com a lista de htmls")
        if len(htmls) != len(id_cnj_list):
            raise ValueError(
                "htmls and id_cnj_list must have the same length "
                f"({len(htmls)} != {len(id_cnj_list)})"
            )
        motivos = [MOTIVO_RESPOSTA_PARCIAL if html and _download_mod.faltam_eventos(html) else None for html in htmls]
        rows = _consulta_em_lote.linhas_de_processos(
            id_cnj_list, htmls, motivos, parse=_detalhe_conferido, logger=logger
        )
        self._avisar(id_cnj_list, [r.pop(COLUNA_MOTIVO_FALHA) for r in rows], "cpopg_parse")
        df = _detalhe_em_dataframe(rows)
        _avisar_sem_polos(df, "cpopg_parse")
        return df

    def cpopg(
        self,
        id_cnj: str | Iterable[str],
        **kwargs: Any,
    ) -> pd.DataFrame:
        """Consulta processos de 1º grau no eproc do TRF6.

        ``movimentacoes`` traz todos os eventos, e não só os 10 últimos, que
        são os que a página do processo mostra ao abrir.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: [Filtros](../filtros.md#InputCpopgTRF6) de :class:`InputCpopgTRF6`.

        Raises:
            ValidationError: ``id_cnj`` não é texto nem lista de textos.
            TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha``, que
                resolve o captcha, não está instalado.

        Returns:
            Uma linha por processo, com ``id_cnj``, ``processo``, ``classe``,
                ``data_autuacao`` (``date``), ``data_hora_autuacao``
                (``datetime``), ``situacao``, ``relator``,
                ``orgao_julgador``, ``assuntos``, ``polo_ativo``,
                ``polo_passivo``, ``mpf``, ``perito``, ``movimentacoes`` (com
                ``data`` em ``date`` e ``data_hora`` em ``datetime``) e
                ``motivo_falha``. ``motivo_falha`` é ``None`` no
                processo lido; ``nao_encontrado`` no ausente ou sob sigilo
                (linha só com ``id_cnj``); ``captcha_esgotado`` quando o
                captcha foi recusado em ``max_captcha_attempts`` tentativas.
                As falhas saem num ``UserWarning`` ao fim. O bloqueio
                anti-bot e ``max_captcha_esgotado_seguidos`` CNJs seguidos com
                o captcha esgotado encerram o lote, sem novas consultas.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf6 = jus.scraper("trf6")
            >>> df = trf6.cpopg("0000000-00.0000.0.00.0000")
        """
        inp, cnjs = self._validar(id_cnj, "cpopg", **kwargs)
        df = self._coletar(inp, cnjs, "cpopg")
        _avisar_tabela(df, "cpopg")
        return df

    def vinculos(
        self,
        processos: str | Iterable[str],
        *,
        retomada: str | Path | None = None,
    ) -> pd.DataFrame:
        """Lista os processos relacionados a cada número, como a página de 1º grau os traz.

        Lê os "Processos relacionados" da capa, com os mesmos pedidos do
        :meth:`cpopg`. Nada é inferido por partes ou assunto. Segue um nível só:
        para os relacionados do processo encontrado, chame de novo com o número dele.

        Args:
            processos: Número CNJ ou coleção deles, com ou sem máscara. O
                repetido é consultado uma vez.
            retomada: Pasta da coleta retomável, como no :meth:`cpopg`.

        Raises:
            TypeError: Quando ``processos`` não é texto nem coleção, ou é a
                tabela inteira, um dicionário ou ``bytes``.
            pydantic.ValidationError: Quando o número solto é inválido, antes
                de qualquer pedido.
            TxtcaptchaAusenteError: O pacote opcional ``txtcaptcha``, que
                resolve o captcha, não está instalado.
            PastaRecusadaError: Quando ``retomada`` guarda outra busca, está
                corrompida, tem arquivos alheios ou é usada por outra
                execução, antes de qualquer pedido. Subclasse de ``ValueError``.
            ColetaParcialError: Com ``retomada``, quando a coleta para com
                processo gravado; ``.resultado`` traz a tabela da pasta.

        Returns:
            Uma linha por processo relacionado, com as colunas do ``vinculos``
                dos outros tribunais; o número sem relacionados sai numa linha
                só, e todo número pedido aparece. ``situacao`` é ``vinculado``
                ou ``nao_informado``, quando a página não traz relacionados ou
                a consulta falhou (o motivo fica em ``motivo_falha``;
                ``nao_encontrado``, quando o processo não está na consulta
                pública ou está sob sigilo). Nunca é ``sem_vinculo``, porque a
                página omite a seção em vez de dizer que não há relacionados.
                ``sentido`` é sempre ``relacionado``, porque a página não diz
                qual dos dois é o principal, e ``relacao`` traz o texto dela
                ("Dependente", "Relacionado no 2o. grau"), separado por "; " no
                número que ela lista mais de uma vez. Com "Relacionado no
                2o. grau", ``processo_vinculado`` pode ser o próprio número
                pedido: é o registro dele no 2º grau. ``tipo`` é sempre
                ``outro``, e ``classe`` e ``data`` ficam vazias, porque a página
                não as informa. ``id_vinculado`` só traz o número que não está
                no formato CNJ. As falhas saem também num ``UserWarning``.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf6 = jus.scraper("trf6")
            >>> df = trf6.vinculos("1005229-55.2023.4.06.3801")
            >>> df[["processo_vinculado", "relacao"]]
        """
        inp = _schemas_gerais.InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        cnjs = list(dict.fromkeys(_cnj.cnj_da_entrada(processo) for processo in inp.processos))
        df = self._coletar(inp, cnjs, "vinculos")
        avisar_falhas(
            falhas_de_processos(df, "id_cnj"),
            "TRF6Scraper.vinculos",
            "consulta(s) de processo",
            f"Eles saem com situacao nao_informado, com o motivo em {COLUNA_MOTIVO_FALHA}.",
            sinal_nao_encontrado="o processo não está na consulta pública de 1º grau ou está sob sigilo",
        )
        return df


def _tabela(consultas: list[_Consulta], cnjs: list[str]) -> pd.DataFrame:
    """As linhas das ``consultas``, como no :meth:`TRF6Scraper.cpopg`, com ``motivo_falha``."""
    htmls = [c.html for c in consultas]
    motivos = [c.motivo for c in consultas]
    ler = globals().get("parse_detail") or _parse_mod.parse_detail
    rows = _consulta_em_lote.linhas_de_processos(cnjs, htmls, motivos, parse=ler, logger=logger)
    return _detalhe_em_dataframe(rows, COLUNA_MOTIVO_FALHA)


_PASTA_COM_TODOS_OS_EVENTOS = "cpopg com todos os eventos"
"""A anotação da pasta de ``retomada`` cujas linhas cortadas já têm motivo (:func:`_marcar_eventos_cortados`)."""


def _eventos_cortados(movimentacoes: object) -> bool:
    """Se a lista gravada por uma versão até a 0.7.0 para nos 10 últimos eventos: a completa acaba no evento 1.

    A pasta guarda a tabela, e não o HTML com o link.
    """
    return isinstance(movimentacoes, list) and len(movimentacoes) == 10 and movimentacoes[-1]["evento"] != "1"


def _marcar_eventos_cortados(retomada: Retomada) -> None:
    """Dá ``resposta_parcial`` ao processo que uma versão até a 0.7.0 gravou cortado e sem motivo.

    Com o motivo passageiro, o lote o pede de novo. Feito uma vez por pasta: o que esta versão grava já foi
    conferido na página.
    """
    if retomada.anotacao() == _PASTA_COM_TODOS_OS_EVENTOS:
        return
    for posicao, gravada in retomada.gravadas().items():
        tabela = retomada.tabela_gravada(posicao) if gravada.motivo is None else None
        if tabela is not None and tabela["movimentacoes"].map(_eventos_cortados).any():
            retomada.gravar(posicao, _com_motivo_nos_cortados(tabela), None, motivo=MOTIVO_RESPOSTA_PARCIAL)
    retomada.anotar(_PASTA_COM_TODOS_OS_EVENTOS)


def _com_motivo_nos_cortados(df: pd.DataFrame) -> pd.DataFrame:
    """A tabela com ``resposta_parcial`` nas linhas sem motivo e com :func:`_eventos_cortados`."""
    df[COLUNA_MOTIVO_FALHA] = [
        motivo or (MOTIVO_RESPOSTA_PARCIAL if _eventos_cortados(movimentacoes) else None)
        for motivo, movimentacoes in zip(df[COLUNA_MOTIVO_FALHA], df["movimentacoes"], strict=True)
    ]
    return df


def _tabela_de_vinculos(consultas: list[_Consulta], cnjs: list[str]) -> pd.DataFrame:
    """As linhas do :meth:`TRF6Scraper.vinculos`; a consulta que respondeu sem o processo sai ``nao_encontrado``."""
    lidas = _consulta_em_lote.linhas_de_processos(
        cnjs, [c.html for c in consultas], [c.motivo for c in consultas],
        parse=lambda html: {"relacionados": _parse_mod.parse_relacionados(html)}, logger=logger,
    )
    linhas = []
    for lida in lidas:
        consulta = {"id_cnj": _cnj.cnj_formatado(lida["id_cnj"]), "tribunal": "TRF6", "fonte": "cpopg"}
        if "relacionados" in lida:
            # Sem relacionados, a página omite a seção, sem dizer que não há.
            linhas += _vinculos_mod.linhas_do_processo(consulta, lida["relacionados"], sem_vinculo=False)
        else:
            linhas.append(_vinculos_mod.linha_sem_informacao(consulta, lida[COLUNA_MOTIVO_FALHA]))
    return _vinculos_mod.tabela_de_vinculos(linhas)


_TABELAS: dict[str, Callable[[list[_Consulta], list[str]], pd.DataFrame]] = {
    "cpopg": _tabela,
    "vinculos": _tabela_de_vinculos,
}
"""A tabela de cada método, a mesma com e sem ``retomada``."""


def _avisar_tabela(df: pd.DataFrame, metodo: str) -> None:
    """Os avisos do :meth:`TRF6Scraper.cpopg` lidos da tabela: os processos que falharam e os sem polos."""
    avisar_falhas_da_tabela(df, f"TRF6Scraper.{metodo}")
    _avisar_sem_polos(df, metodo)


def _avisar_sem_polos(df: pd.DataFrame, metodo: str) -> None:
    """Um ``UserWarning`` com os processos lidos sem polo ativo nem passivo (o não lido tem ``None``)."""
    processos = [
        cnj
        for cnj, ativo, passivo in zip(df["id_cnj"], df["polo_ativo"], df["polo_passivo"], strict=True)
        if isinstance(ativo, list) and isinstance(passivo, list) and not (ativo or passivo)
    ]
    if processos:
        exemplos = ", ".join(exemplos_do_aviso(processos))
        avisar(
            f"TRF6Scraper.{metodo}: {len(processos)} processo(s) sem polo ativo nem passivo ({exemplos}). "
            "A tabela de partes não traz a faixa dos polos nem os rótulos AUTOR/RÉU; polo_ativo e "
            "polo_passivo saem vazios."
        )
