"""Parse do ``cpopg`` da família eSAJ com os samples do TJSP: a pasta, o arquivo, a listagem e cada tabela.

O código é de ``juscraper.courts._esaj.cpopg_parse``, comum a TJAC, TJAL,
TJAM, TJCE e TJSP. Os casos de borda que o sample não traz saem de uma troca
de trecho no sample real (``_ler_com_troca``).
"""
from datetime import date, datetime

import pandas as pd
import pytest

from juscraper.core.html import parse_html
from juscraper.courts._esaj import cpopg_parse as esaj_cpopg_parse
from juscraper.courts._esaj.cpopg_download import links_da_busca
from juscraper.courts._esaj.cpopg_parse import cpopg_parse_manager, cpopg_parse_single_html
from tests._esaj._cpopg import SEM_MOVIMENTACOES, TABELAS, ler, sample
from tests._helpers import com_nota, falhar_leitura_em, load_sample, trocar

_METODO = "TJSPScraper.cpopg_parse"
_COLUNAS_MOVIMENTACOES = [
    "file_path", "id_cnj", "cd_processo", "data", "movimento", "observacao", "cd_documento", "documento_publico",
    "caminho_documento",
]
# O sample não está na pasta de um número nem tem o nome que o download dá: os dois saem vazios.
SEM_NUMERO_NO_CAMINHO = {"id_cnj": None, "cd_processo": None}


def _ler_com_troca(tmp_path, nome: str, antes: str, depois: str) -> dict[str, pd.DataFrame]:
    """Lê o sample ``nome`` do TJSP com um único trecho ``antes`` trocado por ``depois``."""
    arquivo = tmp_path / "processo.html"
    arquivo.write_text(trocar(load_sample("tjsp", f"cpopg/{nome}"), antes, depois), encoding="utf-8")
    return cpopg_parse_single_html(str(arquivo))


@pytest.mark.parametrize(
    ("nome", "links"),
    [
        # Ação penal + execução da pena e o colapso "Incidentes e recursos" (href="#"), que fica de fora.
        ("search_lista.html", ["processo.codigo=8L0002YR00000", "processo.codigo=DY00007260000"]),
        # O aviso de consultas simultâneas não tem processos; quem trata é o download.
        ("search_consultas_simultaneas.html", []),
    ],
)
def test_links_da_busca_le_so_os_links_de_processo(nome, links):
    """Da listagem saem só os links para ``show.do``, na ordem da página."""
    resultado = links_da_busca(parse_html(load_sample("tjsp", f"cpopg/{nome}")))

    assert len(resultado) == len(links)
    for link, codigo in zip(resultado, links, strict=True):
        assert link.startswith("/cpopg/show.do?")
        assert codigo in link


