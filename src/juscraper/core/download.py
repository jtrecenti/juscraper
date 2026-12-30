"""Funções auxiliares de download: o cabeçalho do PDF e a gravação em disco.

O documento passa por :func:`baixar_arquivo`, ou por :func:`baixar_com_extensao`
quando só a resposta diz a extensão; os dois conferem o destino antes do pedido
e gravam por :func:`gravar_arquivo`. Nenhum raspador confere o ``%PDF-`` por
conta própria.
"""
from __future__ import annotations

import contextlib
import re
import stat
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from juscraper.common.texto import clean_html
from juscraper.core.exceptions import TRECHO_DO_CORPO
from juscraper.core.failures import MOTIVO_ERRO_DE_GRAVACAO, MOTIVO_NAO_PDF, ErroComMotivo, ErroQueEncerra
from juscraper.core.html import decodificar_html

if TYPE_CHECKING:
    import requests

COLUNA_CAMINHO_INTEIRO_TEOR = "caminho_inteiro_teor"
"""Coluna do caminho do inteiro teor baixado (STM, TJRR, TSE)."""
COLUNA_CAMINHO_ACORDAO = "caminho_acordao"
"""Coluna do caminho do acórdão baixado (eSAJ, STF, TJBA, TJGO, TJMG, TJPB, TJPI, TJPR, TJRJ, TJSC, TJTO, TRF3)."""
COLUNA_CAMINHO_SENTENCA = "caminho_sentenca"
"""Coluna do caminho da sentença baixada (eSAJ, TJMG)."""

INICIO_DO_PDF = b"%PDF-"
"""O cabeçalho com que todo PDF começa (``%PDF-1.4``, ``%PDF-1.7``)."""


MARCA_DO_CAS = b"casChecked=true"
"""Marca da página do CAS no lugar do PDF (eSAJ, ``cjsg/getArquivo.do``): o link de volta, que só ela traz."""
MARCA_DO_RECAPTCHA = b'class="g-recaptcha"'
"""Marca da página do reCAPTCHA no lugar do PDF (TJAC, ``cjsg/getArquivo.do``)."""

PAGINAS_NO_LUGAR_DO_PDF: dict[bytes, str] = {
    MARCA_DO_CAS: (
        "o eSAJ desviou para a conferência de login do CAS (sajcas/verificarLogin.js), que manda "
        "quem não está logado de volta à mesma URL com casChecked=true. Se o pedido já levava esse "
        "parâmetro (o juscraper o manda no cjsg/getArquivo.do), ele deixou de valer; se não levava, "
        "esta rota passou a pedir a conferência. Pedir de novo traz a mesma página: atualize o "
        "juscraper ou abra uma issue com o código do documento"
    ),
    MARCA_DO_RECAPTCHA: (
        "o portal pediu um reCAPTCHA (página com o widget g-recaptcha), que o juscraper não resolve; "
        "tente mais tarde ou abra o documento no navegador"
    ),
}
"""Marca no corpo e diagnóstico das páginas que um portal serve no lugar do PDF; ver :func:`mensagem_sem_pdf`."""

_TITULO = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_COMENTARIOS_INICIAIS = re.compile(r"^(?:\s*<!--.*?-->)+", re.DOTALL)


def mensagem_sem_pdf(origem: str, resposta: requests.Response) -> str:
    """A mensagem do erro de resposta sem PDF, que diz o que veio no lugar dele.

    A página conhecida (:data:`PAGINAS_NO_LUGAR_DO_PDF`) sai com o diagnóstico
    dela; as outras, com o ``<title>`` ou o começo do corpo.

    Args:
        origem: Quem respondeu, no começo da mensagem (``"getArquivo.do"``, ``"o TSE"``).
        resposta: A resposta sem PDF.
    """
    tipo = resposta.headers.get("Content-Type")
    for marca, diagnostico in PAGINAS_NO_LUGAR_DO_PDF.items():
        if marca in resposta.content:
            return f"{origem} respondeu {tipo!r} sem PDF: {diagnostico}; nada foi gravado."
    inicio = decodificar_html(resposta.content)[:4096]
    titulo = _TITULO.search(inicio)
    descricao = clean_html(titulo.group(1)) if titulo else ""
    if not descricao:  # sem título, ou com o título vazio
        descricao = " ".join(_COMENTARIOS_INICIAIS.sub("", inicio).split())
    return f"{origem} respondeu {tipo!r} sem PDF ({descricao[:TRECHO_DO_CORPO]!r}); nada foi gravado."


