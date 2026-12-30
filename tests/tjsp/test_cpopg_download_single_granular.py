"""Caracterização offline da busca HTML CPOPG e das tentativas de download."""
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, call

import lxml.html
import pytest
import requests

import juscraper as jus
from juscraper.core.download import ErroDeGravacaoError
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError
from juscraper.core.html import HtmlElement, parse_html
from juscraper.courts._esaj import falhas_processo as _falhas
from juscraper.courts._esaj.cpopg_download import (
    DownloadDoCpopg,
    baixar_cpopg,
    baixar_um_cpopg,
    links_da_busca,
)
from juscraper.courts._esaj.falhas_processo import motivo_do_processo
from juscraper.courts._esaj.processo import MarcacaoInesperadaError
from juscraper.courts._esaj.schemas import InputCPOPGDownloadEsaj
from juscraper.courts._esaj.tentativas import TIMEOUT as _TIMEOUT
from juscraper.utils import consulta_em_lote as _laco_de_itens
from tests._helpers import load_sample, relogio_do_intervalo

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
    return f'<html><body><div class="unj-entity-header"></div>{texto}</body></html>'


def _documento(texto: str) -> Mock:
    return Mock(text=_processo(texto), status_code=200)


def _raspador(sessao: Mock, sleep_time: float):
    """O raspador do TJSP, com a sessão trocada pelo ``Mock`` e a pausa pedida."""
    raspador = jus.scraper("tjsp", sleep_time=sleep_time)
    raspador.session = sessao
    return raspador


def _baixar_um(sessao: Mock, tmp_path, sleep_time: float, extrair=None, **opcoes):
    """``baixar_um_cpopg`` de ``CNJ`` com a sessão e o extrator de links injetados."""
    lote = DownloadDoCpopg(_raspador(sessao, sleep_time), str(tmp_path), get_links_callback=extrair, **opcoes)
    return baixar_um_cpopg(CNJ, lote)


def _baixar_lote(mocker, sessao: Mock, tmp_path, ids: list, extrair=None, **opcoes):
    """``baixar_cpopg`` de ``ids`` sem pausa; o extrator de links entra no lugar de ``links_da_busca``."""
    if extrair is not None:
        mocker.patch("juscraper.courts._esaj.cpopg_download.links_da_busca", extrair)
    inp = InputCPOPGDownloadEsaj(id_cnj=ids, **opcoes)
    return baixar_cpopg(_raspador(sessao, 0), inp, str(tmp_path))


def _sopa_recebida(extrair: Mock) -> str:
    """Texto da página que o callback de links recebeu, já parseada, na única chamada."""
    extrair.assert_called_once()
    (sopa,) = extrair.call_args.args
    assert isinstance(sopa, HtmlElement)
    return lxml.html.tostring(sopa, encoding="unicode")


@pytest.fixture
def contexto(tmp_path, mocker):
    # As esperas entre tentativas (``_tentativas``) e entre pedidos, com o relógio parado; a primeira busca não espera.
    pausas = relogio_do_intervalo(mocker)
    sessao = Mock()
    resposta = _documento("Busca com acentuação")
    sessao.get.return_value = resposta
    extrair = Mock(return_value=LINKS[:1])
    diretorio = tmp_path / "cpopg" / CNJ_LIMPO
    return sessao, resposta, extrair, pausas, diretorio


def test_link_unico_salva_busca_sem_requisicao_adicional(tmp_path, contexto):
    sessao, resposta, extrair, pausas, diretorio = contexto
    resultado = _baixar_um(sessao, tmp_path, 0.25, extrair)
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
    assert _sopa_recebida(extrair) == resposta.text
    assert pausas == []


def test_status_da_busca_nao_e_verificado(tmp_path, contexto):
    sessao, resposta, extrair, pausas, diretorio = contexto
    resposta.status_code = 503
    _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text
    assert sessao.get.call_count == 1
    assert pausas == []


