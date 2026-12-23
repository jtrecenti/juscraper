"""O que os contratos de inteiro teor do TSE usam em comum."""
import responses

from juscraper.courts.tse.download import INTEIRO_TEOR_URL
from tests._helpers import load_sample_bytes

PDF_PURO = load_sample_bytes("tse", "inteiro_teor/pdf_puro.bin")
TEXTO = "text/plain;charset=UTF-8"


def _registrar(codigo: str, corpo: bytes, content_type: str = "application/pdf") -> None:
    responses.add(responses.GET, f"{INTEIRO_TEOR_URL}/{codigo}", body=corpo, content_type=content_type)
