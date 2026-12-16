"""Blocos da página do processo lidos pelo ``cpopg`` do eSAJ: audiências, histórico de classes, incidentes e delegacia.

E o ``tipo_distribuicao`` de ``basicos``. Os samples ``show_criminal.html`` (ação
penal com flagrante) e ``show_execucao.html`` (execução da pena) do TJSP trazem
os blocos com linhas. No TJAC, TJAL, TJAM e TJCE, os ``search.html`` trazem
as audiências e os incidentes com a frase "Não há ...", e os samples das partes
(``search_todas_as_partes.html``, ``search_reu_preso.html``) trazem linhas de
audiências, de histórico de classes e, no TJCE, um incidente. Adaptado do tjsp-criminal, de Thaís Lima
(``etapa3_ler.py``, ``tabela_da_secao`` e ``ler_processo``).
"""
from pathlib import Path

import pandas as pd
import pytest

from juscraper.core.html import parse_html
from juscraper.courts._esaj.cpopg_parse import cpopg_parse_single_html, ordenar_basicos
from juscraper.courts._esaj.secoes import linhas_da_tabela, tabela_da_secao, tabela_das_audiencias

_TESTS = Path(__file__).resolve().parents[1]


def _sample(sigla: str, nome: str) -> Path:
    return _TESTS / sigla / 'samples' / 'cpopg' / nome


def _ler(sigla: str, nome: str) -> dict[str, pd.DataFrame]:
    return cpopg_parse_single_html(str(_sample(sigla, nome)))


def _linhas(tabela: pd.DataFrame) -> list[dict]:
    """As linhas sem ``file_path``, com ``None`` no lugar do vazio do pandas."""
    return tabela.drop(columns='file_path').astype(object).where(tabela.notna(), None).to_dict('records')


def test_acao_penal_traz_os_quatro_blocos():
    """Ação penal com flagrante: delegacia, duas audiências, histórico do flagrante à ação penal e um incidente."""
    caminho = str(_sample('tjsp', 'show_criminal.html'))

    resultado = _ler('tjsp', 'show_criminal.html')

    assert _linhas(resultado['audiencias']) == [
        {'data': '24/08/2026', 'audiencia': 'Instrução, Debates e Julgamento', 'situacao': 'Redesignada',
         'qt_pessoas': '2'},
        {'data': '21/09/2026', 'audiencia': 'Instrução, Debates e Julgamento', 'situacao': 'Realizada',
         'qt_pessoas': '2'},
    ]
    assert _linhas(resultado['historico_classes']) == [
        {'data': '19/02/2026', 'tipo': 'Evolução', 'classe': 'Ação Penal - Procedimento Ordinário',
         'area': 'Criminal', 'motivo': '-'},
        {'data': '26/01/2026', 'tipo': 'Evolução', 'classe': 'Inquérito Policial', 'area': 'Criminal', 'motivo': '-'},
        {'data': '14/01/2026', 'tipo': 'Inicial', 'classe': 'Auto de Prisão em Flagrante', 'area': 'Criminal',
         'motivo': '-'},
    ]
    assert _linhas(resultado['incidentes']) == [
        {'data': '04/09/2026', 'classe': 'Restituição de Coisas Apreendidas',
         'id_incidente': '0014641-92.2026.8.26.0224', 'cd_incidente': '68001T08E0000'},
    ]
    delegacia = _linhas(resultado['delegacia'])
    assert delegacia[0] == {
        'documento': 'Comunicação de Prisão em Flagrante', 'numero': '2016381/2026',
        'distrito_policial': 'NUCLEO DE ROUBO DE CARGAS', 'municipio': 'Guarulhos-SP',
    }
    assert [linha['documento'] for linha in delegacia] == [
        *['Comunicação de Prisão em Flagrante'] * 3, 'Boletim de Ocorrência',
    ]
    for nome in ('audiencias', 'historico_classes', 'incidentes', 'delegacia'):
        assert (resultado[nome]['file_path'] == caminho).all()


