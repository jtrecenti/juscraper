"""Prova offline que :class:`CJSGComum` e :class:`CJSGComumEsaj` não repetem downloads de página.

As duas classes-base de ``tests/_cjsg_integracao.py`` baixam as páginas 1 e 2
uma única vez em ``brutos`` e derivam ``pagina_1`` e ``paginas_1_e_2`` daí, sem
repetir o pedido da página 1 nem rebaixar páginas 1 e 2.
"""
from __future__ import annotations

_TEST_CJSG_COMUM = '''
from pathlib import Path
import pandas as pd
from tests._cjsg_integracao import CJSGComum, CJSGComumEsaj


class _RaspadorLista:
    downloads: list[tuple[str, object]] = []
    chamadas_cjsg: list[tuple[str, object]] = []

    def cjsg(self, pesquisa, *, paginas):
        self.chamadas_cjsg.append((pesquisa, paginas))
        return pd.DataFrame({"processo": ["p1"]})

    def cjsg_download(self, pesquisa, *, paginas):
        self.downloads.append((pesquisa, paginas))
        return [[{"processo": f"p{p}"}] for p in paginas]

    def cjsg_parse(self, brutos):
        return pd.DataFrame([item for pagina in brutos for item in pagina])


class _RaspadorPasta:
    downloads: list[tuple[str, object]] = []
    chamadas_cjsg: list[tuple[str, object]] = []

    def cjsg(self, pesquisa, *, paginas, **_kw):
        self.chamadas_cjsg.append((pesquisa, paginas))
        return pd.DataFrame({"processo": ["p1"]})

    def cjsg_download(self, pesquisa, *, paginas, diretorio):
        self.downloads.append((pesquisa, paginas))
        pasta = Path(diretorio)
        for p in paginas:
            (pasta / f"cjsg_{p:05d}.html").write_text(f"p{p}", encoding="utf-8")
        return str(pasta)

    def cjsg_parse(self, caminho):
        p = Path(caminho)
        arquivos = [p] if p.is_file() else sorted(p.rglob("*.html"))
        return pd.DataFrame({"processo": [a.read_text(encoding="utf-8") for a in arquivos]})


class TestLista(CJSGComum):
    raspador = _RaspadorLista
    colunas_minimas = ("processo",)


class TestPasta(CJSGComumEsaj):
    raspador = _RaspadorPasta
    colunas_minimas = ("processo",)
    comarcas = ()
    relatores = ()
    juiz_prolator = ("", "")

    # Pula os testes próprios de filtro do eSAJ: este teste confere só as
    # fixtures e os testes herdados de CJSGComum.
    test_filtro_data = None
    test_filtro_comarca = None
    test_filtro_numero_recurso = None
    test_lista_de_comarcas = None
    test_filtro_relator = None
    test_filtro_juiz_prolator = None
    test_listas_de_pessoas = None
    test_filtro_classe = None
    test_filtro_assunto = None
    test_filtro_orgao_julgador = None
    test_filtro_tipo_decisao = None
    test_filtro_ementa = None
    test_filtro_origem = None


def test_um_unico_download_em_cada_base():
    assert _RaspadorLista.downloads == [("direito", range(1, 3))]
    assert _RaspadorLista.chamadas_cjsg == []
    assert _RaspadorPasta.downloads == [("direito", range(1, 3))]
    assert _RaspadorPasta.chamadas_cjsg == []
'''


def test_cjsg_comum_baixa_paginas_uma_unica_vez(pytester):
    """``CJSGComum`` e ``CJSGComumEsaj`` baixam ``range(1, 3)`` uma vez e derivam ``pagina_1`` daí."""
    pytester.makepyfile(test_cjsg_bases=_TEST_CJSG_COMUM)
    result = pytester.runpytest("-p", "no:asyncio")
    # 4 testes de CJSGComum em TestLista + 4 em TestPasta + 1 de conferência dos contadores.
    result.assert_outcomes(passed=9)
