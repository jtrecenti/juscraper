"""O que outros testes usam de ``test_acordao_retomada_contract.py``, fora dele para não os acoplar."""

from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._amostras_de_falha import levantar
from tests._helpers import PDF_FALSO, LoteRetomavel
from tests.tjms._acordao_contract import CD_FORO, GET_ARQUIVO, _cjsg


def _registrar(cd_acordao, body=PDF_FALSO, content_type="application/pdf;charset=UTF-8"):
    """O PDF do acórdão; com uma exceção no ``body``, o pedido dele a levanta."""
    match = [query_param_matcher({"cdAcordao": cd_acordao, "cdForo": CD_FORO, "casChecked": "true"})]
    if isinstance(body, BaseException):
        responses.add_callback(responses.GET, GET_ARQUIVO, callback=levantar(body), match=match)
    else:
        responses.add(responses.GET, GET_ARQUIVO, body=body, content_type=content_type, match=match)


def _pedidos() -> list[str]:
    return [parse_qs(urlparse(str(chamada.request.url)).query)["cdAcordao"][0] for chamada in responses.calls]


def _cjsg_com_quatro_acordaos():
    """As duas linhas reais do cjsg, duas vezes, com códigos distintos: quatro acórdãos."""
    linhas = pd.concat([_cjsg(), _cjsg()], ignore_index=True)
    return linhas.assign(cd_acordao=[f"{codigo}{n}" for n, codigo in enumerate(linhas.cd_acordao)])


def lote_retomavel(tmp_path: Path, _mocker) -> LoteRetomavel:
    """O ``baixar_acordaos`` no contrato compartilhado da retomada por item (``tests/test_retomada_contract.py``).

    Os itens são os códigos dos acórdãos; a tabela do cjsg vai com as linhas na ordem deles.
    """
    tjms = jus.scraper("tjms", download_path=str(tmp_path / "pdfs"))
    por_codigo = _cjsg_com_quatro_acordaos().set_index("cd_acordao", drop=False)

    def consultar(codigos: list[str], pasta: Path | None) -> pd.DataFrame:
        return tjms.baixar_acordaos(por_codigo.loc[codigos].reset_index(drop=True), retomada=pasta)

    def conferir(lida: pd.DataFrame) -> None:
        assert all(Path(caminho).read_bytes() == PDF_FALSO for caminho in lida["caminho_acordao"])

    return LoteRetomavel(
        por_codigo.index.tolist(),
        _registrar,
        _pedidos,
        consultar,
        recusa="linhas",
        conferir=conferir,
        chave="cd_acordao",
    )