def test_execucao_traz_incidente_sem_cnj_e_recurso():
    """Execução da pena: o incidente sem CNJ ("Progressão de Regime - 00001") fica com o código do link."""
    resultado = _ler('tjsp', 'show_execucao.html')

    assert _linhas(resultado['incidentes']) == [
        {'data': '02/10/2020', 'classe': 'Progressão de Regime - 00001', 'id_incidente': None,
         'cd_incidente': '150001RIT0001'},
        {'data': '04/08/2023', 'classe': 'Agravo de Execução Penal', 'id_incidente': '0014804-44.2023.8.26.0041',
         'cd_incidente': '150003YWW0000'},
    ]
    assert _linhas(resultado['historico_classes']) == [
        {'data': '22/09/2020', 'tipo': 'Correção', 'classe': 'Execução da Pena', 'area': 'Criminal', 'motivo': '-'},
        {'data': '17/04/2019', 'tipo': 'Inicial', 'classe': 'Execução Provisória', 'area': 'Criminal', 'motivo': '-'},
    ]
    assert [linha['documento'] for linha in _linhas(resultado['delegacia'])] == [
        'Boletim de Ocorrência', 'Inquérito Policial',
    ]
    assert resultado['audiencias'].empty


@pytest.mark.parametrize(
    ('nome', 'incidentes'),
    [
        ('search.html', [
            ('14/07/2025', 'Cumprimento de sentença', '0000586-95.2025.8.26.0346', '9M0002NDZ0000'),
            ('09/09/2025', 'Cumprimento de sentença', '0000788-72.2025.8.26.0346', '9M0002THU0000'),
        ]),
        ('show_principal.html', [
            ('02/10/2025', 'Cumprimento de sentença', '0000486-95.2025.8.26.0264', '7C0000XX90000'),
        ]),
        ('show_sociedade_advogados.html', [
            ('11/09/2026', 'Cumprimento de Sentença contra a Fazenda Pública', '0000864-31.2026.8.26.0615',
             'H30001R530000'),
        ]),
    ],
)
@pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
def test_incidentes_dos_processos_civeis_do_tjsp(nome, incidentes):
    """Cumprimento de sentença listado como incidente, com o CNJ tirado da classe."""
    tabela = _ler('tjsp', nome)['incidentes']

    assert list(tabela[['data', 'classe', 'id_incidente', 'cd_incidente']].itertuples(index=False, name=None)) == (
        incidentes
    )


def test_historico_de_classes_civel_do_tjsp():
    """Correção de classe num processo cível, com o motivo escrito pelo cartório."""
    tabela = _ler('tjsp', 'show_outros_assuntos.html')['historico_classes']

    assert _linhas(tabela) == [
        {'data': '20/01/2025', 'tipo': 'Correção', 'classe': 'Procedimento do Juizado Especial da Fazenda Pública',
         'area': 'Cível', 'motivo': 'determinação judicial'},
        {'data': '06/06/2017', 'tipo': 'Inicial', 'classe': 'Procedimento Comum Cível', 'area': 'Cível',
         'motivo': '-'},
    ]


_FAMILIA = pytest.mark.parametrize(
    ('sigla', 'nome'),
    [
        ('tjac', 'search.html'),
        ('tjal', 'search.html'),
        ('tjam', 'search.html'),
        ('tjce', 'search.html'),
        ('tjsp', 'show_outros_assuntos.html'),
        ('tjsp', 'show_principal.html'),
    ],
)


@_FAMILIA
@pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
def test_audiencias_sem_linha_nao_viram_audiencia(sigla, nome):
    """"Não há Audiências futuras" (uma célula com ``colspan``) não vira linha, e a âncora acha a tabela."""
    doc = parse_html(_sample(sigla, nome).read_text(encoding='utf-8'))
    tabela = tabela_das_audiencias(doc)

    assert tabela is not None
    assert [celulas for celulas, _ in linhas_da_tabela(tabela)] == [
        ['Não há Audiências futuras vinculadas a este processo.'],
    ]
    assert _ler(sigla, nome)['audiencias'].empty


