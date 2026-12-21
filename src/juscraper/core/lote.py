"""Laço comum dos downloads em lote.

Usado por ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` do eSAJ e por
``baixar_inteiros_teores`` do TSE e do STM. O rótulo de cada linha no log e no aviso sai de
:func:`rotulo_da_linha`, e a célula da tabela de entrada (vazia? que texto?) se lê
por :func:`~juscraper.core.celula.texto_da_celula`, também nos códigos do eSAJ e do TSE.

Uma linha de entrada vira uma linha de saída, com o caminho do arquivo ou o
motivo da falha. O bloqueio anti-bot vale para a sessão inteira: a primeira
linha que sai :data:`~juscraper.core.failures.MOTIVO_BLOQUEIO_ANTI_BOT`
encerra o lote, e as seguintes saem com o mesmo motivo, sem pedido, por
:func:`~juscraper.core.failures.consultar_em_lote`. Só o raspador que detecta
o bloqueio chega a esse motivo. ``DownloadEmLote.encerrar`` acrescenta outra
condição de parada.

O erro ao gravar o arquivo (:class:`~juscraper.core.download.ErroDeGravacaoError`:
disco cheio, pasta sem permissão) tende a se repetir no arquivo seguinte, que
seria baixado à toa: a linha sai
:data:`~juscraper.core.failures.MOTIVO_ERRO_DE_GRAVACAO` e encerra o lote do
mesmo jeito, com as linhas já baixadas no retorno.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any, NamedTuple, TypeVar

import pandas as pd

from juscraper.core.celula import celula_vazia, texto_da_celula
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVOS_QUE_ENCERRAM,
    avisar_falhas,
    consultar_em_lote,
    motivo_do_item,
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


def rotulo_da_linha(linha: object, *colunas: str) -> str:
    """O primeiro valor preenchido das ``colunas`` da linha (de ``itertuples``), em texto.

    É o :attr:`DownloadEmLote.rotulo` dos lotes, no log e no aviso agregado.

    Cada célula é lida por :func:`~juscraper.core.celula.texto_da_celula`: pula a coluna ausente, a
    célula vazia (que ``str`` escreveria ``"None"`` ou ``"nan"``) e o
    ``bool``; o ``float`` inteiro sai sem o ``.0``. Sem nenhuma preenchida,
    sai ``"(sem <colunas>)"``.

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


