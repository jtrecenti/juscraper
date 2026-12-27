"""PDF do inteiro teor dos acórdãos do STF, pelo endereço da coluna ``inteiro_teor_url`` da busca.

O portal (``obterInteiroTeor.asp``) redireciona para o servidor de PDFs dos
autos (:data:`~juscraper.courts.stf.pecas.HOST_DOS_AUTOS`), que fica atrás do
AWS WAF e aceita o cookie obtido para as peças (27/12/2026).

O endereço dos acórdãos recentes leva o id do documento. O dos antigos leva só
o número e a classe do processo: os acórdãos de mesma classe no mesmo processo
têm o mesmo endereço, e o portal responde sempre o PDF de um deles.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, urlsplit

from juscraper.common.avisos import avisar
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import EXEMPLOS_NO_AVISO, EntradaInvalidaError

if TYPE_CHECKING:
    import pandas as pd
    import requests

_ENDERECO = ("https", "portal.stf.jus.br", "/jurisprudencia/obterInteiroTeor.asp")
# O nome do PDF, pelos parâmetros que o endereço traz. A subclasse é um código, que sozinho se confundiria com o número.
_NOME_DO_PDF = {
    frozenset({"idDocumento"}): "{idDocumento}.pdf",
    frozenset({"classe", "numero"}): "{classe}_{numero}.pdf",
    frozenset({"subclasse", "numero"}): "subclasse-{subclasse}_{numero}.pdf",
}
_FORA_DO_NOME = re.compile(r"[^\w-]+")


class AcordaoIndisponivelError(_RecriaSemInit, RespostaSemPdfError):
    """O STF respondeu sem o PDF do acórdão; nada é gravado, e no lote a linha sai ``nao_pdf``."""

    def __init__(self, url: str, mensagem: str) -> None:
        """Guarda o endereço e prefixa a mensagem com ele."""
        self.url = url
        super().__init__(f"Acórdão {url}: {mensagem}")


def endereco_e_nome(inteiro_teor_url: object) -> tuple[str, str]:
    """O endereço a pedir e o nome do PDF.

    Raises:
        EntradaInvalidaError: Não é o endereço de um acórdão, como a célula vazia ou o de uma monocrática.

    Examples: Exemplo
        >>> base = "https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp"
        >>> endereco_e_nome(f"{base}?numero=312&classe=ACO-AgR")[1]
        'ACO-AgR_312.pdf'
        >>> endereco_e_nome(f"{base}?idDocumento=784815439")[1]
        '784815439.pdf'
    """
    url = inteiro_teor_url.strip() if isinstance(inteiro_teor_url, str) else ""
    partes = urlsplit(url)
    pares = parse_qsl(partes.query)
    consulta = {nome: _FORA_DO_NOME.sub("-", valor) for nome, valor in pares}
    nome_do_pdf = _NOME_DO_PDF.get(frozenset(consulta))
    do_portal = (partes.scheme, partes.netloc, partes.path) == _ENDERECO
    if do_portal and nome_do_pdf and len(pares) == len(consulta):
        return url, nome_do_pdf.format(**consulta)
    raise EntradaInvalidaError(
        "STF: inteiro_teor_url deve ser um endereço de acórdão da coluna 'inteiro_teor_url' do listar_decisoes "
        f"({'://'.join(_ENDERECO[:2])}{_ENDERECO[2]}?...), recebido {inteiro_teor_url!r}. O texto das monocráticas "
        "está na coluna 'decisao_texto'."
    )


def pdf_da_resposta(resposta: requests.Response, url: str) -> bytes:
    """O PDF do acórdão em ``resposta``.

    Raises:
        AcordaoIndisponivelError: A resposta não é um PDF.
    """
    if tem_cabecalho_pdf(resposta.content):
        return resposta.content
    raise AcordaoIndisponivelError(url, mensagem_sem_pdf("o STF", resposta))


def avisar_enderecos_repetidos(decisoes: pd.DataFrame) -> None:
    """Avisa dos acórdãos diferentes da tabela que têm o mesmo endereço, e por isso recebem o mesmo PDF.

    Os acórdãos se distinguem pela coluna ``id`` da busca; sem ela, nada é conferido.
    """
    if not {"id", "inteiro_teor_url"} <= set(decisoes.columns):
        return
    distintos = decisoes.dropna(subset=["id", "inteiro_teor_url"]).drop_duplicates(["id", "inteiro_teor_url"])
    repetidos = distintos[distintos.duplicated("inteiro_teor_url", keep=False)]
    if repetidos.empty:
        return
    exemplos = [urlsplit(url).query for url in repetidos["inteiro_teor_url"].unique()[:EXEMPLOS_NO_AVISO]]
    avisar(
        f"STFScraper.baixar_acordaos: {len(repetidos)} acórdãos dividem o endereço do PDF com outro do mesmo processo "
        f"({', '.join(exemplos)}), e o STF responde o mesmo PDF para todos. Confira a data do julgamento na primeira "
        "página: o PDF é de um deles só."
    )
