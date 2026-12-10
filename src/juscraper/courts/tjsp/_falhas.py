"""Linhas de falha da consulta processual do TJSP (``cpopg`` e ``cposg``).

O processo que não foi baixado, ou cujo arquivo não pôde ser lido, fica no
resultado numa linha com ``motivo_falha`` (#460). Os helpers aqui servem aos
dois graus.

O download grava as falhas em :data:`ARQUIVO_FALHAS`, na pasta do grau, e o
parse as lê de lá: assim o fluxo em duas etapas (``cpopg_download`` e depois
``cpopg_parse``) devolve as mesmas linhas de falha que o ``cpopg``. Com
``retomada``, o laço é o de itens comum, e o motivo de cada processo fica no
índice da pasta, com as tabelas dele (:func:`baixar_processos`).
"""
from __future__ import annotations

import json
import logging
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd
from tqdm import tqdm

from ...core.download import gravar_textos
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_NAO_ENCONTRADO,
    avisar_falhas,
    consultar_em_lote,
    motivo_falha_ou_inesperada,
)
from ...utils.cnj import clean_cnj, format_cnj
from .._esaj.processo import SINAL_NAO_ENCONTRADO
from ._tentativas import TentativasEsgotadasError

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

TabelaDoProcesso = Callable[[list[Path], dict[str, str]], "pd.DataFrame | dict[str, pd.DataFrame]"]
"""O que vai para a pasta da retomada de um processo: as tabelas dos arquivos dele, ou as de ``{CNJ: motivo}``."""

FALHAS_DO_PROCESSO: tuple[type[Exception], ...] = (OSError, ValueError, TentativasEsgotadasError)
"""Exceções do download de um processo que viram falha da linha, as mesmas nos dois graus.

``OSError`` cobre todo erro de ``requests``, que herda dele, e o de disco
(``ErroDeGravacaoError`` na gravação do processo);
``ValueError``, a página inesperada (``PaginaInesperadaError``), o código
impróprio para nome de arquivo e o texto que não decodifica. O motivo de cada
uma sai de :func:`motivo_do_processo`. O resto (``AttributeError``,
``KeyError``, ``TypeError``) é erro do raspador, e não da resposta: propaga e
encerra o lote, como em :data:`~juscraper.core.failures.EXCECOES_DE_FALHA_POR_LINHA`.
Esta tupla é mais larga que aquela porque o download do TJSP faz da falha de
qualquer pedido uma linha, como :data:`~juscraper.core.failures.FALHAS_DE_TRANSPORTE`,
e confere cada página com ``PaginaInesperadaError``.
"""


def cnj_invalido(id_cnj: object) -> bool:
    """Entrada que não é texto com 20 dígitos: sai ``entrada_invalida`` sem requisição."""
    return not isinstance(id_cnj, str) or len(clean_cnj(id_cnj)) != 20


def motivo_do_processo(erro: BaseException) -> str:
    """Motivo de falha do processo cujo download falhou.

    Sai de :func:`~juscraper.core.failures.motivo_falha_ou_inesperada`. O
    :class:`~._tentativas.TentativasEsgotadasError` traz o último erro em
    ``__cause__``, e é dele que sai o motivo.
    """
    causa = erro.__cause__ if isinstance(erro, TentativasEsgotadasError) and erro.__cause__ is not None else erro
    return motivo_falha_ou_inesperada(causa)


