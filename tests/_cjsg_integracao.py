"""Testes de integração comuns do ``cjsg`` no modelo comum.

Cada tribunal herda de :class:`CJSGComum` (ou de :class:`CJSGComumEsaj`) numa
classe ``TestCJSG<SIGLA>``, declara ``raspador`` e ``colunas_minimas`` e
escreve só os testes próprios. A classe do tribunal leva o marker
``integration`` (e o ``xfail``, quando houver).

As buscas que os testes só leem são feitas uma vez por classe, na fixture
``brutos`` (páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``): ``pagina_1``
lê a página 1 já baixada em ``brutos`` e ``paginas_1_e_2`` lê as duas, sem
repetir o pedido HTTP. Os testes próprios do tribunal pedem as mesmas
fixtures; os que têm filtro, ``paginas`` próprio ou exercitam o ``cjsg``
público fazem a sua busca. Fixture de escopo maior que ``function`` num mixin vai como
``@pytest.fixture(scope="class")`` sobre ``@classmethod``, lendo os atributos por ``cls``: como método de instância, o
pytest 9 emite ``PytestRemovedIn10Warning``, que o ``filterwarnings = ["error"]`` faz virar ERROR no setup (só aparece
com ``-m integration``).

O mypy confere ``raspador`` contra :class:`RaspadorCJSG` (no eSAJ, contra
``EsajSearchScraper``), isto é, que a classe do tribunal aceita as chamadas
dos testes comuns, como conferia as chamadas escritas em cada arquivo.
"""
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any, ClassVar, Protocol

import pandas as pd
import pytest

from juscraper.common.cnj import clean_cnj
from juscraper.courts._esaj.acordao_cjsg import EsajAcordaoCjsgScraper
from juscraper.courts._esaj.base import EsajSearchScraper
from juscraper.courts._esaj.cjpg import EsajCjpgScraper

TERMO = "direito"
"""Termo das buscas que os testes comuns só leem."""


