"""
Tests for TJSP CJPG functionality.
Includes both integration and unit tests.
"""
import logging
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, call

import lxml.html
import pandas as pd
import pytest

import juscraper
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.core.html import HtmlElement, parse_html
from juscraper.courts._esaj.cjpg_download import _TIMEOUT, cjpg_download
from juscraper.courts._esaj.cjpg_parse import (
    cjpg_n_itens,
    cjpg_n_pags,
    cjpg_n_results,
    cjpg_parse_manager,
    cjpg_parse_single,
)
from juscraper.courts.tjsp.client import TJSPScraper
from tests._helpers import load_sample, load_sample_bytes, relogio_do_intervalo


def _pagina(corpo: str) -> str:
    """Envelope mínimo para os casos de borda que nenhuma página real do eSAJ traz."""
    return f"<!DOCTYPE html><html><body>{corpo}</body></html>"


def _linhas_de_resultado(quantidade: int) -> str:
    linhas = "".join(f'<tr class="fundocinza1"><td>processo {n}</td></tr>' for n in range(1, quantidade + 1))
    return f'<div id="divDadosResultado"><table>{linhas}</table></div>'


# Layouts que a página atual do eSAJ não traz, sem o resumo "Resultados X a Y
# de N" nem o aviso de busca vazia no ``div.aviso``: célula ``bgcolor`` sem a
# palavra "resultado", resumo "Página N, total X", texto em que só o maior
# número serviria, sentença que cita um marcador de busca vazia e linhas sem
# paginação. A cascata antiga tirava deles um total; agora a contagem levanta.
# O HTML mínimo fica aqui, e não em ``samples/``, porque não é resposta do tribunal.
_SEM_CONTAGEM = {
    "bgcolor_legacy": '<table><tr><td bgcolor="#EEEEEE">Mostrando 1 a 10 de 25 ocorrências</td></tr></table>',
    "page_summary": "<table><tr><td>Página 1, total 31 registros encontrados</td></tr></table>",
    "max_number_fallback": "<table><tr><td>Resultados exibidos: itens 1 a 10; total = 47 ocorrências</td></tr></table>",
    "marcador_de_zero_na_sentenca": (
        '<div id="divDadosResultado"><table><tr class="fundocinza1">'
        "<td>Não foram encontrados bens penhoráveis.</td></tr></table></div>"
    ),
    "linhas_sem_paginacao": _linhas_de_resultado(3),
    "pagina_cheia_sem_paginacao": _linhas_de_resultado(10),
    "conteiner_vazio": '<div id="divDadosResultado"></div>',
    "resumo_sem_numero": "<table><tr><td>Resultados temporariamente indisponíveis</td></tr></table>",
}
# Das páginas sem contagem, as que não são página de resultados (sem ``#divDadosResultado``).
_FORA_DE_RESULTADOS = {nome: corpo for nome, corpo in _SEM_CONTAGEM.items() if "divDadosResultado" not in corpo}


@pytest.fixture(scope="module")
def cjpg_direito(tjsp: TJSPScraper) -> pd.DataFrame:
    """Páginas 1 e 2 de ``'direito'`` no cjpg, lidas pela busca simples, pela paginação e pela estrutura.

    A busca tem milhões de sentenças: vazia, é o zero falso do portal, que
    sobreviveu às consultas de ``tentativas_no_zero`` (#1089), e não um
    defeito do teste que a usa.
    """
    resultado = tjsp.cjpg('direito', paginas=range(1, 3))
    if resultado.empty:
        pytest.fail(
            "cjpg('direito') voltou vazio: zero falso do portal (docs/condutas-dos-sistemas.qmd, "
            "\"Bloqueio, CAPTCHA e erro com cara de 'nenhum resultado'\"); repita mais tarde"
        )
    return resultado


