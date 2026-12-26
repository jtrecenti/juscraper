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
from typing import Any, ClassVar, NamedTuple

import numpy as np
import pandas as pd
from pydantic import ValidationError

from ...common.avisos import avisar
from ...common.cnj import cnj_da_entrada, cnj_formatado, format_cnj, numero_de_processo_valido
from ...core.base import BaseScraper, exigir_inteiro_positivo, recusar_argumentos_desconhecidos
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_PARCIAL,
    avisar_falhas,
    exemplos_do_aviso,
    falha_de_processo,
    falhas_de_processos,
    linha_com_colunas,
)
from ...core.intervalo import IntervaloEntrePedidos
from ...core.pecas import sem_o_processo
from ...core.sessao import nova_sessao, timeout_em_tupla, timeout_valido
from ...core.tabelas import coerce_br_date_and_datetime_columns
from ...schemas import InputVinculos
from ...utils.consulta_em_lote import (
    LoteDeItens,
    consultar_em_lote,
    consultar_processo,
    linhas_de_processos,
    seguidos,
)
from ...utils.consulta_padrao import Padronizar
from ...utils.pagination import (
    OpcoesDaPasta,
    PastaDeRetomada,
    Retomada,
    anotacao_da_pasta,
    baixar_com_retomada,
    exigir_pagina,
    tabela_da_retomada,
)
from ...utils.params import raise_on_extra_kwargs
from ...utils.vinculos import linha_sem_informacao, linhas_do_processo, tabela_de_vinculos
from .download import DETALHE, HEADERS, fetch_detail, fetch_todos_os_eventos, link_dos_eventos
from .padrao import padronizar_cpopg
from .parse import COLUNAS_DETALHE, parse_detail, parse_relacionados
from .schemas import InputCpopgTRF6

logger = logging.getLogger("juscraper.trf6")


def _detalhe_em_dataframe(rows: list[dict[str, Any]]) -> pd.DataFrame:
    """DataFrame das linhas, com as colunas de :data:`COLUNAS_DETALHE` em ``None`` onde faltam.

    ``data_autuacao`` sai em ``date``, e ``data_hora_autuacao``, em ``datetime``.
    """
    df = pd.DataFrame([linha_com_colunas(row, COLUNAS_DETALHE) for row in rows])
    return coerce_br_date_and_datetime_columns(df, ["data_autuacao"])


def _detalhe_conferido(html: str) -> dict[str, Any]:
    """:func:`parse_detail` do HTML conferido; outra página no lugar do detalhe levanta ``PaginaInesperadaError``."""
    return parse_detail(exigir_pagina(html, DETALHE))


class _Consulta(NamedTuple):
    """Resultado da consulta de um CNJ; com ``html`` e ``motivo``, faltou a lista completa de eventos."""

    html: str | None
    motivo: str | None


