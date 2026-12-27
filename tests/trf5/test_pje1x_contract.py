"""O ``cpopg`` e o ``vinculos`` do TRF5 procuram no PJe 1.x da seção judiciária o processo que o 2.x não acha."""
from __future__ import annotations

import warnings
from datetime import date, datetime

import pytest
import requests
import responses

import juscraper as jus
from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts._trf.parse import COLUNAS_DETALHE
from juscraper.courts.trf5.pje1x import id_da_busca, secao_do_numero
from tests._extra_ausente import simular_extra_ausente
from tests._helpers import corpo_form_enviado, valores_das_linhas
from tests.trf5 import _cpopg as pje2x
from tests.trf5 import _pje1x as pje1x
from tests.trf5._cpopg import _busca, _formulario

UMA_BUSCA = ["GET captcha", "POST busca"]
CONSULTA_INTEIRA = ["GET busca", *UMA_BUSCA, "GET detalhe", "POST detalhe", "POST detalhe", "POST detalhe"]


@pytest.fixture(autouse=True)
def captcha(txtcaptcha_falso):
    """O captcha sempre lido como ``CODIGO``."""
    txtcaptcha_falso.resposta = [pje1x.CODIGO]
    return txtcaptcha_falso


def _trf5():
    return jus.scraper("trf5", sleep_time=0)


def _ausente_no_2x() -> None:
    _formulario()
    _busca("search_no_results.html")


@responses.activate
def test_processo_que_so_o_1x_tem_sai_com_os_dados_e_todas_as_paginas(captcha) -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _trf5().cpopg(pje1x.PROCESSO)

    assert list(df.columns) == [*COLUNAS_DETALHE, "id_cnj", "motivo_falha"]
    linha = df.iloc[0]
    assert linha["motivo_falha"] is None
    assert linha["processo"] == pje1x.PROCESSO
    assert linha["classe"] == "AÇÃO CIVIL PÚBLICA"
    assert linha["data_distribuicao"] == date(2023, 8, 21)
    assert linha["orgao_julgador"] == "8ª VARA FEDERAL"
    assert linha["assunto"].endswith("Sistema Remuneratório e Benefícios - Piso Salarial")
    assert linha["polo_passivo"] == [
        {"participante": "MUNICIPIO DE QUEBRANGULO (RÉU)", "situacao": None},
        {"participante": "CECILIA ANTONIELE FERNANDES DOS SANTOS - OAB AL10470-A (ADVOGADO)", "situacao": None},
    ]
    assert len(linha["movimentacoes"]) == 60
    assert linha["movimentacoes"][0] == {
        "data": date(2024, 11, 8),
        "data_hora": datetime.fromisoformat("2024-11-08 16:44:34"),
        "descricao": "Juntada de Certidão de Trânsito em Julgado",
        "documento": "08/11/2024 16:44:34 - Certidão de Trânsito em julgado e Baixa - Certidão Trânsito em Julgado",
    }
    assert linha["movimentacoes"][-1]["descricao"].startswith("Distribuído por Sorteio")
    assert linha["documentos"][0]["id"] == pje1x.ID_DA_PECA
    assert pje1x.pedidos() == CONSULTA_INTEIRA

    ao_1x = [c.request for c in responses.calls if "jfal" in str(c.request.url)]
    enviado = corpo_form_enviado(ao_1x[2])
    assert enviado["consultaPublicaForm:Processo:ProcessoDecoration:Processo"] == pje1x.PROCESSO
    assert enviado["consultaPublicaForm:captcha:j_id268:verifyCaptcha"] == pje1x.CODIGO
    assert enviado["consultaPublicaForm:pesq"] == "consultaPublicaForm:pesq"
    assert "consultaPublicaForm:limpa" not in enviado
    assert captcha.chamadas[0].opcoes == {"length": 6}


@responses.activate
def test_processo_que_o_2x_acha_nao_vai_ao_1x(captcha) -> None:
    pje2x.registrar_ate_o_detalhe()
    assert _trf5().cpopg(pje2x.CNJ)["processo"].item() == pje2x.PROCESSO
    assert not captcha.chamadas
    assert not pje1x.pedidos()


@responses.activate
def test_ausente_nos_dois_e_nao_encontrado() -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca_vazia")
    with pytest.warns(UserWarning, match="nem a consulta do PJe 2.x nem a do PJe 1.x"):
        df = _trf5().cpopg(pje1x.CNJ_AUSENTE)
    assert df["motivo_falha"].item() == "nao_encontrado"
    assert pje1x.pedidos() == ["GET busca", *UMA_BUSCA]