@pytest.mark.integration
class TestCJPGIntegration:
    """Integration tests for CJPG that hit the real website."""

    @pytest.fixture(autouse=True)
    def setup(self, tjsp: TJSPScraper):
        """Set up test fixtures."""
        self.scraper = tjsp

    def test_cjpg_basic_search(self, cjpg_direito):
        """Test basic CJPG search functionality."""
        results = cjpg_direito

        assert isinstance(results, pd.DataFrame)
        assert len(results) >= 0

    def test_cjpg_with_filters(self):
        """Test CJPG search with filters."""
        results = self.scraper.cjpg(
            pesquisa='direito',
            classe=['Procedimento Comum Cível'],
            paginas=range(1, 2)
        )

        assert isinstance(results, pd.DataFrame)

    def test_cjpg_pagination(self, cjpg_direito):
        """Test CJPG pagination."""
        results = cjpg_direito

        assert isinstance(results, pd.DataFrame)
        assert len(results) >= 0

    def test_cjpg_date_filters(self):
        """Test CJPG with date filters."""
        results = self.scraper.cjpg(
            'direito',
            data_julgamento_inicio='01/01/2023',
            data_julgamento_fim='31/12/2023',
            paginas=range(1, 2),
        )
        assert isinstance(results, pd.DataFrame)

    def test_cjpg_result_structure(self, cjpg_direito):
        """Test that CJPG results have expected structure."""
        results = cjpg_direito

        assert isinstance(results, pd.DataFrame)

        if len(results) > 0:
            # Check for expected columns
            assert len(results.columns) > 0

    def test_baixar_sentenca_pelos_codigos_da_primeira_linha(self, cjpg_direito, tmp_path):
        linha = cjpg_direito.iloc[0]
        caminho = self.scraper.baixar_sentenca(
            linha.cd_processo, linha.cd_foro, linha.cd_documento, linha.nm_alias, diretorio=str(tmp_path)
        )
        assert Path(caminho).read_bytes().startswith(b"%PDF")

    def test_baixar_sentencas_da_primeira_linha(self, cjpg_direito, tmp_path):
        resultado = self.scraper.baixar_sentencas(cjpg_direito.head(1), diretorio=str(tmp_path))
        assert resultado["motivo_falha"].tolist() == [None]
        assert Path(resultado["caminho_sentenca"].iloc[0]).read_bytes().startswith(b"%PDF")


class TestCJPGUnit:
    """Unit tests for CJPG parsing functions."""

    def test_cjpg_n_pags_novo_formato(self):
        """Página real do TJSP, com "Resultados 1 a 10 de N".

        Regression for the bug where TJSP changed the pagination text from
        "Mostrando 1 a 10 de N resultados" to "Resultados 1 a 10 de N",
        breaking the original regex (which required "resultado" after the
        number).
        """
        html = load_sample('tjsp', 'cjpg/results_normal_page_01.html')
        # "Resultados 1 a 10 de 3565472" → ceil(3565472/10) = 356548
        assert cjpg_n_pags(html) == 356548

    @pytest.mark.parametrize("n_results,expected_pags", [
        (10, 1),      # exact multiple: 1 page (was incorrectly 2 in old code)
        (11, 2),      # 2 pages
        (20, 2),      # exact multiple
        (25, 3),      # legacy fixture value
        (39764, 3977),  # current TJSP real value
    ])
    def test_cjpg_n_pags_ceiling(self, n_results, expected_pags):
        """Ceiling division: results / 10 rounded up. Página real (10 linhas) com o total trocado."""
        html = load_sample('tjsp', 'cjpg/results_normal_page_01.html')
        assert 'de 3565472' in html
        assert cjpg_n_pags(html.replace('de 3565472', f'de {n_results}')) == expected_pags

    def test_cjpg_n_pags_linhas_alem_da_contagem_levantam(self):
        """A página real traz 10 linhas; contagem 1 não é a desta página."""
        html = load_sample('tjsp', 'cjpg/results_normal_page_01.html').replace('de 3565472', 'de 1')
        with pytest.raises(PaginaInesperadaError, match="contagem diz 1"):
            cjpg_n_pags(html)

    def test_cjpg_n_pags_missing_selector(self):
        """Página sem contagem levanta ``PaginaInesperadaError`` (herda de ``ValueError``)."""
        html = "<html><body><p>No pagination</p></body></html>"
        with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
            cjpg_n_pags(html)

    def test_cjpg_parse_single(self):
        """Test parsing a single CJPG results page."""
        df = cjpg_parse_single(Path(__file__).parent / "samples/cjpg/single_page.html")

        assert len(df) == 2  # "jurimétrica" trouxe duas sentenças
        assert df.iloc[0]['id_processo'] == '0003880-96.2022.8.26.0529'
        assert df.iloc[0]['cd_processo'] == 'EP0005URT0000'
        assert df.iloc[0]['classe'] == 'Cumprimento de sentença'
        # A segunda sentença vem sem a linha "Classe:".
        assert pd.isna(df.iloc[1]['classe'])
        assert df['decisao'].str.startswith('SENTENÇA').all()

    def test_cjpg_parse_manager_directory(self):
        """Test parsing multiple CJPG files from directory."""
        html = load_sample('tjsp', 'cjpg/single_page.html')

        with tempfile.TemporaryDirectory() as temp_dir:
            file1 = Path(temp_dir) / 'page1.html'
            file2 = Path(temp_dir) / 'page2.html'

            with file1.open('w', encoding='utf-8') as f:
                f.write(html)
            with file2.open('w', encoding='utf-8') as f:
                f.write(html)

            df = cjpg_parse_manager(temp_dir)

            assert isinstance(df, pd.DataFrame)
            # 2 processes per file * 2 files = 4 total
            assert len(df) == 4

    def test_cjpg_parse_empty_page(self):
        """Test parsing an empty CJPG page."""
        html = '<html><body><div id="divDadosResultado"></div></body></html>'

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            df = cjpg_parse_single(temp_path)
            assert isinstance(df, pd.DataFrame)
            assert len(df) == 0
        finally:
            Path(temp_path).unlink()


