"""Scraper for the Tribunal Regional Federal da 6ª Região (TRF6).

Wraps the eproc public-consultation system at
``eproc1g.trf6.jus.br/eproc/`` (Seção Judiciária de Minas Gerais). The
form gates the search behind a text-based image captcha that the backend
*does* validate; we solve it via :mod:`txtcaptcha` (HuggingFace pretrained
CRNN). Each retry fetches a fresh captcha because the image is bound to
the session's ``PHPSESSID``.
"""
from __future__ import annotations

import logging
import os
from collections.abc import Iterable
from typing import Any, NamedTuple

import numpy as np
import pandas as pd
from pydantic import ValidationError
from tqdm import tqdm

from ...core.avisos import avisar
from ...core.base import BaseScraper, exigir_inteiro_positivo, recusar_argumentos_desconhecidos
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    avisar_falhas_de_processos,
    consultar_em_lote,
    consultar_processo,
    exemplos_do_aviso,
    linha_com_colunas,
    linhas_de_processos,
)
from ...core.http import nova_sessao, timeout_em_tupla, timeout_valido
from ...core.pecas import avisar_falhas_da_tabela
from ...utils.cnj import cnj_da_entrada, format_cnj, numero_de_processo_valido
from ...utils.pagination import exigir_pagina
from ...utils.pagination.retomada import PastaDeRetomada, Retomada, baixar_com_retomada, tabela_da_retomada
from ...utils.params import raise_on_extra_kwargs
from .download import DETALHE, HEADERS, fetch_detail
from .parse import COLUNAS_DETALHE, parse_detail
from .schemas import InputCpopgTRF6

logger = logging.getLogger("juscraper.trf6")


def _detalhe_em_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """DataFrame das linhas, com as colunas de :data:`COLUNAS_DETALHE` em ``None`` onde faltam."""
    return pd.DataFrame([linha_com_colunas(row, COLUNAS_DETALHE) for row in rows])


def _detalhe_conferido(html: str) -> dict[str, Any]:
    """:func:`parse_detail` do HTML conferido como :data:`~juscraper.courts.trf6.download.DETALHE`.

    O formulário, o captcha recusado e o desafio do F5 no lugar do detalhe,
    que o download não devolve, levantam
    :class:`~juscraper.core.exceptions.PaginaInesperadaError` em vez de virar
    processo sem dados.
    """
    return parse_detail(exigir_pagina(html, DETALHE))


class _Consulta(NamedTuple):
    """Resultado da consulta de um CNJ."""

    html: str | None
    motivo: str | None