class TRF6Scraper(BaseScraper):
    """Raspador do TRF6: consulta pública do eproc (1º grau)."""

    BASE_URL = "https://eproc1g.trf6.jus.br/eproc/"
    #: Leva a saída do ``cpopg`` ao formato comum de ``jus.cpopg`` (:mod:`juscraper.utils.consulta_padrao`).
    PADRAO_DA_CONSULTA: ClassVar[Mapping[str, Padronizar]] = {"cpopg": padronizar_cpopg}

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
            sleep_time: Pausa, em segundos, entre CNJs e antes do pedido da
                lista completa de eventos.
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
        self.session = nova_sessao()
        self.session.headers.update(HEADERS)
        self.sleep_time = sleep_time
        self.max_captcha_attempts = max_captcha_attempts
        self.max_captcha_esgotado_seguidos = max_captcha_esgotado_seguidos
        self.timeout: float | tuple[float, float] = timeout_em_tupla(timeout)

    # --- internal helpers -----------------------------------------------

    def _validar(self, id_cnj: str | Iterable[str], metodo: str, /, **kwargs: Any) -> tuple[InputCpopgTRF6, list[str]]:
        """A entrada validada e os CNJs, os válidos sem máscara e os inválidos como vieram."""
        try:
            inp = InputCpopgTRF6.model_validate({"id_cnj": id_cnj, **kwargs})
        except ValidationError as exc:
            raise_on_extra_kwargs(exc, f"TRF6Scraper.{metodo}", schema_cls=InputCpopgTRF6)
            raise
        return inp, [cnj_da_entrada(c) for c in inp.id_cnj]

    def _fetch_one(self, id_cnj_clean: str) -> str | None:
        """HTML do detalhe de um CNJ; ``None`` se a consulta não o traz."""
        formatted = format_cnj(id_cnj_clean)
        return fetch_detail(
            self.session,
            formatted,
            max_captcha_attempts=self.max_captcha_attempts,
            timeout=self.timeout,
        )

    def _baixar(self, cnjs: list[str], retomada: Retomada | None = None, metodo: str = "cpopg") -> list[_Consulta]:
        """Detalhe HTML e motivo de falha de cada CNJ, na ordem da entrada; com ``retomada``, na pasta de ``metodo``."""
        if retomada is not None and metodo == "cpopg":
            _marcar_eventos_cortados(retomada)
        return consultar_em_lote(
            cnjs,
            LoteDeItens[str, _Consulta](
                lambda cnj: self._consultar(cnj, metodo),
                lambda _cnj, motivo: _Consulta(None, motivo),
                sleep_time=self.sleep_time,
                encerrar=self._captcha_errando_sempre,
                tabela_do_item=lambda cnj, consulta: _TABELAS[metodo]([consulta], [cnj]),
                # A consulta refeita que não traz o processo não apaga a linha gravada com os dados dele.
                sem_dados=sem_o_processo,
                valido=numero_de_processo_valido,
            ),
            retomada=retomada,
            descricao=f"TRF6 {metodo}",
        )

    def _baixar_na_pasta(self, inp: InputCpopgTRF6 | InputVinculos, cnjs: list[str], metodo: str = "cpopg") -> str:
        """O lote com a pasta de ``inp.retomada``; devolve a pasta, com a linha de cada CNJ."""
        return str(baixar_com_retomada(
            inp,
            tribunal="TRF6",
            metodo=metodo,
            opcoes=OpcoesDaPasta(unidade="item"),
            baixar=lambda retomada: self._baixar(cnjs, retomada, metodo),
        ))

    def _coletar(self, inp: InputCpopgTRF6 | InputVinculos, cnjs: list[str], metodo: str) -> pd.DataFrame:
        """A tabela de ``metodo`` (:data:`_TABELAS`) dos CNJs, pela pasta de ``inp.retomada``, se houver."""
        tabela = _TABELAS[metodo]
        if inp.retomada is None:
            return tabela(self._baixar(cnjs, metodo=metodo), cnjs)
        pasta = self._baixar_na_pasta(inp, cnjs, metodo)
        return tabela_da_retomada(pasta, lambda _: tabela([], []), tribunal="TRF6", metodo=metodo)

    def _captcha_errando_sempre(self, consultas: list[_Consulta]) -> bool:
        """Se as últimas ``max_captcha_esgotado_seguidos`` consultas esgotaram o captcha."""
        limite = self.max_captcha_esgotado_seguidos
        if limite is None or not seguidos(MOTIVO_CAPTCHA_ESGOTADO, int(limite))(consultas):
            return False
        logger.warning(
            "TRF6: captcha recusado em %d CNJs seguidos; os CNJs restantes, se houver, saem captcha_esgotado "
            "sem consulta.",
            limite,
        )
        return True

    def _consultar(self, cnj: str, metodo: str) -> _Consulta:
        """A consulta de um CNJ; a falha vem no motivo, e não como exceção.

        O ``cpopg`` troca o detalhe pela página com todos os eventos. Se ela falha, fica o detalhe, com o motivo.
        """
        html, motivo = consultar_processo(self._fetch_one, cnj, tribunal="TRF6", logger=logger)
        url = link_dos_eventos(html) if html is not None and metodo == "cpopg" else None
        if url is None:
            return _Consulta(html, motivo)
        intervalo = IntervaloEntrePedidos()
        intervalo.marcar_pedido()  # o do detalhe, que acabou de chegar
        with intervalo.pedido(self.sleep_time):
            completo, motivo = consultar_processo(
                lambda _cnj: fetch_todos_os_eventos(self.session, url, self.timeout),
                cnj, tribunal="TRF6", logger=logger,
            )
        return _Consulta(completo or html, motivo)

    @staticmethod
    def _avisar(cnjs: list[str], motivos: list[str | None], metodo: str) -> None:
        """Um ``UserWarning`` com os CNJs cuja consulta falhou."""
        _avisar_falhas([falha_de_processo(c, m) for c, m in zip(cnjs, motivos, strict=True) if m], metodo)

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
                consulta que falhou). Se só a lista completa de eventos
                falhou, vem o HTML com os 10 últimos, com ``UserWarning``;
                com ``retomada``, a pasta, que :meth:`cpopg_parse` lê.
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
        ``UserWarning``. O que só tem os 10 últimos eventos (a lista completa
        falhou, ou o HTML é de uma versão anterior) é lido, com ``UserWarning``.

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
            df = tabela_da_retomada(htmls, lambda _: _tabela([], []), tribunal="TRF6", metodo="cpopg")
            antiga = anotacao_da_pasta(htmls) != _PASTA_COM_TODOS_OS_EVENTOS
            return _com_motivo_nos_cortados(df) if antiga else df
        if id_cnj_list is None:
            raise TypeError("TRF6Scraper.cpopg_parse exige id_cnj_list com a lista de htmls")
        if len(htmls) != len(id_cnj_list):
            raise ValueError(
                "htmls and id_cnj_list must have the same length "
                f"({len(htmls)} != {len(id_cnj_list)})"
            )
        rows = _linhas(id_cnj_list, htmls, [None] * len(htmls), _detalhe_conferido)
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

        A página do processo só mostra os 10 últimos eventos; com mais de 10,
        a lista completa vem de um pedido a mais, sem outro captcha.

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
                ``motivo_falha``. ``motivo_falha`` é ``None`` quando a
                consulta respondeu, mesmo para processo ausente ou sob sigilo
                (linha só com ``id_cnj``); ``captcha_esgotado`` quando o
                captcha foi recusado em ``max_captcha_attempts`` tentativas.
                Na linha com os dados do processo, ``motivo_falha`` diz que a
                lista completa de eventos falhou, e ``movimentacoes`` só tem os
                10 últimos; com ``retomada``, a chamada repetida a pede de novo.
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
        inp = InputVinculos.model_validate({"processos": processos, "retomada": retomada})
        cnjs = list(dict.fromkeys(cnj_da_entrada(processo) for processo in inp.processos))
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
    return _detalhe_em_dataframe(
        _linhas(cnjs, [c.html for c in consultas], [c.motivo for c in consultas], parse_detail)
    )


