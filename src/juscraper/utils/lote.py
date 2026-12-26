"""Laço comum dos downloads em lote e das coletas com várias linhas por item.

Uma linha de entrada vira uma linha de saída, com o caminho do arquivo ou o
motivo da falha. O bloqueio anti-bot e o erro de gravação encerram o lote, e as
linhas seguintes saem com o mesmo motivo, sem pedido
(:func:`~juscraper.utils.consulta_em_lote.consultar_em_lote`).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import KW_ONLY, dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any, Generic, NamedTuple, TypeVar

import pandas as pd

from juscraper.common.celula import celula_vazia, texto_da_celula
from juscraper.core.download import COLUNA_CAMINHO_ACORDAO, arquivo_ja_baixado
from juscraper.core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_SEM_ACORDAO,
    MOTIVOS_QUE_ENCERRAM,
    ErroComMotivo,
    avisar_falhas,
    capturar_falha_do_item,
    motivo_que_encerra,
)
from juscraper.schemas.lote import InputBaixarDoCjsgBase
from juscraper.schemas.mixins import RetomadaMixin
from juscraper.utils.consulta_em_lote import LoteDeItens, consultar_em_lote
from juscraper.utils.pagination import (
    SEM_CHAMADA,
    Chamada,
    baixar_com_retomada,
    impressao_dos_itens,
    tabela_da_retomada,
)

from .pagination.retomada import OpcoesDaPasta, Retomada

_Item = TypeVar("_Item")


@dataclass(frozen=True)
class DownloadEmLote:
    """O que muda entre os downloads em lote; os padrões são os do ``baixar_acordaos``.

    Attributes:
        colunas: Colunas que o download de uma linha lê, obrigatórias na tabela.
        logger: Logger do módulo do download, que registra a falha de cada linha.
        origem: De onde vem a tabela (``"cjsg"``, ``"cjpg"``), para a
            mensagem da coluna que falta.
        coluna_caminho: Coluna com o caminho do arquivo (``None`` na falha).
        descricao: O que falhou, no plural, para o aviso agregado.
        rotulo: Identifica a linha (de ``itertuples``) no log e no aviso agregado;
            ``None`` usa o ``processo`` e, sem ele, a primeira das ``colunas``.
        encerrar: Recebe os downloads das linhas já processadas (cada um com
            o ``motivo``, ``None`` no sucesso) e diz se o lote acaba; as linhas
            seguintes saem com o motivo da última, sem pedido. Ver
            :func:`~juscraper.utils.consulta_em_lote.seguidos`.
        sinal_nao_encontrado: Ver o parâmetro de mesmo nome de
            :func:`~juscraper.core.failures.avisar_falhas`; o lote cujo
            ``baixar`` não chega a ``nao_encontrado`` o deixa ``None``.
        opcionais: Colunas que o download lê quando a tabela as tem. Com as
            ``colunas``, identificam a tabela na pasta da retomada.
    """

    colunas: tuple[str, ...]
    logger: logging.Logger
    origem: str = "cjsg"
    coluna_caminho: str = COLUNA_CAMINHO_ACORDAO
    descricao: str = "download(s) de inteiro teor"
    rotulo: Callable[[Any], str] | None = None
    encerrar: Callable[[list[_Download]], bool] | None = None
    sinal_nao_encontrado: str | None = None
    opcionais: tuple[str, ...] = ()

    def rotular(self, linha: object) -> str:
        """O texto que identifica ``linha`` no log e no aviso; ver :attr:`rotulo`."""
        if self.rotulo is not None:
            return self.rotulo(linha)
        return rotulo_da_linha(linha, *dict.fromkeys(("processo", self.colunas[0])))


def rotulo_da_linha(linha: object, *colunas: str) -> str:
    """O primeiro valor preenchido das ``colunas`` da linha (de ``itertuples``), em texto.

    Cada célula é lida por :func:`~juscraper.common.celula.texto_da_celula`.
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


def codigo_da_celula(valor: object, conferir: Callable[[str], object], erro: ErroComMotivo) -> str:
    """O código da célula, em texto (:func:`~juscraper.common.celula.texto_da_celula`); levanta ``erro`` fora da forma.

    ``conferir`` recebe o texto (``""`` na célula vazia) e diz se ele tem a forma do portal.
    """
    texto = texto_da_celula(valor)
    if texto is None or not conferir(texto):
        raise erro
    return texto


class _Download(NamedTuple):
    caminho: str | None
    motivo: str | None


