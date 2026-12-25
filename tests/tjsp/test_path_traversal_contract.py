"""Contratos de seguranca: path traversal via identificadores upstream (refs #269).

Os downloaders do TJSP interpolavam um identificador vindo da resposta do
tribunal (``cdProcesso``, ``processo.codigo``, ``cdDocumento``) direto no caminho
de escrita. Estes testes alimentam um identificador malicioso (``../../evil``) e
afirmam que o downloader levanta ``ValueError`` antes de gravar fora do diretorio
de download — em vez de permitir escrita arbitraria de arquivo.

Os corpos de resposta sao construidos inline (entrada adversarial), nao como
samples versionados, porque nao representam markup/JSON real do TJSP.
"""
from unittest.mock import Mock

import pytest
import responses

import juscraper as jus
from juscraper.courts._esaj.cpopg_download import DownloadDoCpopg, baixar_cpopg, baixar_um_cpopg
from juscraper.courts._esaj.schemas import InputCPOPGDownloadEsaj
from juscraper.courts.tjsp.cposg_download import _baixar_um_cposg
from tests._helpers import relogio_do_intervalo, trocar, urls_enviadas

ESAJ = "https://esaj.tjsp.jus.br"

CNJ = "1000149-71.2024.8.26.0346"
CNJ_DIGITS = "10001497120248260346"
EVIL = "../../evil"


# ---------- cpopg (HTML) -----------------------------------------------

def _raspador(sessao: Mock):
    """O raspador do TJSP, sem pausa, com a sessão trocada pelo ``Mock``."""
    raspador = jus.scraper("tjsp", sleep_time=0)
    raspador.session = sessao
    return raspador


def _lote(sessao: Mock, tmp_path, extrair: Mock) -> DownloadDoCpopg:
    """O download de um processo com a sessão e o extrator de links injetados."""
    return DownloadDoCpopg(_raspador(sessao), str(tmp_path), get_links_callback=extrair)


@pytest.mark.parametrize("codigo_invalido", ["..%2F..%2Fevil", "..", "a%2Fb", "a%5Cb"])
def test_cpopg_html_rejeita_codigo_malicioso_no_link_unico(
    tmp_path, mocker, codigo_invalido,
):
    """``processo.codigo`` inválido deve falhar antes de gravar o HTML."""
    relogio_do_intervalo(mocker)
    sessao = Mock()
    sessao.get.return_value = Mock(text='<html><div class="unj-entity-header"></div>Busca</html>', status_code=200)
    extrair = Mock(return_value=[f"/cpopg/show.do?processo.codigo={codigo_invalido}"])

    with pytest.raises(ValueError, match=r"processo.codigo"):
        baixar_um_cpopg(CNJ, _lote(sessao, tmp_path, extrair))

    assert sessao.get.call_count == 1
    assert not list(tmp_path.rglob("*.html"))


def test_cpopg_html_rejeita_codigo_malicioso_antes_de_baixar_documentos(
    tmp_path, mocker,
):
    """Todos os códigos devem ser validados antes de qualquer GET de documento."""
    relogio_do_intervalo(mocker)
    sessao = Mock()
    sessao.get.return_value = Mock(text='<html><div class="unj-entity-header"></div>Busca</html>', status_code=200)
    links = [
        "/cpopg/show.do?processo.codigo=PROCESSO_VALIDO",
        "/cpopg/show.do?processo.codigo=..%2F..%2Fevil",
    ]
    extrair = Mock(return_value=links)

    with pytest.raises(ValueError, match=r"processo.codigo"):
        baixar_um_cpopg(CNJ, _lote(sessao, tmp_path, extrair))

    assert sessao.get.call_count == 1
    assert not list(tmp_path.rglob("*.html"))


