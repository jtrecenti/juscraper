"""Linhas de falha da consulta processual do eSAJ (o ``cpopg`` e o ``cposg``).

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
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

from juscraper.common.sob_demanda import pd

from ...common.celula import celula_vazia, rotulo_da_celula
from ...common.cnj import clean_cnj, format_cnj, numero_de_processo_valido
from ...core.download import gravar_textos
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_CAPTCHA_ESGOTADO,
    MOTIVO_NAO_ENCONTRADO,
    avisar_falhas,
    capturar_falha_do_item,
    motivo_do_item,
)
from ...utils.consulta_em_lote import LoteDeItens, consultar_em_lote, seguidos
from .escolha_da_decisao import SINAL_NAO_ENCONTRADO
from .tentativas import TentativasEsgotadasError

if TYPE_CHECKING:
    from ...utils.pagination.retomada import Retomada

# Processos seguidos com o CAPTCHA recusado (o reCAPTCHA do cpopg do TJMS) que
# encerram o lote: insistir num CAPTCHA que está recusando só prolonga a recusa.
CAPTCHA_ESGOTADO_SEGUIDOS = 2
_CAPTCHA_RECUSANDO = seguidos(MOTIVO_CAPTCHA_ESGOTADO, CAPTCHA_ESGOTADO_SEGUIDOS)

TabelaDoProcesso = Callable[[list[Path], dict[str, str]], "pd.DataFrame | dict[str, pd.DataFrame]"]
"""O que vai para a pasta da retomada de um processo: as tabelas dos arquivos dele, ou as de ``{CNJ: motivo}``."""


class NaRetomada(NamedTuple):
    """A pasta da retomada e o que vai para ela de cada processo (:func:`baixar_processos`).

    Attributes:
        retomada: A pasta da coleta retomável.
        tabela_do_processo: As tabelas do processo, a partir dos arquivos que
            ele deixou e dos motivos dos que ficaram sem arquivo.
        motivo_das_pecas: Dado o CNJ limpo, o motivo da peça que falhou por
            motivo passageiro no processo baixado (os PDFs de ``download_pecas``
            do ``cpopg``); ``None`` sem peças.
        refazer: O ``refazer`` do laço de itens: o processo gravado sem falha
            que é pedido de novo (o PDF de ``download_pecas`` que sumiu do
            destino); ``None`` sem peças.
    """

    retomada: Retomada
    tabela_do_processo: TabelaDoProcesso
    motivo_das_pecas: Callable[[str], str | None] | None = None
    refazer: Callable[[Retomada, int], bool] | None = None


def motivo_do_processo(erro: BaseException) -> str:
    """Motivo de falha do processo cujo download falhou.

    Sai de :func:`~juscraper.core.failures.motivo_do_item`, que levanta a
    falha que propaga. O :class:`~.tentativas.TentativasEsgotadasError` traz
    o último erro em ``__cause__``, e é dele que sai o motivo.
    """
    if isinstance(erro, TentativasEsgotadasError) and erro.__cause__ is not None:
        return motivo_do_item(erro.__cause__)
    return motivo_do_item(erro)


def baixar_processos(
    ids: list,
    pasta: Path,
    baixar: Callable[[str], bool],
    logger: logging.Logger,
    *,
    na_retomada: NaRetomada | None = None,
) -> dict[str, str]:
    """Baixa cada CNJ de ``ids`` com ``baixar`` e grava em ``pasta`` as falhas, o mesmo laço nos dois graus.

    ``baixar`` devolve ``False`` quando a consulta diz não ter o número
    (``nao_encontrado``). A entrada que não é número de processo sai ``entrada_invalida``
    no laço (``valido=``), sem chamar ``baixar``. O laço é o de itens comum
    (:func:`~juscraper.utils.consulta_em_lote.consultar_em_lote`), com ou sem
    ``retomada``: a exceção de cada CNJ sai com o motivo de
    :func:`motivo_do_processo`, com o destino de
    :func:`~juscraper.core.failures.destino_da_falha`, e o erro de cada um
    sai em ``logger``, o do módulo do grau. :data:`CAPTCHA_ESGOTADO_SEGUIDOS`
    processos seguidos com ``captcha_esgotado`` encerram o lote, e os CNJs
    seguintes saem com o mesmo motivo, sem pedido.

    Sem ``retomada``, as falhas vão para o registro que o parse lê
    (:func:`registrar_falhas`); a falha que propaga sobe, mas antes as dos
    CNJs já tentados vão para o registro, e se o disco o recusar, o erro
    continua sendo o que sobe.

    Com ``na_retomada``, não há registro: cada CNJ vai para a pasta como
    ``na_retomada.tabela_do_processo(arquivos, sem_arquivo)``, com os arquivos
    que ele deixou em ``pasta`` (apagados depois) ou o seu motivo, que fica no
    índice dela. O processo já gravado sem falha, ou com falha que repetir
    não muda, não é baixado de novo. ``na_retomada.motivo_das_pecas`` (CNJ
    limpo) dá o motivo da peça que falhou por motivo passageiro no processo
    baixado (os PDFs de ``download_pecas`` do ``cpopg``): ele vai para o
    índice, e não para a tabela, e a retomada pede o processo de novo.
    ``na_retomada.refazer`` pede de novo também o processo gravado sem
    falha cujo PDF sumiu. Nos dois graus, a consulta refeita que falha ou
    não acha o processo gravado com os dados (mesmo ``nao_encontrado``, que é
    definitivo) mantém as tabelas dele, com aviso (:func:`_sem_linha_lida`).

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo nesta
            chamada; vazio com ``retomada``, em que os motivos ficam na pasta.
    """
    if na_retomada is not None:
        _baixar_na_retomada(ids, pasta, baixar, logger, na_retomada)
        return {}
    falhas: dict[str, str] = {}
    tentados: list[object] = []

    def anotar(id_cnj: object, processo: _Processo) -> _Processo:
        """Registra o CNJ consultado, recusado ou pulado pelo encerramento."""
        tentados.append(id_cnj)
        if processo.motivo is not None:
            falhas[chave_do_registro(id_cnj)] = processo.motivo
        return processo

    try:
        # O laço de itens comum: depois do bloqueio ou do erro de disco, os CNJs seguintes saem sem pedido.
        consultar_em_lote(
            ids,
            LoteDeItens(
                lambda id_cnj: anotar(id_cnj, _Processo(_baixar_um(id_cnj, baixar, logger))),
                lambda id_cnj, motivo: anotar(id_cnj, _Processo(motivo)),
                sleep_time=0,
                encerrar=_CAPTCHA_RECUSANDO,
                valido=numero_de_processo_valido,
            ),
            descricao="Baixando processos",
        )
    except BaseException:
        try:
            registrar_falhas(pasta, tentados, falhas)
        except OSError as erro:
            logger.warning("Falhas do lote não gravadas em %s: %s", pasta, erro)
        raise
    registrar_falhas(pasta, tentados, falhas)
    return falhas


def cnjs_unicos(ids: list) -> list:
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
    unicos = cnjs_unicos(ids)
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
    ``bloqueio_anti_bot``; o erro de disco da peça sobe e vira o ``motivo``
    do processo, que encerra o lote.
    """

    motivo: str | None
    pecas: str | None = None

    def motivo_na_pasta(self) -> str | None:
        """O motivo do índice (``motivo_na_pasta`` de :func:`~juscraper.utils.consulta_em_lote.consultar_em_lote`)."""
        return self.motivo or self.pecas