class MonocraticaSemAcordaoError(ErroComMotivo):
    """A linha da busca é de decisão sem acórdão, com o texto já na busca; no lote, ``sem_acordao``."""

    motivo = MOTIVO_SEM_ACORDAO


def recusar_monocratica(
    baixar: Callable[[Any], str], sigla: str, sem_acordao: Callable[[str], bool]
) -> Callable[[object], str]:
    """``baixar`` só para as linhas com acórdão, pela coluna ``base`` do ``cjsg``, quando a tabela a tem.

    Args:
        baixar: O download de uma linha.
        sigla: A sigla do tribunal, na mensagem.
        sem_acordao: Diz se a ``base`` é de decisões sem acórdão (as monocráticas).

    Raises:
        MonocraticaSemAcordaoError: A ``base`` da linha não tem acórdão.
    """

    def baixar_acordao(linha: object) -> str:
        base = texto_da_celula(getattr(linha, "base", None)) or ""
        if sem_acordao(base):
            raise MonocraticaSemAcordaoError(
                f"{sigla}: linha da base {base!r}, sem acórdão; o texto da decisão está no inteiro_teor da busca."
            )
        return baixar(linha)

    return baixar_acordao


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
    a mesma tabela e a mesma pasta baixa só as linhas que faltam, que
    falharam por motivo passageiro ou cujo arquivo não está mais no caminho
    gravado; a busca inclui :func:`impressao_das_linhas`, e o caminho sai absoluto.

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
        linhas, LoteDeItens(baixar_linha, _sem_pedido, sleep_time=0, encerrar=lote.encerrar)
    )
    falhas = [f"{lote.rotular(linha)}: {d.motivo}" for linha, d in zip(linhas, downloads, strict=True) if d.motivo]
    avisar_falhas(falhas, chamada.metodo, lote.descricao, sinal_nao_encontrado=lote.sinal_nao_encontrado)
    colunas = {lote.coluna_caminho: [d.caminho for d in downloads], COLUNA_MOTIVO_FALHA: [d.motivo for d in downloads]}
    # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
    return tabela.assign(**colunas)  # type: ignore[arg-type]


def baixar_do_cjsg(
    baixar: Callable[..., str], inp: InputBaixarDoCjsgBase, lote: DownloadEmLote, chamada: Chamada
) -> pd.DataFrame:
    """:func:`baixar_em_lote` das linhas de ``inp.cjsg``, com ``baixar(<lote.colunas da linha>, inp.diretorio)``."""
    return baixar_em_lote(
        inp.cjsg,
        lambda linha: baixar(*(getattr(linha, coluna) for coluna in lote.colunas), inp.diretorio),
        lote,
        chamada,
        inp=inp,
    )


def _sem_pedido(_linha: object, motivo: str | None) -> _Download:
    return _Download(None, motivo)


def _baixar_linha(baixar: Callable[[Any], str], lote: DownloadEmLote, metodo: str, linha: object) -> _Download:
    """O download de uma linha, com a falha no motivo; a que a matriz de falhas manda propagar sobe."""
    with capturar_falha_do_item() as falha:
        return _Download(baixar(linha), None)
    # A falha que encerra o lote sai em WARNING: é ela que deixa os itens seguintes sem pedido.
    nivel = logging.WARNING if falha.motivo in MOTIVOS_QUE_ENCERRAM else logging.INFO
    lote.logger.log(nivel, "%s: %s: %s", metodo, lote.rotular(linha), falha.exc)
    return _Download(None, falha.motivo)


def arquivo_sumiu(coluna_caminho: str, retomada: Retomada, posicao: int, *, tabela: str | None = None) -> bool:
    """O item gravado sem falha com um arquivo que sumiu do caminho gravado (ou ficou vazio): a retomada o refaz.

    É o ``refazer`` de :class:`~juscraper.utils.consulta_em_lote.LoteDeItens`
    dos lotes que gravam arquivo. ``coluna_caminho``, na tabela ``tabela`` do
    item (sem ela, a primeira), traz em cada linha o caminho de um arquivo
    (``caminho_inteiro_teor``, o ``caminho_documento`` das movimentações do
    ``cpopg`` do eSAJ) ou a lista deles (as ``pecas`` do ``cpopg``), e basta um
    faltar. O arquivo conta como no download avulso, por
    :func:`~juscraper.core.download.arquivo_ja_baixado`.
    """
    caminhos = [
        caminho
        for celula in retomada.valores_gravados(posicao, coluna_caminho, tabela)
        for caminho in (celula if isinstance(celula, list) else [celula])
    ]
    return any(not celula_vazia(caminho) and not arquivo_ja_baixado(Path(str(caminho))) for caminho in caminhos)