@pytest.mark.parametrize('sigla', ['tjac', 'tjal', 'tjam', 'tjce'])
def test_familia_sem_incidentes_nem_delegacia(sigla):
    """"Não há incidentes ..." não vira incidente; sem os blocos, as tabelas saem vazias com as colunas."""
    resultado = _ler(sigla, 'search.html')

    assert resultado['incidentes'].empty
    assert list(resultado['incidentes'].columns) == ['file_path', 'data', 'classe', 'id_incidente', 'cd_incidente']
    assert resultado['delegacia'].empty
    assert list(resultado['delegacia'].columns) == [
        'file_path', 'documento', 'numero', 'distrito_policial', 'municipio',
    ]
    assert resultado['historico_classes'].empty


@pytest.mark.parametrize(
    ('sigla', 'nome', 'data_distribuicao', 'tipo'),
    [
        ('tjac', 'search.html', '23/09/2025 às 13:00 - Sorteio', 'Sorteio'),
        ('tjal', 'search.html', '14/05/2026 às 10:25 - Prevenção', 'Prevenção'),
        ('tjam', 'search.html', '26/07/2021 às 13:20 - Vinculada', 'Vinculada'),
        ('tjce', 'search.html', '11/01/2021 às 10:47 - Encaminhamento', 'Encaminhamento'),
        ('tjsp', 'show_criminal.html', '26/03/2026 às 09:32 - Direcionada', 'Direcionada'),
        (
            'tjsp',
            'show_sociedade_advogados.html',
            '30/10/2020 às 19:05 - Dependência (1501940-60.2019.8.26.0615)',
            'Dependência (1501940-60.2019.8.26.0615)',
        ),
        ('tjsp', 'show_incidente.html', '27/11/2024 às 18:14', None),
    ],
)
@pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
def test_tipo_de_distribuicao(sigla, nome, data_distribuicao, tipo):
    """O texto depois de " - "; ``data_distribuicao`` fica como o portal escreve."""
    basicos = _ler(sigla, nome)['basicos'].iloc[0]

    assert basicos['data_distribuicao'] == data_distribuicao
    assert basicos['tipo_distribuicao'] == tipo


def test_bloco_sem_tabela_nao_toma_a_do_bloco_seguinte():
    """A tabela que vem depois do título seguinte é de outro bloco."""
    doc = parse_html(
        '<html><body>'
        '<h2>Audiências</h2><p>sem tabela</p>'
        '<h2>Histórico de classes</h2><table><tr><td>01/01/2020</td><td>Inicial</td></tr></table>'
        '</body></html>'
    )

    assert tabela_da_secao(doc, 'Audiências') is None
    assert tabela_da_secao(doc, 'Histórico') is not None
    assert tabela_da_secao(doc, 'Dados da delegacia') is None


