"""
Tests for TJSP CPOPG functionality.
Includes both integration and unit tests.
"""
import tempfile
from pathlib import Path

import pandas as pd
import pytest

from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.cpopg_parse import cpopg_parse_manager, cpopg_parse_single_html, get_cpopg_download_links
from tests._helpers import com_nota, load_sample

from .test_utils import create_mock_response

_SAMPLES = Path(__file__).parent / 'samples' / 'cpopg'
_TABELAS = [
    'basicos', 'partes', 'movimentacoes', 'peticoes_diversas',
    'audiencias', 'historico_classes', 'incidentes', 'delegacia',
]


@pytest.fixture(scope="module")
def cpopg_um_processo(tjsp: TJSPScraper):
    """``cpopg`` de um processo, lido pelos testes de processo único e de estrutura."""
    return tjsp.cpopg('1000149-71.2024.8.26.0346', method='html')


@pytest.mark.integration
class TestCPOPGIntegration:
    """Integration tests for CPOPG that hit the real website."""

    @pytest.fixture(autouse=True)
    def setup(self, tjsp: TJSPScraper):
        """Set up test fixtures."""
        self.scraper = tjsp

    def test_cpopg_single_process(self, cpopg_um_processo):
        """Test downloading a single process from CPOPG."""
        results = cpopg_um_processo

        assert isinstance(results, dict)
        assert 'basicos' in results
        assert 'partes' in results
        assert 'movimentacoes' in results
        assert 'peticoes_diversas' in results

        # Check basic info
        assert isinstance(results['basicos'], pd.DataFrame)
        if len(results['basicos']) > 0:
            assert 'id_processo' in results['basicos'].columns

    def test_cpopg_multiple_processes(self):
        """Test downloading multiple processes from CPOPG."""
        process_ids = ['1000149-71.2024.8.26.0346']
        results = self.scraper.cpopg(process_ids, method='html')

        assert isinstance(results, dict)
        assert 'basicos' in results
        assert isinstance(results['basicos'], pd.DataFrame)

    def test_cpopg_result_structure(self, cpopg_um_processo):
        """Test that CPOPG results have expected structure."""
        results = cpopg_um_processo

        assert isinstance(results, dict)

        # All keys should be DataFrames
        for key, value in results.items():
            assert isinstance(value, pd.DataFrame), f"{key} should be a DataFrame"