def arquivos_do_processo(pasta: Path, id_cnj: object, motivo: str | None) -> tuple[list[Path], dict[str, str]]:
    """Os ``.html`` do processo em ``pasta``, a do grau, ou ``{CNJ: motivo}`` do que não foi baixado."""
    if motivo is not None:
        return [], {chave_do_registro(id_cnj): motivo}
    if not numero_de_processo_valido(id_cnj):
        return [], {}
    return sorted((pasta / clean_cnj(id_cnj)).rglob("*.html")), {}


def _baixar_na_retomada(
    ids: list,
    pasta: Path,
    baixar: Callable[[str], bool],
    logger: logging.Logger,
    na_retomada: NaRetomada,
) -> None:
    """O laço de :func:`baixar_processos` com ``na_retomada``."""
    def consultar(id_cnj: str) -> _Processo:
        falha = _baixar_um(id_cnj, baixar, logger)
        if falha is not None or na_retomada.motivo_das_pecas is None:
            return _Processo(falha)
        return _Processo(None, na_retomada.motivo_das_pecas(clean_cnj(str(id_cnj))))

    def tabela(id_cnj: object, processo: _Processo) -> pd.DataFrame | dict[str, pd.DataFrame]:
        tabelas = na_retomada.tabela_do_processo(*arquivos_do_processo(pasta, id_cnj, processo.motivo))
        # Só depois da leitura, que já tem o que vai para a pasta: o erro inesperado do parse sobe
        # com os arquivos do processo no lugar, para o diagnóstico.
        if numero_de_processo_valido(id_cnj):
            shutil.rmtree(pasta / clean_cnj(id_cnj), ignore_errors=True)
        return tabelas

    consultar_em_lote(
        # Sem retomada, o CNJ repetido é baixado e lido uma vez (os arquivos e o registro são por CNJ); aqui também.
        cnjs_unicos(ids),
        LoteDeItens(
            consultar,
            lambda _id_cnj, motivo: _Processo(motivo),
            # A pausa entre os processos fica no download de cada grau, como sem retomada.
            sleep_time=0,
            encerrar=_CAPTCHA_RECUSANDO,
            tabela_do_item=tabela,
            motivo_na_pasta=_Processo.motivo_na_pasta,
            valido=numero_de_processo_valido,
            refazer=na_retomada.refazer,
            sem_dados=_sem_linha_lida,
        ),
        retomada=na_retomada.retomada,
        descricao="Baixando processos",
    )


