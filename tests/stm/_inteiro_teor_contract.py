"""O que outros testes usam de ``test_inteiro_teor_contract.py``, fora dele para não os acoplar."""

import pandas as pd
import responses

PDF = b"%PDF-1.4\n%\xc7\xec\x8f\xa2\n1 0 obj\nendobj\n%%EOF\n"

UUID = "cbb3c68a2a6c472eef9576d05988cef88459cc90295cd7a818e1b04802c93d21"

# Os formatos da coluna ``url_inteiro_teor`` do cjsg.
URL_EPROC = f"https://eproc2g.stm.jus.br/eproc_2g_prod/externo_controlador.php?acao=visualizar_acordao&uuid={UUID}"


def registrar_pdf(url: str) -> None:
    responses.add(responses.GET, url, body=PDF, content_type="application/pdf")


def tabela_cjsg(*urls: object) -> pd.DataFrame:
    return pd.DataFrame({"processo": [f"p{i}" for i in range(len(urls))], "url_inteiro_teor": list(urls)})