class TestCPOPGUnit:
    """Unit tests for CPOPG parsing functions."""

    def test_get_cpopg_download_links_single_process(self):
        """Test extracting download links from single process page."""
        html = '''
        <html>
        <body>
            <form id="popupSenha" action="/cpopg/show.do?cdProcesso=12345">
            </form>
        </body>
        </html>
        '''
        mock_response = create_mock_response(html)
        links = get_cpopg_download_links(mock_response)

        assert isinstance(links, list)
        assert len(links) > 0
        assert 'show.do' in links[0]

    def test_get_cpopg_download_links_multiple_processes(self):
        """Test extracting download links from multiple processes page."""
        html = '''
        <html>
        <body>
            <div id="listagemDeProcessos">
                <a href="/cpopg/show.do?cdProcesso=12345">Process 1</a>
                <a href="/cpopg/show.do?cdProcesso=12346">Process 2</a>
            </div>
        </body>
        </html>
        '''
        mock_response = create_mock_response(html)
        links = get_cpopg_download_links(mock_response)

        assert isinstance(links, list)
        assert len(links) >= 0

    def test_get_cpopg_download_links_lista_ignora_ancoras(self):
        """Busca real com ação penal + execução da pena e o colapso "Incidentes e recursos" (href="#")."""
        mock_response = create_mock_response(load_sample('tjsp', 'cpopg/search_lista.html'))
        links = get_cpopg_download_links(mock_response)

        assert len(links) == 2
        assert all(link.startswith('/cpopg/show.do?') for link in links)
        assert 'processo.codigo=8L0002YR00000' in links[0]
        assert 'processo.codigo=DY00007260000' in links[1]

    def test_get_cpopg_download_links_bloqueio_sem_links(self):
        """O aviso de consultas simultâneas não tem processos; quem trata é o download."""
        mock_response = create_mock_response(load_sample('tjsp', 'cpopg/search_consultas_simultaneas.html'))
        assert get_cpopg_download_links(mock_response) == []

    def test_cpopg_parse_single_html(self):
        """Test parsing a single CPOPG HTML file."""
        html = '''
        <html>
        <body>
            <span id="numeroProcesso">1000149-71.2024.8.26.0346</span>
            <span id="classeProcesso">Procedimento Comum Cível</span>
            <span id="assuntoProcesso">Responsabilidade do Fornecedor</span>
            <span id="foroProcesso">Foro de Martinópolis</span>
            <span id="varaProcesso">2ª Vara Judicial</span>
            <span id="juizProcesso">RENATA ESSER DE SOUZA</span>
            <div id="dataHoraDistribuicaoProcesso">06/02/2024 às 13:47 - Livre</div>
            <div id="valorAcaoProcesso">R$ 81.439,78</div>

            <table id="tablePartesPrincipais">
                <tr>
                    <td><span class="tipoDeParticipacao">Reqte</span></td>
                    <td>Parte Ficticia 1<br>Advogado:<br>Advogado Ficticio 1</td>
                </tr>
                <tr>
                    <td><span class="tipoDeParticipacao">Reqda</span></td>
                    <td>BANCO BRADESCO S.A.<br>Advogado:<br>Advogado Ficticio 2</td>
                </tr>
            </table>

            <tbody id="tabelaTodasMovimentacoes">
                <tr class="containerMovimentacao">
                    <td>05/02/2025</td>
                    <td></td>
                    <td>Remetidos os Autos para o Tribunal de Justiça</td>
                </tr>
                <tr class="containerMovimentacao">
                    <td>04/12/2024</td>
                    <td></td>
                    <td>Contrarrazões Juntada</td>
                </tr>
            </tbody>

            <h2 class="subtitle tituloDoBloco">Petições diversas</h2>
            <table>
                <tr><th>Data</th><th>Tipo</th></tr>
                <tr>
                    <td>14/02/2024</td>
                    <td>Emenda à Inicial</td>
                </tr>
                <tr>
                    <td>19/03/2024</td>
                    <td>Contestação</td>
                </tr>
            </table>
        </body>
        </html>
        '''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            result = cpopg_parse_single_html(temp_path)

            assert isinstance(result, dict)
            assert 'basicos' in result
            assert 'partes' in result
            assert 'movimentacoes' in result
            assert 'peticoes_diversas' in result

            # Check basic info
            assert result['basicos'].iloc[0]['id_processo'] == '1000149-71.2024.8.26.0346'
            assert 'Procedimento Comum Cível' in result['basicos'].iloc[0]['classe']

            # Check partes
            assert len(result['partes']) == 2
            assert result['partes'].iloc[0]['tipo'] == 'Reqte'

            # Check movimentacoes
            assert len(result['movimentacoes']) == 2
            assert '05/02/2025' in result['movimentacoes'].iloc[0]['data']

            # Check peticoes
            assert len(result['peticoes_diversas']) == 2
        finally:
            Path(temp_path).unlink()

    def test_cpopg_parse_manager_directory(self):
        """Test parsing multiple CPOPG files from directory."""
        html = '''
        <html>
        <body>
            <span id="numeroProcesso">1000149-71.2024.8.26.0346</span>
            <span id="classeProcesso">Procedimento Comum Cível</span>
        </body>
        </html>
        '''

        with tempfile.TemporaryDirectory() as temp_dir:
            file1 = Path(temp_dir) / 'process1.html'
            file2 = Path(temp_dir) / 'process2.html'

            with file1.open('w', encoding='utf-8') as f:
                f.write(html)
            with file2.open('w', encoding='utf-8') as f:
                f.write(html.replace('1000149', '1000150'))

            result = cpopg_parse_manager(temp_dir)

            assert isinstance(result, dict)
            assert 'basicos' in result
            assert len(result['basicos']) == 2
            assert result['basicos'].index.tolist() == [0, 1]  # numeração única entre os arquivos

            single_result = cpopg_parse_manager(str(file1))
            assert len(single_result['basicos']) == 1

            unsupported = Path(temp_dir) / 'unsupported.txt'
            unsupported.write_text('unsupported', encoding='utf-8')
            with pytest.raises(ValueError, match='Unknown file extension'):
                cpopg_parse_manager(str(unsupported))

    def test_cpopg_parse_manager_empty_directory_raises(self, tmp_path):
        """A directory without candidate files raises instead of returning ``{}``."""
        with pytest.raises(ValueError, match=r'nenhum arquivo candidato') as excinfo:
            cpopg_parse_manager(str(tmp_path))

        assert str(tmp_path) in str(excinfo.value)

    def test_cpopg_parse_manager_all_files_failing_raises(self, tmp_path):
        """A directory whose every candidate fails to parse reports the failure count and the first error."""
        quebrado = tmp_path / 'quebrado.html'
        quebrado.write_bytes(b'\xff\xfe\xfa invalido em utf-8')

        with pytest.raises(ValueError, match=r'1 arquivo\(s\) candidato\(s\), 1 com erro') as excinfo:
            cpopg_parse_manager(str(tmp_path))

        assert str(tmp_path) in str(excinfo.value)
        assert 'Primeiro erro, em quebrado.html' in str(excinfo.value)

    def test_cpopg_parse_manager_all_files_failing_shows_the_notes_of_the_first_error(self, tmp_path, monkeypatch):
        """The notes of the first error go into the message, which ``{erro}`` used to hide."""
        (tmp_path / 'quebrado.html').write_text('<html></html>', encoding='utf-8')

        def falhar(_caminho):
            raise com_nota(ValueError('marcação ilegível'), 'Os arquivos baixados ficaram em /tmp/x.')

        monkeypatch.setattr('juscraper.courts._esaj.cpopg_parse.cpopg_parse_single', falhar)
        with pytest.raises(ValueError, match=r"quebrado\.html: ValueError\('marcação ilegível'\) Os arquivos baixados"):
            cpopg_parse_manager(str(tmp_path))

    def test_cpopg_parse_manager_broken_file_becomes_failure_row(self, tmp_path):
        """A broken file next to a readable one keeps a row with motivo_falha and goes into a warning."""
        pasta = tmp_path / '10093677620178260344'
        pasta.mkdir()
        valido = pasta / 'show_outros_assuntos.html'
        valido.write_text(load_sample('tjsp', 'cpopg/show_outros_assuntos.html'), encoding='utf-8')
        quebrado = pasta / 'quebrado.html'
        quebrado.write_bytes(b'\xff\xfe\xfa invalido em utf-8')

        with pytest.warns(UserWarning, match=r'cpopg_parse: 1 leitura\(s\) de arquivo falharam.*quebrado\.html'):
            result = cpopg_parse_manager(str(tmp_path))

        assert list(result) == _TABELAS
        basicos = result['basicos']
        assert basicos[['file_path', 'id_processo', 'motivo_falha']].to_dict('records') == [
            {'file_path': str(valido), 'id_processo': '1009367-76.2017.8.26.0344', 'motivo_falha': None},
            {'file_path': str(quebrado), 'id_processo': '1009367-76.2017.8.26.0344',
             'motivo_falha': 'resposta_inesperada'},
        ]
        assert basicos.index.tolist() == [0, 1]  # a linha de falha continua a numeração, sem índice repetido
        assert basicos.iloc[1].drop(['file_path', 'id_processo', 'motivo_falha']).isna().all()

    def test_cpopg_parse_empty_file(self):
        """Test parsing an empty CPOPG HTML file."""
        html = '<html><body></body></html>'

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            result = cpopg_parse_single_html(temp_path)

            assert isinstance(result, dict)
            assert 'basicos' in result
            assert len(result['basicos']) == 1
            # Should have empty DataFrames for other tables
            assert len(result['partes']) == 0
            assert len(result['movimentacoes']) == 0
            assert list(result['partes'].columns) == ['file_path', 'tipo', 'nome', 'advogados', 'reu_preso']
            assert list(result['movimentacoes'].columns) == [
                'file_path',
                'data',
                'movimento',
                'observacao',
                'cd_documento',
                'documento_publico',
                'caminho_documento',
            ]
            assert list(result['peticoes_diversas'].columns) == ['file_path', 'data', 'tipo']
        finally:
            Path(temp_path).unlink()

    def test_parse_alternative_template(self):
        """Test parsing incidente template (unj-larger with CNJ, no id=numeroProcesso)."""
        html = '''
        <html><body>
        <div class="unj-entity-header__summary__barra">
            <div id="containerDadosPrincipaisProcesso" class="container">
                <div class="row">
                    <div class="col-lg-12 col-xl-13">
                        <span class="unj-label">Execução de Sentença</span>
                        <div>
                            <span class="unj-larger">
                                Cumprimento de Sentença contra a Fazenda Pública&nbsp;(0015615-74.2025.8.26.0577)
                            </span>
                        </div>
                    </div>
                </div>
                <div class="row">
                    <div class="col-lg-2 col-xl-3 mb-3">
                        <span class="unj-label">Assunto</span>
                        <div><span id="assuntoProcesso">Reajuste de Prestações</span></div>
                    </div>
                    <div class="col-lg-2 col-xl-2 mb-2">
                        <span class="unj-label">Foro</span>
                        <div><span id="foroProcesso">Foro de São José dos Campos</span></div>
                    </div>
                    <div class="col-lg-3 col-xl-2 mb-2">
                        <span class="unj-label">Vara</span>
                        <div><span id="varaProcesso">Anexo do Juizado Especial</span></div>
                    </div>
                </div>
            </div>
        </div>
        </body></html>
        '''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            result = cpopg_parse_single_html(temp_path)
            basicos = result['basicos'].iloc[0]

            assert basicos['id_processo'] == '0015615-74.2025.8.26.0577'
            assert basicos['classe'] == 'Cumprimento de Sentença contra a Fazenda Pública'
            assert basicos['assunto'] == 'Reajuste de Prestações'
            assert basicos['foro'] == 'Foro de São José dos Campos'
            assert basicos['vara'] == 'Anexo do Juizado Especial'
        finally:
            Path(temp_path).unlink()

    def test_parse_extra_fields_standard_template(self):
        """Test extra fields (Outros assuntos, Controle) are captured in standard template."""
        html = '''
        <html><body>
        <div class="unj-entity-header__summary__barra">
            <div id="containerDadosPrincipaisProcesso" class="container">
                <div class="row">
                    <div class="col-lg-12">
                        <span id="numeroProcesso" class="unj-larger-1">1009367-76.2017.8.26.0344</span>
                    </div>
                </div>
                <div class="row">
                    <div class="col-lg-3">
                        <span class="unj-label">Classe</span>
                        <div><span id="classeProcesso">Procedimento Comum Cível</span></div>
                    </div>
                    <div class="col-lg-2">
                        <span class="unj-label">Foro</span>
                        <div><span id="foroProcesso">Foro de Marília</span></div>
                    </div>
                </div>
            </div>
        </div>
        <div id="maisDetalhes" class="collapse">
            <div class="row">
                <div class="col-lg-3 mb-2">
                    <span class="unj-label">Controle</span>
                    <div id="numeroControleProcesso">2017/006364</div>
                </div>
                <div class="col-lg-2 mb-2">
                    <span class="unj-label">Área</span>
                    <div id="areaProcesso"><span>Cível</span></div>
                </div>
                <div class="col-lg-2 mb-2">
                    <span class="unj-label">Outros assuntos</span>
                    <div><span>ICMS/ Imposto sobre Circulação de Mercadorias</span></div>
                </div>
            </div>
        </div>
        </body></html>
        '''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            result = cpopg_parse_single_html(temp_path)
            basicos = result['basicos'].iloc[0]

            assert basicos['id_processo'] == '1009367-76.2017.8.26.0344'
            assert basicos['classe'] == 'Procedimento Comum Cível'
            assert basicos['foro'] == 'Foro de Marília'
            assert basicos['controle'] == '2017/006364'
            assert basicos['area'] == 'Cível'
            assert basicos['outros_assuntos'] == 'ICMS/ Imposto sobre Circulação de Mercadorias'
        finally:
            Path(temp_path).unlink()

    def test_parse_alternative_template_with_processo_principal(self):
        """Test incidente template captures Processo principal field."""
        html = '''
        <html><body>
        <div class="unj-entity-header__summary__barra">
            <div id="containerDadosPrincipaisProcesso" class="container">
                <div class="row">
                    <div class="col-lg-12 col-xl-13">
                        <span class="unj-label">Execução de Sentença</span>
                        <div>
                            <span class="unj-larger">
                                Cumprimento de Sentença contra a Fazenda Pública&nbsp;(0000384-69.2025.8.26.0136)
                            </span>
                            <span class="unj-tag">Extinto</span>
                        </div>
                    </div>
                </div>
                <div class="row">
                    <div class="col-lg-2 col-xl-3 mb-3">
                        <span class="unj-label">Assunto</span>
                        <div><span id="assuntoProcesso">Gratificações e Adicionais</span></div>
                    </div>
                    <div class="col-lg-2 col-xl-2 mb-2">
                        <span class="unj-label">Foro</span>
                        <div><span id="foroProcesso">Foro de Cerqueira César</span></div>
                    </div>
                    <div class="col-lg-3 col-xl-2 mb-2">
                        <span class="unj-label">Vara</span>
                        <div><span id="varaProcesso">Juizado Especial Cível e Criminal</span></div>
                    </div>
                    <div class="col-lg-4 col-xl-3 mb-2">
                        <span class="unj-label">Processo principal</span>
                        <div><a class="processoPrinc" href="#">1002742-24.2024.8.26.0136</a></div>
                    </div>
                </div>
            </div>
        </div>
        <div id="maisDetalhes" class="collapse">
            <div class="row">
                <div class="col-lg-3 mb-2">
                    <span class="unj-label">Recebido em </span>
                    <div id="dataHoraDistribuicaoProcesso">28/02/2025 às 12:15</div>
                </div>
                <div class="col-lg-3 mb-2">
                    <span class="unj-label">Controle</span>
                    <div id="numeroControleProcesso">2024/001363</div>
                </div>
                <div class="col-lg-2 mb-2">
                    <span class="unj-label">Área</span>
                    <div id="areaProcesso"><span>Cível</span></div>
                </div>
            </div>
        </div>
        </body></html>
        '''

        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name

        try:
            result = cpopg_parse_single_html(temp_path)
            basicos = result['basicos'].iloc[0]

            assert basicos['id_processo'] == '0000384-69.2025.8.26.0136'
            assert basicos['classe'] == 'Cumprimento de Sentença contra a Fazenda Pública'
            assert basicos['assunto'] == 'Gratificações e Adicionais'
            assert basicos['foro'] == 'Foro de Cerqueira César'
            assert basicos['vara'] == 'Juizado Especial Cível e Criminal'
            assert basicos['processo_principal'] == '1002742-24.2024.8.26.0136'
            assert basicos['data_distribuicao'] == '28/02/2025 às 12:15'
            assert basicos['controle'] == '2024/001363'
            assert basicos['area'] == 'Cível'
        finally:
            Path(temp_path).unlink()

    @pytest.mark.parametrize(
        ('sample_name', 'basic_values', 'party_values', 'n_movimentacoes', 'petition'),
        [
            pytest.param(
                'show_outros_assuntos.html',
                {
                    'id_processo': '1009367-76.2017.8.26.0344',
                    'classe': 'Procedimento do Juizado Especial da Fazenda Pública',
                    'assunto': 'Repetição de indébito',
                    'foro': 'Foro de Marília',
                    'vara': 'Vara da Fazenda Pública',
                    'juiz': 'WALMIR IDALENCIO DOS SANTOS CRUZ',
                    'data_distribuicao': '06/06/2017 às 09:08 - Livre',
                    'valor_acao': 'R$         10.000,00',
                    'situacao': 'Extinto',
                    'tipo_distribuicao': 'Livre',
                    'controle': '2017/006364',
                    'area': 'Cível',
                    'outros_assuntos': 'ICMS/ Imposto sobre Circulação de Mercadorias',
                },
                {
                    'tipo': 'Reqte',
                    'nome': 'Parte Ficticia 1',
                    'advogados': ['Advogado Ficticio 1', 'Advogado Ficticio 2'],
                    'reu_preso': False,
                },
                35,
                {'data': '06/07/2017', 'tipo': 'Contestação'},
                id='principal',
            ),
            pytest.param(
                'show_incidente.html',
                {
                    'id_processo': '0000564-95.2025.8.26.0068',
                    'classe': 'Cumprimento de sentença',
                    'assunto': 'Atraso de vôo',
                    'foro': 'Foro de Barueri',
                    'vara': '1ª Vara do Juizado Especial Cível e Criminal',
                    'juiz': None,
                    'data_distribuicao': '27/11/2024 às 18:14',
                    'valor_acao': None,
                    'situacao': 'Extinto',
                    'tipo_distribuicao': None,
                    'processo_principal': '1013762-56.2023.8.26.0068',
                    'controle': '2023/002711',
                    'area': 'Cível',
                },
                {
                    'tipo': 'Exeqte',
                    'nome': 'Exequente Ficticio',
                    'advogados': ['Advogado do Exequente'],
                    'reu_preso': False,
                },
                0,
                {'data': '13/02/2025', 'tipo': 'Pedido de Expedição de Mandado de Levantamento'},
                id='incidente',
                marks=pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning'),
            ),
        ],
    )
    def test_cpopg_parse_sample_contract(
        self,
        sample_name,
        basic_values,
        party_values,
        n_movimentacoes,
        petition,
    ):
        """Ordem dos campos e forma das tabelas no processo principal e no incidente.

        ``show_outros_assuntos.html`` é o arquivo que o ``cpopg_download`` grava, com as
        movimentações; ``show_incidente.html`` é a página crua, sem elas. Das petições
        diversas, confere uma petição real.
        """
        sample_path = _SAMPLES / sample_name
        result = cpopg_parse_single_html(str(sample_path))

        assert list(result) == _TABELAS
        assert list(result['basicos'].columns) == ['file_path', *basic_values]
        assert result['basicos'].iloc[0].to_dict() == {'file_path': str(sample_path), **basic_values}
        assert list(result['partes'].columns) == ['file_path', 'tipo', 'nome', 'advogados', 'reu_preso']
        assert result['partes'].iloc[0].to_dict() == {'file_path': str(sample_path), **party_values}
        movimentacoes = result['movimentacoes']
        assert list(movimentacoes.columns) == [
            'file_path',
            'data',
            'movimento',
            'observacao',
            'cd_documento',
            'documento_publico',
            'caminho_documento',
        ]
        assert len(movimentacoes) == n_movimentacoes
        peticoes = result['peticoes_diversas']
        assert list(peticoes.columns) == ['file_path', 'data', 'tipo']
        assert petition in peticoes[['data', 'tipo']].to_dict('records')

    def test_cpopg_parse_movimentacoes_gravadas_pelo_download(self):
        """Movimentações que o ``cpopg_download`` junta à página: com e sem documento vinculado."""
        sample_path = _SAMPLES / 'show_outros_assuntos.html'

        movimentacoes = cpopg_parse_single_html(str(sample_path))['movimentacoes']

        primeira = movimentacoes.iloc[0]
        assert (primeira['data'], primeira['movimento'], primeira['observacao']) == (
            '08/04/2025', 'Arquivado Definitivamente', '',
        )
        assert pd.isna(primeira['cd_documento'])
        assert primeira['documento_publico'] is None
        com_documento = movimentacoes[movimentacoes['cd_documento'].notna()]
        assert com_documento.iloc[0].to_dict() == {
            'file_path': str(sample_path),
            'data': '08/04/2025',
            'movimento': 'Trânsito em Julgado às partes',
            'observacao': (
                'Certifico e dou fé que a r. Sentença transitou em julgado em 17/02/2025. '
                'Certifico ainda que, não havendo atos a cumprir, o processo foi definitivamente '
                'baixado no sistema.'
            ),
            'cd_documento': '96501176',
            'documento_publico': False,
            'caminho_documento': None,
        }

    def test_cpopg_parse_avisa_movimentacoes_nao_carregadas(self):
        """Página salva sem a lista carregada avisa em vez de parecer processo sem movimentações."""
        sample_path = _SAMPLES / 'show_principal.html'

        with pytest.warns(UserWarning, match='não traz as movimentações'):
            result = cpopg_parse_single_html(str(sample_path))

        assert result['movimentacoes'].empty

    @pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
    @pytest.mark.parametrize(
        ('sample_name', 'n_peticoes', 'primeira'),
        [
            ('search.html', 27, ('14/02/2024', 'Emenda à Inicial')),
            ('show_principal.html', 4, ('17/02/2025', 'Contestação')),
            ('show_incidente.html', 1, ('13/02/2025', 'Pedido de Expedição de Mandado de Levantamento')),
            (
                'show_sociedade_advogados.html',
                5,
                ('24/02/2021', 'Impugnação aos Embargos à Execução Fiscal (ART. 17, DA LEI 6.830/80)'),
            ),
        ],
    )
    def test_cpopg_parse_peticoes_diversas_ignora_separador_do_cabecalho(self, sample_name, n_peticoes, primeira):
        """A linha separadora do ``<thead>`` (duas ``<td>`` vazias) não vira petição."""
        peticoes = cpopg_parse_single_html(str(_SAMPLES / sample_name))['peticoes_diversas']

        assert len(peticoes) == n_peticoes
        assert (peticoes[['data', 'tipo']] != '').all(axis=None)
        assert tuple(peticoes.iloc[0][['data', 'tipo']]) == primeira

    @pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
    def test_cpopg_parse_principal_situacao_e_advogada(self):
        """Situação vem do labelSituacaoProcesso, não da etiqueta de prioridade; "Advogada:" separa como "Advogado:".

        As partes vêm da lista completa (``tableTodasPartes``), com os 9 autores;
        a tabela principal mostra só o primeiro e a ré.
        """
        sample_path = _SAMPLES / 'show_principal.html'

        result = cpopg_parse_single_html(str(sample_path))

        assert result['basicos'].iloc[0]['situacao'] == 'Extinto'
        partes = result['partes']
        assert len(partes) == 10
        assert partes.iloc[0][['tipo', 'nome']].tolist() == ['Reqte', 'Autor Um']
        assert partes.iloc[0]['advogados'] == ['Advogado Ficticio', 'Advogada Ficticia']
        assert partes.iloc[8]['nome'] == 'Autor Nove'
        assert partes.iloc[9][['tipo', 'nome']].tolist() == ['Reqda', 'AZUL LINHAS AÉREAS BRASILEIRAS']
        assert partes.iloc[9]['advogados'] == ['Advogado da Re']
        assert not partes['nome'].str.contains('Advogad').any()

    @pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
    def test_cpopg_parse_processo_em_andamento_sem_situacao(self):
        """Sem etiqueta de situação no cabeçalho, a coluna sai ``None``."""
        html = load_sample('tjsp', 'cpopg/show_principal.html').replace(
            '<span id="labelSituacaoProcesso" class="unj-tag">Extinto</span>', ''
        )
        with tempfile.NamedTemporaryFile(mode='w', suffix='.html', delete=False, encoding='utf-8') as f:
            f.write(html)
            temp_path = f.name
        try:
            result = cpopg_parse_single_html(temp_path)
        finally:
            Path(temp_path).unlink()

        assert result['basicos'].iloc[0]['situacao'] is None

    def test_cpopg_parse_movimento_com_documento_vinculado(self):
        """Na tabela antiga, a descrição das linhas com documento fica dentro do link."""
        sample_path = _SAMPLES / 'search.html'

        movimentacoes = cpopg_parse_single_html(str(sample_path))['movimentacoes']

        assert len(movimentacoes) == 118
        assert movimentacoes['movimento'].ne('').all()
        assert movimentacoes.iloc[1]['movimento'] == 'Certidão de Cartório Expedida'

    @pytest.mark.parametrize('rotulo', ['Soc. Advogados:', 'Def. Púb:', 'Procurador:'])
    def test_cpopg_parse_separa_representante_por_qualquer_rotulo(self, tmp_path, rotulo):
        """Qualquer rótulo de representante separa o nome da parte, não só "Advogado:"/"Advogada:".

        O sample traz "Soc. Advogados:" (baixado com ``baixar_movimentacoes=False``);
        "Def. Púb:" e "Procurador:" aparecem em outros processos e trocam só o texto do rótulo.
        """
        html = load_sample('tjsp', 'cpopg/show_sociedade_advogados.html')
        arquivo = tmp_path / 'processo.html'
        arquivo.write_text(html.replace('Soc. Advogados:', rotulo), encoding='utf-8')

        result = cpopg_parse_single_html(str(arquivo))

        partes = result['partes']
        assert partes[['tipo', 'nome']].values.tolist() == [
            ['Embargte', 'Banco Bradesco S.A.'],
            ['Embargdo', 'PREFEITURA MUNICIPAL DE TANABI'],
        ]
        assert partes['advogados'].tolist() == [['Advogado do Banco'], ['PROCURADORIA DO MUNICÍPIO DE TANABI']]
        assert result['movimentacoes'].empty

    @pytest.mark.parametrize(
        ('rotulo', 'chave'),
        [
            ('Crèche Maître Flûte Naïf', 'creche_maitre_flute_naif'),
            ('Nº de controle', 'n_de_controle'),
            ('1ª Vara:', '1_vara'),
        ],
        ids=['acento_fora_do_portugues', 'ordinal_masculino_sai', 'ordinal_feminino_sai'],
    )
    def test_cpopg_parse_campo_dinamico_tira_qualquer_acento_e_so_o_acento(self, tmp_path, rotulo, chave):
        """Qualquer letra acentuada vira a letra sem acento; "º" e "ª" não são acento e saem da chave."""
        html = load_sample('tjsp', 'cpopg/show_outros_assuntos.html')
        assert html.count('class="unj-label">Controle<') == 1
        arquivo = tmp_path / 'processo.html'
        html = html.replace('class="unj-label">Controle<', f'class="unj-label">{rotulo}<')
        arquivo.write_text(html, encoding='utf-8')

        basicos = cpopg_parse_single_html(str(arquivo))['basicos'].iloc[0]

        assert basicos[chave] == '2017/006364'

    def test_cpopg_parse_rotulo_dinamico_preenche_campo_que_o_id_nao_achou(self, tmp_path):
        """O rótulo "Valor da ação" preenche ``valor_acao`` quando a div do valor vem sem o id ``valorAcaoProcesso``.

        Os campos que o seletor por id já preencheu ficam com o valor do seletor.
        """
        html = load_sample('tjsp', 'cpopg/show_outros_assuntos.html')
        assert html.count('<div id="valorAcaoProcesso">') == 1
        arquivo = tmp_path / 'processo.html'
        arquivo.write_text(html.replace('<div id="valorAcaoProcesso">', '<div>'), encoding='utf-8')

        basicos = cpopg_parse_single_html(str(arquivo))['basicos'].iloc[0]

        assert basicos['valor_acao'] == 'R$         10.000,00'
        assert basicos['data_distribuicao'] == '06/06/2017 às 09:08 - Livre'

    def test_cpopg_parse_campo_dinamico_tira_acentos_do_rotulo(self, tmp_path):
        """O rótulo de um campo dinâmico vira a chave sem acento, para todas as vogais acentuadas do português.

        O sample traz só "Área", "Distribuição" e "Valor da ação"; o rótulo aqui
        troca o texto de "Controle" para exercitar as demais letras.
        """
        html = load_sample('tjsp', 'cpopg/show_outros_assuntos.html')
        assert html.count('class="unj-label">Controle<') == 1
        rotulo = 'Remessa à Câmara Competência até Juízo Órgão Cônjuge Observações Último Freqüência'
        arquivo = tmp_path / 'processo.html'
        html = html.replace('class="unj-label">Controle<', f'class="unj-label">{rotulo}<')
        arquivo.write_text(html, encoding='utf-8')

        basicos = cpopg_parse_single_html(str(arquivo))['basicos'].iloc[0]

        chave = 'remessa_a_camara_competencia_ate_juizo_orgao_conjuge_observacoes_ultimo_frequencia'
        assert basicos[chave] == '2017/006364'
        assert 'controle' not in basicos.index