def test_cache_html_e_respeitado_antes_da_busca(tmp_path, contexto):
    sessao, _, extrair, pausas, diretorio = contexto
    diretorio.mkdir(parents=True)
    (diretorio / "existente.html").write_text("cache", encoding="utf-8")
    assert _baixar_um(sessao, tmp_path, 0.25, extrair) == str(diretorio)
    sessao.get.assert_not_called()
    extrair.assert_not_called()
    assert pausas == []


def test_varios_links_baixam_html_individual_em_ordem(tmp_path, contexto):
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [resposta, _documento("Decisão"), _documento("Petição")]
    _baixar_um(sessao, tmp_path, 0, extrair)
    assert sessao.get.call_args_list[1:] == [call(url, timeout=_TIMEOUT) for url in URLS_DOCUMENTOS]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Decisão")
    assert (diretorio / f"{CNJ_LIMPO}_SEGUNDO.html").read_text(encoding="utf-8") == _processo("Petição")


def test_busca_sem_links_nao_repete_busca(tmp_path, contexto):
    """A página do processo sem link é marcação que o código não lê: nova busca daria o mesmo."""
    sessao, _, extrair, pausas, diretorio = contexto
    extrair.return_value = []
    with pytest.raises(MarcacaoInesperadaError, match="nenhum link de processo"):
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert sessao.get.call_count == 1
    assert list(diretorio.iterdir()) == []
    assert pausas == []


def test_link_sem_codigo_para_sem_repetir_a_busca(tmp_path, contexto):
    """O link sem ``processo.codigo`` sai como no cposg (``PaginaInesperadaError``) e não muda com nova busca."""
    sessao, _, extrair, pausas, diretorio = contexto
    extrair.return_value = ["/cpopg/show.do?processo.foro=346"]
    with pytest.raises(MarcacaoInesperadaError, match="sem o código") as excinfo:
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    erro = excinfo.value
    assert (erro.tribunal, erro.etapa) == ("TJSP", "cpopg search.do")
    assert f"busca de {CNJ_LIMPO} listou processos" in str(erro)
    assert "'/cpopg/show.do?processo.foro=346'" in str(erro)
    assert motivo_do_processo(erro) == "resposta_inesperada"
    assert sessao.get.call_count == 1
    assert list(diretorio.iterdir()) == []
    assert pausas == []


def test_callback_ausente_usa_os_links_da_busca(tmp_path, contexto):
    """Sem ``get_links_callback``, o download lê a busca com ``links_da_busca``, a única implementação."""
    sessao, resposta, _, _, diretorio = contexto
    resposta.text = f'<div id="listagemDeProcessos"><a href="{LINKS[0]}">1000000-00.2024</a></div>'
    sessao.get.side_effect = [resposta, _documento("Processo")]
    _baixar_um(sessao, tmp_path, 0)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Processo")


def test_bloqueio_por_consultas_simultaneas_espera_e_repete_busca(tmp_path, contexto):
    sessao, resposta, extrair, pausas, diretorio = contexto
    bloqueio = Mock(text=load_sample("tjsp", "cpopg/search_consultas_simultaneas.html"), status_code=200)
    sessao.get.side_effect = [bloqueio, bloqueio, resposta]
    _baixar_um(sessao, tmp_path, 0.25, extrair)
    # Recuo progressivo com piso de 1 segundo; o callback só vê a busca boa.
    assert pausas == [1, 2]
    assert _sopa_recebida(extrair) == resposta.text
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text


def test_bloqueio_persistente_levanta_erro(tmp_path, contexto):
    sessao, _, extrair, pausas, diretorio = contexto
    sessao.get.return_value = Mock(text="Foram identificadas multiplas consultas simultâneas.", status_code=200)
    with pytest.raises(RuntimeError, match="consultas simultâneas"):
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert sessao.get.call_count == 5
    # Sem espera depois da última tentativa: nada viria depois dela.
    assert pausas == [1, 2, 4, 8]
    extrair.assert_not_called()
    assert list(diretorio.iterdir()) == []


