"""Linhas de falha da consulta processual do TJSP (``cpopg`` e ``cposg``).

O processo que não foi baixado, ou cujo arquivo não pôde ser lido, fica no
resultado numa linha com ``motivo_falha`` (#460). Os helpers aqui servem aos
dois graus.

O download grava as falhas em :data:`ARQUIVO_FALHAS`, na pasta do grau, e o
parse as lê de lá: assim o fluxo em duas etapas (``cpopg_download`` e depois
``cpopg_parse``) devolve as mesmas linhas de falha que o ``cpopg``.
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from ...core.avisos import avisar
from ...core.download import ErroDeGravacaoError
from ...core.exceptions import BloqueioAntiBotWarning
from ...core.failures import (
    COLUNA_MOTIVO_FALHA,
    MOTIVO_BLOQUEIO_ANTI_BOT,
    MOTIVO_ENTRADA_INVALIDA,
    MOTIVO_ERRO_DE_GRAVACAO,
    MOTIVO_LIMITE_DE_REQUISICOES,
    MOTIVO_NAO_ENCONTRADO,
    MOTIVO_RESPOSTA_INESPERADA,
    motivo_falha_ou_inesperada,
    resumir_falhas,
)
from ...utils.cnj import clean_cnj, format_cnj
from ._tentativas import ConsultaBloqueadaError, TentativasEsgotadasError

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

FALHAS_DE_LEITURA: tuple[type[Exception], ...] = (OSError, ValueError, AttributeError)
"""Exceções da leitura de um arquivo baixado que viram linha ``resposta_inesperada``, nos dois graus.

O arquivo já passou pela conferência de tipo no download; o ``AttributeError``
é o sinal usual da marcação que o parser não lê (um ``find`` que volta
``None``). ``KeyError`` e ``TypeError`` propagam: ver **Limites conhecidos**
em ``CONTRIBUTING.md`` > **Download cpopg e cposg do TJSP**.
"""


def cnj_invalido(id_cnj: object) -> bool:
    """Entrada que não é texto com 20 dígitos: sai ``entrada_invalida`` sem requisição."""
    return not isinstance(id_cnj, str) or len(clean_cnj(id_cnj)) != 20


def motivo_do_processo(erro: BaseException) -> str:
    """Motivo de falha do processo cujo download falhou.

    O :class:`~._tentativas.TentativasEsgotadasError` traz o último erro em
    ``__cause__``, e é dele que sai o motivo. O bloqueio por consultas
    simultâneas sai ``limite_de_requisicoes``, e o erro ao gravar o processo
    (``ErroDeGravacaoError``), ``erro_de_gravacao``. Erro sem motivo no
    vocabulário (página fora do formato, código de processo inválido,
    ``TooManyRedirects``, a leitura de um arquivo já salvo) vira
    ``resposta_inesperada``.
    """
    causa = erro.__cause__ if isinstance(erro, TentativasEsgotadasError) and erro.__cause__ is not None else erro
    if isinstance(causa, ConsultaBloqueadaError):
        return MOTIVO_LIMITE_DE_REQUISICOES
    if isinstance(causa, ErroDeGravacaoError):
        return MOTIVO_ERRO_DE_GRAVACAO
    with suppress(TypeError):
        return motivo_falha_ou_inesperada(causa)
    return MOTIVO_RESPOSTA_INESPERADA


def baixar_em_lote(ids: list, pasta: Path, baixar: Callable[[str], bool], logger: logging.Logger) -> dict[str, str]:
    """Baixa cada CNJ de ``ids`` com ``baixar`` e grava em ``pasta`` as falhas, o mesmo laço nos dois graus.

    ``baixar`` devolve ``False`` quando a consulta diz não ter o número
    (``nao_encontrado``). A entrada sem 20 dígitos sai ``entrada_invalida``
    sem chamar ``baixar``. As :data:`FALHAS_DO_PROCESSO` saem com o motivo de
    :func:`motivo_do_processo`, e o lote segue; o erro de cada uma sai em
    ``logger``, o do módulo do grau. Outra exceção é erro do raspador e
    propaga, mas antes as falhas dos CNJs já tentados vão para o registro que
    o parse lê (:func:`registrar_falhas`); se o disco recusar o registro, o
    erro do raspador continua sendo o que sobe.

    Returns:
        ``{CNJ formatado: motivo}`` dos processos que ficaram sem arquivo.
    """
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

    Sai como :class:`BloqueioAntiBotWarning` quando algum motivo é
    ``bloqueio_anti_bot``, como em :func:`juscraper.core.failures.avisar_falhas`.

    Args:
        sem_arquivo: ``{CNJ formatado: motivo}``, como devolvem os downloads.
        ilegiveis: Uma entrada por arquivo que o parse recusou, já com o motivo.
        metodo: Método público que abre a mensagem.
        onde: Onde as falhas saem com ``motivo_falha``, como
            ``"Eles saem na tabela basicos"``.
    """
    entradas = [f"{cnj}: {motivo}" for cnj, motivo in sem_arquivo.items()] + ilegiveis
    if not entradas:
        return
    descricao = " ou ".join(
        nome for nome, itens in (("consulta(s) de processo", sem_arquivo), ("leitura(s) de arquivo", ilegiveis))
        if itens
    )
    mensagem = f"{metodo}: {resumir_falhas(entradas, descricao)} {onde}, com o motivo em motivo_falha."
    if MOTIVO_NAO_ENCONTRADO in sem_arquivo.values():
        mensagem += (
            f" {MOTIVO_NAO_ENCONTRADO}: a consulta pública não mostra o número, que pode não existir "
            "ou estar em segredo de justiça."
        )
    avisar(mensagem, BloqueioAntiBotWarning if MOTIVO_BLOQUEIO_ANTI_BOT in sem_arquivo.values() else UserWarning)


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
    o arquivo é trocado de uma vez, e um download interrompido não o deixa
    pela metade.
    """
    arquivo = pasta / ARQUIVO_FALHAS
    registro = _ler_registro(arquivo)
    for cnj in pedidos:
        registro.pop(chave_do_registro(cnj), None)
    registro.update({str(cnj): motivo for cnj, motivo in falhas.items()})
    if not registro:
        arquivo.unlink(missing_ok=True)
        return
    pasta.mkdir(parents=True, exist_ok=True)
    temporario = arquivo.with_suffix(".tmp")
    temporario.write_text(json.dumps(registro, ensure_ascii=False, indent=1), encoding="utf-8")
    temporario.replace(arquivo)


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
