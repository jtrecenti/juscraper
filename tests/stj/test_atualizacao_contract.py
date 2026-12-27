"""Contratos do cache dos espelhos do STJ: o que é baixado, o que não é e o download interrompido."""
from __future__ import annotations

import contextlib
import json
import warnings

import pytest
import requests
import responses

from juscraper.core.exceptions import PaginaInesperadaError, PastaRecusadaError
from juscraper.core.intervalo import IntervaloEntrePedidos
from juscraper.courts.stj.exceptions import OrgaoForaDoCacheError, PrimeiroDownloadWarning
from juscraper.utils.cache_de_arquivos import CacheDeArquivos
from tests.stj._portal import HISTORICO, MES, NOVOS, REPETIDO, SEM_LANCAMENTOS, Portal, espelhos, raspador

ORGAO = "Segunda Seção"
PASTA = "segunda-secao"


@pytest.fixture
def servidor():
    with responses.mock:
        yield Portal().registrar()


@pytest.fixture
def pedacos_de_100_bytes(mocker):
    """O pedaço que a queda interrompe se perde: com o de 256 kB, os arquivos dos samples nunca avançariam."""
    mocker.patch("juscraper.utils.cache_de_arquivos._PEDACO", 100)


def _contar(pasta, *args, **kwargs) -> int:
    return int(raspador(pasta).contar_decisoes(*args, orgao_julgador=ORGAO, **kwargs)["acordaos"])


def _situacoes(tabela) -> dict[str, str]:
    return {arquivo.split("_")[0]: situacao for arquivo, situacao in zip(tabela.arquivo, tabela.situacao, strict=True)}


def test_primeira_busca_avisa_o_tamanho_e_baixa_so_o_orgao_pedido(servidor, tmp_path):
    with pytest.warns(PrimeiroDownloadWarning, match=r"Segunda Seção baixa \d+ kB de espelhos"):
        assert _contar(tmp_path) == 6

    assert servidor.catalogos == ["espelhos-de-acordaos-segunda-secao"]
    assert servidor.pedidos == [(nome, None) for nome in (HISTORICO, REPETIDO, MES, SEM_LANCAMENTOS, NOVOS)]
    assert [pasta.name for pasta in tmp_path.iterdir()] == [PASTA]


@pytest.mark.usefixtures("servidor")
def test_tabela_da_atualizacao(tmp_path):
    tabela = raspador(tmp_path).atualizar_espelhos(ORGAO)

    assert list(tabela.columns) == [
        "orgao_julgador", "arquivo", "tamanho", "data_atualizacao", "data_hora_atualizacao", "situacao",
    ]
    assert set(tabela.orgao_julgador) == {ORGAO}


def test_segunda_busca_nao_baixa_nada(servidor, tmp_path):
    _contar(tmp_path)
    servidor.pedidos.clear()
    servidor.catalogos.clear()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        stj = raspador(tmp_path)
        assert stj.contar_decisoes(orgao_julgador=ORGAO) == {"acordaos": 6}
        assert len(stj.listar_decisoes(orgao_julgador=ORGAO)) == 6

    assert servidor.pedidos == []
    assert len(servidor.catalogos) == 1, "o catálogo é conferido uma vez por raspador"


def test_sem_atualizar_nao_ha_pedido(servidor, tmp_path):
    with pytest.raises(OrgaoForaDoCacheError, match="Segunda Seção"):
        _contar(tmp_path, atualizar=False)
    assert servidor.catalogos == []

    _contar(tmp_path)
    servidor.catalogos.clear()
    assert _contar(tmp_path, atualizar=False) == 6
    assert servidor.catalogos == []