def test_excecao_depois_de_bloqueio_prevalece_no_erro_final(tmp_path, contexto):
    sessao, _, extrair, _, _ = contexto
    bloqueio = Mock(text="Foram identificadas multiplas consultas simultâneas.", status_code=200)
    sessao.get.side_effect = [bloqueio] * 4 + [requests.ConnectionError("rede")]
    with pytest.raises(RuntimeError, match="último erro: rede") as erro:
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert isinstance(erro.value.__cause__, requests.ConnectionError)


def test_lista_com_um_processo_baixa_o_show_do(tmp_path, contexto):
    """Listagem com um processo e o colapso de incidentes: a busca não é a página do processo."""
    sessao, resposta, extrair, _, diretorio = contexto
    resposta.text = '<div id="listagemDeProcessos"><a href="#">Incidentes e recursos</a></div>'
    sessao.get.side_effect = [resposta, _documento("Processo")]
    _baixar_um(sessao, tmp_path, 0, extrair)
    assert sessao.get.call_args_list[1:] == [call(URLS_DOCUMENTOS[0], timeout=_TIMEOUT)]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Processo")


@pytest.mark.parametrize("erro", [requests.ConnectionError("rede"), requests.ReadTimeout("prazo")])
def test_cinco_falhas_de_rede_levantam_erro_com_diretorio_vazio(tmp_path, contexto, erro):
    sessao, _, extrair, pausas, diretorio = contexto
    sessao.get.side_effect = erro
    with pytest.raises(RuntimeError, match="5 tentativas") as excinfo:
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert excinfo.value.__cause__ is erro
    assert sessao.get.call_count == 5
    # Uma entre cada par de tentativas; nenhuma depois da última.
    assert pausas == [0.25] * 4
    assert list(diretorio.iterdir()) == []
    extrair.assert_not_called()


@pytest.mark.parametrize(("erro", "motivo"), [
    (ValueError("valor"), "resposta_inesperada"),
    # Só o erro da gravação do processo sai erro_de_gravacao; o OSError de outra origem, não.
    (ErroDeGravacaoError(28, "No space left on device"), "erro_de_gravacao"),
    (PermissionError(13, "Permission denied"), "resposta_inesperada"),
    (AttributeError("atributo"), "resposta_inesperada"),
    (UnicodeDecodeError("utf-8", b"\xe9", 0, 1, "byte inválido"), "resposta_inesperada"),
    (requests.TooManyRedirects("laço"), "resposta_inesperada"),
    (requests.HTTPError("404", response=Mock(status_code=404)), "http_404"),
])
def test_erro_que_nao_e_passageiro_nao_repete_a_busca(tmp_path, contexto, erro, motivo):
    """Fora a falha passageira (rede, status retentável, bloqueio, página de outro tipo), nova busca dá o mesmo."""
    sessao, _, extrair, pausas, diretorio = contexto
    sessao.get.side_effect = erro
    with pytest.raises(type(erro)) as excinfo:
        _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert excinfo.value is erro
    assert motivo_do_processo(excinfo.value) == motivo
    assert sessao.get.call_count == 1
    assert pausas == []
    assert list(diretorio.iterdir()) == []
    extrair.assert_not_called()


def test_show_do_fora_do_formato_repete_a_busca(tmp_path, contexto):
    """A página de erro do eSAJ com HTTP 200 no ``show.do`` costuma passar ao refazer a busca."""
    sessao, resposta, extrair, pausas, diretorio = contexto
    extrair.return_value = LINKS
    erro = Mock(text="<html>Não foi possível executar esta operação</html>", status_code=200)
    sessao.get.side_effect = [resposta, erro, resposta, _documento("Decisão"), _documento("Petição")]
    _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert [chamada.args[0] for chamada in sessao.get.call_args_list] == [
        BASE + "cpopg/search.do", URLS_DOCUMENTOS[0], BASE + "cpopg/search.do", *URLS_DOCUMENTOS,
    ]
    assert pausas == [0.25] * 4  # entre os cinco pedidos; a da nova tentativa já é a do intervalo
    assert sorted(f.name for f in diretorio.iterdir()) == [f"{CNJ_LIMPO}_PRIMEIRO.html", f"{CNJ_LIMPO}_SEGUNDO.html"]