def baixar_processos(  # noqa: PLR0913 - o lote, o download de um CNJ e a pasta da retomada
    ids: list,
    pasta: Path,
    baixar: Callable[[str], bool],
    logger: logging.Logger,
    *,
    retomada: Retomada | None = None,
    tabela_do_processo: TabelaDoProcesso | None = None,
    motivo_das_pecas: Callable[[str], str | None] | None = None,
) -> dict[str, str]:
    """Baixa cada CNJ de ``ids`` com ``baixar`` e grava em ``pasta`` as falhas, o mesmo laço nos dois graus.

    ``baixar`` devolve ``False`` quando a consulta diz não ter o número
    (``nao_encontrado``). A entrada sem 20 dígitos sai ``entrada_invalida``
    sem chamar ``baixar``. As :data:`FALHAS_DO_PROCESSO` saem com o motivo de
    :func:`motivo_do_processo`, e o lote segue; o erro de cada uma sai em
    ``logger``, o do módulo do grau. Outra exceção é erro do raspador e
    propaga, mas antes as falhas dos CNJs já tentados vão para o registro que
    o parse lê (:func:`registrar_falhas`); se o disco recusar o registro, o
    erro do raspador continua sendo o que sobe.

    Com ``retomada``, o laço é o de itens comum
    (:func:`~juscraper.core.failures.consultar_em_lote`), e não há registro:
    cada CNJ vai para a pasta como ``tabela_do_processo(arquivos, sem_arquivo)``,
    com os arquivos que ele deixou em ``pasta`` (apagados depois) ou o seu
    motivo, que fica no índice dela. O processo já gravado sem falha, ou com
    falha que repetir não muda, não é baixado de novo. ``motivo_das_pecas``
    (CNJ limpo) dá o motivo da peça que falhou por motivo passageiro no
    processo baixado (os PDFs de ``download_pecas`` do ``cpopg``): ele vai
    para o índice, e não para a tabela, e a retomada pede o processo de novo.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo nesta
            chamada; vazio com ``retomada``, em que os motivos ficam na pasta.
    """
    if retomada is not None:
        if tabela_do_processo is None:
            raise TypeError("baixar_processos: a retomada exige 'tabela_do_processo', o que vai para a pasta.")
        _baixar_na_retomada(ids, pasta, baixar, logger, retomada, tabela_do_processo, motivo_das_pecas)
        return {}
    falhas: dict[str, str] = {}
    tentados = 0
    try:
        for id_cnj in tqdm(ids, desc="Baixando processos"):
            motivo = _baixar_um(id_cnj, baixar, logger)
            if motivo is not None:
                falhas[chave_do_registro(id_cnj)] = motivo
            tentados += 1
    except BaseException:
        try:
            registrar_falhas(pasta, ids[:tentados], falhas)
        except OSError as erro:
            logger.warning("Falhas do lote não gravadas em %s: %s", pasta, erro)
        raise
    registrar_falhas(pasta, ids[:tentados], falhas)
    return falhas


def _cnjs_unicos(ids: list) -> list:
    """``ids`` sem as entradas que repetem a chave (:func:`chave_do_registro`) de uma anterior."""
    unicos: dict[str, object] = {}
    for id_cnj in ids:
        unicos.setdefault(chave_do_registro(id_cnj), id_cnj)
    return list(unicos.values())


def motivos_da_pasta(retomada: Retomada, ids: list) -> dict[str, str]:
    """``{CNJ formatado: motivo}`` dos processos de ``ids`` gravados com motivo na pasta, lidos do índice.

    Sem ler as tabelas: o índice já está em memória. No ``cposg``, o motivo
    do índice é o da linha do processo na tabela; no ``cpopg`` com
    ``download_pecas``, ele traz também o da peça que falhou, que a tabela
    não tem (:class:`_Processo`).
    """
    unicos = _cnjs_unicos(ids)
    return {
        chave_do_registro(unicos[posicao - 1]): motivo
        for posicao, gravada in sorted(retomada.gravadas().items())
        if (motivo := gravada.motivo) is not None and posicao <= len(unicos)
    }


@dataclass(frozen=True)
class _Processo:
    """A consulta de um CNJ no laço da retomada.

    ``motivo`` é o do processo que não foi baixado (``None`` no baixado), e
    ``pecas``, o da peça do processo baixado que falhou por motivo
    passageiro. O que vai para o índice da pasta (:meth:`motivo_na_pasta`) é
    um ou outro: a tabela do processo baixado não tem motivo, e é o da peça
    que faz a retomada pedi-lo de novo. O da peça não encerra o lote: o PDF é
    pedido por ``sessao.get``, sem a guarda anti-bot, e não sai
    ``bloqueio_anti_bot``.
    """

    motivo: str | None
    pecas: str | None = None

    def motivo_na_pasta(self) -> str | None:
        """O motivo do índice (``motivo_na_pasta`` de :func:`~juscraper.core.failures.consultar_em_lote`)."""
        return self.motivo or self.pecas


