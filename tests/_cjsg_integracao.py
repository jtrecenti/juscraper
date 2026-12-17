"""Testes de integração comuns do ``cjsg`` no modelo comum.

Cada tribunal herda de :class:`CJSGComum` (ou de :class:`CJSGComumEsaj`) numa
classe ``TestCJSG<SIGLA>``, declara ``raspador`` e ``colunas_minimas`` e
escreve só os testes próprios. A classe do tribunal leva o marker
``integration`` (e o ``xfail``, quando houver).

As buscas que os testes só leem são feitas uma vez por classe, nas fixtures:
a página 1 de ``TERMO`` pelo ``cjsg`` e as páginas 1 e 2 pelo
``cjsg_download`` + ``cjsg_parse``. Os testes próprios do tribunal pedem as
mesmas fixtures; os que têm filtro ou ``paginas`` próprio fazem a sua busca.

O mypy confere ``raspador`` contra :class:`RaspadorCJSG` (no eSAJ, contra
``EsajSearchScraper``), isto é, que a classe do tribunal aceita as chamadas
dos testes comuns, como conferia as chamadas escritas em cada arquivo.
"""
from pathlib import Path
from typing import Any, ClassVar, Protocol

import pandas as pd
import pytest

from juscraper.courts._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from juscraper.courts._esaj.base import EsajSearchScraper

TERMO = "direito"
"""Termo das buscas que os testes comuns só leem."""


class RaspadorCJSG(Protocol):
    """Chamadas que os testes comuns fazem ao raspador."""

    def cjsg(self, pesquisa: str, /, *, paginas: int) -> pd.DataFrame: ...

    def cjsg_download(self, pesquisa: str, /, *, paginas: range) -> Any: ...

    def cjsg_parse(self, brutos: Any, /) -> pd.DataFrame: ...


class CJSGComum:
    """Testes comuns do ``cjsg``; ver o docstring do módulo."""

    raspador: ClassVar[type[RaspadorCJSG]]
    colunas_minimas: ClassVar[tuple[str, ...]]

    @pytest.fixture(scope="class")
    @classmethod
    def scraper(cls) -> RaspadorCJSG:
        return cls.raspador()

    @pytest.fixture(scope="class")
    @classmethod
    def pagina_1(cls, scraper: RaspadorCJSG) -> pd.DataFrame:
        """Primeira página de ``TERMO`` pelo ``cjsg``."""
        return scraper.cjsg(TERMO, paginas=1)

    @pytest.fixture(scope="class")
    @classmethod
    def brutos(cls, scraper: RaspadorCJSG) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``."""
        return scraper.cjsg_download(TERMO, paginas=range(1, 3))

    @pytest.fixture(scope="class")
    @classmethod
    def paginas_1_e_2(cls, scraper: RaspadorCJSG, brutos: Any) -> pd.DataFrame:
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

    def test_paginas_int(self, scraper: RaspadorCJSG, paginas_1_e_2: pd.DataFrame) -> None:
        """paginas=2 is equivalent to range(1, 3) (here, from cjsg_download)."""
        df_int = scraper.cjsg(TERMO, paginas=2)
        assert len(df_int) == len(paginas_1_e_2)


class CJSGComumEsaj(CJSGComum):
    """Testes comuns do ``cjsg`` de um tribunal eSAJ.

    O ``cjsg_download`` grava num diretório temporário, e o filtro de data de
    julgamento, igual em todo o eSAJ, entra nos testes comuns.
    """

    raspador: ClassVar[type[EsajSearchScraper]]
    comarca: ClassVar[tuple[int, str]]
    """Id de uma comarca no ``cjsg`` e o nome que a coluna ``comarca`` traz."""

    @pytest.fixture(scope="class")
    @classmethod
    def brutos(cls, scraper: EsajSearchScraper, tmp_path_factory: pytest.TempPathFactory) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``, num diretório temporário."""
        diretorio = str(tmp_path_factory.mktemp(cls.raspador.__name__))
        return scraper.cjsg_download(TERMO, paginas=range(1, 3), diretorio=diretorio)

    def test_filtro_data(self, scraper: EsajSearchScraper) -> None:
        """Date filter works."""
        df = scraper.cjsg(
            TERMO,
            data_julgamento_inicio="01/01/2024",
            data_julgamento_fim="30/06/2024",
            paginas=1,
        )
        assert isinstance(df, pd.DataFrame)
        assert len(df) > 0

    def test_filtro_comarca(self, scraper: EsajSearchScraper) -> None:
        """A busca com ``comarca`` traz só essa comarca (#1098: ia o estado inteiro)."""
        id_comarca, nome = self.comarca
        df = scraper.cjsg(
            "dano moral",
            comarca=id_comarca,
            data_julgamento_inicio="01/01/2025",
            data_julgamento_fim="31/03/2025",
            paginas=1,
        )
        assert df["comarca"].notna().any()
        assert set(df["comarca"].dropna()) == {nome}


class AcordaoPorCodigoEsaj:
    """Testes ao vivo de ``baixar_acordao`` e ``baixar_acordaos`` (``_esaj/acordao_cjsg.py``).

    Para combinar com :class:`CJSGComumEsaj`: a linha vem da ``pagina_1`` da
    classe, sem busca nova.
    """

    raspador: ClassVar[type[EsajAcordaoCjsgScraper]]

    def test_baixar_acordao(self, scraper: EsajAcordaoCjsgScraper, pagina_1: pd.DataFrame, tmp_path: Path) -> None:
        """O ``cd_acordao`` e o ``cd_foro`` da primeira linha levam ao PDF do acórdão."""
        linha = pagina_1.iloc[0]
        caminho = Path(scraper.baixar_acordao(linha.cd_acordao, linha.cd_foro, diretorio=str(tmp_path)))
        assert caminho.name == f"{linha.cd_acordao}.pdf"
        assert caminho.read_bytes().startswith(b"%PDF")

    def test_baixar_acordaos(self, pagina_1: pd.DataFrame, tmp_path: Path) -> None:
        """Numa instância nova, sem a sessão da busca: o PDF vem sem login nem captcha (#466)."""
        resultado = self.raspador().baixar_acordaos(pagina_1.head(1), diretorio=str(tmp_path))
        assert resultado["motivo_falha"].tolist() == [None]
        assert Path(resultado["caminho_acordao"].iloc[0]).read_bytes().startswith(b"%PDF")