def test_busca_parseada_uma_vez(tmp_path, contexto, mocker):
    """A busca em lista com um processo é parseada uma vez para a mensagem, os links e a listagem."""
    sessao, resposta, _, _, diretorio = contexto
    resposta.text = f'<div id="listagemDeProcessos"><a href="{LINKS[0]}">1000000-00.2024</a></div>'
    sessao.get.side_effect = [resposta, _documento("Processo")]
    sopa = Mock(wraps=parse_html)
    mocker.patch("juscraper.courts._esaj.cpopg_download.parse_html", sopa)
    mocker.patch("juscraper.courts._esaj.cpopg_parse.parse_html", sopa)
    _baixar_um(sessao, tmp_path, 0, links_da_busca)
    assert [chamada.args[0] for chamada in sopa.call_args_list] == [resposta.text]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Processo")


def test_falha_parcial_repete_busca_sem_refazer_o_documento_completo(tmp_path, contexto):
    """A nova tentativa refaz a busca, que reabre o processo na sessão, e só o documento que faltou."""
    sessao, resposta, extrair, pausas, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [
        resposta, _documento("Decisão"), Mock(status_code=500),
        resposta, _documento("Petição"),
    ]
    _baixar_um(sessao, tmp_path, 0.25, extrair)
    assert [chamada.args[0] for chamada in sessao.get.call_args_list] == [
        BASE + "cpopg/search.do", *URLS_DOCUMENTOS, BASE + "cpopg/search.do", URLS_DOCUMENTOS[1],
    ]
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == _processo("Decisão")
    assert (diretorio / f"{CNJ_LIMPO}_SEGUNDO.html").read_text(encoding="utf-8") == _processo("Petição")
    assert pausas == [0.25] * 4  # entre os cinco pedidos; a da nova tentativa já é a do intervalo


@pytest.mark.parametrize("nova_busca", ["sem_informacoes", "sem_o_primeiro"])
def test_nova_busca_sem_um_processo_ja_listado_e_refeita(tmp_path, contexto, nova_busca):
    """O processo que a primeira busca listou não some da pasta, nem o número sai ``nao_encontrado``."""
    sessao, resposta, extrair, _, diretorio = contexto
    outra = resposta
    links = [LINKS, LINKS[1:], LINKS]
    if nova_busca == "sem_informacoes":
        outra = Mock(text=load_sample("tjsp", "cpopg/search_sem_informacoes.html"), status_code=200)
        links = [LINKS, LINKS]
    extrair.side_effect = links
    sessao.get.side_effect = [
        resposta, _documento("Decisão"), Mock(status_code=500), outra, resposta, _documento("Petição"),
    ]
    _baixar_um(sessao, tmp_path, 0, extrair)
    assert sorted(f.name for f in diretorio.iterdir()) == [f"{CNJ_LIMPO}_PRIMEIRO.html", f"{CNJ_LIMPO}_SEGUNDO.html"]


def test_processo_que_pede_senha_fica_de_fora_e_nao_e_pedido_de_novo(tmp_path, contexto):
    """O processo que pede a senha, numa busca com outro legível, fica de fora e vai para o aviso do lote.

    Também não é pedido de novo na tentativa seguinte.
    """
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    pagina_da_senha = Mock(text=load_sample("tjce", "cpopg/show_pede_senha.html"), status_code=200)
    sessao.get.side_effect = [
        resposta, pagina_da_senha, Mock(status_code=500),
        resposta, _documento("Petição"),
    ]
    pedem_senha: list[str] = []
    _baixar_um(sessao, tmp_path, 0, extrair, pedem_senha=pedem_senha)
    assert [chamada.args[0] for chamada in sessao.get.call_args_list] == [
        BASE + "cpopg/search.do", *URLS_DOCUMENTOS, BASE + "cpopg/search.do", URLS_DOCUMENTOS[1],
    ]
    assert sorted(path.name for path in diretorio.iterdir()) == [f"{CNJ_LIMPO}_SEGUNDO.html"]
    assert pedem_senha == [f"{CNJ} (código PRIMEIRO)"]