class TRF6Scraper(BaseScraper):
    """TRF6 eproc consulta pública (1º grau)."""

    BASE_URL = "https://eproc1g.trf6.jus.br/eproc/"

    def __init__(  # noqa: PLR0913 - um parâmetro por ajuste público do raspador
        self,
        verbose: int = 0,
        download_path: str | None = None,
        sleep_time: float = 1.0,
        max_captcha_attempts: int | np.integer = 3,
        max_captcha_esgotado_seguidos: int | np.integer | None = 3,
        timeout: float | tuple[float, float] | list[float] = 30.0,
        **kwargs: Any,
    ) -> None:
        """Configura a sessão da consulta pública.

        Args:
            verbose: Nível de log.
            download_path: Diretório de downloads.
            sleep_time: Pausa entre CNJs, em segundos.
            max_captcha_attempts: Captchas tentados por CNJ antes de ele sair
                com ``captcha_esgotado``.
            max_captcha_esgotado_seguidos: CNJs seguidos com
                ``captcha_esgotado`` que encerram o lote: o resolvedor está
                errando sempre, e os CNJs restantes saem com o mesmo motivo,
                sem nova consulta. ``None`` não encerra.
            timeout: Prazo, em segundos, de cada requisição ao portal (o
                formulário com o captcha e a busca): um número ou o par
                ``(conexão, leitura)``. Default ``30``. O raspador não tem
                perfis HTTP, e por isso recusa ``politica=``.
            **kwargs: Recusados: o raspador não tem outra opção.

        Raises:
            TypeError: ``max_captcha_attempts`` ou ``max_captcha_esgotado_seguidos``
                não é ``int`` (nem ``None``, no segundo), ou veio ``politica=``
                ou outro argumento desconhecido.
            ValueError: Um dos dois é menor que 1, ou ``timeout`` não é um
                número positivo e finito nem um par deles; ``None`` não vale,
                porque deixaria a consulta sem prazo.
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
        self.session = nova_sessao()
        self.session.headers.update(HEADERS)
        self.set_verbose(verbose)
        self.set_download_path(download_path)
        self.sleep_time = sleep_time
        self.max_captcha_attempts = max_captcha_attempts
        self.max_captcha_esgotado_seguidos = max_captcha_esgotado_seguidos
        self.timeout: float | tuple[float, float] = timeout_em_tupla(timeout)

    # --- internal helpers -----------------------------------------------

    def _validar(self, id_cnj: str | Iterable[str], metodo: str, /, **kwargs: Any) -> tuple[InputCpopgTRF6, list[str]]:
        """Valida via pydantic e devolve a entrada e os CNJs, os válidos sem a máscara; ``metodo`` é o método público.

        O item inválido da coleção segue como veio e sai ``entrada_invalida``
        em :meth:`_consultar`, sem pedido.
        """
        try:
            inp = InputCpopgTRF6.model_validate({"id_cnj": id_cnj, **kwargs})
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, f"TRF6Scraper.{metodo}", schema_cls=InputCpopgTRF6)
            raise
        return inp, [cnj_da_entrada(c) for c in inp.id_cnj]

    def _fetch_one(self, id_cnj_clean: str) -> str | None:
        """Fetch the detail HTML for a single CNJ. ``None`` when not found."""
        formatted = format_cnj(id_cnj_clean)
        return fetch_detail(
            self.session,
            formatted,
            max_captcha_attempts=self.max_captcha_attempts,
            timeout=self.timeout,
        )

    def _baixar(self, cnjs: list[str], retomada: Retomada | None = None) -> list[_Consulta]:
        """Detalhe HTML e motivo de falha de cada CNJ, na ordem da entrada.

        Regras de falha e de bloqueio anti-bot em :meth:`cpopg`. ``TxtcaptchaAusenteError``
        (``txtcaptcha`` ausente), um ``ExtraAusenteError``, propaga. Com
        ``retomada``, cada CNJ vai para a pasta como a linha que
        :func:`_tabela` dá a ele (unidade ``item``).
        """
        return consultar_em_lote(
            tqdm(cnjs, desc="TRF6 cpopg"),
            self._consultar,
            lambda motivo: _Consulta(None, motivo),
            sleep_time=self.sleep_time,
            encerrar=self._captcha_errando_sempre,
            retomada=retomada,
            tabela_do_item=lambda cnj, consulta: _tabela([consulta], [cnj]),
        )

    def _baixar_na_pasta(self, inp: InputCpopgTRF6, cnjs: list[str]) -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        return str(baixar_com_retomada(
            inp,
            tribunal="TRF6",
            metodo="cpopg",
            unidade="item",
            baixar=lambda retomada: self._baixar(cnjs, retomada),
        ))

    def _captcha_errando_sempre(self, consultas: list[_Consulta]) -> bool:
        """Se as últimas ``max_captcha_esgotado_seguidos`` consultas esgotaram o captcha."""
        limite = self.max_captcha_esgotado_seguidos
        if limite is None or len(consultas) < limite:
            return False
        if any(c.motivo != MOTIVO_CAPTCHA_ESGOTADO for c in consultas[-limite:]):
            return False
        logger.warning(
            "TRF6: captcha recusado em %d CNJs seguidos; os CNJs restantes, se houver, saem captcha_esgotado "
            "sem consulta.",
            limite,
        )
        return True

    def _consultar(self, cnj: str) -> _Consulta:
        """A consulta de um CNJ; a falha vem no motivo, e não como exceção."""
        return _Consulta(*consultar_processo(
            self._fetch_one, cnj, tribunal="TRF6", logger=logger, valido=numero_de_processo_valido,
        ))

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

        Falhas individuais não interrompem o lote; um bloqueio anti-bot, ou o
        captcha esgotado em ``max_captcha_esgotado_seguidos`` CNJs seguidos,
        encerra o lote, e os CNJs restantes saem ``None``. As falhas entram
        num único ``UserWarning`` ao fim; :meth:`cpopg` traz o motivo de cada
        uma em ``motivo_falha``.

        Args:
            id_cnj: CNJ único ou lista, com ou sem máscara.
            **kwargs: Só ``retomada``, como em :meth:`cpopg`; nome
                desconhecido levanta ``TypeError``.

        Returns:
            Lista na ordem da entrada, com o HTML do detalhe de cada CNJ.
                ``None`` indica processo que a consulta pública não devolveu:
                sigilo, CNJ inexistente ou falha da consulta (requisição,
                captcha esgotado). Com ``retomada``, a pasta, com a linha de
                :meth:`cpopg` de cada CNJ, que :meth:`cpopg_parse` lê.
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

        A entrada ``None`` vira linha com ``id_cnj`` e ``None`` nas demais
        colunas, para separar "consultado, mas ausente" de "nunca consultado".
        Um HTML que o parser recusa, ou que não é o detalhe do processo (o
        formulário, o captcha recusado, o desafio do F5), vira linha só com
        ``id_cnj`` preenchido, com ``UserWarning``, e o lote continua. As
        colunas do detalhe existem mesmo quando nenhum HTML foi lido. Sem a coluna ``motivo_falha``: um
        ``None`` vindo de :meth:`cpopg_download` pode ser processo ausente ou
        consulta que falhou, e só :meth:`cpopg` sabe qual.

        Args:
            htmls: Lista devolvida por :meth:`cpopg_download`, com o HTML ou
                ``None`` de cada CNJ, ou a pasta de ``retomada``.
            id_cnj_list: CNJs na mesma ordem de ``htmls``; obrigatório com a
                lista, dispensado com a pasta.

        Returns:
            Uma linha por CNJ, com as colunas de :meth:`cpopg`, exceto
                ``motivo_falha`` (que vem com a pasta).

        Raises:
            TypeError: Lista sem ``id_cnj_list``.
            ValueError: Quando ``htmls`` e ``id_cnj_list`` têm tamanhos
                diferentes.
        """
        if isinstance(htmls, (str, os.PathLike)):
            return tabela_da_retomada(htmls, lambda _: _tabela([], []), tribunal="TRF6", metodo="cpopg")
        if id_cnj_list is None:
            raise TypeError("TRF6Scraper.cpopg_parse exige id_cnj_list com a lista de htmls")
        if len(htmls) != len(id_cnj_list):
            raise ValueError(
                "htmls and id_cnj_list must have the same length "
                f"({len(htmls)} != {len(id_cnj_list)})"
            )
        rows = linhas_de_processos(
            id_cnj_list, htmls, [None] * len(htmls), parse=_detalhe_conferido, logger=logger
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
        """Consulta processos no eproc do TRF6 (download e parse).

        Devolve uma linha por processo, com as colunas ``id_cnj``, ``processo``, ``classe``,
        ``data_autuacao``, ``situacao``, ``relator``, ``orgao_julgador``,
        ``assuntos``, ``polo_ativo``, ``polo_passivo``, ``mpf``, ``perito``,
        ``movimentacoes`` e ``motivo_falha``. As colunas do detalhe existem
        mesmo quando nenhum CNJ do lote foi lido, com ``None`` nas linhas não
        lidas.

        ``motivo_falha`` é ``None`` quando a consulta respondeu, inclusive
        para processo ausente ou sob sigilo (linha só com ``id_cnj``
        preenchido). Quando a consulta de um CNJ falha, a linha sai só com
        ``id_cnj`` e o motivo preenchidos, no vocabulário de
        :data:`juscraper.core.failures.MOTIVOS_FALHA` (``http_<status>``,
        ``timeout``, ``conexao``; ``captcha_esgotado`` para captcha recusado
        nas ``max_captcha_attempts`` tentativas; ``resposta_inesperada`` para
        formulário sem captcha, HTML que o parser recusa ou outro erro), e o
        lote segue. Um desafio anti-bot vale para a sessão inteira: o lote
        para no CNJ desafiado, sem novos pedidos, e ele e os seguintes saem
        com ``bloqueio_anti_bot``. Do mesmo modo, depois de
        ``max_captcha_esgotado_seguidos`` CNJs seguidos com
        ``captcha_esgotado`` (default 3), o resolvedor está errando sempre: o
        lote para, e os CNJs seguintes saem com ``captcha_esgotado`` sem nova
        consulta. As falhas entram num único
        ``UserWarning`` ao fim
        (:class:`~juscraper.core.exceptions.BloqueioAntiBotWarning` quando
        há bloqueio anti-bot).

        Args:
            id_cnj: Número CNJ ou lista de números.
            **kwargs: Só o argumento abaixo; nome desconhecido levanta
                ``TypeError``.

                * ``retomada`` (str | Path | None): Pasta da coleta
                  retomável. Cada CNJ vai para ela assim que consultado, e
                  repetir a chamada com os mesmos CNJs e a mesma pasta
                  consulta só os que faltam ou que falharam por motivo
                  passageiro; a tabela devolvida é a da pasta. Detalhes em
                  ``docs/api-conventions.qmd``, "Resumable collection".

        Raises:
            TypeError: Quando um kwarg desconhecido é passado.
            ValidationError: Quando ``id_cnj`` não é texto nem lista de textos.
            TxtcaptchaAusenteError: Quando o pacote opcional ``txtcaptcha``,
                que resolve o captcha, não está instalado.

        Returns:
            Uma linha por processo, com as colunas descritas acima.

        Examples: Exemplo
            >>> import juscraper as jus
            >>> trf6 = jus.scraper("trf6")
            >>> df = trf6.cpopg("0000000-00.0000.0.00.0000")
        """
        inp, cnjs = self._validar(id_cnj, "cpopg", **kwargs)
        if inp.retomada is None:
            df = _tabela(self._baixar(cnjs), cnjs)
        else:
            df = tabela_da_retomada(
                self._baixar_na_pasta(inp, cnjs), lambda _: _tabela([], []), tribunal="TRF6", metodo="cpopg",
            )
        _avisar_tabela(df, "cpopg")
        return df


def _tabela(consultas: list[_Consulta], cnjs: list[str]) -> pd.DataFrame:
    """As linhas das ``consultas``, como no :meth:`TRF6Scraper.cpopg`, com ``motivo_falha``."""
    htmls = [c.html for c in consultas]
    motivos = [c.motivo for c in consultas]
    return _detalhe_em_dataframe(linhas_de_processos(cnjs, htmls, motivos, parse=parse_detail, logger=logger))


def _avisar_tabela(df: pd.DataFrame, metodo: str) -> None:
    """Os avisos do :meth:`TRF6Scraper.cpopg` lidos da tabela: os processos que falharam e os sem polos."""
    avisar_falhas_da_tabela(df, f"TRF6Scraper.{metodo}")
    _avisar_sem_polos(df, metodo)


def _avisar_sem_polos(df: pd.DataFrame, metodo: str) -> None:
    """Um ``UserWarning`` com os processos lidos cuja tabela de partes não deu polo ativo nem passivo.

    O processo lido tem os polos em lista (vazia, sem a parte); o não lido, ``None``.
    """
    if df.empty:
        return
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