class TestCJPGNResults:
    """Tests do helper :func:`cjpg_n_results` (issue #92)."""

    def test_extracts_raw_count_novo_formato(self):
        """Página real: 'Resultados 1 a 10 de 3565472' -> 3565472."""
        html = load_sample("tjsp", "cjpg/results_normal_page_01.html")
        assert cjpg_n_results(html) == 3565472

    def test_single_page_conta_os_dois_resultados(self):
        """Página real com "Resultados 1 a 2 de 2": conta 2, e não o link da página "1" (#740)."""
        html = load_sample("tjsp", "cjpg/single_page.html")
        assert cjpg_n_results(html) == 2
        assert cjpg_n_pags(html) == 1

    def test_sentenca_com_marcador_de_zero_nao_zera_a_contagem(self):
        """Sentenças que citam "não foram encontrados" não viram busca sem resultado."""
        html = load_sample("tjsp", "cjpg/sentenca_nao_foram_encontrados.html")
        assert cjpg_n_results(html) == 102853

    @pytest.mark.parametrize("corpo", _SEM_CONTAGEM.values(), ids=_SEM_CONTAGEM.keys())
    def test_pagina_sem_contagem_levanta_em_vez_de_estimar(self, corpo):
        with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
            cjpg_n_results(_pagina(corpo))

    @pytest.mark.parametrize("corpo", _FORA_DE_RESULTADOS.values(), ids=_FORA_DE_RESULTADOS.keys())
    def test_cjpg_n_itens_de_pagina_que_nao_e_de_resultados_e_none(self, corpo):
        """Sem ``#divDadosResultado`` e sem o aviso de busca vazia, a página não conta linhas.

        ``None``, e não ``0``: a conferência do download distingue a página que
        não é de resultados (formulário, erro) da página de resultados vazia.
        """
        assert cjpg_n_itens(_pagina(corpo)) is None

    def test_cjpg_n_itens_da_busca_vazia_e_zero(self):
        assert cjpg_n_itens(load_sample("tjsp", "cjpg/no_results.html")) == 0

    @pytest.mark.parametrize("sigla", ["tjsp", "tjms"])
    def test_aviso_de_busca_vazia_so_no_conteiner(self, sigla):
        """A frase do aviso fora do ``div.aviso`` não é busca vazia (sample real de cada tribunal)."""
        html = load_sample(sigla, "cjpg/no_results.html")
        assert cjpg_n_results(html) == 0
        fora = html.replace('class="aviso ', 'class="outroBloco ')
        assert 'class="aviso' not in fora
        with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
            cjpg_n_results(fora)

    def test_captcha_error_takes_precedence_over_zero_marker(self):
        html = _pagina('<div class="mensagemErro">Falha na verificação do captcha. Nenhum resultado encontrado.</div>')
        with pytest.raises(ValueError, match="Captcha não foi resolvido"):
            cjpg_n_results(html)

    def test_search_form_without_zero_marker_raises_missing_selector(self):
        """The real CJPG form has an empty ``id`` and also appears on result
        pages, so the parser does not claim the search stayed on the form.
        A form page without the zero-results notice gets the generic error.
        """
        zero_notice = "Não foi encontrado nenhum resultado correspondente à busca realizada."
        html = load_sample("tjsp", "cjpg/no_results.html")
        assert zero_notice in html
        html = html.replace(zero_notice, "")
        with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
            cjpg_n_results(html)

    @pytest.mark.parametrize(
        ("counter", "expected"),
        [(cjpg_n_results, 3565472), (cjpg_n_pags, 356548)],
    )
    def test_accepts_response_content_bytes(self, counter, expected):
        html = load_sample_bytes("tjsp", "cjpg/results_normal_page_01.html")
        assert counter(html) == expected

    def test_zero_results_returns_zero(self):
        html = load_sample("tjsp", "cjpg/no_results.html")
        assert cjpg_n_results(html) == 0

    def test_n_pags_zero_sem_resultados(self):
        """Busca sem resultados dá 0 páginas; o caso com resultados está em ``test_cjpg_n_pags_novo_formato``."""
        assert cjpg_n_pags(load_sample("tjsp", "cjpg/no_results.html")) == 0


