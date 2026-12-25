"""O que os testes das buscas de decisões do TJMG (monocráticas, turmas, sentenças) usam em comum."""
from __future__ import annotations

import responses

from juscraper.courts.tjmg.decisoes import ACERVOS
from tests._helpers import load_sample_bytes, query_param_subset_matcher
from tests.tjmg._helpers import BASE

# O primeiro arquivo de ``cjpg/sentencas_page_01.html`` e um das turmas recursais do PJe, de ``cjsg/``.
ID_SENTENCA = "1-330900240-dab3d0f5b29bb56a4cb36609551e5b30"
ID_PJE = "649065b0269460ab107b129990dbf89c3b8d0062"
HTML = b"<html><body><p>Senten\xe7a fict\xedcia</p></body></html>"
ERRO_DO_SERVIDOR = b"java.lang.NullPointerException"


def add_pagina(base: str, pagina: int, sample: str, status: int = 200, **consulta: str) -> None:
    """A página ``pagina`` (1-based) da lista de ``base``, só para a query string que contém ``consulta``."""
    responses.add(
        responses.GET,
        f"{BASE}/{ACERVOS[base].rota}",
        body=load_sample_bytes("tjmg", sample) if status == 200 else b"",
        status=status,
        content_type="text/html;charset=ISO-8859-1",
        match=[query_param_subset_matcher({"pg": str(pagina - 1), **consulta})],
    )


def registrar_arquivo(id_documento: str, corpo: bytes = HTML, tipo: str | None = "text/html;name=x.html") -> None:
    """A rota do arquivo de ``id_documento``; ``tipo`` ``None`` é a resposta sem ``Content-Type``."""
    if "-" in id_documento:
        sistema, codigo, resumo = id_documento.split("-")
        rota, params = "downloadArquivo.do", {
            "sistemaOrigem": sistema, "codigoArquivo": codigo, "hashArquivo": resumo,
        }
    else:
        rota, params = "downloadDocumentoPJe.do", {"numero": id_documento}
    responses.add(
        responses.GET, f"{BASE}/{rota}", body=corpo, content_type=tipo, match=[query_param_subset_matcher(params)]
    )