def test_arquivo_novo_alterado_e_inalterado(servidor, tmp_path):
    novo = servidor.recursos.pop(NOVOS)
    stj = raspador(tmp_path)
    assert set(_situacoes(stj.atualizar_espelhos(ORGAO)).values()) == {"novo"}
    assert _contar(tmp_path) == 5
    servidor.pedidos.clear()

    servidor.recursos[NOVOS] = novo
    [espelho] = espelhos("mes.json")
    espelho["ementa"] = "Ementa corrigida pelo tribunal."
    servidor.alterar(MES, json.dumps([espelho]).encode(), "2026-12-26T10:00:00")

    assert _situacoes(stj.atualizar_espelhos(ORGAO)) == {
        "20220508": "inalterado", "20220531": "inalterado", "20221130": "alterado", "20240229": "inalterado",
        "20261130": "novo",
    }
    assert [nome for nome, _ in servidor.pedidos] == [MES, NOVOS]
    assert _contar(tmp_path) == 6
    assert _contar(tmp_path, '"corrigida pelo tribunal"') == 1


def test_espelho_que_saiu_do_arquivo_alterado_sai_da_busca(servidor, tmp_path):
    assert _contar(tmp_path) == 6
    servidor.alterar(MES, b"[]", "2026-12-26T10:00:00")
    assert _contar(tmp_path) == 5


def test_do_espelho_repetido_vale_o_arquivo_publicado_por_ultimo(servidor, tmp_path):
    # O histórico foi reeditado em 2024, depois do arquivo do mês, e traz mais referências.
    def referencias() -> int:
        tabela = raspador(tmp_path).listar_decisoes(orgao_julgador=ORGAO)
        [lista] = tabela.loc[tabela.id_espelho == "813190", "referencias_legislativas"]
        return len(lista)

    do_historico = next(e for e in espelhos("historico.json") if e["id"] == "000813190")
    [do_mes] = espelhos("mes_repetido.json")
    assert len(do_historico["referenciasLegislativas"]) != len(do_mes["referenciasLegislativas"])
    assert referencias() == len(do_historico["referenciasLegislativas"])

    servidor.recursos[REPETIDO]["last_modified"] = "2026-12-26T10:00:00"
    assert referencias() == len(do_mes["referenciasLegislativas"])


def test_espelho_corrigido_em_arquivo_novo_nao_e_achado_pelo_texto_antigo(servidor, tmp_path):
    assert _contar(tmp_path, "sumula 315") == 1

    # O arquivo mais novo que todos só acrescenta ao índice, que não é refeito.
    [espelho] = espelhos("mes_com_campos_novos.json")
    recurso = servidor.recursos[NOVOS]
    servidor.recursos["20261231.json"] = {
        **recurso, "id": "dddddddd", "url": recurso["url"].replace(NOVOS, "20261231.json"),
        "last_modified": "2027-01-10T10:00:00",
    }
    servidor.conteudo["20261231.json"] = json.dumps([{**espelho, "id": "0001519665", "ementa": "Outra."}]).encode()
    assert _contar(tmp_path, "sumula 315") == 0
    assert _contar(tmp_path, "outra") == 1
    assert _contar(tmp_path) == 6


@pytest.mark.usefixtures("pedacos_de_100_bytes")
def test_download_interrompido_continua_do_byte_em_que_parou(servidor, tmp_path):
    servidor.cortes[HISTORICO] = [700, 500]
    assert _contar(tmp_path) == 6
    assert servidor.pedidos[:3] == [(HISTORICO, None), (HISTORICO, "bytes=700-"), (HISTORICO, "bytes=1200-")]


@pytest.mark.usefixtures("pedacos_de_100_bytes")
def test_download_que_nao_avanca_para_e_a_chamada_seguinte_continua(servidor, tmp_path):
    servidor.cortes[HISTORICO] = [700, 0, 0, 0]
    with pytest.raises(requests.ConnectionError, match="continua dali"):
        _contar(tmp_path)
    servidor.pedidos.clear()

    assert _contar(tmp_path) == 6
    assert servidor.pedidos[0] == (HISTORICO, "bytes=700-")
    assert not list(tmp_path.rglob("*.parcial"))


def test_servidor_sem_range_recomeca_o_arquivo(servidor, tmp_path):
    servidor.aceita_range = False
    servidor.cortes[HISTORICO] = [700]
    assert _contar(tmp_path) == 6
    [historico] = (tmp_path / PASTA).glob("20220508*.zip")
    assert historico.read_bytes() == servidor.conteudo[HISTORICO]


