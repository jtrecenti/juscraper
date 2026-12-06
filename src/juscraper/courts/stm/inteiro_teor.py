"""Download do inteiro teor dos acórdãos do STM.

A coluna ``url_inteiro_teor`` do ``cjsg`` aponta para dois endereços, e os
dois devolvem o PDF direto: o visualizador do eproc, nos acórdãos recentes, e
a pasta de PDFs em ``www2.stm.jus.br``, nos antigos. Em 45 dos 22.848
acórdãos com inteiro teor (coleta de 05/12/2026), o portal publica o endereço
de ``www2`` sem a barra entre a pasta e o arquivo
(``.../01.000014501.0000145.pdf``), que dá 404; :func:`url_corrigida` repõe
a barra antes do pedido.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import requests

from ...core.exceptions import _RecriaSemInit
from ...core.failures import MOTIVO_ENTRADA_INVALIDA, MOTIVO_NAO_PDF, ErroComMotivo

_HOST_EPROC = "eproc2g.stm.jus.br"
_HOST_WWW2 = "www2.stm.jus.br"
_CAMINHO_DO_EPROC = "/eproc_2g_prod/externo_controlador.php"
_UUID = re.compile(r"[0-9a-fA-F]+")
# ``/pesquisa/acordao/<ano>/<classe>/<id>/<arquivo>.pdf``; a pasta ``<id>`` falta em alguns.
_PDF_DO_WWW2 = re.compile(r"/pesquisa/acordao/(\d{4})/(\d+)/(?:\w[\w.\-]*/)?(\w[\w.\-]*\.pdf)")
# A pasta colada ao arquivo de mesmo nome: ``/01.0000145`` + ``01.0000145.pdf``.
_SEM_BARRA = re.compile(r"/(\d{2}\.\d{7})(\1\.pdf)$")
_INICIO_DO_PDF = b"%PDF-"


class InteiroTeorIndisponivelError(_RecriaSemInit, ErroComMotivo):
    """O portal respondeu, mas não entregou o PDF do inteiro teor; nada é gravado.

    No lote, a linha sai com ``motivo_falha`` ``nao_pdf``.

    Attributes:
        url: Endereço pedido.
    """

    motivo = MOTIVO_NAO_PDF

    def __init__(self, url: str, mensagem: str) -> None:
        """Guarda o endereço e prefixa a mensagem com ele."""
        self.url = url
        super().__init__(f"Inteiro teor {url}: {mensagem}")


class EnderecoInvalidoError(ValueError, ErroComMotivo):
    """``url_inteiro_teor`` fora dos dois formatos que o ``cjsg`` devolve; nada é pedido.

    É ``ValueError``; no lote, a linha sai com ``motivo_falha`` ``entrada_invalida``.
    """

    motivo = MOTIVO_ENTRADA_INVALIDA


def url_corrigida(url: str) -> str:
    """O endereço com a barra que o portal às vezes tira entre a pasta e o arquivo de ``www2``.

    Examples: Exemplo
        >>> url_corrigida("https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.000014501.0000145.pdf")
        'https://www2.stm.jus.br/pesquisa/acordao/2005/510/01.0000145/01.0000145.pdf'
    """
    return _SEM_BARRA.sub(r"/\1/\2", url)


def endereco_e_nome(url_inteiro_teor: object) -> tuple[str, str]:
    """O endereço a pedir (com a barra reposta) e o nome do PDF; recusa o que não é inteiro teor do STM.

    No eproc, o nome é o ``uuid`` do acórdão. Em ``www2``, é o do arquivo
    precedido do ano e da classe do caminho, porque o mesmo nome de arquivo
    se repete em anos e classes diferentes.

    Raises:
        EnderecoInvalidoError: Se não for um dos dois formatos que o ``cjsg`` devolve.
    """
    if isinstance(url_inteiro_teor, str):
        url = url_corrigida(url_inteiro_teor.strip())
        partes = urlsplit(url)
        if partes.scheme == "https" and partes.netloc == _HOST_EPROC and partes.path == _CAMINHO_DO_EPROC:
            consulta = parse_qs(partes.query)
            uuids = consulta.get("uuid", [])
            if consulta.get("acao") == ["visualizar_acordao"] and len(uuids) == 1 and _UUID.fullmatch(uuids[0]):
                return url, f"{uuids[0]}.pdf"
        if partes.scheme == "https" and partes.netloc == _HOST_WWW2 and not partes.query:
            pdf = _PDF_DO_WWW2.fullmatch(partes.path)
            if pdf:
                return url, "_".join(pdf.groups())
    raise EnderecoInvalidoError(
        "STM: url_inteiro_teor deve ser um endereço da coluna 'url_inteiro_teor' do cjsg "
        f"(https://{_HOST_EPROC}{_CAMINHO_DO_EPROC}?acao=visualizar_acordao&uuid=... ou "
        f"https://{_HOST_WWW2}/pesquisa/acordao/<ano>/<classe>/.../<arquivo>.pdf), "
        f"recebido {url_inteiro_teor!r}."
    )


def pdf_ja_baixado(destino: Path) -> bool:
    """Se ``destino`` já é um PDF: existe e começa com ``%PDF-``.

    O arquivo vazio, truncado antes do cabeçalho ou ilegível conta como não
    baixado, e o download é refeito. O PDF cortado no meio passaria, mas
    :func:`~juscraper.core.download.gravar_arquivo` não o deixa no destino.
    """
    try:
        with destino.open("rb") as arquivo:
            return arquivo.read(len(_INICIO_DO_PDF)) == _INICIO_DO_PDF
    except OSError:
        return False


def pdf_da_resposta(resposta: requests.Response, url: str) -> bytes:
    """O PDF do inteiro teor em ``resposta``: o corpo tem de começar com ``%PDF-``.

    Raises:
        InteiroTeorIndisponivelError: Quando a resposta não é um PDF.
    """
    if resposta.content.startswith(_INICIO_DO_PDF):
        return resposta.content
    inicio = resposta.content[:200].decode("utf-8", "replace").strip()
    raise InteiroTeorIndisponivelError(
        url, f"o STM respondeu {resposta.headers.get('Content-Type')!r} sem PDF ({inicio!r}); nada foi gravado."
    )