def _sem_linha_lida(tabela: pd.DataFrame) -> bool:
    """Se a (primeira) tabela do processo só tem linhas de falha: o ``sem_dados`` do laço da retomada.

    É ``basicos`` no ``cpopg`` e a tabela do ``cposg``: a consulta que não achou
    o processo (``nao_encontrado``), a que falhou e a cujos arquivos o parse
    recusou. O processo lido em parte (um arquivo de incidente ou recurso
    recusado, ``resposta_inesperada``) tem linha lida e conta como com dados.
    """
    return bool(tabela[COLUNA_MOTIVO_FALHA].notna().all())


def _baixar_um(id_cnj: str, baixar: Callable[[str], bool], logger: logging.Logger) -> str | None:
    """Motivo de falha de um CNJ do lote, ou ``None`` quando ele foi baixado; o inválido não chega aqui."""
    with capturar_falha_do_item(motivo_do_processo) as falha:
        return None if baixar(id_cnj) else MOTIVO_NAO_ENCONTRADO
    # A mensagem basta, sem traceback: o erro do raspador também vira linha (resposta_inesperada).
    logger.error("Erro ao baixar o processo %s: %s", id_cnj, falha.exc)
    return falha.motivo


def avisar_falhas_de_processo(
    sem_arquivo: dict, ilegiveis: list[str], metodo: str, onde: str, *, sinal: str = SINAL_NAO_ENCONTRADO
) -> None:
    """Um único ``UserWarning`` com os processos sem arquivo e os arquivos ilegíveis, se houver.

    É o :func:`juscraper.core.failures.avisar_falhas`, com a descrição das
    duas fontes de falha e o sinal do ``nao_encontrado`` do eSAJ.

    Args:
        sem_arquivo: ``{CNJ formatado: motivo}``, como devolvem os downloads.
        ilegiveis: Uma entrada por arquivo que o parse recusou, já com o motivo.
        metodo: Método público que abre a mensagem.
        onde: Onde as falhas saem com ``motivo_falha``, como
            ``"Eles saem na tabela basicos"``.
        sinal: O que ``nao_encontrado`` quer dizer no tribunal
            (:func:`~juscraper.courts._esaj.outro_sistema.sinal_nao_encontrado`).
    """
    descricao = " ou ".join(
        nome for nome, itens in (("consulta(s) de processo", sem_arquivo), ("leitura(s) de arquivo", ilegiveis))
        if itens
    )
    avisar_falhas(
        [f"{rotulo_da_celula(cnj)}: {motivo}" for cnj, motivo in sem_arquivo.items()] + ilegiveis,
        metodo,
        descricao,
        f"{onde}, com o motivo em {COLUNA_MOTIVO_FALHA}.",
        sinal_nao_encontrado=sinal,
    )