def test_cpopg_html_lote_continua_apos_codigo_malicioso(tmp_path, mocker):
    """Um processo inválido não interrompe o lote nem causa cinco retries."""
    relogio_do_intervalo(mocker)
    sessao = Mock()
    sessao.get.return_value = Mock(text='<html><div class="unj-entity-header"></div>Busca</html>', status_code=200)
    extrair = Mock(side_effect=[
        ["/cpopg/show.do?processo.codigo=PROCESSO_PRIMEIRO"],
        ["/cpopg/show.do?processo.codigo=..%2F..%2Fevil"],
        ["/cpopg/show.do?processo.codigo=PROCESSO_TERCEIRO"],
    ])
    cnjs = [
        CNJ,
        "1000000-00.2024.8.26.0001",
        "1000000-00.2024.8.26.0002",
    ]

    mocker.patch("juscraper.courts._esaj.cpopg_download.links_da_busca", extrair)
    inp = InputCPOPGDownloadEsaj(id_cnj=cnjs)
    falhas = baixar_cpopg(_raspador(sessao), inp, str(tmp_path))

    assert falhas == {"1000000-00.2024.8.26.0001": "resposta_inesperada"}

    primeiro = tmp_path / "cpopg" / CNJ_DIGITS
    terceiro = tmp_path / "cpopg" / "10000000020248260002"
    assert (primeiro / f"{CNJ_DIGITS}_PROCESSO_PRIMEIRO.html").exists()
    assert (terceiro / "10000000020248260002_PROCESSO_TERCEIRO.html").exists()
    assert not (tmp_path / "evil.html").exists()
    assert sessao.get.call_count == 3
    assert extrair.call_count == 3


def test_cpopg_html_value_error_na_gravacao_nao_repete_a_busca(tmp_path, mocker):
    """ValueError de gravação sai na primeira tentativa: gravar de novo daria o mesmo erro."""
    pausa = mocker.patch("time.sleep")
    sessao = Mock()
    sessao.get.return_value = Mock(text='<html><div class="unj-entity-header"></div>Busca</html>', status_code=200)
    extrair = Mock(return_value=[
        "/cpopg/show.do?processo.codigo=PROCESSO_VALIDO",
    ])
    gravar = mocker.patch(
        "juscraper.courts._esaj.cpopg_download._gravar_documentos",
        side_effect=ValueError("erro de gravação"),
    )

    with pytest.raises(ValueError, match="erro de gravação"):
        baixar_um_cpopg(CNJ, _lote(sessao, tmp_path, extrair))

    assert sessao.get.call_count == 1
    assert extrair.call_count == 1
    assert gravar.call_count == 1
    pausa.assert_not_called()  # nenhuma nova tentativa, e sozinho o processo não espera antes


# ---------- cposg (HTML) ------------------------------------------------

_LISTAGEM_MALICIOSA = (
    '<html><body><div id="listagemDeProcessos">'
    f'<a class="linkProcesso" href="/cposg/show.do?processo.codigo={EVIL}">proc</a>'
    '</div></body></html>'
)

_MODAL_MALICIOSO = (
    '<html><body><div id="modalIncidentes">'
    f'<input id="processoSelecionado" value="{EVIL}"/>'
    '</div></body></html>'
)

_SIMPLES_MALICIOSO = (
    '<html><body><div class="unj-entity-header"></div>'
    f'<input name="cdProcesso" value="{EVIL}"/>'
    '</body></html>'
)