def tem_cabecalho_pdf(conteudo: bytes, inicio: int = 0) -> bool:
    """Se ``conteudo`` traz o cabeçalho do PDF (:data:`INICIO_DO_PDF`) na posição ``inicio``.

    Examples: Exemplo
        >>> tem_cabecalho_pdf(b"%PDF-1.7 ...")
        True
        >>> tem_cabecalho_pdf(b"<html>Arquivo nao localizado</html>")
        False
    """
    return conteudo.startswith(INICIO_DO_PDF, inicio)


def pdf_ja_baixado(destino: Path) -> bool:
    """Se ``destino`` já é um PDF: existe e começa com :data:`INICIO_DO_PDF`; vazio ou ilegível não conta."""
    try:
        with destino.open("rb") as arquivo:
            return tem_cabecalho_pdf(arquivo.read(len(INICIO_DO_PDF)))
    except OSError:
        return False


def arquivo_ja_baixado(destino: Path) -> bool:
    """Se ``destino`` já tem o arquivo: o ``.pdf`` por :func:`pdf_ja_baixado`; outro, se não está vazio."""
    if destino.suffix.lower() == ".pdf":
        return pdf_ja_baixado(destino)
    try:
        info = destino.stat()
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode) and info.st_size > 0


def baixar_arquivo(destino: Path, pedir: Callable[[], bytes]) -> str:
    """O caminho de ``destino``, com o que ``pedir`` devolve gravado nele, se ainda não estiver lá.

    O arquivo que já está no destino (:func:`arquivo_ja_baixado`) volta sem
    chamar ``pedir``. ``pedir`` faz o pedido, com a pausa, e levanta o erro do
    raspador quando a resposta não é o documento (no PDF, a
    :class:`RespostaSemPdfError`): nada é gravado.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da gravação (:func:`gravar_arquivo`).
    """
    if not arquivo_ja_baixado(destino):
        gravar_arquivo(pedir(), destino)
    return str(destino)


def baixar_com_extensao(
    pasta: Path, nome: str, extensoes: tuple[str, ...], pedir: Callable[[], tuple[bytes, str]]
) -> str:
    """:func:`baixar_arquivo` do documento cuja extensão só a resposta diz.

    Procura em ``pasta`` o ``nome`` com cada uma das ``extensoes``, nesta
    ordem; sem nenhum, ``pedir`` devolve o conteúdo e a extensão dele.

    Raises:
        ErroDeGravacaoError: O ``OSError`` da gravação (:func:`gravar_arquivo`).
    """
    for extensao in extensoes:
        if arquivo_ja_baixado(destino := pasta / f"{nome}{extensao}"):
            return str(destino)
    conteudo, extensao = pedir()
    return str(gravar_arquivo(conteudo, pasta / f"{nome}{extensao}"))


class RespostaSemPdfError(ErroComMotivo):
    """Base de "o servidor respondeu ao pedido de PDF com outra coisa"; nada é gravado.

    Cada raspador levanta a sua subclasse (``DocumentoNaoPdfError`` do eSAJ,
    ``InteiroTeorIndisponivelError`` do TSE e do STM); ``except
    RespostaSemPdfError`` pega todas. No lote, a linha sai com
    :data:`~juscraper.core.failures.MOTIVO_NAO_PDF`.
    """

    motivo = MOTIVO_NAO_PDF


class ErroDeGravacaoError(OSError, ErroQueEncerra):
    """O ``OSError`` de :func:`gravar_arquivo`, com os mesmos ``errno``, mensagem e arquivo.

    Separa a falha de disco dos outros ``OSError`` de um download (os do
    ``requests`` também herdam dele); no lote, a linha sai com
    :data:`~juscraper.core.failures.MOTIVO_ERRO_DE_GRAVACAO`. O erro original
    fica em ``__cause__``.
    """

    motivo = MOTIVO_ERRO_DE_GRAVACAO


def temporario(destino: Path) -> Path:
    """O temporário de ``destino`` para gravar e renomear: o nome inteiro mais ``.tmp`` (não troca a extensão)."""
    return destino.with_name(f"{destino.name}.tmp")


def gravar_arquivo(conteudo: bytes, destino: Path) -> Path:
    """Grava ``conteudo`` em ``destino`` por arquivo temporário renomeado.

    Um erro ou interrupção no meio não deixa arquivo truncado nem apaga o que
    já estava em ``destino``. Cria as pastas que faltam.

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

    Todos os temporários são gravados antes da primeira renomeação. Cria as
    pastas que faltam.

    Raises:
        ErroDeGravacaoError: O ``OSError`` das pastas, da gravação ou da renomeação.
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