@pytest.mark.usefixtures("pedacos_de_100_bytes")
def test_pedaco_de_uma_versao_nao_continua_a_outra(servidor, tmp_path):
    servidor.cortes[HISTORICO] = [700, 0, 0, 0]
    with pytest.raises(requests.ConnectionError):
        _contar(tmp_path)
    servidor.pedidos.clear()
    servidor.recursos[HISTORICO]["last_modified"] = "2026-12-26T10:00:00"

    assert _contar(tmp_path) == 6
    assert servidor.pedidos[0] == (HISTORICO, None)
    assert not list(tmp_path.rglob("*.parcial"))


def test_versao_nova_interrompida_deixa_a_antiga_na_busca(servidor, tmp_path):
    _contar(tmp_path)
    servidor.alterar(MES, b"[]" + b" " * 900, "2026-12-26T10:00:00")
    servidor.cortes[MES] = [100, 0, 0, 0]
    with pytest.raises(requests.ConnectionError):
        _contar(tmp_path)
    assert _contar(tmp_path, atualizar=False) == 6


def test_resposta_de_outro_tamanho_nao_entra_no_cache(servidor, tmp_path):
    servidor.no_lugar[MES] = b"<html>manutencao</html>"
    with pytest.raises(requests.ConnectionError, match=f"a fonte informa {len(servidor.conteudo[MES])}"):
        _contar(tmp_path)
    assert not list((tmp_path / PASTA).glob("20221130*"))
    assert [nome for nome, _ in servidor.pedidos].count(MES) == 1, "a resposta inteira errada não é pedida de novo"


def test_primeiro_download_pela_metade_nao_passa_por_completo(servidor, tmp_path):
    servidor.no_lugar[MES] = b"<html>manutencao</html>"
    with pytest.raises(requests.ConnectionError):
        _contar(tmp_path)
    with pytest.raises(OrgaoForaDoCacheError, match="ainda não estão completos"):
        _contar(tmp_path, atualizar=False)

    servidor.no_lugar.clear()
    with pytest.warns(PrimeiroDownloadWarning):
        assert _contar(tmp_path) == 6


@pytest.mark.usefixtures("servidor")
def test_a_pausa_conta_do_fim_do_download(tmp_path, mocker):
    passos: list[str] = []
    pedido = IntervaloEntrePedidos.pedido
    ler = requests.Response.iter_content

    @contextlib.contextmanager
    def pedido_espiado(self, intervalo):
        with pedido(self, intervalo):
            yield
        passos.append("fim do pedido")

    def ler_espiado(resposta, *args, **kwargs):
        yield from ler(resposta, *args, **kwargs)
        passos.append("corpo lido")

    mocker.patch.object(IntervaloEntrePedidos, "pedido", pedido_espiado)
    mocker.patch.object(requests.Response, "iter_content", ler_espiado)
    _contar(tmp_path)
    assert passos == ["corpo lido", "fim do pedido"] * 6  # o catálogo e os cinco arquivos


def test_arquivo_apagado_a_mao_e_baixado_de_novo(servidor, tmp_path):
    _contar(tmp_path)
    [mes] = (tmp_path / PASTA).glob("20221130*.json")
    mes.unlink()
    servidor.pedidos.clear()
    assert _contar(tmp_path) == 6
    assert servidor.pedidos == [(MES, None)]


def test_indice_apagado_e_refeito_sem_pedido(servidor, tmp_path):
    _contar(tmp_path)
    (tmp_path / PASTA / "indice.sqlite").write_bytes(b"nao e um banco")
    servidor.pedidos.clear()
    assert _contar(tmp_path, atualizar=False) == 6
    assert servidor.pedidos == []


