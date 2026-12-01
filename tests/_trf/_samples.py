"""Leitura dos samples do ``cpopg`` da família ``_trf`` como texto."""

from __future__ import annotations

from tests._helpers import load_sample_bytes


def cpopg_html(tribunal: str, nome: str, encoding: str = "latin-1") -> str:
    """O sample ``tests/<tribunal>/samples/cpopg/<nome>`` decodificado em ``encoding``.

    O formulário e o detalhe do PJe vêm em latin-1; a busca e as páginas do
    paginador (respostas Ajax), em UTF-8. Decodifica os bytes crus, e não usa
    ``load_sample(encoding=...)``, porque ``read_text`` converte ``CRLF`` em
    ``LF`` e o raspador recebe o ``CRLF``.
    """
    return load_sample_bytes(tribunal, f"cpopg/{nome}").decode(encoding)
