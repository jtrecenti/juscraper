"""Funções auxiliares de download: o cabeçalho do PDF e a gravação em disco.

Todo download de PDF passa por :func:`baixar_pdf` (o PDF que já está no
destino não é pedido de novo), confere o corpo por :func:`tem_cabecalho_pdf`,
levanta uma subclasse de :class:`RespostaSemPdfError` quando o corpo não é PDF
e grava por :func:`gravar_arquivo`. As peças baixadas com a consulta
(:func:`juscraper.core.pecas.baixar_pecas`), PDF ou não, conferem o destino
por :func:`arquivo_ja_baixado`. Ver ``CONTRIBUTING.md`` > **Falhas HTTP, falhas por
linha e coleta parcial** > **Download de PDF**.
"""
from __future__ import annotations

import contextlib
import stat
from collections.abc import Callable
from pathlib import Path

from juscraper.core.failures import MOTIVO_ERRO_DE_GRAVACAO, MOTIVO_NAO_PDF, ErroComMotivo, ErroQueEncerra

INICIO_DO_PDF = b"%PDF-"
"""O cabeçalho com que todo PDF começa (``%PDF-1.4``, ``%PDF-1.7``)."""


def tem_cabecalho_pdf(conteudo: bytes, inicio: int = 0) -> bool:
    """Se ``conteudo`` traz o cabeçalho do PDF (:data:`INICIO_DO_PDF`) na posição ``inicio``.

    É a única checagem de "a resposta é PDF" dos downloads; o resto do
    arquivo não é lido.

    Examples: Exemplo
        >>> tem_cabecalho_pdf(b"%PDF-1.7 ...")
        True
        >>> tem_cabecalho_pdf(b"<html>Arquivo nao localizado</html>")
        False
    """
    return conteudo.startswith(INICIO_DO_PDF, inicio)


def pdf_ja_baixado(destino: Path) -> bool:
    """Se ``destino`` já é um PDF: existe e começa com :data:`INICIO_DO_PDF`.

    O arquivo vazio, truncado antes do cabeçalho ou ilegível conta como não
    baixado, e o download é refeito. O PDF cortado no meio passaria, mas
    :func:`gravar_arquivo` não o deixa no destino.
    """
    try:
        with destino.open("rb") as arquivo:
            return tem_cabecalho_pdf(arquivo.read(len(INICIO_DO_PDF)))
    except OSError:
        return False


def arquivo_ja_baixado(destino: Path) -> bool:
    """Se ``destino`` já tem o arquivo: o ``.pdf`` por :func:`pdf_ja_baixado`; outro, se não está vazio.

    Para os downloads que gravam também arquivo que não é PDF (as peças HTML
    da família ``_trf``). Sem cabeçalho a conferir, o arquivo não vazio
    conta como baixado: :func:`gravar_arquivo` não deixa arquivo cortado no
    destino, e o raspador confere a resposta antes de devolvê-la para gravar
    (no ``_trf``, só pelo endereço final; ver ``CONTRIBUTING.md`` > **Peças
    baixadas com a consulta**).
    """
    if destino.suffix.lower() == ".pdf":
        return pdf_ja_baixado(destino)
    try:
        info = destino.stat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size > 0


def baixar_pdf(destino: Path, pedir: Callable[[], bytes]) -> str:
    """O caminho de ``destino``, com o PDF que ``pedir`` devolve gravado nele, se ainda não estiver lá.

    O PDF que já está no destino (:func:`pdf_ja_baixado`) volta sem chamar
    ``pedir``, sem pedido nem espera; o arquivo vazio ou que não começa com
    :data:`INICIO_DO_PDF` (uma página HTML) é baixado de novo. ``pedir`` faz
    o pedido e confere a resposta, levantando a :class:`RespostaSemPdfError`
    do raspador quando ela não é PDF.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da gravação (:func:`gravar_arquivo`).
    """
    if not pdf_ja_baixado(destino):
        gravar_arquivo(pedir(), destino)
    return str(destino)


