"""Contratos offline das audiências públicas do STF."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.failures import EntradaInvalidaError
from juscraper.courts.stf.audiencias import (
    AUDIENCIAS_URL,
    COLUNAS_AUDIENCIAS,
    DocumentoIndisponivelError,
    endereco_e_nome,
    parse_audiencias,
    parse_ultima_pagina,
)
from tests._baixar_um import baixar_um
from tests._helpers import PDF_FALSO, linhas_com_none, load_sample, relogio_do_intervalo, valores_das_linhas
from tests.stf._audiencias import CRONOGRAMA, EDITAL, ULTIMA_PAGINA, registrar_pagina

pytestmark = pytest.mark.usefixtures("pausas")


def _por_audiencia(sample: str) -> pd.DataFrame:
    return pd.DataFrame(parse_audiencias(load_sample("stf", sample))).drop_duplicates("titulo")


@responses.activate
def test_lista_todas_as_paginas_uma_linha_por_documento(mocker):
    pausas = relogio_do_intervalo(mocker)
    registrar_pagina(1, "listar_audiencias/pagina_01.html")
    registrar_pagina(2)
    registrar_pagina(3)

    df = jus.scraper("stf", sleep_time=2).listar_audiencias()

    assert len(responses.calls) == 3
    assert pausas == [2, 2]
    assert list(df.columns) == COLUNAS_AUDIENCIAS
    assert df["titulo"].nunique() == 20 + 12
    financiamento = linhas_com_none(df[df["numero"] == 12].drop_duplicates("documento"))
    assert [linha["documento"] for linha in financiamento] == [
        "Despacho convocatório", "Cronograma", "Bibliografia e Legislação Correlata", "Notas Taquigráficas",
    ]
    linha = financiamento[0]
    assert linha.pop("descricao").startswith("Financiamento de campanhas eleitorais Data designada: Dias 17 e 24")
    assert linha == {
        "numero": 12, "titulo": "Audiência pública nº 12", "data_inicio": date(2013, 6, 17),
        "data_fim": date(2013, 6, 24), "ministro": "Luiz Fux", "processos": ["ADI 4650"], "incidentes": ["4136819"],
        "documento": "Despacho convocatório",
        "url_documento": "https://www.stf.jus.br/arquivo/cms/audienciasPublicas/anexo/"
        "ConvocacaoAudienciaPublicaFinanciamentoDeCampanhas.pdf",
    }


def test_numero_datas_ministro_e_processos_de_toda_audiencia():
    recentes, antigas = _por_audiencia("listar_audiencias/pagina_01.html"), _por_audiencia(ULTIMA_PAGINA)

    # A mais nova da página 1 ainda não tinha número (27/12/2026).
    assert valores_das_linhas(recentes, ["numero"]) == [[None], *([n] for n in range(51, 32, -1))]
    assert antigas["numero"].tolist() == list(range(12, 0, -1))
    todas = pd.concat([recentes, antigas])
    assert todas[["data_inicio", "data_fim", "ministro"]].notna().all(axis=None)
    assert todas["processos"].str.len().gt(0).all()
    assert todas["incidentes"].str.len().gt(0).all()


@pytest.mark.parametrize(("sample", "numero", "ministro", "processos"), [
    # A classe vem uma vez só, antes dos números.
    ("pagina_01", 50, "Alexandre de Moraes", ["ADI 7952", "ADI 7956", "ADI 7957", "ADI 7958"]),
    ("pagina_01", 47, "Gilmar Mendes", ["ARE 1532603", "ADPF 324"]),
    # O portal pôs no link a ADI da nº 46; só o texto diz o processo certo.
    ("pagina_01", 48, "Dias Toffoli", ["ADI 7788", "ARE 1542420"]),
    ("pagina_01", 38, "DIAS TOFFOLI e LUIZ FUX", ["RE 1037396", "RE 1057258"]),
    # O texto cita antes o presidente do tribunal, que não a convocou.
    ("pagina_03", 8, "Luiz Fux", ["ADI 4679", "ADI 4747", "ADI 4756"]),
    ("pagina_03", 5, "Ricardo Lewandowski", ["ADPF 186", "RE 597285"]),
])
def test_ministro_e_processos_saem_do_texto(sample, numero, ministro, processos):
    df = _por_audiencia(f"listar_audiencias/{sample}.html").set_index("numero")
    assert df.loc[numero, "ministro"] == ministro
    assert df.loc[numero, "processos"] == processos


def _pagina_com(conteudo: str) -> str:
    return (
        '<div class="audiencia"><div class="titulo"><strong>Audiência pública nº 21</strong></div>'
        '<div class="periodo"><span>02/06/2017</span> - <span>05/06/2017</span></div>'
        f'<div class="conteudo">{conteudo}</div></div>'
    )


def test_texto_sem_ministro_nem_link_do_processo():
    """Como na audiência nº 21, que só cita os processos, e sem documento nenhum."""
    [linha] = parse_audiencias(_pagina_com("Referência: ADI 5527, Rel. Min. Rosa Weber e ADPF 403, Rel. Min. Fachin"))
    assert linha["ministro"] is None
    assert linha["processos"] == ["ADI 5527", "ADPF 403"]
    assert linha["incidentes"] == []
    assert linha["documento"] is linha["url_documento"] is None


def test_quem_convocou_vem_antes_do_relator_citado():
    [linha] = parse_audiencias(_pagina_com(
        "Na ADI nº 3.510, do ministro Edson Fachin, o ministro Luiz Fux, do Supremo Tribunal Federal (STF), convocou"
    ))
    assert (linha["ministro"], linha["processos"]) == ("Luiz Fux", ["ADI 3510"])


def test_link_ilegivel_nao_derruba_a_lista_e_o_vazio_nao_apaga_o_titulo():
    link = "https://www.stf.jus.br/arquivo/cms/a.pdf"
    [linha] = parse_audiencias(_pagina_com(
        f'<a href="http://[Edital]">x</a><a href="{link}">Edital</a><a href="{link}"> </a>'
        '<a href="http://[detalhe.asp">ADI 1</a>'
    ))
    assert (linha["documento"], linha["url_documento"], linha["incidentes"]) == ("Edital", link, [])


@pytest.mark.parametrize(("texto", "processos"), [
    ("ADI 5956, 19 de agosto, e HC 143.641 e 2 outros", ["ADI 5956", "HC 143641"]),
    ("RE 5527 e ADI 5527", ["RE 5527", "ADI 5527"]),
    ("ADIs 7995, 7688 e 7.697", ["ADI 7995", "ADI 7688", "ADI 7697"]),
])
def test_numeros_que_o_texto_cita(texto, processos):
    assert parse_audiencias(_pagina_com(texto))[0]["processos"] == processos


@pytest.mark.parametrize(("titulo", "numero"), [
    ("Audiência Pública Nº 53", 53), ("Audiência pública - nº 46", 46), ("Audiência sobre a Lei nº 14.790/2023", None),
])
def test_numero_e_o_da_audiencia(titulo, numero):
    html = _pagina_com("").replace("Audiência pública nº 21", titulo)
    assert parse_audiencias(html)[0]["numero"] == numero


def test_documento_repetido_sai_uma_vez_e_em_https():
    link = "www.stf.jus.br/arquivo/cms/audienciasPublicas/anexo/a.pdf"
    linhas = parse_audiencias(_pagina_com(
        f'O <a href="http://{link}">ministro</a> convocou. <a href="https://www.youtube.com/x">Vídeos</a> | '
        f'<a href="https://{link}"> Despacho convocatório </a>'
    ))
    assert [(linha["documento"], linha["url_documento"]) for linha in linhas] == [
        ("Despacho convocatório", f"https://{link}")
    ]


@pytest.mark.parametrize("ler", [parse_audiencias, parse_ultima_pagina])
def test_outra_pagina_levanta(ler):
    with pytest.raises(PaginaInesperadaError):
        ler("<html><body>manutenção</body></html>")


@responses.activate
def test_recusa_do_portal_para_na_primeira():
    responses.add(responses.GET, AUDIENCIAS_URL, status=403)
    with pytest.raises(BotChallengeBlockedError, match="STF"):
        jus.scraper("stf").listar_audiencias()
    assert len(responses.calls) == 1


@pytest.mark.parametrize(("url", "corpo", "arquivo"), [
    pytest.param(EDITAL, PDF_FALSO, "15378885006.pdf", id="pdf"),
    pytest.param(
        CRONOGRAMA, b"PK\x03\x04docx", "audienciasPublicas_anexo_AUDIENCIA_PUBLICA__ANENCEFALOS__CRONOGRAMA.docx",
        id="docx",
    ),
])
@responses.activate
def test_baixa_pdf_e_docx_uma_vez(url, corpo, arquivo, tmp_path):
    responses.add(responses.GET, url, body=corpo)
    stf = jus.scraper("stf", download_path=str(tmp_path))

    caminho = baixar_um(stf.baixar_documentos_audiencias, url_documento=url)

    assert Path(caminho) == tmp_path / "audiencias" / arquivo
    assert Path(caminho).read_bytes() == corpo
    assert baixar_um(stf.baixar_documentos_audiencias, url_documento=url) == caminho
    assert len(responses.calls) == 1


@responses.activate
def test_resposta_sem_o_arquivo_nao_grava(tmp_path):
    """O portal responde 200 sem corpo ao id que não existe (27/12/2026)."""
    responses.add(responses.GET, EDITAL, body=b"", content_type="text/html")
    with pytest.raises(DocumentoIndisponivelError, match="nada foi gravado"):
        baixar_um(jus.scraper("stf").baixar_documentos_audiencias, tmp_path, url_documento=EDITAL)
    assert list(tmp_path.rglob("*")) == []


@pytest.mark.parametrize("url", [
    None,
    "",
    "https://exemplo.com/arquivo/cms/a.pdf",
    "ftp://www.stf.jus.br/arquivo/cms/a.pdf",
    "https://portal.stf.jus.br/processos/downloadPeca.asp?id=../1",
    "https://[www.stf.jus.br/arquivo/cms/a.pdf",
    "https://portal.stf.jus.br/processos/detalhe.asp?incidente=1",
    "https://www.stf.jus.br/arquivo/cms/audienciasPublicas/anexo/slides.pptx",
])
def test_endereco_que_nao_e_de_documento_e_recusado(url):
    with pytest.raises(EntradaInvalidaError, match="url_documento"):
        endereco_e_nome(url)


@responses.activate
def test_lote_baixa_as_linhas_escolhidas_e_a_falha_nao_para(tmp_path):
    responses.add(responses.GET, EDITAL, body=PDF_FALSO)
    responses.add(responses.GET, CRONOGRAMA, status=404)
    tabela = pd.DataFrame({"url_documento": [EDITAL, CRONOGRAMA, None]})

    with pytest.warns(UserWarning, match=r"2 download\(s\) de documento de audiência"):
        df = jus.scraper("stf").baixar_documentos_audiencias(tabela, tmp_path)

    assert valores_das_linhas(df, ["caminho_documento", "motivo_falha"]) == [
        [str(tmp_path / "audiencias" / "15378885006.pdf"), None], [None, "http_404"], [None, "entrada_invalida"],
    ]


def test_enderecos_diferentes_tem_nomes_diferentes():
    pasta = "https://www.stf.jus.br/arquivo/cms/x"
    urls = [f"{pasta}/2024/a.pdf", f"{pasta}/2025/a.pdf", f"{pasta}/2025/a.docx"]
    assert len({endereco_e_nome(url)[1] for url in urls}) == 3


@responses.activate
def test_403_do_s3_e_falha_so_da_linha(tmp_path):
    """O S3 responde 403 ao arquivo que não existe; só o 403 do STF é recusa e encerra o lote."""
    no_s3 = "https://noticias-stf-wp-prd.s3.sa-east-1.amazonaws.com/wp-content/uploads/a.pdf"
    responses.add(responses.GET, no_s3, status=403)
    responses.add(responses.GET, EDITAL, body=PDF_FALSO)
    tabela = pd.DataFrame({"url_documento": [no_s3, EDITAL]})

    with pytest.warns(UserWarning, match=r"1 download\(s\)"):
        df = jus.scraper("stf").baixar_documentos_audiencias(tabela, tmp_path)

    assert valores_das_linhas(df, ["motivo_falha"]) == [["nao_pdf"], [None]]
    assert len(responses.calls) == 2


@responses.activate
def test_retomada_nao_pede_o_que_ja_veio(tmp_path):
    responses.add(responses.GET, EDITAL, body=PDF_FALSO)
    tabela = pd.DataFrame({"url_documento": [EDITAL]})
    for _ in range(2):
        df = jus.scraper("stf").baixar_documentos_audiencias(tabela, tmp_path, retomada=tmp_path / "pasta")
        assert df["motivo_falha"].isna().all()
    assert len(responses.calls) == 1