def _baixar_na_retomada(  # noqa: PLR0913 - o lote, o download de um CNJ e a pasta da retomada
    ids: list,
    pasta: Path,
    baixar: Callable[[str], bool],
    logger: logging.Logger,
    retomada: Retomada,
    tabela_do_processo: TabelaDoProcesso,
    motivo_das_pecas: Callable[[str], str | None] | None,
) -> None:
    """O laço de :func:`baixar_processos` com ``retomada``."""

    def consultar(id_cnj: object) -> _Processo:
        falha = _baixar_um(id_cnj, baixar, logger)
        if falha is not None or motivo_das_pecas is None:
            return _Processo(falha)
        return _Processo(None, motivo_das_pecas(clean_cnj(str(id_cnj))))

    def tabela(id_cnj: object, processo: _Processo) -> pd.DataFrame | dict[str, pd.DataFrame]:
        do_processo = None if cnj_invalido(id_cnj) else pasta / clean_cnj(str(id_cnj))
        sem_arquivo = {} if processo.motivo is None else {chave_do_registro(id_cnj): processo.motivo}
        arquivos = sorted(do_processo.rglob("*.html")) if do_processo is not None and not sem_arquivo else []
        tabelas = tabela_do_processo(arquivos, sem_arquivo)
        # Só depois da leitura, que já tem o que vai para a pasta: o erro inesperado do parse sobe
        # com os arquivos do processo no lugar, para o diagnóstico.
        if do_processo is not None:
            shutil.rmtree(do_processo, ignore_errors=True)
        return tabelas

    consultar_em_lote(
        # Sem retomada, o CNJ repetido é baixado e lido uma vez (os arquivos e o registro são por CNJ); aqui também.
        tqdm(_cnjs_unicos(ids), desc="Baixando processos"),
        consultar,
        _Processo,
        # A pausa entre os processos fica no download de cada grau, como sem retomada.
        sleep_time=0,
        retomada=retomada,
        tabela_do_item=tabela,
        motivo_na_pasta=_Processo.motivo_na_pasta,
    )


def _baixar_um(id_cnj: object, baixar: Callable[[str], bool], logger: logging.Logger) -> str | None:
    """Motivo de falha de um CNJ do lote, ou ``None`` quando ele foi baixado."""
    if not isinstance(id_cnj, str) or cnj_invalido(id_cnj):
        return MOTIVO_ENTRADA_INVALIDA
    try:
        return None if baixar(id_cnj) else MOTIVO_NAO_ENCONTRADO
    except FALHAS_DO_PROCESSO as erro:
        # Falha da resposta, e não do código: a mensagem basta, sem traceback.
        logger.error("Erro ao baixar o processo %s: %s", id_cnj, erro)  # noqa: TRY400 - ver comentário acima
        return motivo_do_processo(erro)


def avisar_falhas_de_processo(sem_arquivo: dict, ilegiveis: list[str], metodo: str, onde: str) -> None:
    """Um único ``UserWarning`` com os processos sem arquivo e os arquivos ilegíveis, se houver.

    É o :func:`juscraper.core.failures.avisar_falhas`, com a descrição das
    duas fontes de falha e o sinal do ``nao_encontrado`` do eSAJ
    (:data:`~juscraper.courts._esaj.processo.SINAL_NAO_ENCONTRADO`).

    Args:
        sem_arquivo: ``{CNJ formatado: motivo}``, como devolvem os downloads.
        ilegiveis: Uma entrada por arquivo que o parse recusou, já com o motivo.
        metodo: Método público que abre a mensagem.
        onde: Onde as falhas saem com ``motivo_falha``, como
            ``"Eles saem na tabela basicos"``.
    """
    descricao = " ou ".join(
        nome for nome, itens in (("consulta(s) de processo", sem_arquivo), ("leitura(s) de arquivo", ilegiveis))
        if itens
    )
    avisar_falhas(
        [f"{cnj}: {motivo}" for cnj, motivo in sem_arquivo.items()] + ilegiveis,
        metodo,
        descricao,
        f"{onde}, com o motivo em {COLUNA_MOTIVO_FALHA}.",
        sinal_nao_encontrado=SINAL_NAO_ENCONTRADO,
    )


def avisar_falhas_da_pasta(tabela: pd.DataFrame, coluna: str, metodo: str, onde: str) -> None:
    """O aviso de :func:`avisar_falhas_de_processo` com as falhas lidas da pasta da retomada.

    Cada linha com ``motivo_falha`` é um processo, pelo número em ``coluna``:
    a tabela não diz se a falha foi do download ou da leitura do arquivo.
    """
    com_motivo = tabela[tabela[COLUNA_MOTIVO_FALHA].notna()]
    avisar_falhas_de_processo(
        dict(zip(com_motivo[coluna].astype(str), com_motivo[COLUNA_MOTIVO_FALHA].astype(str), strict=True)),
        [], metodo, onde,
    )


ARQUIVO_FALHAS = "falhas_download.json"
"""``{CNJ formatado: motivo}`` dos processos sem arquivo, em ``<download>/cpopg`` ou ``<download>/cposg``."""