class RespostaSemPdfError(ErroComMotivo):
    """Base de "o servidor respondeu ao pedido de PDF com outra coisa"; nada é gravado.

    Cada raspador levanta a sua subclasse, com o nome público e a mensagem
    dele (``DocumentoNaoPdfError`` do eSAJ, ``InteiroTeorIndisponivelError``
    do TSE e do STM); ``except RespostaSemPdfError`` pega todas. No lote, a
    linha sai com o ``motivo`` da classe, :data:`~juscraper.core.failures.MOTIVO_NAO_PDF`.
    A recusa passageira (o ``LimiteDeRequisicoesError`` do TSE, ``limite_de_requisicoes``)
    não é resposta sem PDF e fica fora desta base.
    """

    motivo = MOTIVO_NAO_PDF


class ErroDeGravacaoError(OSError, ErroQueEncerra):
    """O ``OSError`` de :func:`gravar_arquivo`, com os mesmos ``errno``, mensagem e arquivo.

    Separa a falha de disco dos outros ``OSError`` de um download (as exceções
    do ``requests`` também herdam dele), para os lotes que a convertem em
    linha com :data:`~juscraper.core.failures.MOTIVO_ERRO_DE_GRAVACAO`, o
    ``motivo`` da classe. O erro original fica em ``__cause__``.
    """

    motivo = MOTIVO_ERRO_DE_GRAVACAO


def temporario(destino: Path) -> Path:
    """O arquivo temporário em que :func:`gravar_arquivo` grava antes de renomear para ``destino``: o nome com ``.tmp``.

    Acrescenta ao nome, em vez de trocar a extensão: ``a.parquet`` e
    ``a.json`` têm cada um o seu temporário, e o nome com pontos e sem
    extensão (um CNJ) não perde o último segmento. Toda gravação por
    temporário renomeado do pacote passa por aqui
    (``test_temporario_so_pelo_helper``).
    """
    return destino.with_name(f"{destino.name}.tmp")


def gravar_arquivo(conteudo: bytes, destino: Path) -> Path:
    """Grava ``conteudo`` em ``destino`` por arquivo temporário renomeado.

    Um erro no meio (disco cheio, sem permissão) ou a interrupção
    (``KeyboardInterrupt``) não deixa arquivo truncado nem apaga o que já
    estava em ``destino``; o temporário é apagado. Cria as pastas de
    ``destino`` que faltam.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da criação das pastas ou da gravação.
    """
    provisorio = temporario(destino)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        provisorio.write_bytes(conteudo)
        provisorio.replace(destino)
    except OSError as exc:
        raise erro_de_gravacao(exc) from exc
    finally:  # depois da troca, o temporário já não existe
        with contextlib.suppress(OSError):
            provisorio.unlink(missing_ok=True)
    return destino


def gravar_textos(destinos: dict[Path, str]) -> None:
    """Grava cada texto no seu destino, em UTF-8: todos ou nenhum.

    Todos os temporários (:func:`temporario`) são
    gravados antes da primeira renomeação: um erro de disco no segundo não
    deixa o primeiro com o nome final, lido depois como o conjunto inteiro.
    Cria as pastas que faltam.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da criação das pastas, da gravação
            ou da renomeação; os temporários são apagados, também na
            interrupção.
    """
    temporarios = {destino: temporario(destino) for destino in destinos}
    try:
        for destino, texto in destinos.items():
            destino.parent.mkdir(parents=True, exist_ok=True)
            temporarios[destino].write_text(texto, encoding="utf-8")
        for destino, provisorio in temporarios.items():
            provisorio.replace(destino)
    except OSError as exc:
        raise erro_de_gravacao(exc) from exc
    finally:  # depois das trocas, os temporários já não existem
        for provisorio in temporarios.values():
            with contextlib.suppress(OSError):
                provisorio.unlink(missing_ok=True)


def erro_de_gravacao(exc: OSError) -> ErroDeGravacaoError:
    """O :class:`ErroDeGravacaoError` com o ``errno``, a mensagem e o arquivo de ``exc``; levantar ``from exc``."""
    if exc.errno is None:
        erro = ErroDeGravacaoError(*exc.args)
        if exc.filename is not None:  # atribuir None mudaria a mensagem para "[Errno None] None: None"
            erro.filename, erro.filename2 = exc.filename, exc.filename2
        return erro
    # Os cinco campos do ``OSError``: ``args`` não traz o arquivo, que entra na
    # mensagem, e no Windows o ``winerror`` a faz sair como a do original
    # (``[WinError 5]``, e não ``[Errno 13]``).
    return ErroDeGravacaoError(exc.errno, exc.strerror, exc.filename, getattr(exc, "winerror", None), exc.filename2)
