"""Contrato de ``listar_dados_abertos``: o catálogo, a exportação pelo Qlik, a cópia local e os tipos."""
from __future__ import annotations

import datetime
import json
import re
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosedError, InvalidStatus
from websockets.http11 import Response as RespostaDoWebSocket

import juscraper as jus
from juscraper.core.exceptions import BotChallengeBlockedError, PaginaInesperadaError, PastaRecusadaError
from juscraper.courts.stf import _qlik, corte_aberta
from juscraper.courts.stf.corte_aberta import TabelaForaDoCacheError
from tests._helpers import load_sample, load_sample_bytes, resposta_falsa
from tests.stj._portal import _CorpoQueCai

TEMAS, DECISOES = "repercussao_geral_temas", "decisoes_2026"
_FORMATOS = {"texto": "U", "numero": "F", "data": "TS"}
_CSV = f"https://{_qlik.HOST}/tempcontent/sessao/tabela.csv"


class Painel:
    """O portal falso: o catálogo e o CSV por HTTP, e o Qlik no lugar do ``connect``.

    Attributes:
        versao: A última recarga que o Qlik informa.
        corpo: O CSV exportado.
        erros: O que levantar, ou o ``error`` a responder, por método do Qlik (``"connect"`` é a própria conexão).
        chamadas: Os métodos chamados no Qlik, em ordem.
        trechos: O ``Range`` de cada pedido do CSV.
        quedas: Quantos pedidos do CSV caem no meio.
    """

    def __init__(self, tabela: str = TEMAS) -> None:
        self.descricao: dict[str, Any] = json.loads(load_sample("stf", f"listar_dados_abertos/{tabela}.json"))
        self.versao = self.descricao["versao"]
        self.corpo = load_sample_bytes("stf", f"listar_dados_abertos/{tabela}.csv")
        self.erros: dict[str, Any] = {}
        self.chamadas: list[str] = []
        self.trechos: list[str | None] = []
        self.quedas = 0
        self.conexoes: list[tuple[str, dict[str, Any]]] = []
        self._respostas: list[str] = []
        responses.add(
            responses.GET, _qlik.CATALOGO_URL, body=load_sample("stf", "listar_dados_abertos/qliksense.js"),
            headers={"Set-Cookie": "X-Qlik-Session=abc; Path=/; HttpOnly"},
        )
        responses.add_callback(responses.GET, _CSV, self._csv)

    def _csv(self, pedido: requests.PreparedRequest) -> tuple[int, dict[str, str], Any]:
        if pedido.headers.get("Range") == "bytes=0-0":
            assert pedido.headers["Accept-Encoding"] == "identity"  # com gzip, o portal não responde
            return 206, {"Content-Range": f"bytes 0-0/{len(self.corpo)}"}, self.corpo[:1]
        self.trechos.append(pedido.headers.get("Range"))
        inicio = int(re.findall(r"\d+", self.trechos[-1] or "0")[0])
        if self.quedas:  # cem bytes, e o fim antes da hora
            self.quedas -= 1
            return 206 if inicio else 200, {}, _CorpoQueCai(b"" if inicio else self.corpo[:100])
        return 206 if inicio else 200, {}, self.corpo[inicio:]

    def connect(self, url: str, **kwargs: Any) -> Painel:
        """No lugar do ``connect`` do ``websockets``."""
        self.conexoes.append((url, kwargs))
        if erro := self.erros.get("connect"):
            raise erro
        return self

    def __enter__(self) -> Painel:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def send(self, mensagem: str) -> None:
        """Guarda a resposta da chamada, depois de um aviso, como o Qlik manda."""
        pedido = json.loads(mensagem)
        self.chamadas.append(pedido["method"])
        erro = self.erros.get(pedido["method"])
        if isinstance(erro, Exception):
            raise erro
        corpo = {"error": erro} if erro else {"result": self._resultado(pedido["method"])}
        self._respostas += [json.dumps({"method": "OnConnected"}), json.dumps({"id": pedido["id"], **corpo})]

    def recv(self, timeout: float) -> str:
        """A próxima mensagem."""
        assert timeout
        return self._respostas.pop(0)

    def _resultado(self, metodo: str) -> dict[str, Any]:
        colunas = [
            {"qFallbackTitle": titulo, "qNumFormat": {"qType": _FORMATOS[tipo]}}
            for titulo, tipo in self.descricao["tipos"].items()
        ]
        tamanho = {"qcx": len(colunas), "qcy": self.descricao["linhas"]}
        cubo = {"qSize": tamanho, "qDimensionInfo": colunas[:-1], "qMeasureInfo": colunas[-1:]}
        resultados: dict[str, dict[str, Any]] = {
            "GetLayout": {"qLayout": {"qHyperCube": cubo}},
            "GetAppLayout": {"qLayout": {"qLastReloadTime": self.versao}},
            "ExportData": {"qUrl": "/tempcontent/sessao/tabela.csv"},
        }
        return resultados.get(metodo, {"qReturn": {"qHandle": 1}})


