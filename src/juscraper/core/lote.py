"""Laço comum dos downloads em lote.

Usado por ``baixar_acordaos``, ``baixar_acordaos_por_processo`` e ``baixar_sentencas`` do eSAJ e por
``baixar_inteiros_teores`` do TSE e do STM. O rótulo de cada linha no log e no aviso sai de
:func:`rotulo_da_linha`, e a célula da tabela de entrada (vazia? que texto?) se lê
por :func:`texto_da_celula` e :func:`celula_vazia`, também nos códigos do eSAJ e do TSE.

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
from typing import Any, NamedTuple, TypeVar, cast

import numpy as np
import pandas as pd

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    EXCECOES_DE_FALHA_POR_LINHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ERRO_DE_GRAVACAO,
    ErroComMotivo,
    avisar_falhas,
    consultar_em_lote,
    motivo_falha_ou_inesperada,
)
from juscraper.schemas.mixins import RetomadaMixin
from juscraper.utils.pagination import baixar_com_retomada, impressao_dos_itens, tabela_da_retomada

_Item = TypeVar("_Item")

_FALHAS_DA_LINHA: tuple[type[BaseException], ...] = (
    *EXCECOES_DE_FALHA_POR_LINHA, PaginaInesperadaError, ErroComMotivo,
)
"""Exceções de ``baixar`` que viram linha de falha em todo lote, sem lista por lote.

