"""O portal do ``vinculos`` do PJe em HTML (TRF5 e TJPE), para o contrato e para a pasta completa da retomada."""
from __future__ import annotations

from collections.abc import Callable

import responses

from tests._helpers import corpo_form_enviado, load_sample_bytes
from tests.tjpe import _cpopg_contract as tjpe
from tests.trf5 import _cpopg as trf5

URLS = {"trf5": (trf5.LIST_URL, trf5.DETAIL_URL), "tjpe": (tjpe.LIST_URL, tjpe.DETAIL_URL)}
PRINCIPAL = {"trf5": "0801032-05.2019.4.05.8103", "tjpe": "0000700-22.2024.8.17.3320"}
DERIVADO = {"trf5": "0031394-13.2025.4.05.8103", "tjpe": "0000001-94.2025.8.17.3320"}

_HTML = "text/html;charset=ISO-8859-1"
_CAMPO_DO_NUMERO = "fPP:numProcesso-inputNumeroProcessoDecoration:numProcesso-inputNumeroProcesso"


def pagina(sigla: str, nome: str) -> bytes:
    """O sample ``nome`` do ``cpopg`` de ``sigla``."""
    return load_sample_bytes(sigla, f"cpopg/{nome}.html")


def campos_da_busca(request) -> tuple[str, str]:
    """``(número, processo referência)`` que a busca enviou."""
    campos = corpo_form_enviado(request)
    (referencia,) = (valor for campo, valor in campos.items() if campo.endswith(":processoReferenciaInput"))
    return campos[_CAMPO_DO_NUMERO], referencia


def periodo_da_busca(request) -> tuple[str | None, str | None]:
    """``(de, até)`` da "Data de Autuação" que a busca enviou."""
    campos = corpo_form_enviado(request)
    de, ate = (campos.get(f"fPP:dataAutuacaoDecoration:dataAutuacao{lado}InputDate") for lado in ("Inicio", "Fim"))
    return de or None, ate or None


def registrar_portal(
    sigla: str,
    *,
    detalhe: str = "detail_normal",
    derivados: bytes | Callable[[str | None, str | None], bytes] | None = None,
    ausentes: frozenset[str] = frozenset(),
    com_derivados: frozenset[str] | None = None,
) -> None:
    """Formulário, detalhe e as duas buscas: a do número acha todos menos ``ausentes``.

    A busca por processo referência responde com ``derivados`` (``search_derivados.html``) aos números de
    ``com_derivados`` (só o principal do sample) e vem vazia para os demais. ``derivados`` pode ser a função do
    período da busca, ``(de, até)``, que dá a página.
    """
    lista, url_do_detalhe = URLS[sigla]
    com_derivados = frozenset({PRINCIPAL[sigla]}) if com_derivados is None else com_derivados

    def buscar(request) -> tuple[int, dict[str, str], bytes]:
        numero, referencia = campos_da_busca(request)
        assert bool(numero) != bool(referencia), "a busca é por um dos dois campos"
        if referencia:
            corpo = derivados(*periodo_da_busca(request)) if callable(derivados) else derivados
            corpo = (corpo or pagina(sigla, "search_derivados")) if referencia in com_derivados else None
        else:
            corpo = None if numero in ausentes else pagina(sigla, "search_one_result")
        return 200, {}, corpo or pagina(sigla, "search_no_results")

    responses.add(responses.GET, lista, body=pagina(sigla, "form_initial"), content_type=_HTML)
    responses.add_callback(responses.POST, lista, callback=buscar, content_type="text/xml;charset=UTF-8")
    responses.add(responses.GET, url_do_detalhe, body=pagina(sigla, detalhe), content_type=_HTML)
