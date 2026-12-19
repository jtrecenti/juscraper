"""A busca do ``cjsg`` e do ``cjpg`` do eSAJ dividida em janelas de data (``auto_chunk``), com e sem ``retomada``.

:func:`dividir_em_janelas` valida a entrada uma vez e decide as janelas;
:func:`baixar_janelas` é o único laço de janelas do download: cada janela é
uma cópia da entrada validada (``model_copy``), baixada pelo gancho
``baixar`` da :class:`BuscaDoEsaj` e lida pelo ``parse``. Sem ``retomada``,
a janela que falha não para as demais (:func:`~juscraper.utils.params.juntar_janelas`);
com ela, cada janela grava na sua parte da pasta, e a coleta para na janela
que falha, com o que está na pasta. O ``count_only`` soma as contagens das
mesmas janelas (:func:`somar_contagens_por_janela`), sem baixar.
"""
from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

import pandas as pd
from pydantic import BaseModel, ValidationError

from ...core.exceptions import ColetaParcialError
from ...utils.pagination.chaves import chave_da_janela
from ...utils.pagination.laco import coleta_completa
from ...utils.pagination.retomada import Retomada, baixar_com_retomada, fins_abertos_da_pasta
from ...utils.params import (
    converter_intervalo_usuario,
    fill_open_ended_dates,
    iter_date_windows,
    juntar_janelas,
    normalize_datas,
    pop_datas_canonicas,
    raise_on_extra_kwargs,
    recusar_paginas_na_divisao,
    sem_repetidos,
    validate_intervalo_datas,
)
from .download import citar_pasta

# Janela do auto-chunk em anos de calendário. O eSAJ aceita
# ``fim < inicio + 1 ano`` e responde 404 em ``trocaDePagina.do`` fora
# disso (probe TJAC 2026-10: 01/01/2013-01/01/2014 falha; 01/03/2015-
# 29/02/2016 passa). Em dias fixos o limite varia entre 364 e 365 conforme o
# intervalo contenha 29/02, e 366 gerava janelas sempre recusadas. A mesma
# regra trava ``auto_chunk=False`` e ``data_publicacao_*`` (probe TJAC 2026-10:
# publicacao 01/01/2013-01/01/2014 tambem da 404).
ESAJ_JANELA_ANOS = 1

Janela = tuple[str | None, str | None]


@dataclass(frozen=True)
class BuscaDoEsaj:
    """Um endpoint de busca do eSAJ para o template :meth:`~.base.EsajSearchScraper._run_search`.

    Os ganchos são os privados da família (``_cjsg_download``,
    ``_cjsg_baixar``...), e nunca os métodos públicos, que o raspador pode
    sobrescrever (o ``fonte`` do TJSP).

    Attributes:
        endpoint: ``"cjsg"`` ou ``"cjpg"``, o método gravado na pasta de ``retomada``.
        input_cls: Schema do endpoint (``INPUT_CJSG`` / ``INPUT_CJPG``).
        dedup_key: Coluna das linhas repetidas entre janelas (``cd_acordao``, ``cd_documento``).
        download: O ``*_download`` privado, que valida a chamada e devolve a pasta.
        baixar: O download com a entrada já validada e a ``retomada`` (ou ``None``).
        parse: O ``*_parse`` privado, que lê a pasta.
        contar: O ``count_only``.
        coluna_data: Coluna conferida contra o intervalo pedido, ou ``None``.
    """

    endpoint: Literal["cjsg", "cjpg"]
    input_cls: type[BaseModel]
    dedup_key: str
    download: Callable[..., str]
    baixar: Callable[[Any, Retomada | None], str]
    parse: Callable[[str], pd.DataFrame]
    contar: Callable[..., int]
    coluna_data: str | None = None


def _normalize_auto_chunk_dates(
    input_cls: type[BaseModel],
    kwargs: dict,
) -> tuple[dict[str, Any], str, bool]:
    """Normalize and coerce dates without consuming the caller's ``kwargs``."""
    date_format = getattr(input_cls, "BACKEND_DATE_FORMAT", "%d/%m/%Y")
    schema_field_names = set(input_cls.model_fields)
    has_data_publicacao = {
        "data_publicacao_inicio",
        "data_publicacao_fim",
    }.issubset(schema_field_names)

    # ``normalize_datas`` sees a copy created by ``**kwargs``, leaving the caller's dictionary intact.
    sniff = normalize_datas(**kwargs)

    # Antes do preenchimento: o limite ilegível não ganha o outro lado nem o aviso de "assumindo".
    # ``data_publicacao`` só no schema que a declara; nos demais, sai como ``extra_forbidden``.
    converter_intervalo_usuario(sniff, "data_julgamento", date_format)
    if has_data_publicacao:
        converter_intervalo_usuario(sniff, "data_publicacao", date_format)

    return sniff, date_format, has_data_publicacao


