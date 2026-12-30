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
from urllib.parse import parse_qsl
from zlib import crc32

from juscraper.common.avisos import avisar
from juscraper.core.download import RespostaSemPdfError, mensagem_sem_pdf, tem_cabecalho_pdf
from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import EntradaInvalidaError, exemplos_do_aviso

if TYPE_CHECKING:
    import pandas as pd
    import requests

_ENDERECO = "https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?"
# O nome do PDF, pelos parâmetros que o endereço traz. A subclasse é um código, que sozinho se confundiria com o número.
_NOME_DO_PDF = {
    frozenset({"idDocumento"}): "{idDocumento}",
    frozenset({"classe", "numero"}): "{classe}_{numero}",
    frozenset({"subclasse", "numero"}): "subclasse-{subclasse}_{numero}",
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
    if url.startswith(_ENDERECO):
        consulta = url.removeprefix(_ENDERECO)
        pares = parse_qsl(consulta)
        parametros = dict(pares)
        nome = _NOME_DO_PDF.get(frozenset(parametros))
        if nome and len(pares) == len(parametros):
            original = nome.format(**parametros)
            limpo = _FORA_DO_NOME.sub("-", original)
            # Dois endereços que só diferem no que o nome não guarda não podem dividir o arquivo, nem o "RE" e o "re"
            # do índice, em disco que não separa maiúsculas.
            unico = limpo == original and not parametros.get("classe", "").islower()
            sufixo = "" if unico else f"-{crc32(consulta.encode()):08x}"
            return url, f"{limpo}{sufixo}.pdf"
    raise EntradaInvalidaError(
        "STF: inteiro_teor_url deve ser um endereço de acórdão da coluna 'inteiro_teor_url' do listar_decisoes "
        f"({_ENDERECO}...), recebido {inteiro_teor_url!r}. O texto das monocráticas está na coluna 'decisao_texto'."
    )


def _consulta_do_acordao(inteiro_teor_url: object) -> str | None:
    """O que identifica o acórdão no endereço; ``None`` se não é o endereço de um."""
    try:
        return endereco_e_nome(inteiro_teor_url)[0].removeprefix(_ENDERECO)
    except EntradaInvalidaError:
        return None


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
    acordaos = decisoes[["id"]].assign(consulta=decisoes["inteiro_teor_url"].map(_consulta_do_acordao))
    distintos = acordaos.dropna().drop_duplicates()
    repetidos = distintos.loc[distintos.duplicated("consulta", keep=False), "consulta"]
    if repetidos.empty:
        return
    exemplos = exemplos_do_aviso(repetidos.unique().tolist())
    avisar(
        f"STFScraper.baixar_acordaos: {len(repetidos)} acórdãos dividem o endereço do PDF com outro do mesmo processo "
        f"({', '.join(exemplos)}), e o STF responde o mesmo PDF para todos. Confira a data do julgamento na primeira "
        "página: o PDF é de um deles só."
    )
