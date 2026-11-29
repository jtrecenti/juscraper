"""Testes de integração comuns do ``cjsg`` no modelo comum.

Cada tribunal herda de :class:`CJSGComum` (ou de :class:`CJSGComumEsaj`, que
baixa num diretório) numa classe ``TestCJSG<SIGLA>``, declara ``sigla`` e
``colunas_minimas`` e escreve só os testes próprios. A classe do tribunal leva
o marker ``integration`` (e o ``xfail``, quando houver).

As buscas que os testes só leem são feitas uma vez por classe, nas fixtures:
a página 1 de ``TERMO`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download`` + ``cjsg_parse``. Os testes próprios do tribunal pedem as
mesmas fixtures; os que têm filtro ou ``paginas`` próprio fazem a sua busca.

O raspador é o parâmetro de tipo da classe (``CJSGComum[TJACScraper]``): o mypy
confere que a classe do tribunal aceita as chamadas descritas em
:class:`RaspadorCJSG`, como conferia as chamadas escritas em cada arquivo.
"""
from typing import Any, ClassVar, Generic, Protocol, TypeVar, cast

import pandas as pd
import pytest

import juscraper as jus

TERMO = "direito"
"""Termo das buscas que os testes comuns só leem."""


class RaspadorCJSG(Protocol):
    """Chamadas que os testes comuns fazem ao raspador."""

    def cjsg(self, pesquisa: str, /, *, paginas: int) -> pd.DataFrame: ...

    def cjsg_download(self, pesquisa: str, /, *, paginas: range) -> Any: ...

    def cjsg_parse(self, brutos: Any, /) -> pd.DataFrame: ...


class RaspadorCJSGEsaj(RaspadorCJSG, Protocol):
    """Raspador que também baixa o ``cjsg`` num diretório."""

    def cjsg_download(self, pesquisa: str, /, *, paginas: range, diretorio: str = ...) -> Any: ...


R = TypeVar("R", bound=RaspadorCJSG)
E = TypeVar("E", bound=RaspadorCJSGEsaj)


class CJSGComum(Generic[R]):
    """Testes comuns do ``cjsg``; ver o docstring do módulo."""

    sigla: ClassVar[str]
    colunas_minimas: ClassVar[tuple[str, ...]]

    @pytest.fixture(scope="class")
    @classmethod
    def scraper(cls) -> R:
        return cast(R, jus.scraper(cls.sigla))

    @pytest.fixture(scope="class")
    @classmethod
    def pagina_1(cls, scraper: R) -> pd.DataFrame:
        """Primeira página de ``TERMO`` pelo ``cjsg``."""
        return scraper.cjsg(TERMO, paginas=1)

    @pytest.fixture(scope="class")
    @classmethod
    def brutos(cls, scraper: R) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``."""
        return scraper.cjsg_download(TERMO, paginas=range(1, 3))

    @pytest.fixture(scope="class")
    @classmethod
    def paginas_1_e_2(cls, scraper: R, brutos: Any) -> pd.DataFrame:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download`` + ``cjsg_parse``."""
        return scraper.cjsg_parse(brutos)

    def test_busca_simples(self, pagina_1: pd.DataFrame) -> None:
        """Simple search returns results."""
        assert isinstance(pagina_1, pd.DataFrame)
        assert len(pagina_1) > 0

    def test_colunas_esperadas(self, pagina_1: pd.DataFrame) -> None:
        """Result contains minimum expected columns."""
        assert set(self.colunas_minimas).issubset(set(pagina_1.columns))

    def test_paginacao(self, pagina_1: pd.DataFrame, paginas_1_e_2: pd.DataFrame) -> None:
        """Pagination brings results from multiple pages."""
        assert len(paginas_1_e_2) > len(pagina_1)

    def test_download_e_parse(self, paginas_1_e_2: pd.DataFrame) -> None:
        """cjsg_download + cjsg_parse returns a DataFrame with results."""
        assert isinstance(paginas_1_e_2, pd.DataFrame)
        assert len(paginas_1_e_2) > 0

    def test_paginas_int(self, scraper: R, paginas_1_e_2: pd.DataFrame) -> None:
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg(TERMO, paginas=2)
        assert len(df_int) == len(paginas_1_e_2)


class CJSGComumEsaj(CJSGComum[E]):
    """Testes comuns do ``cjsg`` de um tribunal eSAJ, que baixa num diretório temporário."""

    @pytest.fixture(scope="class")
    @classmethod
    def brutos(cls, scraper: E, tmp_path_factory: pytest.TempPathFactory) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``, num diretório temporário."""
        diretorio = str(tmp_path_factory.mktemp(cls.sigla))
        return scraper.cjsg_download(TERMO, paginas=range(1, 3), diretorio=diretorio)
