"""Mede como o PDPJ e o JusBR respondem ao que não existe e à entrada inválida, com token real.

Da raiz do repositório, no Mac ou noutra máquina de IP residencial::

    uv run --extra dev --extra navegador python -m tests.fixtures.capture.pdpj_ausencia

Sem token válido em cache, abre o login do gov.br no Chrome (``auth_govbr``). Faz cerca de 40 pedidos, com 3 s
entre os de um mesmo raspador e os dois raspadores em paralelo (hosts diferentes): pouco mais de um minuto. Não
grava arquivo: imprime uma tabela Markdown para a issue ou o PR, com ``<CNJ real>`` e ``<id real>`` no lugar dos
valores, só o tamanho das respostas 200 e nunca o token. Os pedidos saem das funções ``fetch_*`` dos raspadores.
Sem 200 nos pedidos de controle, o resto da tabela não vale.
"""
from __future__ import annotations

import contextlib
import re
import sys
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import requests

import juscraper as jus
from juscraper.aggregators.jusbr import download as jusbr
from juscraper.aggregators.jusbr.parse import uuid_do_href
from juscraper.aggregators.pdpj import download as pdpj
from juscraper.core.exceptions import InvalidJSONResponseError

PAUSA = 3.0
CNJ_INEXISTENTE = "00000017320238260100"
# Os processos públicos de ``tests/pdpj/test_pdpj_integration.py``.
PROCESSOS = ["10029886420194014100", "50211226520184036100", "10122143420204013300"]
ID_INEXISTENTE = str(uuid.uuid4())
IDS_MALFORMADOS = ["abc", "123456789"]

_CNJ = re.compile(r"\d{7}-?\d{2}\.?\d{4}\.?\d\.?\d{2}\.?\d{4}")


class Medicao:
    """Os pedidos de um raspador, um por vez, e as linhas da tabela."""

    def __init__(self, sessao: requests.Session) -> None:
        self.sessao = sessao
        self.linhas: list[str] = []
        self.ids_reais: set[str] = set()

    def pedir(self, caso: str, buscar: Callable[..., Any], *args: Any, auth: Any = None, **kwargs: Any) -> Any:
        """Faz o pedido de ``buscar`` (um ``fetch_*``), anota a resposta e devolve o JSON do 200, se houver."""
        respostas: list[requests.Response] = []

        def request_fn(metodo: str, url: str, *, perfil: str, **opcoes: Any) -> requests.Response:
            del perfil  # sem a política do raspador: um pedido só, e o status de erro não levanta
            time.sleep(PAUSA)
            respostas.append(self.sessao.request(metodo, url, timeout=60, auth=auth, **opcoes))
            return respostas[-1]

        try:
            with contextlib.suppress(InvalidJSONResponseError):  # o corpo de erro não tem a forma do 200
                buscar(request_fn, *args, **kwargs)
        except requests.RequestException as erro:
            self.linhas.append(f"| {caso} | | {type(erro).__name__} | |")
            return None
        resposta = respostas[-1]
        url = self._sem_dados(str(resposta.request.url))
        self.linhas.append(f"| {caso} | `{url}` | {resposta.status_code} | {self._corpo(resposta)} |")
        with contextlib.suppress(ValueError):
            return resposta.json() if resposta.ok else None
        return None

    def _corpo(self, resposta: requests.Response) -> str:
        if resposta.ok:
            return f"{len(resposta.content)} bytes"
        texto = self._sem_dados(" ".join(resposta.text[:300].split())).replace("|", "/")
        desafio = resposta.headers.get("www-authenticate")
        return f"`{texto}`" + (f"; `WWW-Authenticate: {self._sem_dados(desafio)}`" if desafio else "")

    def _sem_dados(self, texto: str) -> str:
        for id_real in self.ids_reais:
            texto = texto.replace(id_real, "<id real>")
        return _CNJ.sub(
            lambda achado: "<CNJ inexistente>" if re.sub(r"\D", "", achado[0]) == CNJ_INEXISTENTE else "<CNJ real>",
            texto,
        )


def _documentos_do_jusbr(dado: Any) -> Iterator[dict[str, Any]]:
    """Os metadados com ``hrefTexto`` e ``arquivo``, em qualquer nível dos detalhes."""
    if isinstance(dado, dict):
        if dado.get("hrefTexto") and dado.get("arquivo"):
            yield dado
        dado = list(dado.values())
    if isinstance(dado, list):
        for item in dado:
            yield from _documentos_do_jusbr(item)


def _medir_documento(
    medicao: Medicao, nome: str, buscar: Callable[..., Any], controle: tuple[str, str], base_url: str,
) -> None:
    """O pedido de ``controle`` (processo e documento reais) e os quatro casos de documento de um endpoint."""
    processo, documento = controle
    casos = [
        ("controle (200)", processo, documento),
        ("id inexistente no formato certo", processo, ID_INEXISTENTE),
        *((f"id malformado `{malformado}`", processo, malformado) for malformado in IDS_MALFORMADOS),
        ("documento real, CNJ inexistente", CNJ_INEXISTENTE, documento),
    ]
    for caso, cnj, id_documento in casos:
        medicao.pedir(f"{nome}: {caso}", lambda pedir, c=cnj, d=id_documento: buscar(pedir, c, d, base_url))