@pytest.fixture
def abrir(monkeypatch, tmp_path):
    """Cria o painel de uma tabela e o raspador com o cache em ``tmp_path``."""
    def _abrir(tabela: str = TEMAS) -> tuple[Painel, Any]:
        painel = Painel(tabela)
        monkeypatch.setattr(_qlik, "connect", painel.connect)
        return painel, raspador(tmp_path)

    with responses.mock:
        yield _abrir


def raspador(pasta: object) -> Any:
    """Outra sessão, sem pausa, com o mesmo cache."""
    return jus.scraper("stf", cache_path=pasta, sleep_time=0)


def _pedidos_http() -> list[str]:
    return [str(chamada.request.url).rsplit("/", 1)[1] for chamada in responses.calls]


def test_primeira_chamada_exporta_e_le_a_tabela(abrir):
    painel, stf = abrir()
    df = stf.listar_dados_abertos(TEMAS)
    assert painel.chamadas == ["OpenDoc", "GetObject", "GetLayout", "GetAppLayout", "ExportData"]
    assert _pedidos_http() == ["qliksense.js", "tabela.csv", "tabela.csv"]
    url, opcoes = painel.conexoes[0]
    assert url.endswith("/app/d00163a8-3179-4450-8084-c0e1ca3daf49")
    assert opcoes["additional_headers"] == {"Cookie": "X-Qlik-Session=abc"}
    assert len(df) == 3
    tema = df.set_index("numero_tema").loc[1511]
    assert (tema["processo_paradigma"], tema["data_autuacao"]) == ("ARE 1636795", datetime.date(2026, 12, 1))


def test_tipos_e_vazios_dos_temas(abrir):
    _, stf = abrir()
    df = stf.listar_dados_abertos(TEMAS)
    assert str(df["numero_tema"].dtype) == "Int64"
    assert df["tempo_admissibilidade_tema_anos"].dtype == "float64"
    assert df["data_hora_revogacao_suspensao_nacional"].notna().sum() == 1
    assert "data_hora_autuacao" not in df.columns  # o portal só tem o dia
    assert not df.isin(["-", "*NI*", ""]).any().any()
    assert "tempo_admissibilidade_tema_str" in df.columns  # o título termina com aspas


def test_data_marcada_como_texto_por_causa_do_ni(abrir):
    """``Data baixa`` tem ``*NI*``: o Qlik a marca como texto, e ela sai como data."""
    painel, stf = abrir(DECISOES)
    assert painel.descricao["tipos"]["Data baixa"] == "texto"
    df = stf.listar_dados_abertos(DECISOES)
    assert df["data_baixa"].isna().any()
    assert df["data_baixa"].dropna().map(type).eq(datetime.date).all()
    assert "data_hora_da_decisao" not in df.columns  # sempre meia-noite
    assert str(df["qde_decisoes"].dtype) == "Int64"


def test_mesma_versao_nao_e_exportada_de_novo(abrir, tmp_path):
    painel, stf = abrir()
    primeira = stf.listar_dados_abertos(TEMAS)
    painel.chamadas.clear()
    stf.listar_dados_abertos("Repercussão geral temas")  # conferida nesta sessão: nenhum pedido
    assert (painel.chamadas, len(responses.calls)) == ([], 3)
    pd.testing.assert_frame_equal(raspador(tmp_path).listar_dados_abertos(TEMAS), primeira)
    assert "ExportData" not in painel.chamadas
    assert _pedidos_http()[3:] == ["qliksense.js"]


def test_versao_nova_substitui_a_copia(abrir, tmp_path):
    painel, stf = abrir()
    stf.listar_dados_abertos(TEMAS)
    painel.versao = "2026-12-28T09:12:05.430Z"
    painel.corpo = painel.corpo.replace(b"ARE 1636795", b"ARE 1")
    df = raspador(tmp_path).listar_dados_abertos(TEMAS)
    assert "ARE 1" in set(df["processo_paradigma"])


def test_atualizar_false_nao_faz_pedido(abrir, tmp_path):
    painel, stf = abrir()
    with pytest.raises(TabelaForaDoCacheError, match="Já baixadas: nenhuma"):
        stf.listar_dados_abertos(TEMAS, atualizar=False)
    assert not responses.calls
    stf.listar_dados_abertos(TEMAS)
    feitos = len(responses.calls), len(painel.conexoes)
    assert len(raspador(tmp_path).listar_dados_abertos(TEMAS, atualizar=False)) == 3
    assert (len(responses.calls), len(painel.conexoes)) == feitos


