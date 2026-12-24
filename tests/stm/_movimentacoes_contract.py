"""O que outros testes usam de ``test_movimentacoes_contract.py``, fora dele para não os acoplar."""

import responses
from responses.matchers import query_param_matcher

from juscraper.courts.stm.download import build_modal_params
from juscraper.courts.stm.movimentacoes_download import MODAL_URL
from tests._helpers import load_sample

COM_DOCUMENTO = "a7fc40acdc77117f9b4b94aad657d928"
COMPLEMENTO_E_DOCUMENTO = "6311bbae5cc48a9c47d54d1cd860e405"


def registrar_movimentacoes(
    id_processo: str, sample: str | None = None, *, body: str | bytes | None = None, status: int = 200
) -> None:
    """Registra a resposta do modal para ``id_processo``; registrada duas vezes, sai na ordem."""
    responses.add(
        responses.GET,
        MODAL_URL,
        body=load_sample("stm", f"movimentacoes/{sample}") if sample is not None else (body or ""),
        status=status,
        content_type="text/html; charset=UTF-8",
        match=[query_param_matcher(build_modal_params("feitos", id_processo, "movimentacoes"))],
    )