def _linhas(
    cnjs: list[str], htmls: list[str | None], motivos: list[str | None], parse: Callable[[str], dict[str, Any]]
) -> list[dict[str, Any]]:
    """Uma linha por CNJ; a lida de um HTML que só tem os últimos eventos sai ``resposta_parcial``, se sem motivo."""
    linhas = linhas_de_processos(cnjs, htmls, motivos, parse=parse, logger=logger)
    for linha, html in zip(linhas, htmls, strict=True):
        if html is not None and linha[COLUNA_MOTIVO_FALHA] is None and link_dos_eventos(html):
            linha[COLUNA_MOTIVO_FALHA] = MOTIVO_RESPOSTA_PARCIAL
    return linhas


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
    conferido pelo link da página.
    """
    if retomada.anotacao() == _PASTA_COM_TODOS_OS_EVENTOS:
        return
    for posicao, gravada in retomada.gravadas().items():
        if gravada.motivo is None and any(map(_eventos_cortados, retomada.valores_gravados(posicao, "movimentacoes"))):
            tabela = retomada.tabela_gravada(posicao)
            if tabela is not None:
                retomada.gravar_falha(posicao, _com_motivo_nos_cortados(tabela), MOTIVO_RESPOSTA_PARCIAL)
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
    lidas = linhas_de_processos(
        cnjs, [c.html for c in consultas], [c.motivo for c in consultas],
        parse=lambda html: {"relacionados": parse_relacionados(html)}, logger=logger,
    )
    linhas = []
    for lida in lidas:
        consulta = {"id_cnj": cnj_formatado(lida["id_cnj"]), "tribunal": "TRF6", "fonte": "cpopg"}
        if "relacionados" in lida:
            # Sem relacionados, a página omite a seção, sem dizer que não há.
            linhas += linhas_do_processo(consulta, lida["relacionados"], sem_vinculo=False)
        else:
            linhas.append(linha_sem_informacao(consulta, lida[COLUNA_MOTIVO_FALHA] or MOTIVO_NAO_ENCONTRADO))
    return tabela_de_vinculos(linhas)


_TABELAS: dict[str, Callable[[list[_Consulta], list[str]], pd.DataFrame]] = {
    "cpopg": _tabela,
    "vinculos": _tabela_de_vinculos,
}
"""A tabela de cada método, a mesma com e sem ``retomada``."""


def _avisar_tabela(df: pd.DataFrame, metodo: str) -> None:
    """Os avisos do :meth:`TRF6Scraper.cpopg` lidos da tabela: os processos que falharam e os sem polos."""
    _avisar_falhas(falhas_de_processos(df, "id_cnj"), metodo)
    _avisar_sem_polos(df, metodo)


def _avisar_falhas(falhas: list[str], metodo: str) -> None:
    """O aviso das falhas do ``cpopg``, que diz também como sai a linha em que só a lista de eventos falhou."""
    avisar_falhas(
        falhas,
        f"TRF6Scraper.{metodo}",
        "consulta(s) de processo",
        "As linhas correspondentes saem com o conteúdo None ou, se só faltou a lista completa de eventos, com os 10 "
        "últimos em movimentacoes.",
    )


def _avisar_sem_polos(df: pd.DataFrame, metodo: str) -> None:
    """Um ``UserWarning`` com os processos lidos sem polo ativo nem passivo (o não lido tem ``None``)."""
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
