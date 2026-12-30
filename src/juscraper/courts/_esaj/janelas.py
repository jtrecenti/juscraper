"""A busca do ``cjsg`` e do ``cjpg`` do eSAJ: validação única e divisão em janelas de data (``auto_chunk``).

:func:`dividir_em_janelas` valida a busca uma única vez pelo pipeline comum e
devolve sempre a entrada validada e as janelas (:func:`validar_intervalo_do_esaj`),
inclusive quando há uma janela só ou ``auto_chunk=False``.
:func:`baixar_janelas` é o único laço de janelas do download: cada janela é
uma cópia da entrada validada (``model_copy``), baixada pelo gancho
``baixar`` da :class:`BuscaDoEsaj` e lida pelo ``parse``. Sem ``retomada``,
a janela que falha não para as demais (:func:`~juscraper.utils.janelas.juntar_janelas`);
com ela, cada janela grava na sua parte da pasta, e a coleta para na janela
que falha, com o que está na pasta. O ``count_only`` soma as contagens das
mesmas janelas (:func:`somar_contagens_por_janela`), sem baixar.
"""
from __future__ import annotations

import dataclasses
import functools
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from juscraper.common.sob_demanda import pd

if TYPE_CHECKING:
    from pydantic import BaseModel

from ...common.contagem_previa import TotalDeResultados, avisar_dos_ignorados
from ...common.datas import (
    FORMATO_DATA_BR,
    OpcoesDoIntervalo,
    iter_date_windows,
    ler_data_usuario,
    validate_intervalo_datas,
)
from ...core.exceptions import ColetaParcialError
from ...core.tabelas import sem_repetidos
from ...utils.janelas import juntar_janelas
from ...utils.pagination.chaves import chave_da_janela
from ...utils.pagination.laco import coleta_completa
from ...utils.pagination.retomada import Retomada, baixar_com_retomada, recusar_diretorio_com_retomada
from ...utils.params import apply_input_pipeline_search
from .download import citar_pasta
from .retomada import baixar_no_esaj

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

    Os ganchos são os privados da família (``_cjsg_baixar``,
    ``_cjsg_parse``...), e nunca os métodos públicos, que o raspador pode
    sobrescrever (o ``fonte`` do TJSP).

    Attributes:
        endpoint: ``"cjsg"`` ou ``"cjpg"``, o método gravado na pasta de ``retomada``.
        input_cls: Schema do endpoint (``INPUT_CJSG`` / ``INPUT_CJPG``).
        dedup_key: Coluna ou colunas das linhas repetidas entre janelas (``cd_acordao`` com ``cd_foro``,
            ``cd_documento``).
        baixar: O download com a entrada já validada e a ``retomada`` (ou ``None``), e ``diretorio`` opcional.
        parse: O ``*_parse`` privado, que lê a pasta.
        contar: O probe ``count_only`` de uma janela, com a entrada já validada.
        nullable_pesquisa: Se ``pesquisa=None`` vira ``""`` (``cjpg``).
        coluna_data: Coluna conferida contra o intervalo pedido, ou ``None``.
    """

    endpoint: Literal["cjsg", "cjpg"]
    input_cls: type[BaseModel]
    dedup_key: str | tuple[str, ...]
    baixar: Callable[..., str]
    parse: Callable[[str], pd.DataFrame]
    contar: Callable[[Any], int]
    nullable_pesquisa: bool = False
    coluna_data: str | None = None

    def intervalo_pedido(self, kwargs: Mapping[str, Any]) -> tuple[date | None, date | None] | None:
        """O intervalo de ``coluna_data`` como a chamada o pediu, antes de o pipeline completar o limite aberto."""
        if self.coluna_data is None:
            return None
        return (
            ler_data_usuario(kwargs.get(f"{self.coluna_data}_inicio")),
            ler_data_usuario(kwargs.get(f"{self.coluna_data}_fim")),
        )


def baixar_entrada(busca: BuscaDoEsaj, inp: BaseModel, *, tribunal: str, diretorio: str | Path | None = None) -> str:
    """Baixa a busca numa janela só, com a entrada validada: a pasta das páginas, ou a da ``retomada``.

    ``diretorio`` com ``retomada`` levanta ``ValueError`` antes de qualquer pedido
    (:func:`~juscraper.utils.pagination.retomada.recusar_diretorio_com_retomada`).
    """
    recusar_diretorio_com_retomada(diretorio, getattr(inp, "retomada", None))
    return baixar_no_esaj(
        inp, tribunal=tribunal, metodo=busca.endpoint, baixar=functools.partial(busca.baixar, inp, diretorio=diretorio),
    )


def _campos_do_periodo(inp: BaseModel) -> tuple[str, str]:
    """O início e o fim que dividem a busca: o par ``FILTRO_DE_DATA`` do schema."""
    rotulo = getattr(type(inp), "FILTRO_DE_DATA", "data_julgamento")
    return f"{rotulo}_inicio", f"{rotulo}_fim"


def _janela_da_busca(inp: BaseModel, inicio: str | None, fim: str | None, **outros: object) -> BaseModel:
    """A cópia de ``inp`` com as datas de uma janela."""
    campo_inicio, campo_fim = _campos_do_periodo(inp)
    return inp.model_copy(update={campo_inicio: inicio, campo_fim: fim, **outros})


def validar_intervalo_do_esaj(inp: BaseModel, *, dividir: bool) -> list[Janela]:
    """Confere o limite de 1 ano do eSAJ na entrada validada e devolve as janelas.

    ``data_publicacao`` não se divide e passa sempre pelo limite de 1 ano.
    O período da busca (``FILTRO_DE_DATA`` do schema) divide em janelas com ``dividir`` (o ``auto_chunk`` da
    chamada); sem ele, passa pelo mesmo limite, como no ``*_download``. Com mais
    de uma janela (fora de ``count_only``), ``paginas`` explícito é recusado:
    por janela ou no total, seria ambíguo.
    """
    date_format = getattr(type(inp), "BACKEND_DATE_FORMAT", FORMATO_DATA_BR)
    limite = OpcoesDoIntervalo(max_anos=ESAJ_JANELA_ANOS, formato=date_format, origem="O eSAJ")
    campo_inicio, campo_fim = _campos_do_periodo(inp)
    di, df_ = getattr(inp, campo_inicio, None), getattr(inp, campo_fim, None)
    dp_i = getattr(inp, "data_publicacao_inicio", None)
    dp_f = getattr(inp, "data_publicacao_fim", None)
    validate_intervalo_datas(dp_i, dp_f, dataclasses.replace(limite, rotulo="data_publicacao"))
    if not dividir:
        validate_intervalo_datas(di, df_, dataclasses.replace(limite, rotulo=campo_inicio.removesuffix("_inicio")))
        return [(di, df_)]
    janelas = list(iter_date_windows(di, df_, max_anos=ESAJ_JANELA_ANOS, formato=date_format))
    if len(janelas) > 1 and not getattr(inp, "count_only", False) and getattr(inp, "paginas", None) is not None:
        raise ValueError(
            "auto_chunk=True não pode ser combinado com 'paginas' quando o "
            f"intervalo excede o limite do tribunal ({ESAJ_JANELA_ANOS} ano(s)). "
            "Reduza a janela."
        )
    return janelas


def dividir_em_janelas(
    busca: BuscaDoEsaj, *, classe: str, pesquisa: str, paginas: object, kwargs: dict
) -> tuple[BaseModel, list[Janela]]:
    """Valida a busca do eSAJ uma única vez e devolve a entrada validada e as janelas.

    Sempre devolve ``(inp, janelas)`` — também com uma janela só ou com
    ``auto_chunk=False`` — para que o download da janela única use ``inp`` sem
    passar pelo pipeline outra vez. Com ``count_only=True``, avisa se
    ``paginas`` ou ``retomada`` vieram e os ignora antes da validação do schema; o
    ``TypeError`` do kwarg desconhecido cita ``<classe>.<endpoint>(count_only=True)``.
    ``auto_chunk`` sai de ``kwargs`` antes do schema, como antes: a entrada
    fica com o default, e a identidade da pasta de ``retomada`` não muda com ele.
    """
    auto_chunk = kwargs.pop("auto_chunk", True)
    metodo = f"{classe}.{busca.endpoint}()"
    if kwargs.get("count_only", False):
        avisar_dos_ignorados(paginas=paginas, retomada=kwargs.pop("retomada", None))
        paginas = None
        metodo = f"{classe}.{busca.endpoint}(count_only=True)"
    inp = apply_input_pipeline_search(
        busca.input_cls,
        metodo,
        pesquisa=pesquisa,
        paginas=paginas,
        kwargs=kwargs,
        conferir_pesquisa=True,
        nullable_pesquisa=busca.nullable_pesquisa,
        origem_mensagem="O eSAJ",
    )
    return inp, validar_intervalo_do_esaj(inp, dividir=bool(auto_chunk))


def somar_contagens_por_janela(busca: BuscaDoEsaj, inp: BaseModel, janelas: list[Janela]) -> TotalDeResultados:
    """Soma ``busca.contar`` nas ``janelas`` e diz, no erro, qual janela falhou.

    A soma de várias janelas é um máximo: o documento publicado de novo conta em cada uma, e a coleta o traz uma vez.

    ``count_only`` para na primeira falha (contagem parcial nao tem uso), mas
    sem a nota o usuario receberia um 404 cru sem saber que datas repetir.
    """
    if len(janelas) == 1:
        return TotalDeResultados(busca.contar(inp))
    total = 0
    for win_i, win_f in janelas:
        janela = _janela_da_busca(inp, win_i, win_f)
        try:
            total += busca.contar(janela)
        except Exception as exc:
            exc.add_note(f"count_only: falhou a janela de {win_i} a {win_f}.")
            raise
    return TotalDeResultados(
        total,
        "maximo",
        f"A busca foi contada em {len(janelas)} janelas de até um ano, e o documento que se repete entre elas conta em "
        "cada uma, mas sai uma vez só na tabela.",
    )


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
    passaram (:func:`~juscraper.utils.janelas.juntar_janelas`). Com
    ``retomada``, cada janela grava na sua parte da pasta, que guarda a busca
    inteira (o intervalo pedido, com o fim aberto da primeira sessão); a
    janela completa não é pedida de novo, e a falha numa janela para a coleta
    com o que está na pasta. Nos dois, a linha repetida pela ``dedup_key``
    sai, no resultado e no parcial do erro.
    """

    def baixar_janela(inicio: str | None, fim: str | None, retomada: Retomada | None) -> str:
        return busca.baixar(_janela_da_busca(inp, inicio, fim, paginas=None), retomada)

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
            if not coleta_completa(parte, None, None):
                baixar_janela(inicio, fim, parte)
        return str(retomada.pasta)

    sem_repetidas = functools.partial(sem_repetidos, chave=busca.dedup_key)
    try:
        tabela = busca.parse(baixar_com_retomada(inp, tribunal=tribunal, metodo=busca.endpoint, baixar=todas))
    except ColetaParcialError as erro:
        erro.ajustar_resultado(sem_repetidas)
        raise
    return sem_repetidas(tabela)


__all__ = [
    "ESAJ_JANELA_ANOS",
    "BuscaDoEsaj",
    "Janela",
    "baixar_entrada",
    "baixar_janelas",
    "dividir_em_janelas",
    "ler_e_apagar_pasta",
    "somar_contagens_por_janela",
    "validar_intervalo_do_esaj",
]