class TestCJPGDownload1Based:
    """Unit tests for CJPG download with 1-based pagination using mocks."""

    def _make_mock_response(self, text="<html>page</html>"):
        mock = MagicMock()
        mock.text = text
        mock.content = text.encode('utf-8')
        return mock

    def _download_with_mocks(self, tmp_path, mocker, *, n_pags, sigla="tjsp", **opcoes):
        """Run the internal downloader while retaining its collaborators."""
        mock_session = MagicMock()
        r0_response = self._make_mock_response("<html>page1</html>")
        page_response = self._make_mock_response("<html>page2+</html>")
        mock_session.get.side_effect = [r0_response] + [page_response] * (n_pags + 10)
        count_pages = mocker.patch(
            "juscraper.courts._esaj.cjpg_download.cjpg_n_pags",
            return_value=n_pags,
        )
        # Páginas falsas: a conferência de cada uma é testada com samples reais no contrato.
        mocker.patch("juscraper.courts._esaj.cjpg_download.cjpg_n_itens", return_value=10)
        mocker.patch("juscraper.courts._esaj.cjpg_passadas.cjpg_n_itens", return_value=10)
        mocker.patch("juscraper.courts._esaj.cjpg_download.cjpg_chaves", return_value=[])
        # As passadas contra o total anunciado têm contrato próprio (tests/_esaj/test_cjpg_passadas.py).
        mocker.patch("juscraper.courts._esaj.cjpg_download.cjpg_n_results", return_value=n_pags * 10)
        mocker.patch("juscraper.courts._esaj.cjpg_download.PassadasDoCjpg")

        path = cjpg_download(
            pesquisa="teste",
            session=mock_session,
            u_base=f"https://esaj.{sigla}.jus.br/",
            download_path=str(tmp_path),
            sleep_time=opcoes.pop("sleep_time", 0),
            **opcoes,
        )

        saved_files = sorted(file.name for file in Path(path).iterdir())
        trocar_urls = [
            item.args[0]
            for item in mock_session.get.call_args_list[1:]
            if "trocarDePagina" in item.args[0]
        ]
        return path, saved_files, trocar_urls, mock_session, r0_response, count_pages

    def test_default_all_pages(self, tmp_path, mocker):
        """Default (None) downloads all 3 pages: saves 00001, 00002, 00003."""
        _, files, urls, _, _, _ = self._download_with_mocks(tmp_path, mocker, n_pags=3)
        assert files == ["cjpg_00001.html", "cjpg_00002.html", "cjpg_00003.html"]
        assert len(urls) == 2  # trocarDePagina for pages 2 and 3

    def test_single_page(self, tmp_path, mocker):
        """range(1, 2) downloads only page 1."""
        _, files, urls, _, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=3,
            paginas=range(1, 2),
        )
        assert files == ["cjpg_00001.html"]
        assert len(urls) == 0  # no trocarDePagina calls

    def test_three_pages(self, tmp_path, mocker):
        """range(1, 4) downloads pages 1, 2, 3."""
        _, files, urls, _, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=5,
            paginas=range(1, 4),
        )
        assert files == ["cjpg_00001.html", "cjpg_00002.html", "cjpg_00003.html"]
        assert len(urls) == 2

    def test_custom_range(self, tmp_path, mocker):
        """range(6, 11) downloads pages 6-10 (no page 1)."""
        _, files, urls, _, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=20,
            paginas=range(6, 11),
        )
        assert files == [f"cjpg_{p:05d}.html" for p in range(6, 11)]
        assert len(urls) == 5  # all via trocarDePagina

    def test_exceeds_available(self, tmp_path, mocker):
        """range(1, 101) with only 3 pages available: downloads only 1, 2, 3."""
        _, files, urls, _, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=3,
            paginas=range(1, 101),
        )
        assert files == ["cjpg_00001.html", "cjpg_00002.html", "cjpg_00003.html"]
        assert len(urls) == 2

    def test_counter_receives_first_page_content_and_return_is_str(self, tmp_path, mocker):
        path, _, _, _, r0_response, count_pages = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=1,
            paginas=[1],
        )

        assert isinstance(path, str)
        # A página 1 é lida uma vez, de ``r0.content``, e a contagem recebe a sopa dessa leitura.
        count_pages.assert_called_once()
        (primeira,), kwargs = count_pages.call_args
        assert kwargs == {"tribunal": "TJSP"}
        assert isinstance(primeira, HtmlElement)
        assert lxml.html.tostring(primeira, encoding="unicode") == lxml.html.tostring(
            parse_html(r0_response.content), encoding="unicode"
        )

    def test_zero_pages_still_saves_first_page(self, tmp_path, mocker):
        path, files, _, mock_session, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=0,
            paginas=[3],
        )

        assert files == ["cjpg_00001.html"]
        assert Path(path, "cjpg_00001.html").read_text(encoding="utf-8") == "<html>page1</html>"
        assert mock_session.get.call_count == 1

    def test_sparse_page_list_discards_unavailable_pages(self, tmp_path, mocker):
        pausas = relogio_do_intervalo(mocker)

        _, files, _, mock_session, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=3,
            paginas=[1, 3, 99],
            sleep_time=0.25,
        )

        assert files == ["cjpg_00001.html", "cjpg_00003.html"]
        assert mock_session.get.call_args_list[1:] == [
            call("https://esaj.tjsp.jus.br/cjpg/trocarDePagina.do?pagina=3&conversationId=", timeout=_TIMEOUT)
        ]
        assert pausas == [0.25]

    def test_pagina_zero_repetida_e_alem_do_total(self, tmp_path, mocker, caplog):
        """Página 0 e além do total saem num aviso no logger do tribunal; a repetida baixa uma vez."""
        with caplog.at_level(logging.WARNING, logger="juscraper.tjsp"):
            _, files, urls, _, _, _ = self._download_with_mocks(
                tmp_path,
                mocker,
                n_pags=3,
                paginas=[0, 2, 2, 99],
            )

        assert files == ["cjpg_00002.html"]
        assert urls == ["https://esaj.tjsp.jus.br/cjpg/trocarDePagina.do?pagina=2&conversationId="]
        assert [(r.name, r.getMessage()) for r in caplog.records if r.name == "juscraper.tjsp"] == [
            ("juscraper.tjsp", "TJSP: páginas 0, 99 fora do intervalo 1-3"),
        ]

    def test_aviso_sai_no_logger_do_tribunal_de_u_base(self, tmp_path, mocker, caplog):
        with caplog.at_level(logging.WARNING, logger="juscraper.tjms"):
            _, files, *_ = self._download_with_mocks(tmp_path, mocker, n_pags=2, paginas=[1, 5], sigla="tjms")
        assert files == ["cjpg_00001.html"]

        assert [(r.name, r.getMessage()) for r in caplog.records] == [
            ("juscraper.tjms", "TJMS: página 5 fora do intervalo 1-2"),
        ]

    def test_range_step_preserves_page_order_and_request_urls(self, tmp_path, mocker):
        pausas = relogio_do_intervalo(mocker)

        _, files, _, mock_session, _, _ = self._download_with_mocks(
            tmp_path,
            mocker,
            n_pags=5,
            paginas=range(1, 8, 2),
            sleep_time=0.4,
        )

        assert files == [
            "cjpg_00001.html",
            "cjpg_00003.html",
            "cjpg_00005.html",
        ]
        assert mock_session.get.call_args_list[1:] == [
            call("https://esaj.tjsp.jus.br/cjpg/trocarDePagina.do?pagina=3&conversationId=", timeout=_TIMEOUT),
            call("https://esaj.tjsp.jus.br/cjpg/trocarDePagina.do?pagina=5&conversationId=", timeout=_TIMEOUT),
        ]
        assert pausas == [0.4, 0.4]

    def test_count_error_saves_debug_html_and_preserves_cause(self, tmp_path, mocker, caplog):
        mock_session = MagicMock()
        mock_session.get.return_value = self._make_mock_response("<html>diagnostico</html>")
        upstream_error = RuntimeError("falha ao contar páginas")
        mocker.patch(
            "juscraper.courts._esaj.cjpg_download.cjpg_n_pags",
            side_effect=upstream_error,
        )
        # A pasta de download ainda não existe: o diagnóstico precisa criá-la
        # junto com ``cjpg_debug``, senão o usuário recebe FileNotFoundError
        # no lugar do ValueError que aponta para o HTML salvo.
        download_path = tmp_path / "ainda_nao_existe"

        with (
            caplog.at_level(logging.ERROR, logger="juscraper.cjpg_download"),
            pytest.raises(ValueError, match="falha ao contar páginas") as exc_info,
        ):
            cjpg_download(
                pesquisa="teste",
                session=mock_session,
                u_base="https://esaj.tjsp.jus.br/",
                download_path=str(download_path),
            )

        assert exc_info.value.__cause__ is upstream_error
        debug_files = list(Path(download_path, "cjpg_debug").glob("cjpg_primeira_pagina_*.html"))
        assert len(debug_files) == 1
        assert debug_files[0].read_text(encoding="utf-8") == "<html>diagnostico</html>"
        assert str(debug_files[0]) in str(exc_info.value)
        assert any(
            record.name == "juscraper.cjpg_download"
            and record.levelno == logging.ERROR
            and "Erro ao extrair número de páginas" in record.getMessage()
            and str(debug_files[0]) in record.getMessage()
            for record in caplog.records
        )

    def test_pagina_sem_contagem_mantem_o_tipo_do_erro(self, tmp_path):
        """O formulário (sample real sem o aviso) no lugar da 1a página sobe como ``PaginaInesperadaError``."""
        zero_notice = "Não foi encontrado nenhum resultado correspondente à busca realizada."
        mock_session = MagicMock()
        mock_session.get.return_value = self._make_mock_response(
            load_sample("tjsp", "cjpg/no_results.html").replace(zero_notice, "")
        )

        with pytest.raises(PaginaInesperadaError, match=r"não traz a contagem.*HTML salvo em") as exc_info:
            cjpg_download(
                pesquisa="teste", session=mock_session, u_base="https://esaj.tjsp.jus.br/", download_path=str(tmp_path)
            )

        assert exc_info.value.tribunal == "TJSP"
        assert isinstance(exc_info.value.__cause__, PaginaInesperadaError)