def test_tabela_desconhecida_sugere_as_parecidas(abrir):
    painel, stf = abrir()
    with pytest.raises(ValueError, match="controle_concentrado_legitimados"):
        stf.listar_dados_abertos("legitimados")
    assert not painel.conexoes


def test_catalogo_com_todas_as_tabelas():
    resposta = resposta_falsa(load_sample_bytes("stf", "listar_dados_abertos/qliksense.js"))
    tabelas = {tabela.nome: tabela for tabela in _qlik.ler_catalogo(resposta)}
    assert len(tabelas) == 44
    assert tabelas["acervo_partes"].app == "d271b5dd-2cdc-4b22-8545-66ef26744c2e"
    assert tabelas["decisoes_2000_a_2004"].objeto == "bpQEgd"
    assert "decisoes_covid_processos" in tabelas


def test_catalogo_sem_tabelas_levanta(abrir):
    _, stf = abrir()
    responses.replace(responses.GET, _qlik.CATALOGO_URL, body="<html>manutenção</html>")
    with pytest.raises(PaginaInesperadaError, match="sem a lista de tabelas"):
        stf.listar_dados_abertos(TEMAS)


def _recusa(status: int) -> InvalidStatus:
    return InvalidStatus(RespostaDoWebSocket(status, "", Headers()))


def test_403_nao_e_repetido(abrir):
    """O portal recusa o IP por algum tempo depois de muitos pedidos: insistir só prolonga."""
    painel, stf = abrir()
    painel.erros["connect"] = _recusa(403)
    with pytest.raises(BotChallengeBlockedError):
        stf.listar_dados_abertos(TEMAS)
    assert len(painel.conexoes) == 1
    painel.erros.clear()
    stf.listar_dados_abertos(TEMAS)  # a chamada seguinte abre outra sessão: a recusa pode ser só da vencida
    assert _pedidos_http().count("qliksense.js") == 2
    responses.replace(responses.GET, _qlik.CATALOGO_URL, status=403)
    outra = raspador(stf.cache_path)
    antes = len(responses.calls)
    with pytest.raises(BotChallengeBlockedError):
        outra.listar_dados_abertos(TEMAS)
    assert len(responses.calls) == antes + 1


@pytest.mark.parametrize(("metodo", "erro", "excecao"), [
    ("connect", _recusa(503), requests.ConnectionError),
    ("connect", TimeoutError("timed out"), requests.ConnectionError),
    ("ExportData", ConnectionClosedError(None, None), requests.ConnectionError),
    ("ExportData", {"code": 5, "message": "Access denied"}, PaginaInesperadaError),
])
def test_falha_do_qlik_nao_grava_nada(abrir, metodo, erro, excecao):
    painel, stf = abrir()
    painel.erros[metodo] = erro
    with pytest.raises(excecao):
        stf.listar_dados_abertos(TEMAS)
    painel.erros.clear()
    assert len(stf.listar_dados_abertos(TEMAS)) == 3


def test_resposta_do_qlik_fora_do_formato(abrir, monkeypatch):
    painel, stf = abrir()
    monkeypatch.setattr(painel, "_resultado", lambda _metodo: {})
    with pytest.raises(PaginaInesperadaError, match="fora do formato"):
        stf.listar_dados_abertos(TEMAS)


@pytest.mark.parametrize(("estragar", "mensagem"), [
    (lambda corpo: corpo.split(b"\r\n")[0] + b"\r\n", "0 linhas"),
    (lambda corpo: corpo + b'"campo sem fim', "não se lê"),
    (lambda corpo: corpo.replace(b"ARE 1636795", b"ARE \xff"), "não se lê"),
])
def test_exportacao_ruim_e_descartada_e_a_copia_anterior_fica(abrir, tmp_path, estragar, mensagem):
    painel, stf = abrir()
    stf.listar_dados_abertos(TEMAS)
    inteiro, painel.corpo, painel.versao = painel.corpo, estragar(painel.corpo), "2026-12-28T09:12:05.430Z"
    outra = raspador(tmp_path)
    with pytest.raises(PaginaInesperadaError, match=mensagem):
        outra.listar_dados_abertos(TEMAS)
    assert len(outra.listar_dados_abertos(TEMAS, atualizar=False)) == 3
    painel.corpo = inteiro
    assert len(outra.listar_dados_abertos(TEMAS)) == 3
    assert len(list((tmp_path / "dados_abertos" / TEMAS).glob("*.csv*"))) == 1


def test_linha_com_campo_a_mais_nao_e_cortada(tmp_path):
    (tmp_path / "t.csv").write_bytes(b"Processo,B\r\na,b,c\r\nd,e,f\r\n")
    with pytest.raises(PaginaInesperadaError, match="não se lê"):
        corte_aberta.ler_tabela(tmp_path / "t.csv", _qlik.Descricao("v", 2, {"Processo": "texto", "B": "texto"}))