def _propagate_auto_chunk_noop_dates(kwargs: dict, sniff: dict[str, Any]) -> None:
    """Canonicalize dates in ``kwargs`` before the downstream noop path."""
    kwargs["data_julgamento_inicio"] = sniff["data_julgamento_inicio"]
    kwargs["data_julgamento_fim"] = sniff["data_julgamento_fim"]
    for key in ("data_publicacao_inicio", "data_publicacao_fim"):
        if sniff.get(key) is not None:
            kwargs[key] = sniff[key]


def somar_contagens_por_janela(probe: Callable[[str | None, str | None], int], di: str, df_: str) -> int:
    """Soma ``probe`` nas janelas do eSAJ e diz, no erro, qual janela falhou.

    ``count_only`` para na primeira falha (contagem parcial nao tem uso), mas
    sem a nota o usuario receberia um 404 cru sem saber que datas repetir.
    """
    total = 0
    for win_i, win_f in iter_date_windows(di, df_, max_anos=ESAJ_JANELA_ANOS):
        try:
            total += probe(win_i, win_f)
        except Exception as exc:
            exc.add_note(f"count_only: falhou a janela de {win_i} a {win_f}.")
            raise
    return total


def _janelas_do_par_completo(
    sniff: dict, rotulos: tuple[str, ...], date_format: str, fins_da_retomada: Mapping[str, str]
) -> tuple[list[Janela], list[str]]:
    """As janelas do auto-chunk, pelo par de datas completo, e os ``*_fim`` que a chamada deixou abertos.

    O par completo decide as janelas, sem aviso e sem mexer em ``sniff``: a
    busca de uma janela só segue com o par aberto, e o pipeline do download o
    completa, avisa uma vez e leva o fim à pasta da retomada. Completar ANTES
    de ``iter_date_windows``: com ``_inicio`` ``None`` e ``_fim`` preenchido,
    ele faria passthrough e o auto-chunk pularia exatamente o caso que precisa
    dividir. A publicação não é dividida: é validada aqui, antes das janelas,
    para o ``ValueError`` sair limpo em vez de repetir em cada janela e virar
    ``ColetaParcialError`` "N de N janelas falharam".
    """
    abertos = [
        f"{rotulo}_fim" for rotulo in rotulos
        if sniff.get(f"{rotulo}_fim") is None and sniff.get(f"{rotulo}_inicio") is not None
    ]
    completo = dict(sniff)
    for rotulo in rotulos:
        fill_open_ended_dates(
            completo, formato=date_format, rotulo=rotulo, fim_da_retomada=fins_da_retomada.get(f"{rotulo}_fim"),
            aviso=False,
        )
    if "data_publicacao" in rotulos:
        validate_intervalo_datas(
            completo["data_publicacao_inicio"], completo["data_publicacao_fim"], max_anos=ESAJ_JANELA_ANOS,
            formato=date_format, rotulo="data_publicacao", origem="O eSAJ",
        )
    janelas = list(
        iter_date_windows(
            completo["data_julgamento_inicio"], completo["data_julgamento_fim"], max_anos=ESAJ_JANELA_ANOS
        )
    )
    return janelas, abertos