def test_codigos_validados_antes_de_baixar_documentos(tmp_path, contexto):
    sessao, _, extrair, _, diretorio = contexto
    extrair.return_value = [LINKS[0], "sem-codigo"]
    with pytest.raises(PaginaInesperadaError, match="sem o código"):
        _baixar_um(sessao, tmp_path, 0, extrair)
    assert sessao.get.call_count == 1
    assert list(diretorio.iterdir()) == []


def test_falha_no_segundo_documento_nao_deixa_o_primeiro_gravado(tmp_path, contexto):
    """Processo com vários documentos é gravado inteiro ou não é gravado (#455)."""
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    falha = requests.ConnectionError("rede")
    sessao.get.side_effect = [resposta, _documento("Decisão"), falha, *[resposta, falha] * 4]
    with pytest.raises(RuntimeError, match="5 tentativas"):
        _baixar_um(sessao, tmp_path, 0, extrair)
    assert list(diretorio.iterdir()) == []

    sessao.get.side_effect = [resposta, _documento("Decisão"), _documento("Petição")]
    _baixar_um(sessao, tmp_path, 0, extrair)
    assert sorted(f.name for f in diretorio.iterdir()) == [f"{CNJ_LIMPO}_PRIMEIRO.html", f"{CNJ_LIMPO}_SEGUNDO.html"]


def test_leitura_que_falha_nao_deixa_html_vazio(tmp_path, contexto):
    """Erro ao ler a resposta não deixa ``.html`` de 0 byte que marcaria o processo como baixado (#453)."""
    sessao, _, extrair, _, diretorio = contexto
    resposta = Mock(status_code=200)
    type(resposta).text = property(lambda _self: (_ for _ in ()).throw(ValueError("leitura")))
    sessao.get.return_value = resposta
    with pytest.raises(ValueError, match="leitura"):
        _baixar_um(sessao, tmp_path, 0, extrair)
    assert sessao.get.call_count == 1
    assert list(diretorio.iterdir()) == []