def test_cpopg_parse_manager_le_pasta_e_arquivo(tmp_path):
    """Na pasta, a numeração segue entre os arquivos; um arquivo avulso também é lido; outra extensão levanta."""
    for nome in ("show_outros_assuntos.html", "show_sociedade_advogados.html"):
        (tmp_path / nome).write_text(load_sample("tjsp", f"cpopg/{nome}"), encoding="utf-8")

    result = cpopg_parse_manager(str(tmp_path), _METODO)

    assert result["basicos"]["processo"].tolist() == ["1009367-76.2017.8.26.0344", "1001774-51.2020.8.26.0615"]
    assert result["basicos"].index.tolist() == [0, 1]
    assert len(cpopg_parse_manager(str(tmp_path / "show_outros_assuntos.html"), _METODO)["basicos"]) == 1
    outro = tmp_path / "outro.txt"
    outro.write_text("outro", encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown file extension"):
        cpopg_parse_manager(str(outro), _METODO)


def test_cpopg_parse_manager_pasta_sem_arquivo_candidato_levanta(tmp_path):
    """A pasta sem arquivo candidato levanta em vez de devolver ``{}``."""
    with pytest.raises(ValueError, match="nenhum arquivo candidato") as excinfo:
        cpopg_parse_manager(str(tmp_path), _METODO)

    assert str(tmp_path) in str(excinfo.value)


def test_cpopg_parse_manager_todos_os_arquivos_falhando_levanta(tmp_path):
    """Com todo candidato ilegível, a mensagem traz a contagem de falhas e o primeiro erro."""
    (tmp_path / "quebrado.html").write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with pytest.raises(ValueError, match=r"1 arquivo\(s\) candidato\(s\), 1 com erro") as excinfo:
        cpopg_parse_manager(str(tmp_path), _METODO)

    assert str(tmp_path) in str(excinfo.value)
    assert "Primeiro erro, em quebrado.html" in str(excinfo.value)


def test_cpopg_parse_manager_todos_falhando_mostra_as_notas_do_primeiro_erro(tmp_path, monkeypatch):
    """As notas do primeiro erro entram na mensagem, que o ``{erro}`` escondia."""
    (tmp_path / "quebrado.html").write_text("<html></html>", encoding="utf-8")

    falhar_leitura_em(
        monkeypatch, esaj_cpopg_parse, "linhas_do_html", "quebrado.html",
        erro=lambda _mensagem: com_nota(ValueError("marcação ilegível"), "Os arquivos baixados ficaram em /tmp/x."),
    )
    with pytest.raises(ValueError, match=r"quebrado\.html: ValueError\('marcação ilegível'\) Os arquivos baixados"):
        cpopg_parse_manager(str(tmp_path), _METODO)


def test_cpopg_parse_manager_arquivo_quebrado_vira_linha_de_falha(tmp_path):
    """Um arquivo quebrado ao lado de um legível vira linha com ``motivo_falha`` e entra num aviso."""
    pasta = tmp_path / "10093677620178260344"
    pasta.mkdir()
    valido = pasta / "show_outros_assuntos.html"
    valido.write_text(load_sample("tjsp", "cpopg/show_outros_assuntos.html"), encoding="utf-8")
    quebrado = pasta / "quebrado.html"
    quebrado.write_bytes(b"\xff\xfe\xfa invalido em utf-8")

    with pytest.warns(UserWarning, match=r"cpopg_parse: 1 leitura\(s\) de arquivo falharam.*quebrado\.html"):
        result = cpopg_parse_manager(str(tmp_path), _METODO)

    assert list(result) == TABELAS
    basicos = result["basicos"]
    assert basicos[["file_path", "processo", "motivo_falha"]].to_dict("records") == [
        {"file_path": str(valido), "processo": "1009367-76.2017.8.26.0344", "motivo_falha": None},
        {"file_path": str(quebrado), "processo": "1009367-76.2017.8.26.0344", "motivo_falha": "resposta_inesperada"},
    ]
    assert basicos.index.tolist() == [0, 1]  # a linha de falha continua a numeração, sem índice repetido
    assert basicos.iloc[1].drop(["file_path", "id_cnj", "processo", "motivo_falha"]).isna().all()


@pytest.mark.parametrize(
    ("sample_name", "basic_values", "party_values", "n_movimentacoes", "petition"),
    [
        pytest.param(
            "show_outros_assuntos.html",
            {
                "processo": "1009367-76.2017.8.26.0344",
                "classe": "Procedimento do Juizado Especial da Fazenda Pública",
                "assunto": "Repetição de indébito",
                "foro": "Foro de Marília",
                "orgao_julgador": "Vara da Fazenda Pública",
                "juiz": "WALMIR IDALENCIO DOS SANTOS CRUZ",
                "data_distribuicao": date(2017, 6, 6),
                "valor_acao": "R$         10.000,00",
                "data_hora_distribuicao": datetime.fromisoformat("2017-06-06T09:08"),
                "situacao": "Extinto",
                "outro_sistema": None,
                "tipo_distribuicao": "Livre",
                "controle": "2017/006364",
                "area": "Cível",
                "outros_assuntos": "ICMS/ Imposto sobre Circulação de Mercadorias",
            },
            {
                "tipo": "Reqte",
                "nome": "Parte Ficticia 1",
                "advogados": ["Advogado Ficticio 1", "Advogado Ficticio 2"],
                "reu_preso": False,
            },
            35,
            {"data": date(2017, 7, 6), "tipo": "Contestação"},
            id="principal",
        ),
        pytest.param(
            "show_incidente.html",
            {
                "processo": "0000564-95.2025.8.26.0068",
                "classe": "Cumprimento de sentença",
                "assunto": "Atraso de vôo",
                "foro": "Foro de Barueri",
                "orgao_julgador": "1ª Vara do Juizado Especial Cível e Criminal",
                "juiz": None,
                "data_distribuicao": date(2024, 11, 27),
                "valor_acao": None,
                "data_hora_distribuicao": datetime.fromisoformat("2024-11-27T18:14"),
                "situacao": "Extinto",
                "outro_sistema": None,
                "tipo_distribuicao": None,
                "processo_principal": "1013762-56.2023.8.26.0068",
                "controle": "2023/002711",
                "area": "Cível",
            },
            {
                "tipo": "Exeqte",
                "nome": "Exequente Ficticio",
                "advogados": ["Advogado do Exequente"],
                "reu_preso": False,
            },
            0,
            {"data": date(2025, 2, 13), "tipo": "Pedido de Expedição de Mandado de Levantamento"},
            id="incidente",
            marks=SEM_MOVIMENTACOES,
        ),
    ],
)
def test_cpopg_parse_sample_contract(sample_name, basic_values, party_values, n_movimentacoes, petition):
    """Ordem dos campos e forma das tabelas no processo principal e no incidente.

    ``show_outros_assuntos.html`` é o arquivo que o ``cpopg_download`` grava, com as
    movimentações; ``show_incidente.html`` é a página crua, sem elas, no modelo de
    incidente (CNJ dentro de ``span.unj-larger``, sem ``#numeroProcesso``, e com
    "Processo principal"). Das petições diversas, confere uma petição real.
    """
    sample_path = sample("tjsp", sample_name)
    result = cpopg_parse_single_html(str(sample_path))

    assert list(result) == TABELAS
    assert list(result["basicos"].columns) == ["file_path", "id_cnj", "cd_processo", *basic_values]
    identidade = {"file_path": str(sample_path), **SEM_NUMERO_NO_CAMINHO}
    assert result["basicos"].iloc[0].to_dict() == {**identidade, **basic_values}
    assert list(result["partes"].columns) == [*identidade, "tipo", "nome", "advogados", "reu_preso"]
    assert result["partes"].iloc[0].to_dict() == {**identidade, **party_values}
    assert list(result["movimentacoes"].columns) == _COLUNAS_MOVIMENTACOES
    assert len(result["movimentacoes"]) == n_movimentacoes
    peticoes = result["peticoes_diversas"]
    assert list(peticoes.columns) == ["file_path", "id_cnj", "cd_processo", "data", "tipo"]
    assert petition in peticoes[["data", "tipo"]].to_dict("records")


def test_cpopg_parse_movimentacoes_gravadas_pelo_download():
    """Movimentações que o ``cpopg_download`` junta à página: com e sem documento vinculado."""
    sample_path = sample("tjsp", "show_outros_assuntos.html")

    movimentacoes = cpopg_parse_single_html(str(sample_path))["movimentacoes"]

    primeira = movimentacoes.iloc[0]
    assert (primeira["data"], primeira["movimento"], primeira["observacao"]) == (
        date(2025, 4, 8), "Arquivado Definitivamente", "",
    )
    assert pd.isna(primeira["cd_documento"])
    assert primeira["documento_publico"] is None
    com_documento = movimentacoes[movimentacoes["cd_documento"].notna()]
    assert com_documento.iloc[0].to_dict() == {
        "file_path": str(sample_path),
        **SEM_NUMERO_NO_CAMINHO,
        "data": date(2025, 4, 8),
        "movimento": "Trânsito em Julgado às partes",
        "observacao": (
            "Certifico e dou fé que a r. Sentença transitou em julgado em 17/02/2025. "
            "Certifico ainda que, não havendo atos a cumprir, o processo foi definitivamente "
            "baixado no sistema."
        ),
        "cd_documento": "96501176",
        "documento_publico": False,
        "caminho_documento": None,
    }


def test_cpopg_parse_avisa_movimentacoes_nao_carregadas():
    """Página salva sem a lista carregada avisa em vez de parecer processo sem movimentações."""
    with pytest.warns(UserWarning, match="não traz as movimentações"):
        result = ler("tjsp", "show_principal.html")

    assert result["movimentacoes"].empty


@SEM_MOVIMENTACOES
@pytest.mark.parametrize(
    ("sample_name", "n_peticoes", "primeira"),
    [
        ("search.html", 27, (date(2024, 2, 14), "Emenda à Inicial")),
        ("show_principal.html", 4, (date(2025, 2, 17), "Contestação")),
        ("show_incidente.html", 1, (date(2025, 2, 13), "Pedido de Expedição de Mandado de Levantamento")),
        (
            "show_sociedade_advogados.html",
            5,
            (date(2021, 2, 24), "Impugnação aos Embargos à Execução Fiscal (ART. 17, DA LEI 6.830/80)"),
        ),
    ],
)
def test_cpopg_parse_peticoes_diversas_ignora_separador_do_cabecalho(sample_name, n_peticoes, primeira):
    """A linha separadora do ``<thead>`` (duas ``<td>`` vazias) não vira petição."""
    peticoes = ler("tjsp", sample_name)["peticoes_diversas"]

    assert len(peticoes) == n_peticoes
    assert (peticoes[["data", "tipo"]] != "").all(axis=None)
    assert tuple(peticoes.iloc[0][["data", "tipo"]]) == primeira


@SEM_MOVIMENTACOES
def test_cpopg_parse_principal_situacao_e_advogada():
    """Situação vem do labelSituacaoProcesso, não da etiqueta de prioridade; "Advogada:" separa como "Advogado:".

    A ordem e os tipos das 10 partes ficam em ``test_cpopg_partes.py``.
    """
    result = ler("tjsp", "show_principal.html")

    assert result["basicos"].iloc[0]["situacao"] == "Extinto"
    partes = result["partes"]
    assert partes.iloc[0]["advogados"] == ["Advogado Ficticio", "Advogada Ficticia"]
    assert partes.iloc[9]["advogados"] == ["Advogado da Re"]
    assert not partes["nome"].str.contains("Advogad").any()


@SEM_MOVIMENTACOES
def test_cpopg_parse_processo_em_andamento_sem_situacao(tmp_path):
    """Sem etiqueta de situação no cabeçalho, a coluna sai ``None``."""
    result = _ler_com_troca(
        tmp_path, "show_principal.html", '<span id="labelSituacaoProcesso" class="unj-tag">Extinto</span>', "",
    )

    assert result["basicos"].iloc[0]["situacao"] is None


def test_cpopg_parse_movimento_com_documento_vinculado():
    """Na tabela antiga, a descrição das linhas com documento fica dentro do link."""
    movimentacoes = ler("tjsp", "search.html")["movimentacoes"]

    assert len(movimentacoes) == 118
    assert movimentacoes["movimento"].ne("").all()
    assert movimentacoes.iloc[1]["movimento"] == "Certidão de Cartório Expedida"


@pytest.mark.parametrize("rotulo", ["Soc. Advogados:", "Def. Púb:", "Procurador:"])
def test_cpopg_parse_separa_representante_por_qualquer_rotulo(tmp_path, rotulo):
    """Qualquer rótulo de representante separa o nome da parte, não só "Advogado:"/"Advogada:".

    O sample traz "Soc. Advogados:" (baixado com ``baixar_movimentacoes=False``);
    "Def. Púb:" e "Procurador:" aparecem em outros processos e trocam só o texto do rótulo.
    """
    result = _ler_com_troca(tmp_path, "show_sociedade_advogados.html", "Soc. Advogados:", rotulo)

    partes = result["partes"]
    assert partes[["tipo", "nome"]].values.tolist() == [
        ["Embargte", "Banco Bradesco S.A."],
        ["Embargdo", "PREFEITURA MUNICIPAL DE TANABI"],
    ]
    assert partes["advogados"].tolist() == [["Advogado do Banco"], ["PROCURADORIA DO MUNICÍPIO DE TANABI"]]
    assert result["movimentacoes"].empty


@pytest.mark.parametrize(
    ("rotulo", "chave"),
    [
        (
            "Remessa à Câmara Competência até Juízo Órgão Cônjuge Observações Último Freqüência",
            "remessa_a_camara_competencia_ate_juizo_orgao_conjuge_observacoes_ultimo_frequencia",
        ),
        ("Crèche Maître Flûte Naïf", "creche_maitre_flute_naif"),
        ("Nº de controle", "n_de_controle"),
        ("1ª Vara:", "1_vara"),
    ],
    ids=["vogais_do_portugues", "acento_fora_do_portugues", "ordinal_masculino_sai", "ordinal_feminino_sai"],
)
def test_cpopg_parse_campo_dinamico_tira_qualquer_acento_e_so_o_acento(tmp_path, rotulo, chave):
    """O rótulo de um campo dinâmico vira a chave sem acento; "º" e "ª" não são acento e saem da chave.

    O sample traz só "Área", "Distribuição" e "Valor da ação"; o rótulo aqui
    troca o texto de "Controle" para exercitar as demais letras.
    """
    result = _ler_com_troca(
        tmp_path, "show_outros_assuntos.html", 'class="unj-label">Controle<', f'class="unj-label">{rotulo}<',
    )

    basicos = result["basicos"].iloc[0]
    assert basicos[chave] == "2017/006364"
    assert "controle" not in basicos.index


def test_cpopg_parse_rotulo_dinamico_preenche_campo_que_o_id_nao_achou(tmp_path):
    """O rótulo "Valor da ação" preenche ``valor_acao`` quando a div do valor vem sem o id ``valorAcaoProcesso``.

    Os campos que o seletor por id já preencheu ficam com o valor do seletor.
    """
    result = _ler_com_troca(tmp_path, "show_outros_assuntos.html", '<div id="valorAcaoProcesso">', "<div>")

    basicos = result["basicos"].iloc[0]
    assert basicos["valor_acao"] == "R$         10.000,00"
    assert basicos["data_distribuicao"] == date(2017, 6, 6)