O motivo de cada uma sai de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`.
"""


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


def celula_vazia(valor: object) -> bool:
    """Diz se a célula da tabela de entrada está vazia: ``None``, ``NaN``, ``NaT``, ``pd.NA`` ou texto em branco.

    O ``NaN`` do numpy (``np.float32``, ``np.float64``) também conta, e o
    valor que não é escalar (uma lista), não.
    """
    if isinstance(valor, str):
        return not valor.strip()
    return valor is None or bool(pd.api.types.is_scalar(valor) and pd.isna(cast(Any, valor)))


def texto_da_celula(valor: object) -> str | None:
    """O texto de uma célula da tabela de entrada, como código ou rótulo; ``""`` na vazia, ``None`` no ``bool``.

    É a leitura de célula dos lotes: o rótulo (:func:`rotulo_da_linha`) e os
    códigos do eSAJ e do TSE saem daqui, e a mesma célula dá o mesmo texto
    nos três. A célula vazia (:func:`celula_vazia`) sai ``""``. O ``float``
    de valor inteiro, também o do numpy (o código de uma coluna lida de CSV
    ou parquet com célula vazia), sai sem o ``.0`` (:func:`_inteiro_exato`);
    o texto, sem os espaços das pontas. O ``bool`` não é código nem rótulo e
    sai ``None``: quem lê o código o recusa, e o rótulo passa à coluna
    seguinte.

    Examples: Exemplo
        >>> import numpy as np
        >>> texto_da_celula(np.float32(3834193.0)), texto_da_celula(" 12 "), texto_da_celula(float("nan"))
        ('3834193', '12', '')
        >>> texto_da_celula(True) is None
        True
    """
    if celula_vazia(valor):
        return ""
    if isinstance(valor, (bool, np.bool_)):
        return None
    if _inteiro_exato(valor):
        return str(int(cast(float, valor)))
    return str(valor).strip()


def _inteiro_exato(valor: object) -> bool:
    """``float`` (também o do numpy) de valor inteiro abaixo de onde o tipo começa a arredondar inteiros.

    A partir de ``2 ** (mantissa + 1)`` o tipo pula inteiros, e o valor lido
    pode ser o vizinho do código gravado: no ``np.float32`` (``2 ** 24``,
    16.777.216), o ``cdAcordao`` 20401627 do TJSP vira 20401628. Esse valor
    fica com o texto do ``float`` (``2.0401628e+07``), que nenhum código aceita.
    """
    if not isinstance(valor, (float, np.floating)) or not float(valor).is_integer():
        return False
    return abs(float(valor)) < 2 ** (np.finfo(type(valor)).nmant + 1)


def rotulo_da_linha(linha: object, *colunas: str) -> str:
    """O primeiro valor preenchido das ``colunas`` da linha (de ``itertuples``), em texto.

    É o :attr:`DownloadEmLote.rotulo` dos lotes, no log e no aviso agregado.

    Cada célula é lida por :func:`texto_da_celula`: pula a coluna ausente, a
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
) -> Callable[[list[_Download]], bool]:
    """O erro de gravação ou ``regra``, que lê motivos, na forma que :func:`consultar_em_lote` chama."""
    motivos: list[str | None] = []  # os de ``feitos``, um a um: refazer a lista a cada linha custaria O(N²)

    def encerrar(feitos: list[_Download]) -> bool:
        motivos.extend(d.motivo for d in feitos[len(motivos):])
        if feitos[-1].motivo == MOTIVO_ERRO_DE_GRAVACAO:
            return True
        return regra is not None and regra(motivos)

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

    Viram linha de falha as
    :data:`~juscraper.core.failures.EXCECOES_DE_FALHA_POR_LINHA`, a
    :class:`~juscraper.core.exceptions.PaginaInesperadaError` e a
    :class:`~juscraper.core.failures.ErroComMotivo`; qualquer outra
    exceção de ``baixar`` propaga e encerra o lote. A página inesperada sai
    :data:`~juscraper.core.failures.MOTIVO_RESPOSTA_INESPERADA`, e o lote segue.

    Com ``inp.retomada``, cada linha vai para a pasta (unidade ``item``, na
    posição dela na tabela) com as duas colunas, e repetir a chamada com a
    mesma tabela e a mesma pasta baixa só as linhas que faltam ou que
    falharam por motivo passageiro. A busca da pasta é ``inp`` sem a tabela,
    mais as ``lote.colunas`` de cada linha (:func:`impressao_das_linhas`); a
    tabela devolvida é a da pasta, com um índice novo.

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


def _sem_pedido(motivo: str | None) -> _Download:
    return _Download(None, motivo)


def _baixar_linha(baixar: Callable[[Any], str], lote: DownloadEmLote, metodo: str, linha: object) -> _Download:
    """O download de uma linha, com a falha de :data:`_FALHAS_DA_LINHA` no motivo."""
    try:
        return _Download(baixar(linha), None)
    except _FALHAS_DA_LINHA as erro:
        motivo, mensagem = motivo_falha_ou_inesperada(erro), str(erro)
    if motivo in (MOTIVO_BLOQUEIO_ANTI_BOT, MOTIVO_ERRO_DE_GRAVACAO):
        lote.logger.warning("%s: %s em %s; o lote para aqui: %s", metodo, motivo, lote.rotulo(linha), mensagem)
    else:
        lote.logger.info("%s: %s", lote.rotulo(linha), mensagem)
    return _Download(None, motivo)


def impressao_das_linhas(tabela: pd.DataFrame, colunas: Iterable[str]) -> str:
    """O sha256 das ``colunas`` de cada linha de ``tabela``, em texto: a lista de itens na busca da pasta.

    Outra tabela (outra linha, outra ordem, outro código) é outra busca, e a
    pasta a recusa; as demais colunas da tabela não entram.
    """
    presentes = [coluna for coluna in colunas if coluna in tabela.columns]
    return impressao_dos_itens(tabela[presentes].astype(str).to_numpy().tolist())


def _baixar_com_pasta(  # noqa: PLR0913 - o lote de baixar_em_lote, com o schema e a sigla da pasta
    tabela: pd.DataFrame,
    baixar_linha: Callable[[Any], _Download],
    lote: DownloadEmLote,
    metodo: str,
    inp: RetomadaMixin,
    tribunal: str,
) -> pd.DataFrame:
    """:func:`baixar_em_lote` com a pasta de ``inp.retomada``: as linhas vão para a pasta, e a tabela sai dela."""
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
    vazia = tabela.iloc[0:0].assign(**{lote.coluna_caminho: [], COLUNA_MOTIVO_FALHA: []})
    resultado = tabela_da_retomada(str(pasta), lambda _: vazia, tribunal=tribunal, metodo=endpoint)
    motivos = resultado[COLUNA_MOTIVO_FALHA]
    falhas = [
        f"{lote.rotulo(linha)}: {motivo}"
        for linha, motivo in zip(resultado.itertuples(index=False), motivos, strict=True)
        if pd.notna(motivo)
    ]
    avisar_falhas(falhas, metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    return resultado


class LinhasDoItem(NamedTuple):
    """As linhas de um item (processo, grupo de documentos) e o motivo da falha dele.

    ``linhas`` ``None`` é o item que o encerramento do lote deixou sem
    consulta: :func:`coletar_linhas_por_item` pede as linhas dele a
    ``sem_consulta``.
    """

    linhas: list[dict[str, Any]] | None
    motivo: str | None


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
    em que aparecem.

    Raises:
        ColetaParcialError: Com ``retomada``, a exceção que derruba o lote,
            ou o lote encerrado com itens sem consulta, com o que está na pasta.
    """
    def falha(motivo: str | None) -> LinhasDoItem:
        return LinhasDoItem(None, motivo)

    def linhas(item: _Item, consulta: LinhasDoItem) -> list[dict[str, Any]]:
        return consulta.linhas if consulta.linhas is not None else sem_consulta(item, consulta.motivo)

    if inp is None or inp.retomada is None:
        consultas = consultar_em_lote(itens, consultar, falha, sleep_time=sleep_time)
        return tabela([
            linha for item, consulta in zip(itens, consultas, strict=True) for linha in linhas(item, consulta)
        ])
    pasta = baixar_com_retomada(
        inp,
        tribunal=tribunal,
        metodo=metodo,
        unidade="item",
        identidade=identidade,
        baixar=lambda retomada: consultar_em_lote(
            itens, consultar, falha, sleep_time=sleep_time, retomada=retomada,
            tabela_do_item=lambda item, consulta: tabela(linhas(item, consulta)),
        ),
    )
    lida = tabela_da_retomada(str(pasta), lambda _: tabela([]), tribunal=tribunal, metodo=metodo)
    return lida if ordenar is None else ordenar(lida)