@responses.activate
def test_cposg_html_rejeita_codigo_malicioso(tmp_path, mocker):
    """processo.codigo com '..' levanta ValueError antes do GET show.do."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    responses.add(
        responses.GET, f"{ESAJ}/cposg/open.do",
        body="<html></html>", status=200, content_type="text/html",
    )
    responses.add(
        responses.GET, f"{ESAJ}/cposg/search.do",
        body=_LISTAGEM_MALICIOSA, status=200, content_type="text/html",
    )

    with pytest.raises(ValueError, match=r"processo.codigo"):
        _baixar_um_cposg(CNJ, scraper, str(tmp_path), baixar_movimentacoes=True)

    # nenhum HTML de processo gravado
    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cposg_html_modal_rejeita_codigo_malicioso(tmp_path, mocker):
    """Caso 2 (modal): processo.codigo com '..' levanta ValueError antes do show.do."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    responses.add(
        responses.GET, f"{ESAJ}/cposg/open.do",
        body="<html></html>", status=200, content_type="text/html",
    )
    responses.add(
        responses.GET, f"{ESAJ}/cposg/search.do",
        body=_MODAL_MALICIOSO, status=200, content_type="text/html",
    )

    with pytest.raises(ValueError, match=r"processo.codigo"):
        _baixar_um_cposg(CNJ, scraper, str(tmp_path), baixar_movimentacoes=True)

    assert not list(tmp_path.rglob("*.html"))


@responses.activate
def test_cposg_html_simples_rejeita_codigo_malicioso(tmp_path, mocker):
    """Caso 3 (resposta simples): cdProcesso com '..' levanta ValueError antes da escrita."""
    mocker.patch("time.sleep")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    responses.add(
        responses.GET, f"{ESAJ}/cposg/open.do",
        body="<html></html>", status=200, content_type="text/html",
    )
    responses.add(
        responses.GET, f"{ESAJ}/cposg/search.do",
        body=_SIMPLES_MALICIOSO, status=200, content_type="text/html",
    )

    with pytest.raises(ValueError, match="cdProcesso"):
        _baixar_um_cposg(CNJ, scraper, str(tmp_path), baixar_movimentacoes=True)

    assert not list(tmp_path.rglob("*.html"))


# ---------- acordao (movimentacao) ------------------------------------

_MODAL_ACORDAO_MALICIOSO = (
    '<html><body><div id="modalIncidentes">'
    f'<input id="processoSelecionado" value="{EVIL}"/>'
    "</div></body></html>"
)

_MOVIMENTACAO_MALICIOSA = (
    '<table><tbody id="tabelaMovimentacoesAjax"><tr class="fundoClaro movimentacaoProcesso">'
    '<td class="dataMovimentacaoProcesso">30/10/2026</td><td></td>'
    '<td class="descricaoMovimentacaoProcesso">'
    f'<a class="linkMovVincProc" href="#?cdDocumento=1" cdDocumento="{EVIL}">Julgado virtualmente</a>'
    "</td></tr></tbody></table>"
)


@responses.activate
def test_acordao_rejeita_cd_processo_malicioso_antes_do_show(tmp_path):
    """CdProcesso do modal com '..' levanta ValueError antes de abrir o processo."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    responses.add(responses.GET, f"{ESAJ}/cposg/search.do", body=_MODAL_ACORDAO_MALICIOSO, status=200)

    with pytest.raises(ValueError, match=r"processo.codigo"):
        scraper.baixar_acordao_por_processo(CNJ, "01/10/2026")

    assert len(responses.calls) == 1
    assert not list(tmp_path.rglob("*.pdf"))


@responses.activate
@pytest.mark.usefixtures("pausas")
def test_acordao_rejeita_cd_documento_malicioso(tmp_path):
    """CdDocumento com '..' levanta ValueError antes de verificar o acesso."""
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    # A página do processo do TJSP só traz o container que o AJAX enche.
    pagina = trocar(
        _SIMPLES_MALICIOSO.replace(EVIL, "RI0001"), "</body>", '<div id="containerMovimentacoesAjax"></div></body>'
    )
    responses.add(responses.GET, f"{ESAJ}/cposg/search.do", body=pagina, status=200)
    responses.add(responses.GET, f"{ESAJ}/cposg/carregarMovimentacoesAjax.do", body=_MOVIMENTACAO_MALICIOSA, status=200)

    with pytest.raises(ValueError, match="cdDocumento"):
        scraper.baixar_acordao_por_processo(CNJ, "01/10/2026")

    assert not any("verificarAcesso" in url for url in urls_enviadas())
    assert not list(tmp_path.rglob("*.pdf"))