@responses.activate
def test_captcha_recusado_pede_outra_imagem_e_nao_le_o_resultado_da_busca_anterior() -> None:
    """``busca_captcha_errado.html`` repete, sob a recusa, a tabela da busca anterior."""
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca_captcha_errado", "busca")
    pje1x.detalhe()
    assert _trf5().cpopg(pje1x.CNJ)["processo"].item() == pje1x.PROCESSO
    assert pje1x.pedidos() == ["GET busca", *UMA_BUSCA, *UMA_BUSCA, *CONSULTA_INTEIRA[3:]]


@responses.activate
def test_leitura_de_outro_tamanho_nao_e_enviada_e_esgota_o_captcha(captcha) -> None:
    captcha.resposta = ["12345"]
    _ausente_no_2x()
    pje1x.formulario()
    with pytest.warns(UserWarning, match="captcha_esgotado"):
        df = _trf5().cpopg(pje1x.CNJ)
    assert df["motivo_falha"].item() == "captcha_esgotado"
    assert pje1x.pedidos() == ["GET busca", *["GET captcha"] * 3]


@responses.activate
def test_sessao_expirada_e_renovada() -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca_sem_sessao", "busca")
    pje1x.detalhe()
    assert _trf5().cpopg(pje1x.CNJ)["processo"].item() == pje1x.PROCESSO
    assert pje1x.pedidos() == ["GET busca", *UMA_BUSCA, *CONSULTA_INTEIRA]


def test_busca_que_traz_outro_processo_levanta() -> None:
    with pytest.raises(PaginaInesperadaError, match="outro processo"):
        id_da_busca(pje1x.sample("busca.html").decode(), "0000000-00.2099.4.05.8000")


@responses.activate
def test_secao_fora_do_ar_para_de_receber_pedidos_no_lote() -> None:
    """Depois de duas falhas seguidas, os outros números da seção saem com o mesmo motivo, e as outras seções seguem."""
    _ausente_no_2x()
    responses.add(responses.GET, f"{pje1x.base('ce')}ConsultaPublica/listView.seam", body=requests.ConnectionError())
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()
    do_ceara = [f"000000{i}0020994058100" for i in range(4)]
    with pytest.warns(UserWarning, match="conexao"):
        df = _trf5().cpopg([*do_ceara, pje1x.CNJ])
    assert list(df["motivo_falha"]) == ["conexao"] * 4 + [None]
    assert pje1x.pedidos("ce") == ["GET busca"] * 2


@responses.activate
def test_sem_o_extra_o_aviso_manda_instalar_e_a_retomada_procura_de_novo(monkeypatch, tmp_path) -> None:
    """O ``nao_encontrado`` só do 2.x não fica definitivo na pasta: com o extra, o processo é achado."""
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()
    with monkeypatch.context() as sem_extra:
        simular_extra_ausente(sem_extra, "txtcaptcha")
        with pytest.warns(UserWarning, match=r"pip install 'juscraper\[captcha\]'"):
            df = _trf5().cpopg(pje1x.CNJ, retomada=tmp_path / "pasta")
    assert df["motivo_falha"].item() == "nao_encontrado"
    assert not pje1x.pedidos()

    df = _trf5().cpopg(pje1x.CNJ, retomada=tmp_path / "pasta")
    assert df["processo"].item() == pje1x.PROCESSO
    assert df["motivo_falha"].isna().all()


@responses.activate
def test_vinculos_do_numero_que_so_o_1x_tem_sai_sem_nao_encontrado() -> None:
    """O 1.x não mostra vínculo: só a busca pelo número é feita, sem o detalhe."""
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = _trf5().vinculos(pje1x.CNJ)

    colunas = ["id_cnj", "situacao", "processo_vinculado", "motivo_falha"]
    assert valores_das_linhas(df, colunas) == [[pje1x.PROCESSO, "nao_informado", None, None]]
    assert pje1x.pedidos() == ["GET busca", *UMA_BUSCA]


@responses.activate
def test_vinculos_do_ausente_nos_dois_e_nao_encontrado() -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca_vazia")
    with pytest.warns(UserWarning, match=r"^TRF5Scraper\.vinculos: .*nem a consulta do PJe 2.x nem a do PJe 1.x"):
        df = _trf5().vinculos(pje1x.CNJ_AUSENTE)
    assert valores_das_linhas(df, ["situacao", "motivo_falha"]) == [["nao_informado", "nao_encontrado"]]


@responses.activate
def test_vinculos_do_numero_que_o_2x_acha_nao_vai_ao_1x(captcha) -> None:
    pje2x.registrar_ate_o_detalhe()
    assert _trf5().vinculos(pje2x.CNJ)["motivo_falha"].isna().all()
    assert not captcha.chamadas
    assert not pje1x.pedidos()