def chave_do_registro(cnj: object) -> str:
    """Chave de ``cnj`` no registro de falhas: o CNJ formatado, ou a entrada como ``str`` sem 20 dígitos."""
    return str(format_cnj(cnj, strict=False))  # type: ignore[call-overload]  # entrada fora de str: "None", "123"


def registrar_falhas(pasta: Path, pedidos: list, falhas: dict) -> None:
    """Grava em ``pasta`` as falhas do lote, para o parse as devolver como linhas.

    Os CNJs ``pedidos``, como vieram do usuário, saem do registro antes de as ``falhas`` entrarem: o
    processo baixado agora não guarda a falha de um download anterior na
    mesma pasta. A entrada que não é texto (``None``, número) entra como
    ``str``, a única chave que o JSON guarda. Registro vazio apaga o arquivo;
    o arquivo é trocado de uma vez (:func:`~juscraper.core.download.gravar_textos`),
    e um download interrompido não o deixa pela metade.
    """
    arquivo = pasta / ARQUIVO_FALHAS
    registro = _ler_registro(arquivo)
    for cnj in pedidos:
        registro.pop(chave_do_registro(cnj), None)
    registro.update({str(cnj): motivo for cnj, motivo in falhas.items()})
    if not registro:
        arquivo.unlink(missing_ok=True)
        return
    gravar_textos({arquivo: json.dumps(registro, ensure_ascii=False, indent=1)})


def processos_sem_arquivo(pasta: Path, arquivos: list[Path]) -> dict[str, str]:
    """As falhas registradas em ``pasta``, menos as dos CNJs que têm arquivo em ``arquivos``.

    O processo baixado antes e que falhou num download seguinte na mesma
    pasta sai pelo arquivo que já estava lá, e não numa segunda linha, de falha.
    """
    com_arquivo = {cnj_da_pasta(arquivo) for arquivo in arquivos}
    return {cnj: motivo for cnj, motivo in _ler_registro(pasta / ARQUIVO_FALHAS).items() if cnj not in com_arquivo}


def _ler_registro(arquivo: Path) -> dict[str, str]:
    if not arquivo.is_file():
        return {}
    registro: dict[str, str] = json.loads(arquivo.read_text(encoding="utf-8"))
    return registro


def arquivos_e_falhas(
    pasta: Path, arquivos: list[Path], pedidos: list | None,
) -> tuple[list[Path], dict[str, str]]:
    """Os ``arquivos`` e as falhas registradas em ``pasta`` (:func:`processos_sem_arquivo`) dos CNJs ``pedidos``.

    Com ``pedidos`` ``None``, tudo o que está na pasta. O ``cpopg`` e o
    ``cposg`` compostos passam os CNJs do lote: a pasta de download pode
    guardar processos e falhas de um ``*_download`` anterior, e só os números
    do lote entram no resultado, pela :func:`chave_do_registro`.
    """
    sem_arquivo = processos_sem_arquivo(pasta, arquivos)
    if pedidos is None:
        return arquivos, sem_arquivo
    chaves = {chave_do_registro(cnj) for cnj in pedidos}
    return (
        [arquivo for arquivo in arquivos if cnj_da_pasta(arquivo) in chaves],
        {cnj: motivo for cnj, motivo in sem_arquivo.items() if cnj in chaves},
    )


def cnj_da_pasta(arquivo: Path) -> str | None:
    """CNJ formatado da pasta do processo (``<download>/<cnj limpo>/<arquivo>.html``); ``None`` fora dela."""
    nome = arquivo.parent.name
    return format_cnj(nome) if nome.isdigit() and len(nome) == 20 else None


def com_linhas_de_falha(tabela: pd.DataFrame, falhas: list[dict]) -> pd.DataFrame:
    """Acrescenta a ``tabela`` as linhas de falha e, se faltar, a coluna ``motivo_falha``, ``None`` nas linhas lidas.

    Cada falha é um ``dict`` com ``motivo_falha`` e as colunas que a
    identificam (o CNJ, o arquivo); as demais colunas saem ``None``.
    """
    if COLUNA_MOTIVO_FALHA not in tabela.columns:
        tabela = tabela.assign(**{COLUNA_MOTIVO_FALHA: None})
    if not falhas:
        return tabela
    linhas = pd.DataFrame(falhas, columns=tabela.columns, dtype=object)
    if tabela.empty:
        return linhas
    return pd.concat([tabela, linhas], ignore_index=True)