class RaspadorCJSG(Protocol):
    """Chamadas que os testes comuns fazem ao raspador."""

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
    def brutos(cls, scraper: RaspadorCJSG) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``."""
        return scraper.cjsg_download(TERMO, paginas=range(1, 3))

    @pytest.fixture(scope="class")
    @classmethod
    def pagina_1(cls, scraper: RaspadorCJSG, brutos: Any) -> pd.DataFrame:
        """Primeira página de ``TERMO``, lida da página 1 já baixada em ``brutos``."""
        return scraper.cjsg_parse(brutos[:1])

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


INICIO_DE_PESSOAS, FIM_DE_PESSOAS = "01/01/2025", "30/06/2025"
"""Janela de julgamento dos testes de :class:`FiltrosDePessoaEsaj`."""


class FiltrosDePessoaEsaj:
    """Testes ao vivo de ``relator`` e ``juiz_prolator`` no ``cjsg`` do eSAJ e das listas de ids.

    O relator sai na coluna ``relator``, e a página 1 confere o filtro. O juiz
    prolator não sai em coluna: a conferência é pelo total, menor que o da
    busca sem ele. As contagens vêm antes da busca, que para na página 1. A
    janela vai de :data:`INICIO_DE_PESSOAS` a :data:`FIM_DE_PESSOAS`.
    """

    relatores: ClassVar[tuple[tuple[str, str], tuple[str, str]]]
    """Dois relatores com acórdãos na janela: (id de ``listar_relatores()``, nome)."""
    juiz_prolator: ClassVar[tuple[str, str]]
    """Um juiz prolator com acórdãos na janela: (id de ``listar_juizes_prolatores()``, nome)."""

    @staticmethod
    def _contar(scraper: EsajSearchScraper, **filtros: Any) -> int:
        return int(scraper.cjsg(
            "dano moral", count_only=True,
            data_julgamento_inicio=INICIO_DE_PESSOAS, data_julgamento_fim=FIM_DE_PESSOAS, **filtros,
        ))

    def test_filtro_relator(self, scraper: EsajSearchScraper) -> None:
        """A página 1 traz só o relator pedido, e dois relatores (de pessoas diferentes) somam os dois totais."""
        conferir_filtro_de_lista(
            partial(
                scraper.cjsg, "dano moral",
                data_julgamento_inicio=INICIO_DE_PESSOAS, data_julgamento_fim=FIM_DE_PESSOAS,
            ),
            "relator",
            self.relatores,
        )

    def test_filtro_juiz_prolator(self, scraper: EsajSearchScraper) -> None:
        """O total com o juiz prolator fica entre zero e o total sem ele."""
        assert 0 < self._contar(scraper, juiz_prolator=self.juiz_prolator[0]) < self._contar(scraper)

    def test_listas_de_pessoas(self, scraper: EsajSearchScraper) -> None:
        """Os ids dos testes de filtro saem das listas, com o nome da pessoa."""
        relatores = scraper.listar_relatores()
        juizes = scraper.listar_juizes_prolatores()
        for id_, nome in self.relatores:
            assert relatores.loc[relatores["id"] == id_, "nome"].tolist() == [nome]
        id_juiz, nome_juiz = self.juiz_prolator
        assert juizes.loc[juizes["id"] == id_juiz, "nome"].tolist() == [nome_juiz]


def conferir_filtro_de_lista(buscar: Callable[..., Any], filtro: str, itens: tuple[tuple[Any, str], ...]) -> None:
    """Dois itens do ``filtro`` somam os dois totais, e a página 1 do primeiro traz só ele.

    ``buscar`` é o ``cjsg`` ou o ``cjpg`` com o termo e a janela já postos;
    ``itens`` são pares (id, nome na coluna de mesmo nome que o filtro). Com
    um item só, não há soma a conferir. Conta antes de buscar, e a busca para
    na página 1: com o filtro ignorado, a soma falha sem baixar o tribunal inteiro.
    """
    ids = [id_ for id_, _ in itens]
    totais = [int(buscar(**{filtro: id_}, count_only=True)) for id_ in ids]
    assert all(totais)
    if len(ids) > 1:
        assert int(buscar(**{filtro: ids}, count_only=True)) == sum(totais)
    (id_1, nome_1), *_ = itens
    assert set(buscar(**{filtro: id_1}, paginas=1)[filtro].dropna()) == {nome_1}


def conferir_relator_do_cjpg(
    scraper: EsajCjpgScraper, relatores: tuple[tuple[str, str], tuple[str, str]], inicio: str, fim: str,
) -> None:
    """O ``relator`` do ``cjpg`` (o magistrado), por :func:`conferir_filtro_de_lista`, e o id na lista de primeiro grau.

    ``relatores`` são dois pares (id de ``listar_relatores(grau="1")``, nome na coluna ``relator``).
    """
    conferir_filtro_de_lista(
        partial(scraper.cjpg, "dano moral", data_julgamento_inicio=inicio, data_julgamento_fim=fim),
        "relator",
        relatores,
    )
    (id_1, nome_1), _ = relatores
    magistrados = scraper.listar_relatores(grau="1")
    assert magistrados.loc[magistrados["id"] == id_1, "nome"].tolist() == [nome_1]


def conferir_lista_de_comarcas(scraper: EsajSearchScraper, comarcas: tuple[tuple[int, str], ...]) -> None:
    """Cada (id, nome) de ``comarcas`` está em ``listar_comarcas()``, onde o id pode repetir (ver o docstring dela)."""
    lista = scraper.listar_comarcas()
    for id_, nome in comarcas:
        assert nome in lista.loc[lista["id"] == str(id_), "nome"].tolist()


class CJSGComumEsaj(CJSGComum, FiltrosDePessoaEsaj):
    """Testes comuns do ``cjsg`` de um tribunal eSAJ.

    O ``cjsg_download`` grava num diretório temporário, e o filtro de data de
    julgamento, igual em todo o eSAJ, entra nos testes comuns.
    """

    raspador: ClassVar[type[EsajSearchScraper]]
    comarcas: ClassVar[tuple[tuple[int, str], ...]]
    """Uma ou duas comarcas com acórdãos na janela: (id do popup de comarca do ``cjsg``, nome na coluna ``comarca``)."""

    @pytest.fixture(scope="class")
    @classmethod
    def brutos(cls, scraper: EsajSearchScraper, tmp_path_factory: pytest.TempPathFactory) -> Any:
        """Páginas 1 e 2 de ``TERMO`` pelo ``cjsg_download``, num diretório temporário."""
        diretorio = str(tmp_path_factory.mktemp(cls.raspador.__name__))
        return scraper.cjsg_download(TERMO, paginas=range(1, 3), diretorio=diretorio)

    @pytest.fixture(scope="class")
    @classmethod
    def pagina_1(cls, scraper: EsajSearchScraper, brutos: Any) -> pd.DataFrame:
        """Primeira página de ``TERMO``, lida do primeiro HTML já baixado em ``brutos``."""
        primeiro = sorted(Path(brutos).rglob("*.html"))[0]
        return scraper.cjsg_parse(primeiro)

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
        """Uma comarca traz só ela (#1098: ia o estado inteiro), e duas somam os dois totais."""
        conferir_filtro_de_lista(
            partial(scraper.cjsg, "dano moral", data_julgamento_inicio="01/01/2025", data_julgamento_fim="31/03/2025"),
            "comarca",
            self.comarcas,
        )

    def test_filtro_numero_recurso(self, scraper: EsajSearchScraper, pagina_1: pd.DataFrame) -> None:
        """``numero_recurso`` traz só o recurso pedido, com ou sem máscara; número inexistente não traz nada."""
        numero = pagina_1["processo"].iloc[0]
        for pedido in (numero, clean_cnj(numero)):
            assert set(scraper.cjsg("", numero_recurso=pedido, paginas=1)["processo"]) == {numero}
        assert scraper.cjsg("", numero_recurso="0000000-00.1999.8.00.0000", paginas=1).empty

    def test_lista_de_comarcas(self, scraper: EsajSearchScraper) -> None:
        """Os ids de :attr:`comarcas`, que :meth:`test_filtro_comarca` confere, saem de ``listar_comarcas()``."""
        conferir_lista_de_comarcas(scraper, self.comarcas)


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