@responses.activate
def test_vinculos_para_de_pedir_a_secao_fora_do_ar() -> None:
    _ausente_no_2x()
    responses.add(responses.GET, f"{pje1x.base('ce')}ConsultaPublica/listView.seam", body=requests.ConnectionError())
    pje1x.formulario()
    pje1x.buscas("busca")
    do_ceara = [f"000000{i}0020994058100" for i in range(4)]
    with pytest.warns(UserWarning, match="conexao"):
        df = _trf5().vinculos([*do_ceara, pje1x.CNJ])
    assert valores_das_linhas(df, ["motivo_falha"]) == [["conexao"]] * 4 + [[None]]
    assert pje1x.pedidos("ce") == ["GET busca"] * 2


@responses.activate
def test_vinculos_sem_o_extra_manda_instalar_e_a_retomada_procura_de_novo(monkeypatch, tmp_path) -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    with monkeypatch.context() as sem_extra:
        simular_extra_ausente(sem_extra, "txtcaptcha")
        with pytest.warns(UserWarning, match=r"pip install 'juscraper\[captcha\]'"):
            df = _trf5().vinculos(pje1x.CNJ, retomada=tmp_path / "pasta")
    assert df["motivo_falha"].item() == "nao_encontrado"
    assert not pje1x.pedidos()

    df = _trf5().vinculos(pje1x.CNJ, retomada=tmp_path / "pasta")
    assert valores_das_linhas(df, ["situacao", "motivo_falha"]) == [["nao_informado", None]]


@responses.activate
def test_download_e_parse_leem_o_detalhe_do_1x() -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()
    htmls = _trf5().cpopg_download(pje1x.CNJ)
    df = _trf5().cpopg_parse(htmls, [pje1x.CNJ])
    assert df["processo"].item() == pje1x.PROCESSO
    assert len(df["movimentacoes"].item()) == 60


@responses.activate
def test_pecas_do_1x_sao_gravadas_pelo_id(tmp_path) -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()
    pje1x.pecas()
    df = _trf5().cpopg(pje1x.CNJ, download_pecas=True, diretorio=tmp_path)
    gravadas = df["pecas"].item()
    assert df["pecas_falhas"].item() == []
    assert len(gravadas) == len({d["id"] for d in df["documentos"].item()}) == 30
    peca = tmp_path / pje1x.CNJ / f"{pje1x.ID_DA_PECA}.html"
    assert str(peca) in gravadas
    assert peca.read_bytes() == pje1x.sample("peca.html")


@responses.activate
def test_pagina_de_erro_no_lugar_da_peca_nao_e_gravada(tmp_path) -> None:
    _ausente_no_2x()
    pje1x.formulario()
    pje1x.buscas("busca")
    pje1x.detalhe()
    pje1x.pecas_na_pagina_de_erro()
    with pytest.warns(UserWarning, match=r"30 download\(s\) de peça falharam"):
        df = _trf5().cpopg(pje1x.CNJ, download_pecas=True, diretorio=tmp_path)
    assert df["pecas"].item() == []
    assert {f["motivo_falha"] for f in df["pecas_falhas"].item()} == {"resposta_inesperada"}


def test_lista_vazia_da_tabela_vazia() -> None:
    assert _trf5().cpopg([]).empty
    assert _trf5().cpopg_parse([], []).empty


def test_copia_parada_na_migracao_sai_com_aviso() -> None:
    html = pje1x.sample("detalhe_migrado.html").decode("latin-1")
    aviso = rf"^TRF5Scraper\.cpopg_parse: 1 processo.*parados na migração.*{pje2x.CNJ_PAGINADO}"
    with pytest.warns(UserWarning, match=aviso):
        df = _trf5().cpopg_parse([html], [pje2x.CNJ_PAGINADO])
    assert df["movimentacoes"].item()[0]["descricao"] == (
        "Migrada a tramitação do processo do sistema eletrônico originário para o outro sistema eletrônico"
    )


@pytest.mark.parametrize(
    ("numero", "uf"),
    [
        ("0810052-96.2023.4.05.8000", "al"),
        ("0801032-05.2019.4.05.8103", "ce"),
        ("0800002-81.2023.4.05.8203", "pb"),
        ("0000272-78.2013.4.05.8304", "pe"),
        ("0001256-43.2005.4.05.8401", "rn"),
        ("0800081-30.2023.4.05.8504", "se"),
        ("0000003-89.2021.8.17.2290", "pe"),
        ("0000000-00.2099.4.05.0000", None),
        ("0000000-00.2020.8.26.0100", None),
    ],
)
def test_secao_do_numero(numero: str, uf: str | None) -> None:
    assert secao_do_numero("".join(filter(str.isdigit, numero))) == uf