def dividir_em_janelas(  # noqa: PLR0913 - recebe a chamada antes do schema, sem inp
    *,
    input_cls: type[BaseModel],
    method_label: str,
    pesquisa: str,
    paginas: object,
    kwargs: dict,
    fins_da_retomada: Mapping[str, str] | None = None,
) -> tuple[BaseModel, list[Janela]] | None:
    """Valida a busca do eSAJ uma única vez e devolve a entrada e as janelas anuais, se ela se divide.

    Remove ``auto_chunk`` de ``kwargs``. Se não houver divisão, devolve ``None``
    e deixa as datas normalizadas para o download. Senão, cada janela recebe
    os mesmos filtros de publicação. Com retomada, o fim aberto é o da
    primeira sessão: o de ``fins_da_retomada`` ou, sem ele, o gravado na pasta
    de ``retomada``.
    """
    auto_chunk = kwargs.pop("auto_chunk", True)
    if not auto_chunk:
        return None

    sniff, date_format, has_data_publicacao = _normalize_auto_chunk_dates(input_cls, kwargs)
    rotulos = ("data_julgamento", "data_publicacao") if has_data_publicacao else ("data_julgamento",)
    # Com retomada, o fim aberto é o que a primeira sessão da pasta preencheu, e não hoje.
    if fins_da_retomada is None:
        fins_da_retomada = fins_abertos_da_pasta(kwargs.get("retomada"))
    windows, abertos = _janelas_do_par_completo(sniff, rotulos, date_format, fins_da_retomada)
    if len(windows) <= 1:
        _propagate_auto_chunk_noop_dates(kwargs, sniff)
        return None

    # A busca dividida completa o par aqui, com o ``UserWarning`` uma vez, e não em cada janela.
    for rotulo in rotulos:
        fill_open_ended_dates(
            sniff, formato=date_format, rotulo=rotulo, fim_da_retomada=fins_da_retomada.get(f"{rotulo}_fim")
        )

    pop_datas_canonicas(kwargs)
    extras = {
        k: v for k, v in sniff.items()
        if v is not None and not k.startswith("data_julgamento")
    }

    try:
        inp = input_cls(
            pesquisa=pesquisa,
            paginas=paginas,
            data_julgamento_inicio=sniff["data_julgamento_inicio"],
            data_julgamento_fim=sniff["data_julgamento_fim"],
            **extras,
            **kwargs,
        )
    except ValidationError as exc:
        raise_on_extra_kwargs(exc, method_label)
        raise

    recusar_paginas_na_divisao(paginas, max_anos=ESAJ_JANELA_ANOS)
    if callable(registrar := getattr(inp, "registrar_fins_abertos", None)):
        registrar({fim: sniff[fim] for fim in abertos})  # o fim aberto vai ao manifesto da pasta da retomada
    return inp, windows


def ler_e_apagar_pasta(parse: Callable[[str], pd.DataFrame], path: str) -> pd.DataFrame:
    """Lê a pasta baixada e a apaga, menos quando a leitura levanta.

    A pasta fica para abrir ou reler a página perdida, também na interrupção
    manual no meio da leitura, que perderia as páginas já baixadas. O erro
    de :func:`~juscraper.courts._esaj.parse.ler_diretorio` já traz o caminho
    absoluto dela; os demais o recebem numa nota.
    """
    try:
        tabela = parse(path)
    except BaseException as erro:
        citar_pasta(erro, path)
        raise
    shutil.rmtree(path, ignore_errors=True)
    return tabela


def baixar_janelas(busca: BuscaDoEsaj, inp: BaseModel, janelas: list[Janela], *, tribunal: str) -> pd.DataFrame:
    """Baixa e lê cada janela, uma cópia de ``inp`` com as datas dela, e tira as linhas repetidas entre janelas.

    Sem ``retomada``, cada janela baixa na sua pasta, que a leitura apaga; a
    janela que falha entra no ``ColetaParcialError`` do fim, com as que
    passaram (:func:`~juscraper.utils.params.juntar_janelas`). Com
    ``retomada``, cada janela grava na sua parte da pasta, que guarda a busca
    inteira (o intervalo pedido, com o fim aberto da primeira sessão); a
    janela completa não é pedida de novo, e a falha numa janela para a coleta
    com o que está na pasta. Nos dois, a linha repetida pela ``dedup_key``
    sai, no resultado e no parcial do erro.
    """

    def baixar_janela(inicio: str | None, fim: str | None, retomada: Retomada | None) -> str:
        janela = inp.model_copy(update={"paginas": None, "data_julgamento_inicio": inicio, "data_julgamento_fim": fim})
        return busca.baixar(janela, retomada)

    if getattr(inp, "retomada", None) is None:
        return juntar_janelas(
            lambda inicio, fim: ler_e_apagar_pasta(busca.parse, baixar_janela(inicio, fim, None)),
            janelas,
            busca.dedup_key,
        )

    def todas(retomada: Retomada | None) -> str:
        if retomada is None:
            raise TypeError("baixar_janelas: a busca não tem 'retomada'.")
        for inicio, fim in janelas:
            parte = retomada.parte(chave_da_janela(inicio, fim))
            if not coleta_completa(parte, None, None, tribunal=tribunal):
                baixar_janela(inicio, fim, parte)
        return str(retomada.pasta)

    def sem_repetidas(tabela: pd.DataFrame) -> pd.DataFrame:
        return sem_repetidos(tabela, busca.dedup_key)

    try:
        tabela = busca.parse(baixar_com_retomada(inp, tribunal=tribunal, metodo=busca.endpoint, baixar=todas))
    except ColetaParcialError as erro:
        erro.ajustar_resultado(sem_repetidas)
        raise
    return sem_repetidas(tabela)


__all__ = [
    "ESAJ_JANELA_ANOS",
    "BuscaDoEsaj",
    "baixar_janelas",
    "dividir_em_janelas",
    "ler_e_apagar_pasta",
    "somar_contagens_por_janela",
]