def test_download_interrompido_continua_na_chamada_seguinte(abrir, tmp_path, monkeypatch):
    """A exportação nova tem outro endereço e os mesmos bytes."""
    painel, stf = abrir()
    pasta = tmp_path / "dados_abertos" / TEMAS
    monkeypatch.setattr("juscraper.utils.cache_de_arquivos._PEDACO", 100)
    painel.quedas = 99
    with pytest.raises(requests.ConnectionError, match="continua dali"):
        stf.listar_dados_abertos(TEMAS)
    assert next(pasta.glob("*.parcial")).stat().st_size == 100
    painel.quedas = 0
    assert len(stf.listar_dados_abertos(TEMAS)) == 3
    assert painel.trechos[-1] == "bytes=100-"


def test_portal_que_nao_informa_o_tamanho(abrir):
    _, stf = abrir()
    responses.replace(responses.GET, _CSV, body=b"x")
    with pytest.raises(PaginaInesperadaError, match="tamanho"):
        stf.listar_dados_abertos(TEMAS)


def test_sessao_vencida_e_aberta_de_novo(abrir, monkeypatch):
    painel, stf = abrir()
    stf.listar_dados_abertos(TEMAS)
    monkeypatch.setattr(corte_aberta, "_VALIDADE_DA_SESSAO", 0)
    painel.erros["OpenDoc"] = {"message": "só interessa a conexão"}
    with pytest.raises(PaginaInesperadaError):
        stf.listar_dados_abertos(DECISOES)
    assert _pedidos_http().count("qliksense.js") == 2


def test_copia_apagada_ou_corrompida(abrir, tmp_path):
    _, stf = abrir()
    stf.listar_dados_abertos(TEMAS)
    pasta = tmp_path / "dados_abertos" / TEMAS
    next(pasta.glob("*.csv")).unlink()
    with pytest.raises(TabelaForaDoCacheError):
        stf.listar_dados_abertos(TEMAS, atualizar=False)
    assert len(stf.listar_dados_abertos(TEMAS)) == 3  # baixa de novo
    (pasta / "descricao.json").write_text("{", encoding="utf-8")
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        raspador(tmp_path).listar_dados_abertos(TEMAS)


def _ler(tmp_path, titulo: str, tipo: _qlik.Tipo, *celulas: str) -> pd.DataFrame:
    arquivo = tmp_path / "t.csv"
    arquivo.write_bytes("\r\n".join(["Processo," + titulo, *(f'ADI 1,"{c}"' for c in celulas)]).encode())
    descricao = _qlik.Descricao("v", len(celulas), {"Processo": "texto", titulo: tipo})
    return corte_aberta.ler_tabela(arquivo, descricao)


@pytest.mark.parametrize(("celulas", "esperado"), [
    (("1.256", "-", "988"), [1256, None, 988]),
    (("1.234,50", "0,02"), [1234.5, 0.02]),
    (("01723300620261000000", "1"), ["01723300620261000000", "1"]),  # número único do CNJ
    (("17233006202610000000", "1"), ["17233006202610000000", "1"]),
    (("12", "**Cancelado**"), ["12", "**Cancelado**"]),
])
def test_numero_so_e_convertido_sem_perda(tmp_path, celulas, esperado):
    coluna = _ler(tmp_path, "Valor", "numero", *celulas)["valor"]
    assert [None if pd.isna(valor) else valor for valor in coluna] == esperado


def test_data_ilegivel_deixa_a_coluna_em_texto(tmp_path):
    assert _ler(tmp_path, "Data baixa", "data", "01/02/2024", "**Cancelado**")["data_baixa"][1] == "**Cancelado**"
    assert _ler(tmp_path, "Julgado em", "data", "01/02/2024 00:00:00")["julgado_em"][0] == datetime.date(2024, 2, 1)
    assert _ler(tmp_path, "Julgado em", "data", "01/02/2024 10:00:00")["julgado_em"][0] == "01/02/2024 10:00:00"


def test_hora_nao_sobrescreve_coluna_do_portal(tmp_path):
    (tmp_path / "t.csv").write_bytes(b"Data baixa,Data hora baixa\r\n01/02/2024 08:00:00,03/04/2025 10:11:12\r\n")
    tipos: dict[str, _qlik.Tipo] = {"Data baixa": "data", "Data hora baixa": "texto"}
    linha = corte_aberta.ler_tabela(tmp_path / "t.csv", _qlik.Descricao("v", 1, tipos)).iloc[0]
    assert (linha["data_baixa"], linha["data_hora_baixa"]) == ("01/02/2024 08:00:00", datetime.date(2025, 4, 3))


def test_titulos_que_dao_o_mesmo_nome(tmp_path):
    assert list(_ler(tmp_path, "PROCESSO", "texto", "x").columns) == ["processo", "processo_2"]
