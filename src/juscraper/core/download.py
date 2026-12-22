"""Funções auxiliares de download: o cabeçalho do PDF e a gravação em disco.

Todo download de PDF passa por :func:`baixar_pdf` (o PDF que já está no
destino não é pedido de novo), confere o corpo por :func:`tem_cabecalho_pdf`,
levanta uma subclasse de :class:`RespostaSemPdfError` quando o corpo não é PDF
e grava por :func:`gravar_arquivo`. As peças baixadas com a consulta
(:func:`juscraper.core.pecas.baixar_pecas`), PDF ou não, conferem o destino
por :func:`arquivo_ja_baixado`. Ver ``docs/_dev/falhas.md`` > **Download de PDF**.
"""
from __future__ import annotations

import contextlib
import re
import stat
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from juscraper.core.exceptions import TRECHO_DO_CORPO
from juscraper.core.failures import MOTIVO_ERRO_DE_GRAVACAO, MOTIVO_NAO_PDF, ErroComMotivo, ErroQueEncerra
from juscraper.core.html import decodificar_html
from juscraper.core.parse_utils import clean_html

if TYPE_CHECKING:
    import requests

INICIO_DO_PDF = b"%PDF-"
"""O cabeçalho com que todo PDF começa (``%PDF-1.4``, ``%PDF-1.7``)."""


MARCA_DO_CAS = b"casChecked=true"
"""Marca da página do CAS no lugar do PDF (TJSP e TJMS, ``cjsg/getArquivo.do`` sem ``casChecked``, #714, #1114).

A página carrega ``sajcas/verificarLogin.js``, mas o cabeçalho de toda página
do eSAJ também: a marca é o link de volta, que só ela traz.
"""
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
"""Marca no corpo e diagnóstico (o que a página é e o que fazer) das páginas que um portal serve no lugar do PDF.

:func:`mensagem_sem_pdf` as reconhece; cada uma tem sample real em ``tests/core/test_download.py``, gravado
pela captura com a mesma marca (``PaginaNoLugarDoPdf`` em ``tests/fixtures/capture/_util.py``).
"""

_TITULO = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_COMENTARIOS_INICIAIS = re.compile(r"^(?:\s*<!--.*?-->)+", re.DOTALL)


def mensagem_sem_pdf(origem: str, resposta: requests.Response) -> str:
    """A mensagem do erro de resposta sem PDF, que diz o que veio no lugar dele.

    A página conhecida (:data:`PAGINAS_NO_LUGAR_DO_PDF`) sai com o diagnóstico
    dela. As outras, com o ``<title>`` ou, sem título, o começo do corpo, sem os
    comentários HTML iniciais (o ``<!-- Nodo 5 -->`` do eSAJ), com os espaços
    juntados e cortado em :data:`~juscraper.core.exceptions.TRECHO_DO_CORPO`
    caracteres.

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
    (no ``_trf``, só pelo endereço final; ver ``docs/_dev/falhas.md`` > **Peças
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
