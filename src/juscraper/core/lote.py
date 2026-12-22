"""Laço comum dos downloads em lote e das coletas com várias linhas por item.

Uma linha de entrada vira uma linha de saída, com o caminho do arquivo ou o
motivo da falha. O bloqueio anti-bot e o erro de gravação encerram o lote, e as
linhas seguintes saem com o mesmo motivo, sem pedido
(:func:`~juscraper.core.failures.consultar_em_lote`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import KW_ONLY, dataclass, replace
from functools import partial
from typing import Any, Generic, NamedTuple, TypeVar

import pandas as pd

from juscraper.core.celula import celula_vazia, texto_da_celula
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVOS_QUE_ENCERRAM,
    LoteDeItens,
    avisar_falhas,
    capturar_falha_do_item,
    consultar_em_lote,
    motivo_que_encerra,
)
from juscraper.schemas.mixins import RetomadaMixin
from juscraper.utils.pagination import baixar_com_retomada, impressao_dos_itens, tabela_da_retomada

_Item = TypeVar("_Item")


@dataclass(frozen=True)
class DownloadEmLote:
    """O que muda entre os downloads em lote.

    Attributes:
        origem: De onde vem a tabela (``"cjsg"``, ``"cjpg"``), para a
            mensagem da coluna que falta.
        colunas: Colunas que o download de uma linha lê.
        coluna_caminho: Coluna com o caminho do arquivo (``None`` na falha).
        descricao: O que falhou, no plural, para o aviso agregado.
        logger: Logger do módulo do download, que registra a falha de cada linha.
        rotulo: Identifica a linha (de ``itertuples``) no log e no aviso agregado.
        encerrar: Recebe os motivos das linhas já processadas (``None`` no
            sucesso) e diz se o lote acaba; as linhas seguintes saem com o
            motivo da última, sem pedido.
        sinal_nao_encontrado: Ver o parâmetro de mesmo nome de
            :func:`~juscraper.core.failures.avisar_falhas`; o lote cujo
            ``baixar`` não chega a ``nao_encontrado`` o deixa ``None``.
    """

    origem: str
    colunas: tuple[str, ...]
    coluna_caminho: str
    descricao: str
    logger: logging.Logger
    rotulo: Callable[[Any], str]
    encerrar: Callable[[list[str | None]], bool] | None = None
    sinal_nao_encontrado: str | None = None


class Chamada(NamedTuple):
    """O método público que roda o lote, para o aviso e a pasta da retomada, e o tribunal dele.

    Attributes:
        tribunal: Sigla, para a pasta e as mensagens da retomada.
        metodo: Nome qualificado do método público (``"Raspador.baixar"``),
            ou só o endpoint (``"baixar"``).
    """

    tribunal: str
    metodo: str

    @property
    def endpoint(self) -> str:
        """O nome do método sem a classe: ``"Raspador.baixar"`` vira ``"baixar"``."""
        return self.metodo.rsplit(".", 1)[-1]


SEM_CHAMADA = Chamada("", "")
"""A :class:`Chamada` da coleta sem pasta de retomada, que não precisa dizer tribunal nem método."""


def rotulo_da_linha(linha: object, *colunas: str) -> str:
    """O primeiro valor preenchido das ``colunas`` da linha (de ``itertuples``), em texto.

    Cada célula é lida por :func:`~juscraper.core.celula.texto_da_celula`.
    Sem nenhuma preenchida, sai ``"(sem <colunas>)"``.

    Examples: Exemplo
        >>> from collections import namedtuple
        >>> Linha = namedtuple("Linha", ["processo", "cd_acordao"])
        >>> rotulo_da_linha(Linha(float("nan"), 123.0), "processo", "cd_acordao")
        '123'
        >>> rotulo_da_linha(Linha(None, None), "processo", "cd_acordao")
        '(sem processo nem cd_acordao)'
    """
    for coluna in colunas:
        if texto := texto_da_celula(getattr(linha, coluna, None)):
            return texto
    return f"(sem {' nem '.join(colunas)})"


class _Download(NamedTuple):
    caminho: str | None
    motivo: str | None


def _pelos_motivos(
    regra: Callable[[list[str | None]], bool] | None,
) -> Callable[[list[_Download]], bool] | None:
    """``regra``, que lê motivos, na forma que :func:`consultar_em_lote` chama; ``None`` sem ela."""
    if regra is None:
        return None
    motivos: list[str | None] = []  # os de ``feitos``, um a um: refazer a lista a cada linha custaria O(N²)

    def encerrar(feitos: list[_Download]) -> bool:
        motivos.extend(d.motivo for d in feitos[len(motivos):])
        return regra(motivos)

    return encerrar


def baixar_em_lote(
    tabela: pd.DataFrame,
    baixar: Callable[[Any], str],
    lote: DownloadEmLote,
    chamada: Chamada,
    *,
    inp: RetomadaMixin | None = None,
) -> pd.DataFrame:
    """``tabela`` com ``lote.coluna_caminho`` e :data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`.

    A exceção de ``baixar`` vira a linha com o motivo de
    :func:`~juscraper.core.failures.motivo_do_item`.

    Com ``inp.retomada``, cada linha vai para a pasta, e repetir a chamada com
    a mesma tabela e a mesma pasta baixa só as linhas que faltam ou que
    falharam por motivo passageiro; a busca inclui :func:`impressao_das_linhas`.

    Args:
        tabela: Linhas de entrada.
        baixar: Baixa o arquivo de uma linha de ``itertuples`` e devolve o caminho.
        lote: Ver :class:`DownloadEmLote`.
        chamada: Ver :class:`Chamada`.
        inp: Os argumentos validados do método, com a ``retomada``; ``None``
            (ou ``inp.retomada`` ``None``) baixa sem pasta.

    Raises:
        ValueError: ``tabela`` com colunas, mas sem alguma das ``lote.colunas``.
        ColetaParcialError: Com ``retomada``, a falha que derruba o lote ou o
            lote encerrado (bloqueio, erro de gravação) com linhas sem pedido.

    Returns:
        As linhas de ``tabela`` com as duas colunas; as falhas saem também num único ``UserWarning`` ao fim.
            A tabela ``(0, 0)`` sai só com as duas colunas.
    """
    faltando = set(lote.colunas) - set(tabela.columns)
    if faltando and tabela.shape != (0, 0):
        raise ValueError(f"{lote.origem} sem as colunas {sorted(faltando)}.")
    baixar_linha = partial(_baixar_linha, baixar, lote, chamada.metodo)
    if inp is not None and inp.retomada is not None:
        return _baixar_com_pasta(tabela, baixar_linha, lote, chamada, inp)
    linhas = list(tabela.itertuples(index=False))
    downloads = consultar_em_lote(
        linhas, LoteDeItens(baixar_linha, _sem_pedido, sleep_time=0, encerrar=_pelos_motivos(lote.encerrar))
    )
    falhas = [f"{lote.rotulo(linha)}: {d.motivo}" for linha, d in zip(linhas, downloads, strict=True) if d.motivo]
    avisar_falhas(falhas, chamada.metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    colunas = {lote.coluna_caminho: [d.caminho for d in downloads], COLUNA_MOTIVO_FALHA: [d.motivo for d in downloads]}
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return tabela.assign(**colunas)  # type: ignore[arg-type]


def _sem_pedido(_linha: object, motivo: str | None) -> _Download:
    return _Download(None, motivo)


def _baixar_linha(baixar: Callable[[Any], str], lote: DownloadEmLote, metodo: str, linha: object) -> _Download:
    """O download de uma linha, com a falha no motivo; a que a matriz de falhas manda propagar sobe."""
    with capturar_falha_do_item() as falha:
        return _Download(baixar(linha), None)
    # A falha que encerra o lote sai em WARNING: é ela que deixa os itens seguintes sem pedido.
    nivel = logging.WARNING if falha.motivo in MOTIVOS_QUE_ENCERRAM else logging.INFO
    lote.logger.log(nivel, "%s: %s: %s", metodo, lote.rotulo(linha), falha.exc)
    return _Download(None, falha.motivo)


def impressao_das_linhas(tabela: pd.DataFrame, colunas: Iterable[str]) -> str:
    """O sha256 das ``colunas`` de cada linha de ``tabela``, em texto: a lista de itens na busca da pasta.

    Cada célula entra por :func:`~juscraper.core.celula.texto_da_celula`: a
    mesma tabela lida de CSV ou parquet é a mesma busca.
    """
    presentes = [coluna for coluna in colunas if coluna in tabela.columns]
    return impressao_dos_itens(
        [texto_da_celula(celula) for celula in linha] for linha in tabela[presentes].itertuples(index=False, name=None)
    )


def _baixar_com_pasta(
    tabela: pd.DataFrame,
    baixar_linha: Callable[[Any], _Download],
    lote: DownloadEmLote,
    chamada: Chamada,
    inp: RetomadaMixin,
) -> pd.DataFrame:
    """:func:`baixar_em_lote` com a pasta: ``tabela``, com índice novo, e o caminho e o motivo lidos da pasta."""
    linhas = list(tabela.itertuples(index=False))

    def linha_da_tabela(posicao: int, download: _Download) -> pd.DataFrame:
        colunas = {lote.coluna_caminho: [download.caminho], COLUNA_MOTIVO_FALHA: [download.motivo]}
        return tabela.iloc[[posicao]].assign(**colunas)  # type: ignore[arg-type]

    do_lote = LoteDeItens(
        lambda posicao: baixar_linha(linhas[posicao]),
        _sem_pedido,
        sleep_time=0,
        encerrar=_pelos_motivos(lote.encerrar),
        tabela_do_item=linha_da_tabela,
    )
    pasta = baixar_com_retomada(
        inp,
        tribunal=chamada.tribunal,
        metodo=chamada.endpoint,
        unidade="item",
        identidade={"linhas": impressao_das_linhas(tabela, lote.colunas)},
        baixar=lambda retomada: consultar_em_lote(range(len(linhas)), do_lote, retomada=retomada),
    )
    colunas = [lote.coluna_caminho, COLUNA_MOTIVO_FALHA]
    lida = tabela_da_retomada(
        str(pasta), lambda _: pd.DataFrame(columns=colunas), tribunal=chamada.tribunal, metodo=chamada.endpoint
    )
    # Não as linhas gravadas: a tabela de CSV de outra sessão é a mesma busca, com outros tipos.
    resultado = tabela.reset_index(drop=True)
    for coluna in colunas:
        resultado[coluna] = lida[coluna].to_numpy()
    falhas = [
        f"{lote.rotulo(linha)}: {motivo}"
        for linha, motivo in zip(resultado.itertuples(index=False), resultado[COLUNA_MOTIVO_FALHA], strict=True)
        if not celula_vazia(motivo)
    ]
    avisar_falhas(falhas, chamada.metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    return resultado


class LinhasDoItem(NamedTuple):
    """As linhas de um item (processo, grupo de documentos) e o motivo da falha dele."""

    linhas: list[dict[str, Any]]
    motivo: str | None

    @classmethod
    def das_linhas(cls, linhas: list[dict[str, Any]]) -> LinhasDoItem:
        """O item com o motivo em cada linha (os documentos de um processo); o do bloqueio vai também para o item."""
        return cls(linhas, motivo_que_encerra(linha.get(COLUNA_MOTIVO_FALHA) for linha in linhas))


@dataclass(frozen=True)
class ColetaPorItem(Generic[_Item]):
    """O que muda entre as coletas de :func:`coletar_linhas_por_item`: a consulta de um item e a tabela das linhas.

    Attributes:
        consultar: Consulta de um item e as linhas dele.
        tabela: Monta o DataFrame de uma lista de linhas, a do lote inteiro
            ou a de um item; é a mesma nos dois casos.
        sem_consulta: As linhas do item sem consulta, com o motivo: o
            recusado por ``valido`` e o que o encerramento deixou para trás.
        sleep_time: Intervalo mínimo entre consultas, em segundos.
        chamada: O método público e o tribunal, para a pasta da retomada.
        identidade: O que a busca da pasta acrescenta ao schema.
        ordenar: Põe as colunas da pasta lida na ordem que ``tabela`` daria ao lote inteiro.
        valido: O de :class:`~juscraper.core.failures.LoteDeItens`.
        anotar: Recebe as linhas de cada item sem consulta, na ordem da
            entrada, para completar a lista de falhas montada durante o laço.
    """

    consultar: Callable[[_Item], LinhasDoItem]
    tabela: Callable[[list[dict[str, Any]]], pd.DataFrame]
    sem_consulta: Callable[[_Item, str | None], list[dict[str, Any]]]
    _: KW_ONLY
    sleep_time: float
    chamada: Chamada = SEM_CHAMADA
    identidade: dict[str, Any] | None = None
    ordenar: Callable[[pd.DataFrame], pd.DataFrame] | None = None
    valido: Callable[[_Item], bool] | None = None
    anotar: Callable[[list[dict[str, Any]]], object] | None = None


def coletar_linhas_por_item(
    itens: list[_Item],
    coleta: ColetaPorItem[_Item],
    *,
    inp: RetomadaMixin | None = None,
) -> pd.DataFrame:
    """A tabela das linhas de cada item, pelo laço de itens comum; com ``inp.retomada``, a da pasta.

    Para o lote cujo item vira várias linhas (os documentos de um processo,
    as tramitações de um CNJ). Com ``inp.retomada``, cada item vai para a pasta
    como ``coleta.tabela(linhas dele)``, e o retorno é a pasta lida.

    Args:
        itens: Os itens a consultar, na ordem da entrada.
        coleta: A consulta de um item e a tabela das linhas; ver :class:`ColetaPorItem`.
        inp: Os argumentos validados do método, com a ``retomada``; ``None``
            (ou ``inp.retomada`` ``None``) coleta sem pasta.

    Raises:
        ColetaParcialError: Com ``retomada``, a exceção que derruba o lote,
            ou o lote encerrado com itens sem consulta, com o que está na pasta.
    """
    tabela = coleta.tabela
    anotar = coleta.anotar

    def falha(item: _Item, motivo: str | None) -> LinhasDoItem:
        linhas = coleta.sem_consulta(item, motivo)
        if anotar is not None:
            anotar(linhas)
        return LinhasDoItem(linhas, motivo)

    lote = LoteDeItens(coleta.consultar, falha, sleep_time=coleta.sleep_time, valido=coleta.valido)
    if inp is None or inp.retomada is None:
        consultas = consultar_em_lote(itens, lote)
        return tabela([linha for consulta in consultas for linha in consulta.linhas])
    do_lote = replace(lote, tabela_do_item=lambda _item, consulta: tabela(consulta.linhas))
    pasta = baixar_com_retomada(
        inp,
        tribunal=coleta.chamada.tribunal,
        metodo=coleta.chamada.endpoint,
        unidade="item",
        identidade=coleta.identidade,
        baixar=lambda retomada: consultar_em_lote(itens, do_lote, retomada=retomada),
    )
    lida = tabela_da_retomada(
        str(pasta), lambda _: tabela([]), tribunal=coleta.chamada.tribunal, metodo=coleta.chamada.endpoint
    )
    return lida if coleta.ordenar is None else coleta.ordenar(lida)