def test_html_vazio_de_versao_antiga_nao_conta_como_baixado(tmp_path, contexto):
    """Um ``.html`` de 0 byte deixado por versão anterior não pula o processo."""
    sessao, resposta, extrair, _, diretorio = contexto
    diretorio.mkdir(parents=True)
    (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").write_text("", encoding="utf-8")
    _baixar_um(sessao, tmp_path, 0, extrair)
    assert (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").read_text(encoding="utf-8") == resposta.text


def test_erro_ao_gravar_o_segundo_documento_nao_deixa_o_primeiro(tmp_path, contexto, mocker):
    """Erro de disco na gravação do segundo documento não deixa o primeiro como ``.html`` nem refaz a busca."""
    sessao, resposta, extrair, _, diretorio = contexto
    extrair.return_value = LINKS
    sessao.get.side_effect = [resposta, _documento("Decisão"), _documento("Petição")]
    gravar = Path.write_text

    def gravar_falhando_no_segundo(caminho, *args, **kwargs):
        if "SEGUNDO" in caminho.name:
            raise OSError(28, "No space left on device")
        return gravar(caminho, *args, **kwargs)

    mocker.patch.object(Path, "write_text", gravar_falhando_no_segundo)
    with pytest.raises(ErroDeGravacaoError, match="No space left") as excinfo:
        _baixar_um(sessao, tmp_path, 0, extrair)
    assert motivo_do_processo(excinfo.value) == "erro_de_gravacao"
    assert sessao.get.call_count == 3
    assert list(diretorio.iterdir()) == []


def test_status_de_erro_do_documento_cita_processo_codigo_e_status(tmp_path, contexto):
    """A mensagem do ``HTTPError`` do show.do separa as partes com espaço."""
    sessao, resposta, extrair, _, _ = contexto
    extrair.return_value = LINKS
    erro_500 = Mock(status_code=500)
    sessao.get.side_effect = [resposta, erro_500] * 5
    with pytest.raises(RuntimeError) as excinfo:
        _baixar_um(sessao, tmp_path, 0, extrair)
    causa = excinfo.value.__cause__
    assert isinstance(causa, requests.HTTPError)
    assert causa.response is erro_500
    assert str(causa) == (
        f"A consulta ao site falhou. Processo: {CNJ_LIMPO}; código: PRIMEIRO; status code 500."
    )
    assert str(causa) in str(excinfo.value)


def test_arquivo_salvo_ilegivel_nao_sai_erro_de_gravacao(tmp_path, contexto, mocker):
    """O ``OSError`` ao ler o processo já salvo não é erro de gravação: sai ``resposta_inesperada``."""
    sessao, _, extrair, _, diretorio = contexto
    diretorio.mkdir(parents=True)
    (diretorio / f"{CNJ_LIMPO}_PRIMEIRO.html").write_text(
        _processo('<div id="containerMovimentacoes"></div>'), encoding="utf-8",
    )
    ler = Path.read_text

    def ler_sem_permissao_no_processo(caminho, *args, **kwargs):
        if "PRIMEIRO" in caminho.name:
            raise PermissionError(13, "Permission denied")
        return ler(caminho, *args, **kwargs)

    mocker.patch.object(Path, "read_text", ler_sem_permissao_no_processo)
    falhas = _baixar_lote(mocker, sessao, tmp_path, [CNJ], extrair)
    assert falhas == {CNJ: "resposta_inesperada"}
    sessao.get.assert_not_called()


def test_erro_que_propaga_sobe_mesmo_quando_o_registro_de_falhas_falha(tmp_path, contexto, mocker):
    """O disco que recusa o registro não troca o erro que propaga (a instalação quebrada) pelo ``OSError``."""
    sessao, _, extrair, _, _ = contexto
    extrair.side_effect = ImportError("cannot import name 'x'")
    mocker.patch(
        "juscraper.courts._esaj.falhas_processo.registrar_falhas", side_effect=OSError(28, "No space left on device"),
    )
    with pytest.raises(ImportError, match="cannot import"):
        _baixar_lote(mocker, sessao, tmp_path, ["123", CNJ], extrair)


def test_aviso_dos_documentos_sai_tambem_quando_o_lote_para_num_erro_que_propaga(tmp_path, mocker):
    """A falha de documento do processo já baixado sai no aviso mesmo se o processo seguinte levanta ``ImportError``."""
    def baixar(id_cnj, lote):
        if id_cnj == CNJ:
            lote.pecas.falhas[f"{CNJ_LIMPO}/123"] = "timeout"
            return ""
        raise ImportError("cannot import name 'x'")

    mocker.patch("juscraper.courts._esaj.cpopg_download.baixar_um_cpopg", side_effect=baixar)
    with pytest.warns(UserWarning, match=f"{CNJ_LIMPO}/123: timeout"), pytest.raises(ImportError):
        _baixar_lote(
            mocker, Mock(), tmp_path, [CNJ, "2000000-00.2024.8.26.0001"], download_pecas=True,
        )


def test_interrupcao_depois_do_bloqueio_registra_os_cnjs_pulados(tmp_path, mocker):
    """O CNJ que o bloqueio deixou sem pedido entra no registro já no laço, e a interrupção seguinte não o perde."""
    ids = [CNJ, "2000000-00.2024.8.26.0001", "3000000-00.2024.8.26.0001"]

    def interrompido(iteravel):
        yield from list(iteravel)[:2]
        raise KeyboardInterrupt

    mocker.patch.object(_laco_de_itens, "tqdm", lambda iteravel, **_kwargs: nullcontext(interrompido(iteravel)))
    registrar = mocker.patch.object(_falhas, "registrar_falhas")
    baixar = Mock(side_effect=BotChallengeBlockedError("https://esaj.tjsp.jus.br", "bloqueado", bot_manager="Akamai"))
    with pytest.raises(KeyboardInterrupt):
        _falhas.baixar_processos(ids, tmp_path, baixar, mocker.Mock())
    baixar.assert_called_once()
    (_pasta, tentados, falhas), _ = registrar.call_args
    assert tentados == ids[:2]
    assert set(falhas.values()) == {"bloqueio_anti_bot"}
    assert len(falhas) == 2