@pytest.mark.parametrize(
    ('sigla', 'nome', 'audiencias', 'historico', 'incidentes'),
    [
        (
            'tjac', 'search_todas_as_partes.html',
            [('18/03/2025', 'de Instrução e Julgamento', 'Realizada', '2')],
            [],
            [],
        ),
        (
            'tjal', 'search_reu_preso.html',
            [('29/11/2025', 'Custódia', 'Realizada', '7'), ('30/04/2026', 'Instrução', 'Realizada', '1')],
            [
                ('23/02/2026', 'Evolução', 'Procedimento Especial da Lei Antitóxicos', 'Criminal', '-'),
                ('28/11/2025', 'Inicial', 'Auto de Prisão em Flagrante', 'Criminal', '-'),
            ],
            [],
        ),
        (
            'tjam', 'search_todas_as_partes.html',
            [
                ('26/03/2018', 'Conciliação - CEJUSC - Cível', 'Não Realizada', '2'),
                ('24/04/2023', 'Instrução e Julgamento', 'Pendente', '2'),
            ],
            [
                ('12/03/2021', 'Evolução', 'Procedimento Comum Cível', 'Cível', '-'),
                ('20/10/2015', 'Inicial', 'Procedimento Sumário', 'Cível', '-'),
            ],
            [],
        ),
        (
            'tjce', 'search_todas_as_partes.html',
            [('18/08/2023', 'Custódia', 'Realizada', '4'), ('16/07/2024', 'Instrução e Julgamento', 'Realizada', '4')],
            [
                ('29/08/2023', 'Evolução', 'Ação Penal - Procedimento Ordinário', 'Criminal', '-'),
                ('18/08/2023', 'Evolução', 'Inquérito Policial', 'Criminal', '-'),
                ('17/08/2023', 'Inicial', 'Auto de Prisão em Flagrante', 'Criminal', '-'),
            ],
            [('31/10/2023', 'Relaxamento de Prisão', '0011914-03.2023.8.06.0167', '4N0002C6C0000')],
        ),
    ],
)
@pytest.mark.filterwarnings('ignore:.*não traz as movimentações:UserWarning')
def test_blocos_com_linhas_na_familia(sigla, nome, audiencias, historico, incidentes):
    """Audiências, histórico de classes e incidentes com linhas fora do TJSP, com os mesmos rótulos de coluna."""
    resultado = _ler(sigla, nome)

    assert [tuple(linha.values()) for linha in _linhas(resultado['audiencias'])] == audiencias
    assert [tuple(linha.values()) for linha in _linhas(resultado['historico_classes'])] == historico
    assert [tuple(linha.values()) for linha in _linhas(resultado['incidentes'])] == incidentes


def test_ancora_sem_tabela_nao_toma_a_do_bloco_seguinte():
    """A âncora das audiências sem tabela antes do título seguinte não lê o histórico de classes como audiência."""
    doc = parse_html(
        '<html><body>'
        '<h2>Audiências</h2><a name="audienciasPlaceHolder"></a><p>sem tabela</p>'
        '<h2>Histórico de classes</h2><table><tr><td>01/01/2020</td><td>Inicial</td></tr></table>'
        '</body></html>'
    )

    assert tabela_das_audiencias(doc) is None


def test_coluna_desconhecida_sai_num_aviso(tmp_path):
    """O rótulo de coluna que o juscraper não conhece sai num ``UserWarning``, e as outras colunas ficam."""
    pagina = tmp_path / 'audiencia.html'
    pagina.write_text(
        '<html><body><h2>Audiências</h2><table>'
        '<tr><th>Data</th><th>Audiência</th><th>Situação</th><th>Sala</th></tr>'
        '<tr><td>01/02/2026</td><td>Instrução</td><td>Realizada</td><td>3</td></tr>'
        '</table></body></html>',
        encoding='utf-8',
    )

    with pytest.warns(UserWarning, match=r'audiencias trouxe colunas .*\(sala\)'):
        audiencias = cpopg_parse_single_html(str(pagina))['audiencias']

    assert _linhas(audiencias) == [
        {'data': '01/02/2026', 'audiencia': 'Instrução', 'situacao': 'Realizada', 'qt_pessoas': None},
    ]


def test_basicos_de_pasta_antiga_traz_as_colunas_fixas():
    """``basicos`` lido de uma pasta gravada antes de ``tipo_distribuicao`` sai com a coluna, vazia."""
    antigo = pd.DataFrame([{'file_path': 'a.html', 'id_processo': '1', 'situacao': 'Extinto'}])

    basicos = ordenar_basicos(antigo)

    assert 'tipo_distribuicao' in basicos.columns
    assert basicos['tipo_distribuicao'].isna().all()
    assert basicos['situacao'].tolist() == ['Extinto']