def impressao_das_linhas(tabela: pd.DataFrame, colunas: Iterable[str]) -> str:
    """O sha256 das ``colunas`` de cada linha de ``tabela``, em texto: a lista de itens na busca da pasta.

    Cada célula entra por :func:`~juscraper.common.celula.texto_da_celula`: a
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
        # Absoluto na pasta, para que retomar de outra pasta corrente ache o arquivo gravado.
        caminho = None if download.caminho is None else str(Path(download.caminho).absolute())
        colunas = {lote.coluna_caminho: [caminho], COLUNA_MOTIVO_FALHA: [download.motivo]}
        # Os stubs do pandas não aceitam ``None`` numa lista de valores de coluna.
        return tabela.iloc[[posicao]].assign(**colunas)  # type: ignore[arg-type]

    do_lote = LoteDeItens(
        lambda posicao: baixar_linha(linhas[posicao]),
        _sem_pedido,
        sleep_time=0,
        encerrar=lote.encerrar,
        tabela_do_item=linha_da_tabela,
        refazer=partial(arquivo_sumiu, lote.coluna_caminho),
    )
    pasta = baixar_com_retomada(
        inp,
        tribunal=chamada.tribunal,
        metodo=chamada.endpoint,
        opcoes=OpcoesDaPasta(
            unidade="item",
            identidade={"linhas": impressao_das_linhas(tabela, (*lote.colunas, *lote.opcionais))},
        ),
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
        f"{lote.rotular(linha)}: {motivo}"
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
    """O que :func:`coletar_linhas_por_item` acrescenta ao laço de itens: a tabela das linhas, a pasta e a nota.

    O laço (a consulta, o item sem consulta, a pausa e o item recusado) é o
    :class:`~juscraper.utils.consulta_em_lote.LoteDeItens` de ``lote``; aqui entra só o
    que é da coleta de linhas.

    Attributes:
        lote: O laço de itens. ``consultar`` dá as linhas de um item, e
            ``falha``, as do item sem consulta, com o motivo: o recusado por
            ``valido`` (``"entrada_invalida"``) e o que o encerramento do lote
            deixou para trás. Não leva ``tabela_do_item``, que a coleta monta
            de ``tabela``.
        tabela: Monta o DataFrame de uma lista de linhas, a do lote inteiro
            ou a de um item; é a mesma nos dois casos.
        chamada: O método público e o tribunal, para a pasta da retomada.
        identidade: O que a busca da pasta acrescenta ao schema.
        ordenar: Põe as colunas da pasta lida na ordem que ``tabela`` daria ao lote inteiro.
        anotar: Recebe as linhas de cada item sem consulta, na ordem da
            entrada, para completar a lista de falhas montada durante o laço.
    """

    lote: LoteDeItens[_Item, LinhasDoItem]
    tabela: Callable[[list[dict[str, Any]]], pd.DataFrame]
    _: KW_ONLY
    chamada: Chamada = SEM_CHAMADA
    identidade: dict[str, Any] | None = None
    ordenar: Callable[[pd.DataFrame], pd.DataFrame] | None = None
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
    lote = coleta.lote
    if anotar is not None:
        falha = lote.falha

        def falha_anotada(item: _Item, motivo: str | None) -> LinhasDoItem:
            sem_consulta = falha(item, motivo)
            anotar(sem_consulta.linhas)
            return sem_consulta

        lote = replace(lote, falha=falha_anotada)
    if inp is None or inp.retomada is None:
        consultas = consultar_em_lote(itens, lote)
        return tabela([linha for consulta in consultas for linha in consulta.linhas])
    do_lote = replace(lote, tabela_do_item=lambda _item, consulta: tabela(consulta.linhas))
    pasta = baixar_com_retomada(
        inp,
        tribunal=coleta.chamada.tribunal,
        metodo=coleta.chamada.endpoint,
        opcoes=OpcoesDaPasta(
            unidade="item",
            identidade=coleta.identidade,
        ),
        baixar=lambda retomada: consultar_em_lote(itens, do_lote, retomada=retomada),
    )
    lida = tabela_da_retomada(
        str(pasta), lambda _: tabela([]), tribunal=coleta.chamada.tribunal, metodo=coleta.chamada.endpoint
    )
    return lida if coleta.ordenar is None else coleta.ordenar(lida)