def medir_pdpj() -> list[str]:
    raspador = jus.scraper("pdpj")
    medicao = Medicao(raspador.session)
    base = raspador.BASE_URL
    processo = PROCESSOS[0]
    lista = medicao.pedir("PDPJ documentos: controle (200)", pdpj.fetch_processo_documentos, processo, base_url=base)
    documentos = [doc for doc in (lista or {}).get("documentos") or [] if doc.get("id")]
    medicao.ids_reais.update(doc["id"] for doc in documentos)
    com_arquivo = next((doc["id"] for doc in documentos if doc.get("arquivo")), None)
    sem_arquivo = next((doc["id"] for doc in documentos if not doc.get("arquivo")), None)
    if com_arquivo is None:
        return [*medicao.linhas, "| PDPJ: sem documento de controle; a medição parou | | | |"]

    def texto(pedir: Any, cnj: str, id_documento: str, base_url: str) -> str:
        return pdpj.fetch_documento_texto(pedir, cnj, id_documento, base_url=base_url)

    def binario(pedir: Any, cnj: str, id_documento: str, base_url: str) -> bytes:
        return pdpj.fetch_documento_binario(pedir, cnj, id_documento, base_url=base_url)

    _medir_documento(medicao, "PDPJ texto", texto, (processo, com_arquivo), base)
    _medir_documento(medicao, "PDPJ binário", binario, (processo, com_arquivo), base)
    if sem_arquivo is not None:
        medicao.pedir("PDPJ texto: documento sem arquivo", texto, processo, sem_arquivo, base)
    for nome, buscar in (
        ("existe", pdpj.fetch_processo_existe),
        ("detalhes", pdpj.fetch_processo_detalhes),
        ("documentos", pdpj.fetch_processo_documentos),
        ("movimentos", pdpj.fetch_processo_movimentos),
        ("partes", pdpj.fetch_processo_partes),
    ):
        medicao.pedir(f"PDPJ {nome}: CNJ inexistente", buscar, CNJ_INEXISTENTE, base_url=base)
    medicao.pedir(
        "PDPJ pesquisa: CNJ inexistente", pdpj.fetch_pesquisa, {"numeroProcesso": CNJ_INEXISTENTE}, base_url=base,
    )
    return medicao.linhas


def medir_jusbr() -> list[str]:
    raspador = jus.scraper("jusbr")
    medicao = Medicao(raspador.session)
    base = raspador.BASE_API_URL_V2
    controle: tuple[str, str] | None = None
    # A listagem devolve o processo e os detalhes falham? É o caso que faria do 401 mais que hipótese.
    for numero, cnj in enumerate(PROCESSOS, 1):
        lista = medicao.pedir(f"JusBR listagem: processo {numero} (200)", jusbr.fetch_process_list, cnj, base)
        for item in (lista or {}).get("content") or []:
            detalhes = medicao.pedir(
                f"JusBR detalhes: processo {numero} (200)", jusbr.fetch_process_details, item["numeroProcesso"], base,
            )
            ids = (uuid_do_href(doc["hrefTexto"]) for doc in _documentos_do_jusbr(detalhes))
            documento = next(filter(None, ids), None)
            if controle is None and documento is not None:
                controle = (cnj, documento)
    if controle is None:
        return [*medicao.linhas, "| JusBR: sem documento de controle; a medição parou | | | |"]
    medicao.ids_reais.add(controle[1])
    _medir_documento(medicao, "JusBR texto", jusbr.fetch_document_text, controle, raspador.BASE_API_URL_V1_DOCS)
    _medir_documento(medicao, "JusBR binário", jusbr.fetch_document_binary, controle, base)
    medicao.pedir("JusBR listagem: CNJ inexistente", jusbr.fetch_process_list, CNJ_INEXISTENTE, base)
    medicao.pedir("JusBR detalhes: CNJ inexistente", jusbr.fetch_process_details, CNJ_INEXISTENTE, base)

    def assinatura_trocada(pedido: requests.PreparedRequest) -> requests.PreparedRequest:
        cabecalho, corpo, assinatura = str(raspador.token).split(".")
        pedido.headers["Authorization"] = f"Bearer {cabecalho}.{corpo}.{assinatura[::-1]}"
        return pedido

    # Há algo na resposta que separe o 401 do CNJ inexistente do 401 do token recusado?
    medicao.pedir(
        "JusBR detalhes: token inválido", jusbr.fetch_process_details, controle[0], base, auth=assinatura_trocada,
    )
    return medicao.linhas


def main() -> None:
    raspador = jus.scraper("pdpj")
    if raspador.token is None:
        raspador.auth_govbr()
    with ThreadPoolExecutor() as executor:
        tabelas = [executor.submit(medir) for medir in (medir_pdpj, medir_jusbr)]
        sys.stdout.write("| Pedido | URL | Status | Corpo |\n|---|---|---|---|\n")
        for tabela in tabelas:
            sys.stdout.write("\n".join(tabela.result()) + "\n")


if __name__ == "__main__":
    main()
