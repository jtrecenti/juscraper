"""Caracterização offline da busca HTML CPOPG e das tentativas de download."""
from pathlib import Path
from unittest.mock import Mock, call

import pytest
import requests

from juscraper.core.exceptions import PaginaInesperadaError
from juscraper.courts.tjsp._falhas import motivo_do_processo
from juscraper.courts.tjsp.cpopg_download import _TIMEOUT, cpopg_download_html_single
from tests._helpers import load_sample

CNJ = "1000000-00.2024.8.26.0001"
CNJ_LIMPO = "10000000020248260001"
BASE = "https://esaj.tjsp.jus.br/"
LINKS = [
    "/cpopg/show.do?localPesquisa.cdLocal=346&processo.codigo=PRIMEIRO&processo.foro=346",
    "/cpopg/show.do?localPesquisa.cdLocal=346&processo.codigo=SEGUNDO&processo.foro=346",
]
# A base termina em barra e o href começa com barra; a URL final tem barra simples.
URLS_DOCUMENTOS = [
    "https://esaj.tjsp.jus.br/cpopg/show.do?localPesquisa.cdLocal=346&processo.codigo=PRIMEIRO&processo.foro=346",
    "https://esaj.tjsp.jus.br/cpopg/show.do?localPesquisa.cdLocal=346&processo.codigo=SEGUNDO&processo.foro=346",
]


def _processo(texto: str) -> str:
    """Página mínima com o cabeçalho que a conferência do ``show.do`` exige (a página real fica no contrato)."""
    return f'<html><div class="unj-entity-header"></div>{texto}</html>'


def _documento(texto: str) -> Mock:
    return Mock(text=_processo(texto), status_code=200)


@pytest.fixture
def contexto(tmp_path, mocker):
    pausa = mocker.patch("juscraper.courts.tjsp.cpopg_download.time.sleep")
    sessao = Mock()
    resposta = _documento("Busca com acentuação")
    sessao.get.return_value = resposta
    extrair = Mock(return_value=LINKS[:1])
    diretorio = tmp_path / "cpopg" / CNJ_LIMPO
    return sessao, resposta, extrair, pausa, diretorio


def test_link_unico_salva_busca_sem_requisicao_adicional(tmp_path, contexto):
    sessao, resposta, extrair, pausa, diretorio = contexto
    resultado = cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert resultado == str(diretorio)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text
    sessao.get.assert_called_once_with(BASE + "cpopg/search.do", params={
        "conversationId": "",
        "cbPesquisa": "NUMPROC",
        "numeroDigitoAnoUnificado": "1000000-00.2024",
        "foroNumeroUnificado": "0001",
        "dadosConsulta.valorConsultaNuUnificado": CNJ,
        "dadosConsulta.valorConsulta": "",
        "dadosConsulta.tipoNuProcesso": "UNIFICADO",
    }, timeout=_TIMEOUT)
    extrair.assert_called_once_with(resposta)
    pausa.assert_called_once_with(0.2)


def test_status_da_busca_nao_e_verificado(tmp_path, contexto):
    sessao, resposta, extrair, pausa, diretorio = contexto
    resposta.status_code = 503
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text
    assert sessao.get.call_count == 1
    pausa.assert_called_once_with(0.2)


def test_cache_html_e_respeitado_antes_da_busca(tmp_path, contexto):
    sessao, _, extrair, pausa, diretorio = contexto
    diretorio.mkdir(parents=True)
    (diretorio / "existente.html").write_text("cache", encoding="utf-8")
    assert cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair) == str(diretorio)
    sessao.get.assert_not_called()
    extrair.assert_not_called()
    pausa.assert_not_called()


def test_varios_links_baixam_html_individual_em_ordem(tmp_path, contexto):
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [resposta, _documento("Decisão"), _documento("Petição")]
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert sessao.get.call_args_list[1:] == [call(url, timeout=_TIMEOUT) for url in URLS_DOCUMENTOS]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Decisão")
    assert (diretorio / f"{CNJ_LIMPO}_SEGUNDO.html").read_text(encoding="utf-8") == _processo("Petição")