def test_arquivo_que_o_portal_publicou_com_defeito_avisa_e_nao_trava_a_busca(servidor, tmp_path):
    servidor.alterar(MES, b'[{"id": "1", }]', "2026-12-26T10:00:00")
    for _ in range(2):  # também na busca seguinte, com o índice pronto
        with pytest.warns(UserWarning, match=r"não se lê.*20221130"):
            assert _contar(tmp_path) == 5
    servidor.alterar(MES, json.dumps(espelhos("mes.json")).encode(), "2026-12-27T10:00:00")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert _contar(tmp_path) == 6


@pytest.mark.parametrize("corpo", [b"null", b'{"error": "x"}', b'[{"foo": 1}]', b'[{"id": "1"}]'])
def test_json_que_nao_e_lista_de_espelhos_avisa(servidor, tmp_path, corpo):
    servidor.alterar(MES, corpo, "2026-12-26T10:00:00")
    with pytest.warns(UserWarning, match=r"não se lê.*20221130"):
        assert _contar(tmp_path) == 5


def test_arquivo_sem_data_de_alteracao_usa_a_de_criacao(servidor, tmp_path):
    servidor.recursos[MES] |= {"last_modified": None, "created": "2022-12-05T10:00:00"}
    tabela = raspador(tmp_path).atualizar_espelhos(ORGAO).set_index("arquivo")
    [hora] = tabela.loc[tabela.index.str.startswith("20221130"), "data_hora_atualizacao"]
    assert str(hora) == "2022-12-05 10:00:00"

    servidor.recursos[MES]["created"] = None
    with pytest.raises(PaginaInesperadaError, match="last_modified"):
        _contar(tmp_path)


def test_zip_corrompido_levanta(servidor, tmp_path):
    servidor.conteudo[HISTORICO] = b"nao e um zip"
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        _contar(tmp_path)


def test_recurso_vazio_e_nome_repetido_no_catalogo(servidor, tmp_path):
    # A Primeira Turma tem um recurso sem nada, e a Quinta, dois "20241130.json" (26/12/2026).
    outro = {**servidor.recursos[MES], "id": "ffffffff-0000-0000-0000-000000000000"}
    vazio = dict.fromkeys(outro) | {"id": "eeeeeeee-0000-0000-0000-000000000000", "url": ""}
    servidor.recursos |= {"vazio": vazio, "outro": {**outro, "size": len(servidor.conteudo[MES])}}

    tabela = raspador(tmp_path).atualizar_espelhos(ORGAO)
    assert sum(arquivo.startswith("20221130_") for arquivo in tabela.arquivo) == 2
    assert not any("csv" in arquivo or "espelhodoacordao" in arquivo for arquivo in tabela.arquivo)


@pytest.mark.parametrize("recursos", [{}, {"sem_tamanho": {"url": "https://dadosabertos.web.stj.jus.br/x.json"}}])
def test_catalogo_sem_arquivos_levanta_e_nao_apaga_o_cache(servidor, tmp_path, recursos):
    _contar(tmp_path)
    servidor.recursos = recursos
    with pytest.raises(PaginaInesperadaError, match="catálogo dos dados abertos"):
        _contar(tmp_path)
    assert _contar(tmp_path, atualizar=False) == 6


@pytest.mark.usefixtures("servidor")
def test_pasta_em_uso_por_outra_execucao(tmp_path):
    cache = CacheDeArquivos(tmp_path / PASTA)
    with cache.atualizando(), pytest.raises(PastaRecusadaError, match="já está em uso"):
        _contar(tmp_path)


@pytest.mark.usefixtures("servidor")
def test_registro_corrompido_diz_o_que_fazer(tmp_path):
    _contar(tmp_path)
    (tmp_path / PASTA / "arquivos.json").write_text("{", encoding="utf-8")
    with pytest.raises(PastaRecusadaError, match="apague a pasta"):
        _contar(tmp_path)


def test_pasta_padrao(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert raspador(None).cache_path == tmp_path / "juscraper" / "stj"
    monkeypatch.delenv("XDG_CACHE_HOME")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))  # a pasta do usuário no Windows
    assert raspador(None).cache_path == tmp_path / ".cache" / "juscraper" / "stj"