class TestCJPGDateRangeValidation:
    """Pre-request date-range validation for the eSAJ 1-year limit (#91)."""

    def _patched_scraper(self):
        """Build a TJSPScraper whose session.get would fail the test if called."""
        scraper = juscraper.scraper('tjsp')
        # Replace session with a MagicMock that records calls — if validation
        # fails to short-circuit, .get() would be invoked and we can detect it.
        scraper.session = MagicMock()
        return scraper

    def test_range_over_one_year_raises_before_request(self):
        scraper = self._patched_scraper()
        with pytest.raises(ValueError, match="no máximo 1 ano"):
            scraper.cjpg_download(
                pesquisa="direito",
                data_julgamento_inicio="01/01/2020",
                data_julgamento_fim="31/12/2021",
            )
        # Crucially, nothing hit the network.
        scraper.session.get.assert_not_called()
        scraper.session.post.assert_not_called()

    def test_invalid_format_raises_before_request(self):
        # ISO + BR mixed are both accepted (coerced to backend format, refs #173).
        # Use a format the coercer cannot recognize (e.g. dotted) so the
        # downstream validate_intervalo_datas raises the expected error.
        scraper = self._patched_scraper()
        with pytest.raises(ValueError, match="Formato esperado"):
            scraper.cjpg_download(
                pesquisa="direito",
                data_julgamento_inicio="01.01.2020",
                data_julgamento_fim="31.12.2020",
            )
        scraper.session.get.assert_not_called()

    def test_inicio_after_fim_raises_before_request(self):
        scraper = self._patched_scraper()
        with pytest.raises(ValueError, match="posterior"):
            scraper.cjpg_download(
                pesquisa="direito",
                data_julgamento_inicio="31/12/2023",
                data_julgamento_fim="01/01/2023",
            )
        scraper.session.get.assert_not_called()

    def test_valid_one_year_window_proceeds_to_request(self):
        """A valid 1-year window should NOT short-circuit; the download
        proceeds and the mocked session receives the first GET."""
        scraper = self._patched_scraper()
        # Make the mock raise after the first .get() so we don't actually
        # exercise the parsing flow — we only care that validation passed.
        scraper.session.get.side_effect = RuntimeError("short-circuit after validate")
        with pytest.raises(RuntimeError, match="short-circuit"):
            scraper.cjpg_download(
                pesquisa="direito",
                data_julgamento_inicio="01/01/2023",
                data_julgamento_fim="31/12/2023",
            )
        assert scraper.session.get.called