def test_busca_sem_links_nao_repete_busca(tmp_path, contexto):
    sessao, _, extrair, pausa, diretorio = contexto
    extrair.return_value = []
    with pytest.raises(RuntimeError, match="Nenhum link encontrado"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert sessao.get.call_count == 1
    assert list(diretorio.iterdir()) == []
    pausa.assert_called_once_with(0.2)


def test_link_sem_codigo_refaz_a_busca_e_sai_como_resposta_inesperada(tmp_path, contexto):
    """O link sem ``processo.codigo`` é página fora do formato, como no cposg: a busca é refeita."""
    sessao, _, extrair, pausa, diretorio = contexto
    extrair.return_value = ["/cpopg/show.do?processo.foro=346"]
    with pytest.raises(RuntimeError, match="5 tentativas") as excinfo:
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    causa = excinfo.value.__cause__
    assert isinstance(causa, PaginaInesperadaError)
    assert (causa.tribunal, causa.etapa) == ("TJSP", "cpopg search.do")
    assert "sem o código (processo.codigo) do link '/cpopg/show.do?processo.foro=346'" in str(causa)
    assert motivo_do_processo(excinfo.value) == "resposta_inesperada"
    assert sessao.get.call_count == 5
    assert pausa.call_args_list == [call(0.2)] * 6
    assert list(diretorio.iterdir()) == []


def test_callback_ausente_falha_depois_da_requisicao(tmp_path, contexto):
    sessao, _, _, pausa, _ = contexto
    with pytest.raises(RuntimeError, match="get_links_callback precisa serfornecido"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2)
    assert sessao.get.call_count == 1
    pausa.assert_called_once_with(0.2)


def test_bloqueio_por_consultas_simultaneas_espera_e_repete_busca(tmp_path, contexto):
    sessao, resposta, extrair, pausa, diretorio = contexto
    bloqueio = Mock(text=load_sample("tjsp", "cpopg/search_consultas_simultaneas.html"), status_code=200)
    sessao.get.side_effect = [bloqueio, bloqueio, resposta]
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    # Recuo progressivo com piso de 1 segundo; o callback só vê a busca boa.
    assert pausa.call_args_list == [call(0.2), call(1), call(2)]
    extrair.assert_called_once_with(resposta)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text


def test_bloqueio_persistente_levanta_erro(tmp_path, contexto):
    sessao, _, extrair, pausa, diretorio = contexto
    sessao.get.return_value = Mock(text="Foram identificadas multiplas consultas simultâneas.", status_code=200)
    with pytest.raises(RuntimeError, match="consultas simultâneas"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert sessao.get.call_count == 5
    # Sem espera depois da última tentativa: nada viria depois dela.
    assert pausa.call_args_list == [call(0.2), call(1), call(2), call(4), call(8)]
    extrair.assert_not_called()
    assert list(diretorio.iterdir()) == []


def test_excecao_depois_de_bloqueio_prevalece_no_erro_final(tmp_path, contexto):
    sessao, _, extrair, _, _ = contexto
    bloqueio = Mock(text="Foram identificadas multiplas consultas simultâneas.", status_code=200)
    sessao.get.side_effect = [bloqueio] * 4 + [requests.ConnectionError("rede")]
    with pytest.raises(RuntimeError, match="último erro: rede") as erro:
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert isinstance(erro.value.__cause__, requests.ConnectionError)


def test_lista_com_um_processo_baixa_o_show_do(tmp_path, contexto):
    """Listagem com um processo e o colapso de incidentes: a busca não é a página do processo."""
    sessao, resposta, extrair, _, diretorio = contexto
    resposta.text = '<div id="listagemDeProcessos"><a href="#">Incidentes e recursos</a></div>'
    sessao.get.side_effect = [resposta, _documento("Processo")]
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert sessao.get.call_args_list[1:] == [call(URLS_DOCUMENTOS[0], timeout=_TIMEOUT)]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Processo")


@pytest.mark.parametrize("erro", [
    requests.ConnectionError("rede"), requests.ReadTimeout("prazo"), ValueError("valor"), OSError("disco"),
    AttributeError("atributo"),
    UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "byte inválido"),
])
def test_cinco_falhas_levantam_erro_com_diretorio_vazio(tmp_path, contexto, erro):
    sessao, _, extrair, pausa, diretorio = contexto
    sessao.get.side_effect = erro
    with pytest.raises(RuntimeError, match="5 tentativas"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert sessao.get.call_count == 5
    assert pausa.call_args_list == [call(0.2)] * 6
    assert list(diretorio.iterdir()) == []
    extrair.assert_not_called()


def test_falha_parcial_repete_busca_e_sobrescreve_arquivo(tmp_path, contexto):
    sessao, resposta, extrair, pausa, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [
        resposta, _documento("Versão antiga"), Mock(status_code=500),
        resposta, _documento("Versão atualizada"), _documento("Petição"),
    ]
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0.2, extrair)
    assert [chamada.args[0] for chamada in sessao.get.call_args_list] == [
        BASE + "cpopg/search.do", *URLS_DOCUMENTOS,
    ] * 2
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Versão atualizada")
    assert (diretorio / f"{CNJ_LIMPO}_SEGUNDO.html").read_text(encoding="utf-8") == _processo("Petição")
    assert pausa.call_args_list == [call(0.2)] * 2


def test_codigos_validados_antes_de_baixar_documentos(tmp_path, contexto):
    sessao, _, extrair, _, diretorio = contexto
    extrair.return_value = [LINKS[0], "sem-codigo"]
    with pytest.raises(RuntimeError, match="5 tentativas") as excinfo:
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert isinstance(excinfo.value.__cause__, PaginaInesperadaError)
    # Só a busca, a cada tentativa: nenhum show.do sai antes de todos os códigos.
    assert [chamada.args[0] for chamada in sessao.get.call_args_list] == [BASE + "cpopg/search.do"] * 5
    assert list(diretorio.iterdir()) == []


def test_falha_no_segundo_documento_nao_deixa_o_primeiro_gravado(tmp_path, contexto):
    """Processo com vários documentos é gravado inteiro ou não é gravado (#455)."""
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [resposta, _documento("Decisão"), requests.ConnectionError("rede")] * 5
    with pytest.raises(RuntimeError, match="5 tentativas"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert list(diretorio.iterdir()) == []

    sessao.get.side_effect = [resposta, _documento("Decisão"), _documento("Petição")]
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert sorted(f.name for f in diretorio.iterdir()) == [f"{CNJ_LIMPO}_PRIMEIRO.html", f"{CNJ_LIMPO}_SEGUNDO.html"]


def test_leitura_que_falha_nao_deixa_html_vazio(tmp_path, contexto):
    """Erro ao ler a resposta não deixa ``.html`` de 0 byte que marcaria o processo como baixado (#453)."""
    sessao, _, extrair, _, diretorio = contexto
    resposta = Mock(status_code=200)
    type(resposta).text = property(lambda _self: (_ for _ in ()).throw(ValueError("leitura")))
    sessao.get.return_value = resposta
    with pytest.raises(RuntimeError, match="5 tentativas"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert list(diretorio.iterdir()) == []


def test_html_vazio_de_versao_antiga_nao_conta_como_baixado(tmp_path, contexto):
    """Um ``.html`` de 0 byte deixado por versão anterior não pula o processo."""
    sessao, resposta, extrair, _, diretorio = contexto
    diretorio.mkdir(parents=True)
    (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").write_text("", encoding="utf-8")
    cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text


def test_erro_ao_gravar_o_segundo_documento_nao_deixa_o_primeiro(tmp_path, contexto, mocker):
    """Erro de disco na gravação do segundo documento não deixa o primeiro como ``.html``."""
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    documentos = [_documento("Decisão"), _documento("Petição")]
    sessao.get.side_effect = [resposta, *documentos] * 5
    gravar = Path.write_text

    def gravar_falhando_no_segundo(caminho, *args, **kwargs):
        if "SEGUNDO" in caminho.name:
            raise OSError(28, "No space left on device")
        return gravar(caminho, *args, **kwargs)

    mocker.patch.object(Path, "write_text", gravar_falhando_no_segundo)
    with pytest.raises(RuntimeError, match="5 tentativas"):
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    assert list(diretorio.iterdir()) == []


def test_status_de_erro_do_documento_cita_processo_codigo_e_status(tmp_path, contexto):
    """A mensagem do ``HTTPError`` do show.do separa as partes com espaço."""
    sessao, resposta, extrair, _, _ = contexto
    extrair.return_value = LINKS
    erro_500 = Mock(status_code=500)
    sessao.get.side_effect = [resposta, erro_500] * 5
    with pytest.raises(RuntimeError) as excinfo:
        cpopg_download_html_single(CNJ, sessao, BASE, str(tmp_path), 0, extrair)
    causa = excinfo.value.__cause__
    assert isinstance(causa, requests.HTTPError)
    assert causa.response is erro_500
    assert str(causa) == (
        f"A consulta ao site falhou. Processo: {CNJ_LIMPO}; código: PRIMEIRO; status code 500."
    )
    assert str(causa) in str(excinfo.value)