def baixar_em_lote(  # noqa: PLR0913 - a tabela, o download, a política do lote e a pasta da retomada (schema e sigla)
    tabela: pd.DataFrame,
    baixar: Callable[[Any], str],
    lote: DownloadEmLote,
    metodo: str,
    *,
    inp: RetomadaMixin | None = None,
    tribunal: str = "",
) -> pd.DataFrame:
    """``tabela`` com ``lote.coluna_caminho`` e :data:`~juscraper.core.failures.COLUNA_MOTIVO_FALHA`.

    A exceção de ``baixar`` vira a linha com o motivo de
    :func:`~juscraper.core.failures.motivo_do_item`, e o destino dela é o de
    :func:`~juscraper.core.failures.destino_da_falha`.

    Com ``inp.retomada``, cada linha vai para a pasta (unidade ``item``, na
    posição dela na tabela) com as duas colunas, e repetir a chamada com a
    mesma tabela e a mesma pasta baixa só as linhas que faltam ou que
    falharam por motivo passageiro. A busca da pasta é ``inp`` sem a tabela,
    mais as ``lote.colunas`` de cada linha (:func:`impressao_das_linhas`); a
    tabela devolvida é a ``tabela`` desta chamada, com um índice novo e as
    duas colunas lidas da pasta.

    Args:
        tabela: Linhas de entrada.
        baixar: Baixa o arquivo de uma linha de ``itertuples`` e devolve o caminho.
        lote: Ver :class:`DownloadEmLote`.
        metodo: Nome qualificado do método público, para o aviso.
        inp: Os argumentos validados do método, com a ``retomada``; ``None``
            (ou ``inp.retomada`` ``None``) baixa sem pasta.
        tribunal: Sigla, para a pasta e as mensagens da retomada.

    Raises:
        ValueError: ``tabela`` com colunas, mas sem alguma das ``lote.colunas``.
        ColetaParcialError: Com ``retomada``, a falha que derruba o lote ou o
            lote encerrado (bloqueio, erro de gravação) com linhas sem pedido.

    Returns:
        As linhas de ``tabela`` com as duas colunas; as falhas saem também num único ``UserWarning`` ao fim.
            A tabela de forma ``(0, 0)``, como a do cjsg/cjpg sem resultado, sai só com as duas colunas,
            sem pedido nem aviso.
    """
    faltando = set(lote.colunas) - set(tabela.columns)
    if faltando and tabela.shape != (0, 0):
        raise ValueError(f"{lote.origem} sem as colunas {sorted(faltando)}.")
    baixar_linha = partial(_baixar_linha, baixar, lote, metodo)
    if inp is not None and inp.retomada is not None:
        return _baixar_com_pasta(tabela, baixar_linha, lote, metodo, inp, tribunal)
    linhas = list(tabela.itertuples(index=False))
    downloads = consultar_em_lote(
        linhas, baixar_linha, _sem_pedido, sleep_time=0, encerrar=_pelos_motivos(lote.encerrar)
    )
    falhas = [f"{lote.rotulo(linha)}: {d.motivo}" for linha, d in zip(linhas, downloads, strict=True) if d.motivo]
    avisar_falhas(falhas, metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    colunas = {lote.coluna_caminho: [d.caminho for d in downloads], COLUNA_MOTIVO_FALHA: [d.motivo for d in downloads]}
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return tabela.assign(**colunas)  # type: ignore[arg-type]


def _sem_pedido(_linha: object, motivo: str | None) -> _Download:
    return _Download(None, motivo)


def _baixar_linha(baixar: Callable[[Any], str], lote: DownloadEmLote, metodo: str, linha: object) -> _Download:
    """O download de uma linha, com a falha no motivo; a que a matriz de falhas manda propagar sobe."""
    try:
        return _Download(baixar(linha), None)
    except Exception as erro:  # noqa: BLE001 - motivo_do_item levanta a falha que propaga
        motivo = motivo_do_item(erro)
        # A falha que encerra o lote sai em WARNING: é ela que deixa os itens seguintes sem pedido.
        nivel = logging.WARNING if motivo in MOTIVOS_QUE_ENCERRAM else logging.INFO
        lote.logger.log(nivel, "%s: %s: %s", metodo, lote.rotulo(linha), erro)
    return _Download(None, motivo)


def impressao_das_linhas(tabela: pd.DataFrame, colunas: Iterable[str]) -> str:
    """O sha256 das ``colunas`` de cada linha de ``tabela``, em texto: a lista de itens na busca da pasta.

    Outra tabela (outra linha, outra ordem, outro código) é outra busca, e a
    pasta a recusa; as demais colunas da tabela não entram. Cada célula entra
    por :func:`~juscraper.core.celula.texto_da_celula`: a mesma tabela lida de
    CSV ou parquet (o código ``3834193`` como ``3834193.0``, o ``None`` como
    ``NaN``) é a mesma busca.
    """
    presentes = [coluna for coluna in colunas if coluna in tabela.columns]
    return impressao_dos_itens(
        [texto_da_celula(celula) for celula in linha] for linha in tabela[presentes].itertuples(index=False, name=None)
    )


def _baixar_com_pasta(  # noqa: PLR0913 - o lote de baixar_em_lote, com o schema e a sigla da pasta
    tabela: pd.DataFrame,
    baixar_linha: Callable[[Any], _Download],
    lote: DownloadEmLote,
    metodo: str,
    inp: RetomadaMixin,
    tribunal: str,
) -> pd.DataFrame:
    """:func:`baixar_em_lote` com a pasta de ``inp.retomada``: as linhas vão para a pasta.

    A saída é ``tabela``, com índice novo, e o caminho e o motivo lidos da pasta.
    """
    linhas = list(tabela.itertuples(index=False))

    def linha_da_tabela(posicao: int, download: _Download) -> pd.DataFrame:
        colunas = {lote.coluna_caminho: [download.caminho], COLUNA_MOTIVO_FALHA: [download.motivo]}
        return tabela.iloc[[posicao]].assign(**colunas)  # type: ignore[arg-type]

    endpoint = metodo.rsplit(".", 1)[-1]
    pasta = baixar_com_retomada(
        inp,
        tribunal=tribunal,
        metodo=endpoint,
        unidade="item",
        identidade={"linhas": impressao_das_linhas(tabela, lote.colunas)},
        baixar=lambda retomada: consultar_em_lote(
            range(len(linhas)), lambda posicao: baixar_linha(linhas[posicao]), _sem_pedido, sleep_time=0,
            encerrar=_pelos_motivos(lote.encerrar), retomada=retomada, tabela_do_item=linha_da_tabela,
        ),
    )
    colunas = [lote.coluna_caminho, COLUNA_MOTIVO_FALHA]
    lida = tabela_da_retomada(str(pasta), lambda _: pd.DataFrame(columns=colunas), tribunal=tribunal, metodo=endpoint)
    # Não as linhas gravadas: a tabela de CSV de outra sessão é a mesma busca, com outros tipos.
    resultado = tabela.reset_index(drop=True)
    for coluna in colunas:
        resultado[coluna] = lida[coluna].to_numpy()
    falhas = [
        f"{lote.rotulo(linha)}: {motivo}"
        for linha, motivo in zip(resultado.itertuples(index=False), resultado[COLUNA_MOTIVO_FALHA], strict=True)
        if not celula_vazia(motivo)
    ]
    avisar_falhas(falhas, metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    return resultado


class LinhasDoItem(NamedTuple):
    """As linhas de um item (processo, grupo de documentos) e o motivo da falha dele.

    As do item sem consulta (o recusado e o que o encerramento do lote deixou
    para trás) saem de ``sem_consulta`` em :func:`coletar_linhas_por_item`.
    """

    linhas: list[dict[str, Any]]
    motivo: str | None

    @classmethod
    def das_linhas(cls, linhas: list[dict[str, Any]]) -> LinhasDoItem:
        """O item com o motivo em cada linha (os documentos de um processo); o do bloqueio vai também para o item.

        O item com motivo de :data:`~juscraper.core.failures.MOTIVOS_QUE_ENCERRAM`
        encerra o lote, e os seguintes saem pelo ``sem_consulta``.
        """
        return cls(linhas, motivo_que_encerra(linha.get(COLUNA_MOTIVO_FALHA) for linha in linhas))


def coletar_linhas_por_item(  # noqa: PLR0913 - o lote, a tabela, a pausa e a pasta da retomada
    itens: list[_Item],
    consultar: Callable[[_Item], LinhasDoItem],
    tabela: Callable[[list[dict[str, Any]]], pd.DataFrame],
    *,
    sleep_time: float,
    sem_consulta: Callable[[_Item, str | None], list[dict[str, Any]]],
    inp: RetomadaMixin | None = None,
    tribunal: str = "",
    metodo: str = "",
    identidade: dict[str, Any] | None = None,
    ordenar: Callable[[pd.DataFrame], pd.DataFrame] | None = None,
    valido: Callable[[_Item], bool] | None = None,
    anotar: Callable[[list[dict[str, Any]]], object] | None = None,
) -> pd.DataFrame:
    """A tabela das linhas de cada item, pelo laço de itens comum; com ``inp.retomada``, a da pasta.

    Para o lote cujo item vira várias linhas (os documentos de um processo,
    as tramitações de um CNJ). ``tabela`` monta o DataFrame de uma lista de
    linhas, a do lote inteiro ou a de um item, e é a mesma nos dois casos:
    com ``inp.retomada``, cada item vai para a pasta como ``tabela(linhas
    dele)`` (unidade ``item``), e o retorno é a pasta lida
    (:func:`~juscraper.utils.pagination.retomada.tabela_da_retomada`).
    ``identidade`` acrescenta à busca o que não está no schema (as chaves
    das linhas de uma tabela de entrada). ``ordenar`` põe as colunas da
    pasta lida na ordem que ``tabela`` daria ao lote inteiro: a tabela de
    cada item tem só as colunas das linhas dele, e a junção as põe na ordem
    em que aparecem. ``valido`` é o de
    :func:`~juscraper.core.failures.consultar_em_lote`: o item que ele recusa
    não é consultado nem espera ``sleep_time``, e as linhas dele saem de
    ``sem_consulta(item, "entrada_invalida")``. ``anotar`` recebe as linhas
    de cada item sem consulta (o recusado e o que o encerramento deixou), na
    ordem da entrada e no lugar do item: é como quem monta a lista de falhas
    durante o laço (a da nota do 401, a do aviso sem a pasta) a completa.

    Raises:
        ColetaParcialError: Com ``retomada``, a exceção que derruba o lote,
            ou o lote encerrado com itens sem consulta, com o que está na pasta.
    """
    def falha(item: _Item, motivo: str | None) -> LinhasDoItem:
        linhas = sem_consulta(item, motivo)
        if anotar is not None:
            anotar(linhas)
        return LinhasDoItem(linhas, motivo)

    if inp is None or inp.retomada is None:
        consultas = consultar_em_lote(itens, consultar, falha, sleep_time=sleep_time, valido=valido)
        return tabela([linha for consulta in consultas for linha in consulta.linhas])
    pasta = baixar_com_retomada(
        inp,
        tribunal=tribunal,
        metodo=metodo,
        unidade="item",
        identidade=identidade,
        baixar=lambda retomada: consultar_em_lote(
            itens, consultar, falha, sleep_time=sleep_time, retomada=retomada, valido=valido,
            tabela_do_item=lambda _item, consulta: tabela(consulta.linhas),
        ),
    )
    lida = tabela_da_retomada(str(pasta), lambda _: tabela([]), tribunal=tribunal, metodo=metodo)
    return lida if ordenar is None else ordenar(lida)