def avisar_falhas_da_pasta(
    tabela: pd.DataFrame, coluna: str, metodo: str, onde: str, *, sinal: str = SINAL_NAO_ENCONTRADO
) -> None:
    """O aviso de :func:`avisar_falhas_de_processo` com as falhas lidas da pasta da retomada.

    Cada linha com ``motivo_falha`` é um processo, pelo número em ``coluna``:
    a tabela não diz se a falha foi do download ou da leitura do arquivo.
    """
    com_motivo = tabela[tabela[COLUNA_MOTIVO_FALHA].notna()]
    avisar_falhas_de_processo(
        dict(zip(com_motivo[coluna], com_motivo[COLUNA_MOTIVO_FALHA].astype(str), strict=True)),
        [], metodo, onde, sinal=sinal,
    )


ARQUIVO_FALHAS = "falhas_download.json"
"""``{CNJ formatado: motivo}`` dos processos sem arquivo, em ``<download>/cpopg`` ou ``<download>/cposg``."""


def chave_do_registro(cnj: object) -> str:
    """Chave de ``cnj`` no registro de falhas: o CNJ formatado, a entrada como ``str`` sem 20 dígitos, ou ``""``.

    A célula vazia (``None``, ``NaN``) é ``""``, e a linha dela sai com o
    número ``None`` (:func:`numero_da_chave`), e não com o texto ``"None"``.
    """
    if celula_vazia(cnj):
        return ""
    return str(format_cnj(cnj, strict=False))  # type: ignore[call-overload]  # entrada fora de str: "123"


def numero_da_chave(chave: str) -> str | None:
    """O número da linha de falha de uma chave do registro (:func:`chave_do_registro`): a célula vazia, ``None``."""
    return chave or None


def registrar_falhas(pasta: Path, pedidos: list, falhas: dict) -> None:
    """Grava em ``pasta`` as falhas do lote, para o parse as devolver como linhas.

    Os CNJs ``pedidos``, como vieram do usuário, saem do registro antes de as ``falhas`` entrarem: o
    processo baixado agora não guarda a falha de um download anterior na
    mesma pasta. A entrada que não é texto entra como ``str``, a única
    chave que o JSON guarda (o número ``123`` como ``"123"``, a célula vazia como
    ``""``: :func:`chave_do_registro`). Registro vazio apaga o arquivo;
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


# O download nomeia ``<cnj limpo>_<código>.html`` no cpopg e ``<cnj limpo>_cd_processo_<código>.html`` no cposg.
_NOME_DO_ARQUIVO = re.compile(r"\d{20}_(?:cd_processo_)?(.+)")


def codigo_do_arquivo(arquivo: Path) -> str | None:
    """O código do processo no eSAJ (``cdProcesso``), do nome que o download deu ao arquivo; ``None`` em outro nome."""
    nome = _NOME_DO_ARQUIVO.fullmatch(arquivo.stem)
    return nome.group(1) if nome is not None else None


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