def test_cjpg_download_usa_diretorio_sem_alterar_download_path(tmp_path, mocker):
    """``diretorio`` deve valer somente para a chamada atual."""
    scraper = juscraper.scraper("tjsp", download_path=str(tmp_path / "padrao"))
    alternativo = tmp_path / "alternativo"
    download = mocker.patch(
        "juscraper.courts._esaj.cjpg.cjpg_download_mod",
        return_value=str(alternativo),
    )

    resultado = scraper.cjpg_download("dano", paginas=1, diretorio=alternativo)

    assert resultado == str(alternativo)
    assert scraper.download_path == str(tmp_path / "padrao")
    assert download.call_args.kwargs["download_path"] == str(alternativo)


def test_cjpg_download_sem_diretorio_usa_download_path(tmp_path, mocker):
    """Sem ``diretorio``, o caminho configurado no scraper continua valendo."""
    caminho = tmp_path / "padrao"
    scraper = juscraper.scraper("tjsp", download_path=str(caminho))
    download = mocker.patch(
        "juscraper.courts._esaj.cjpg.cjpg_download_mod",
        return_value=str(caminho),
    )

    scraper.cjpg_download("dano", paginas=1)

    assert scraper.download_path == str(caminho)
    assert download.call_args.kwargs["download_path"] == str(caminho)


@pytest.mark.parametrize("tribunal", ["tjsp", "tjms"])
def test_cjpg_download_passa_a_sigla_do_tribunal_ao_download(tmp_path, mocker, tribunal):
    download = mocker.patch(
        "juscraper.courts._esaj.cjpg.cjpg_download_mod", return_value=str(tmp_path),
    )

    juscraper.scraper(tribunal, download_path=str(tmp_path)).cjpg_download("dano", paginas=1)

    assert download.call_args.kwargs["tribunal"] == tribunal.upper()
