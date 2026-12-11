"""Contratos (offline) da pasta antiga do Falcao (``retomada``; ``checkpoint_dir`` e ``resume`` deprecados).

A pasta gravada até a 0.6.0 (uma página JSON por arquivo) segue lida e
retomada pelo código antigo (``_checkpoint.py``) até a 0.8.0, com
``DeprecationWarning``; a fixture ``pasta_antiga`` leva a ele toda pasta,
também a vazia. A pasta nova vai ao motor comum
(``test_listar_decisoes_retomada_contract.py``).

O backend bloqueia o IP por cota diária: a retomada não pode gastar requisição
nas páginas já gravadas, nem misturar buscas diferentes no mesmo diretório.
"""
import json
import logging
import warnings
from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest
import requests
import responses

from juscraper.aggregators.falcao._checkpoint import BuscaNoCheckpoint, coletar_na_pasta_antiga
from juscraper.aggregators.falcao.download import SEARCH_URL
from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, causa_original
from tests._helpers import query_param_subset_matcher
from tests.falcao._pasta_antiga import PASTA_ANTIGA
from tests.falcao.test_falcao_contract import (
    AVISO_DE_ORDEM,
    TAMANHO_PADRAO,
    _documentos_da_pagina,
    _ordenacoes_enviadas,
    _paginas_pedidas,
    _register,
    _sample,
)

_POR_PAGINA = len(_sample("acordaos")["documentos"])

pytestmark = PASTA_ANTIGA


def _bloquear_por_cota() -> None:
    responses.add(responses.GET, SEARCH_URL, status=429,
                  headers={"x-rate-limit-retry-after-seconds": "20880"})


def _interromper_na_pagina_3(falcao, checkpoint: Path, total: int = 40) -> None:
    """Primeira sessão: recebe as páginas 1 e 2 e a cota acaba na 3."""
    for pagina in (1, 2):
        _register("acordaos", total=total, pagina=pagina)
    _bloquear_por_cota()
    with pytest.raises(requests.HTTPError) as captura:
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    assert any(str(checkpoint) in nota and "mesma retomada=" in nota for nota in captura.value.__notes__)
    responses.reset()


def _paginas_em_disco(checkpoint: Path) -> list[str]:
    return sorted(p.name for p in checkpoint.glob("acordaos_*.json"))


@responses.activate
def test_retomada_requisita_so_as_paginas_que_faltam(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint)
    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json", "acordaos_0002.json"]

    for pagina in (3, 4):
        _register("acordaos", total=40, pagina=pagina)
    pasta = falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert Path(pasta) == checkpoint
    assert _paginas_pedidas() == [3, 4]
    assert _paginas_em_disco(checkpoint) == [f"acordaos_000{n}.json" for n in (1, 2, 3, 4)]
    assert len(falcao.listar_decisoes_parse(checkpoint)) == 4 * TAMANHO_PADRAO


@responses.activate
def test_retomada_de_coleta_completa_nao_gasta_requisicao(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina)
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    responses.reset()

    df = falcao.listar_decisoes("dano moral", retomada=checkpoint)

    assert len(responses.calls) == 0
    assert len(df) == 2 * TAMANHO_PADRAO


@responses.activate
def test_listar_decisoes_retoma_e_mantem_o_checkpoint(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint, total=30)
    _register("acordaos", total=30, pagina=3)

    df = falcao.listar_decisoes("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [3]
    assert len(df) == 3 * TAMANHO_PADRAO
    assert len(_paginas_em_disco(checkpoint)) == 3


@responses.activate
def test_retomada_com_paginas_explicitas_pula_as_gravadas(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint)
    _register("acordaos", total=40, pagina=4)

    falcao.listar_decisoes_download("dano moral", paginas=[2, 4], retomada=checkpoint)

    assert _paginas_pedidas() == [4]


@responses.activate
def test_retomada_completa_avisa_da_pagina_alem_do_total_registrado(falcao, tmp_path, caplog):
    """Checkpoint completo não requisita nada, mas a página além do total registrado vai para o log."""
    checkpoint = tmp_path / "coleta"
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina)
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    responses.reset()

    with caplog.at_level(logging.WARNING, logger="juscraper.falcao"):
        falcao.listar_decisoes_download("dano moral", paginas=[1, 2, 9], retomada=checkpoint)

    assert len(responses.calls) == 0
    assert "Falcao: página 9 fora do intervalo 1-2" in caplog.text


@responses.activate
def test_pasta_da_mesma_busca_e_retomada_sem_sobrescrever_as_paginas(falcao, tmp_path):
    """Sem ``resume``: a pasta com o manifesto da mesma busca é sempre retomada, e não recomeça do zero."""
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint)
    gravadas = {nome: (checkpoint / nome).read_text(encoding="utf-8") for nome in _paginas_em_disco(checkpoint)}
    for pagina in (3, 4):
        _register("acordaos", total=40, pagina=pagina)

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [3, 4]
    assert all((checkpoint / nome).read_text(encoding="utf-8") == texto for nome, texto in gravadas.items())


@responses.activate
@pytest.mark.parametrize("mudanca", [
    {"pesquisa": "horas extras"},
    {"tribunais": "TST"},
    {"tamanho_pagina": 5},
    {"ordenacao": "mais_recente"},
])
def test_retomada_com_busca_diferente_falha_antes_de_requisitar(falcao, tmp_path, mudanca):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint)
    busca = {"pesquisa": "dano moral", **mudanca}

    with pytest.raises(ValueError, match="guarda outra busca"):
        falcao.listar_decisoes_download(retomada=checkpoint, **busca)

    assert len(responses.calls) == 0


@responses.activate
def test_retomada_avisa_quando_o_total_muda_e_cobre_o_total_novo(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint, total=30)
    for pagina in (3, 4):
        _register("acordaos", total=40, pagina=pagina)

    with pytest.warns(UserWarning, match="mudou de 30 para 40"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [3, 4]
    assert json.loads((checkpoint / "manifest.json").read_text(encoding="utf-8"))["total"] == 40


@responses.activate
def test_retomada_nao_confere_de_novo_o_tamanho_da_pagina_1_gravada(falcao, tmp_path):
    """A página 1 do checkpoint foi conferida quando chegou; a retomada só lhe confere as chaves.

    Gravada por uma versão anterior à regra da página cheia, ela pode ter
    menos documentos que o tamanho de página. Conferida de novo, a retomada
    levantaria a cada tentativa, sem apagar o arquivo.
    """
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint, total=30)
    pagina_1 = checkpoint / "acordaos_0001.json"
    gravada = json.loads(pagina_1.read_text(encoding="utf-8"))
    pagina_1.write_text(json.dumps({**gravada, "documentos": gravada["documentos"][:_POR_PAGINA]}), encoding="utf-8")
    _register("acordaos", total=30, pagina=3)

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [3]


@responses.activate
def test_pagina_1_fora_do_tamanho_nao_fica_no_checkpoint(falcao, tmp_path):
    """A página 1 de uma busca de várias páginas que não vem cheia não conta como concluída."""
    checkpoint = tmp_path / "coleta"
    corpo = {**_sample("acordaos"), "quantidadeTotal": 20}
    _registrar_corpo(corpo, 1)

    with pytest.raises(PaginaInesperadaError, match="a busca tem 2 páginas de 10, mas a primeira traz 5"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_em_disco(checkpoint) == []


@responses.activate
@pytest.mark.parametrize("preparo", ["ausente", "vazia"])
def test_pasta_ausente_ou_vazia_comeca_uma_coleta_nova(falcao, tmp_path, preparo):
    checkpoint = tmp_path / "coleta"
    if preparo == "vazia":
        checkpoint.mkdir()
    _register("acordaos", total=10, pagina=1)

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [1]
    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json"]


@responses.activate
@pytest.mark.parametrize("preparo", ["manifesto_invalido", "divisao_invalida"])
def test_retomada_com_manifesto_corrompido_falha_antes_de_requisitar(falcao, tmp_path, preparo):
    checkpoint = tmp_path / "coleta"
    checkpoint.mkdir()
    if preparo == "manifesto_invalido":
        (checkpoint / "manifest.json").write_text("{", encoding="utf-8")
    if preparo == "divisao_invalida":
        _register("acordaos", pagina=1)
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint / "valido")
        manifesto = json.loads((checkpoint / "valido" / "manifest.json").read_text(encoding="utf-8"))
        manifesto["divisao"] = {"fim": "2024-01-04"}  # sem ``concluida``
        (checkpoint / "manifest.json").write_text(json.dumps(manifesto), encoding="utf-8")
        responses.reset()

    with pytest.raises(ValueError, match="está corrompido"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert len(responses.calls) == 0


@responses.activate
def test_retomada_e_diretorio_juntos_levantam(falcao, tmp_path):
    with pytest.raises(ValueError, match=r"retomada ou diretorio"):
        falcao.listar_decisoes_download(
            "dano moral", diretorio=str(tmp_path), retomada=tmp_path / "coleta",
        )
    assert len(responses.calls) == 0


@responses.activate
def test_bloqueio_na_primeira_requisicao_deixa_checkpoint_retomavel(falcao, tmp_path):
    """Depois de uma chamada com ``retomada`` que falhou, repetir a chamada sempre serve."""
    checkpoint = tmp_path / "coleta"
    _bloquear_por_cota()
    with pytest.raises(requests.HTTPError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    responses.reset()
    _register("acordaos", total=10, pagina=1)

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [1]
    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json"]


@responses.activate
def test_resposta_sem_documentos_e_requisitada_de_novo(falcao, tmp_path):
    """Envelope de erro gravado não conta como página concluída."""
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint, total=30)
    (checkpoint / "acordaos_0002.json").write_text('{"userMessage": "erro"}', encoding="utf-8")
    for pagina in (2, 3):
        _register("acordaos", total=30, pagina=pagina)

    df = falcao.listar_decisoes("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [2, 3]
    assert len(df) == 3 * TAMANHO_PADRAO


@responses.activate
def test_checkpoint_completo_nao_requisita_pagina_alem_do_total(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina)
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    responses.reset()

    falcao.listar_decisoes_download("dano moral", paginas=range(1, 6), retomada=checkpoint)

    assert len(responses.calls) == 0


@responses.activate
def test_retomada_de_checkpoint_completo_no_alcance_repete_o_aviso(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _register("acordaos", total=528)
    with pytest.warns(UserWarning, match="só entrega os 200 primeiros"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, auto_chunk=False)
    responses.reset()

    with pytest.warns(UserWarning, match="só entrega os 200 primeiros"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, auto_chunk=False)

    assert len(responses.calls) == 0


@responses.activate
def test_retomada_que_e_arquivo_levanta_valueerror(falcao, tmp_path):
    arquivo = tmp_path / "coleta.json"
    arquivo.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="não são de uma coleta do Falcao"):
        falcao.listar_decisoes_download("dano moral", retomada=arquivo)
    assert len(responses.calls) == 0


@responses.activate
def test_pagina_interrompida_na_gravacao_e_requisitada_de_novo(falcao, tmp_path):
    """A sobra da gravação interrompida não passa por página concluída."""
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint, total=30)
    (checkpoint / "acordaos_0003.tmp").write_text('{"documentos": [', encoding="utf-8")
    _register("acordaos", total=30, pagina=3)

    df = falcao.listar_decisoes("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [3]
    assert len(df) == 3 * TAMANHO_PADRAO


@responses.activate
@pytest.mark.parametrize("paginas", [None, [1]])
@pytest.mark.parametrize("metodo", ["listar_decisoes", "listar_decisoes_download"])
def test_checkpoint_sem_ordenacao_coleta_por_data_e_nao_avisa(falcao, tmp_path, metodo, paginas):
    """As páginas do checkpoint se somam entre sessões, mesmo com ``paginas`` explícitas."""
    _register("acordaos", pagina=1, ordenacao="menos_recente")

    # filterwarnings=error: aviso viraria falha
    getattr(falcao, metodo)("dano moral", paginas=paginas, retomada=tmp_path / "coleta")

    assert _paginas_pedidas() == [1]
    assert _ordenacoes_enviadas() == ["menos_recente"]


@responses.activate
def test_retomada_sem_ordenacao_e_a_mesma_busca_de_menos_recente(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _interromper_na_pagina_3(falcao, checkpoint)
    for pagina in (3, 4):
        _register("acordaos", total=40, pagina=pagina, ordenacao="menos_recente")

    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, ordenacao="menos_recente")

    assert _paginas_pedidas() == [3, 4]


@responses.activate
@pytest.mark.parametrize("metodo", ["listar_decisoes", "listar_decisoes_download"])
def test_checkpoint_em_mais_relevante_avisa_uma_vez_que_ela_varia(falcao, tmp_path, metodo):
    """Medido ao vivo: a mesma página veio em três versões em três minutos."""
    for pagina in (1, 2):
        _register("acordaos", total=20, pagina=pagina, ordenacao="mais_relevante")

    with pytest.warns(UserWarning, match=f"{AVISO_DE_ORDEM}.*menos_recente") as avisos:
        getattr(falcao, metodo)("dano moral", retomada=tmp_path / "coleta", ordenacao="mais_relevante")

    assert len([a for a in avisos if a.category is UserWarning]) == 1  # o outro é o da pasta antiga
    assert _paginas_pedidas() == [1, 2]


@responses.activate
def test_checkpoint_em_mais_recente_nao_avisa(falcao, tmp_path):
    _register("acordaos", pagina=1, ordenacao="mais_recente")

    # filterwarnings=error: aviso viraria falha
    falcao.listar_decisoes_download("dano moral", retomada=tmp_path / "coleta", ordenacao="mais_recente")


@responses.activate
def test_checkpoint_ocupado_falha_com_o_erro_do_diretorio_e_nao_com_o_aviso(falcao, tmp_path):
    _register("acordaos", pagina=1)
    falcao.listar_decisoes_download("dano moral", retomada=tmp_path)

    with pytest.raises(ValueError, match="ocupado"):  # filterwarnings=error: aviso viraria falha
        falcao.listar_decisoes_download("dano moral", retomada=tmp_path, ordenacao="mais_relevante")


@responses.activate
def test_retomada_aceita_lista_de_filtro_em_outra_ordem(falcao, tmp_path):
    """A mesma lista em outra ordem é a mesma busca; a requisição segue a ordem passada."""
    checkpoint = tmp_path / "coleta"
    _register("acordaos", total=20, pagina=1, tribunais="TST,TRT3")
    _bloquear_por_cota()
    with pytest.raises(requests.HTTPError):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint, tribunais=["TST", "TRT3"])
    responses.reset()

    _register("acordaos", total=20, pagina=2, tribunais="TRT3,TST")
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint, tribunais=["TRT3", "TST"])

    assert _paginas_pedidas() == [2]


@responses.activate
def test_pagina_reprovada_na_conferencia_e_requisitada_na_retomada(falcao, tmp_path):
    """A página vazia dentro do total não fica no checkpoint como concluída."""
    checkpoint = tmp_path / "coleta"
    _register("acordaos", total=30, pagina=1)
    _register("acordaos", "vazio", total=30, pagina=2)
    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json"]
    responses.reset()

    for pagina in (2, 3):
        _register("acordaos", total=30, pagina=pagina)
    df = falcao.listar_decisoes("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [2, 3]
    assert len(df) == 3 * TAMANHO_PADRAO


@responses.activate
def test_primeira_pagina_reprovada_nao_fica_no_checkpoint(falcao, tmp_path):
    checkpoint = tmp_path / "coleta"
    _register("acordaos", "vazio", total=30, pagina=1)

    with pytest.raises(PaginaInesperadaError, match="deveria trazer documentos"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_em_disco(checkpoint) == []


def _registrar_corpo(corpo: dict, pagina: int) -> None:
    responses.add(
        responses.GET, SEARCH_URL, json=corpo, match=[query_param_subset_matcher({"page": str(pagina - 1)})]
    )


@responses.activate
def test_primeira_pagina_sem_contagem_e_requisitada_na_retomada(falcao, tmp_path):
    """A página 1 sem ``quantidadeTotal`` levanta; gravada, não passa por página concluída do checkpoint."""
    checkpoint = tmp_path / "coleta"
    corpo = _sample("acordaos")
    del corpo["quantidadeTotal"]
    _registrar_corpo(corpo, 1)

    with pytest.raises(PaginaInesperadaError, match="não traz a contagem"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    responses.reset()

    # A resposta fica gravada para diagnóstico, mas não conta como concluída: a retomada a pede de novo.
    _register("acordaos", pagina=1)
    falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_pedidas() == [1]


@responses.activate
def test_retomada_recusa_pagina_que_repete_uma_do_checkpoint(falcao, tmp_path):
    """A página 2 que repete a 1 é recusada também na retomada, quando a 1 só está no checkpoint."""
    checkpoint = tmp_path / "coleta"
    corpo = _sample("acordaos")
    # 20 resultados em páginas de 10: duas páginas.
    documentos = _documentos_da_pagina(corpo["documentos"], 1, TAMANHO_PADRAO)
    pagina_1 = {**corpo, "quantidadeTotal": 20, "documentos": documentos}
    _registrar_corpo(pagina_1, 1)
    _registrar_corpo(pagina_1, 2)
    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)
    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json"]
    responses.reset()

    _registrar_corpo(pagina_1, 2)
    with pytest.raises(PaginaInesperadaError, match="repete os itens da página 1"):
        falcao.listar_decisoes_download("dano moral", retomada=checkpoint)

    assert _paginas_em_disco(checkpoint) == ["acordaos_0001.json"]


@responses.activate
def test_checkpoint_dir_e_resume_deprecados_seguem_como_retomada(falcao, tmp_path):
    """``checkpoint_dir`` é o nome antigo de ``retomada``; ``resume`` é ignorado, e a pasta da mesma busca retoma."""
    checkpoint = tmp_path / "coleta"
    _register("acordaos", total=10, pagina=1)
    with pytest.warns(DeprecationWarning, match="'checkpoint_dir' está deprecado. Use 'retomada'"):
        falcao.listar_decisoes_download("dano moral", checkpoint_dir=checkpoint)
    responses.reset()

    with pytest.warns(DeprecationWarning, match="'resume' está deprecado e é ignorado"):
        df = falcao.listar_decisoes("dano moral", retomada=checkpoint, resume=False)

    assert len(responses.calls) == 0
    assert len(df) == TAMANHO_PADRAO
    with pytest.raises(ValueError, match="'retomada' e 'checkpoint_dir' ao mesmo tempo"):
        falcao.listar_decisoes("dano moral", retomada=checkpoint, checkpoint_dir=checkpoint)


def test_coleta_parcial_entra_na_cadeia_da_saida_pela_pasta(tmp_path):
    """O ``ColetaParcialError`` da coleta é o ``__cause__`` do da pasta, e o dele, a falha da página.

    Antes, o de fora apontava direto para a falha, e o de dentro sumia da
    cadeia. A mensagem cita a falha, e não o de dentro.
    """
    causa = requests.ConnectionError("caiu")
    parcial = ColetaParcialError("Falcao: a coleta parou.", resultado=pd.DataFrame(), falhas=[(None, None, causa)])
    parcial.__cause__ = causa
    inp = InputListarDecisoesFalcao(pesquisa="dano", retomada=str(tmp_path / "pasta"), ordenacao="menos_recente")

    def coletar(*_args, **_kwargs):
        raise parcial

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # o aviso da ordem instável da busca
        with pytest.raises(ColetaParcialError, match=r"\(ConnectionError\('caiu'\)\)") as erro:
            coletar_na_pasta_antiga(
                inp, {"colecao": "acordaos", "q": "dano"}, dividir=False, coletar=coletar, coletar_dividindo=coletar
            )

    assert erro.value.__cause__ is parcial
    assert causa_original(erro.value) is causa


@pytest.mark.parametrize("com_falha", [True, False], ids=["causa-da-1a-falha", "sem-falhas"])
def test_coleta_parcial_sem_causa_na_pasta_nao_apaga_a_cadeia(tmp_path, com_falha):
    """O ``ColetaParcialError`` da coleta entra na cadeia da saída pela pasta, com ou sem ``__cause__``.

    O de fora aponta para o de dentro, e ``causa_original`` segue dele para
    a exceção da primeira falha; sem falhas, para nele.
    """
    causa = requests.ConnectionError("caiu")
    parcial = ColetaParcialError(
        "Falcao: a coleta parou.", resultado=pd.DataFrame(), falhas=[(None, None, causa)] if com_falha else []
    )
    inp = InputListarDecisoesFalcao(pesquisa="dano", retomada=str(tmp_path / "pasta"), ordenacao="menos_recente")

    def coletar(*_args, **_kwargs):
        raise parcial

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # o aviso da ordem instável da busca
        with pytest.raises(ColetaParcialError) as erro:
            coletar_na_pasta_antiga(
                inp, {"colecao": "acordaos", "q": "dano"}, dividir=False, coletar=coletar, coletar_dividindo=coletar
            )

    assert erro.value.__cause__ is parcial
    assert causa_original(erro.value) is (causa if com_falha else parcial)
    # A mensagem cita a falha original, e não o de dentro.
    assert ("ConnectionError('caiu')" if com_falha else "ColetaParcialError") in str(erro.value)


class _CheckpointDeUmaPagina:
    """O ``Checkpoint`` que ``BuscaNoCheckpoint`` lê: a página 1 da janela já está no disco, na pasta dela."""

    def __init__(self, pasta: Path) -> None:
        self.pasta = pasta

    def pagina_da_janela(self, _inicio: str, _fim: str, _pagina: int) -> dict:
        return {}

    def pasta_da_janela(self, _inicio: str, _fim: str) -> Path:
        return self.pasta


def _parcial_aninhado(causa: Exception) -> ColetaParcialError:
    """O parcial de uma etapa que virou o de outra: ``__cause__`` é o de dentro, e o dele, ``causa``."""
    etapa = ColetaParcialError("a etapa parou", resultado=pd.DataFrame(), falhas=[(None, None, causa)])
    erro = ColetaParcialError("a coleta parou", resultado=pd.DataFrame(), falhas=etapa.falhas)
    etapa.__cause__, erro.__cause__ = causa, etapa
    return erro


@pytest.mark.parametrize(
    "montar",
    [
        lambda causa: causa,
        _parcial_aninhado,
        lambda causa: ColetaParcialError("a coleta parou", resultado=pd.DataFrame(), falhas=[(None, None, causa)]),
    ],
    ids=["direta", "parcial-aninhado", "parcial-sem-cause"],
)
def test_janela_reprovada_e_apagada_em_qualquer_ponto_da_cadeia(tmp_path, montar):
    """A página reprovada apaga a janela também abaixo de outro parcial ou na 1ª falha do parcial sem ``__cause__``.

    Antes, ``descartar_reprovada`` lia um nível só de ``__cause__``: o parcial
    aninhado e o sem ``__cause__`` deixavam a janela, e a retomada falhava nela de novo.
    """
    janela = tmp_path / "janelas" / "a_b"
    janela.mkdir(parents=True)
    buscar = BuscaNoCheckpoint(
        lambda *_args: {}, cast(Any, None), cast(Any, _CheckpointDeUmaPagina(janela))
    )
    buscar("2024-01-01", "2024-12-31", 1)

    reprovada = PaginaInesperadaError("a página 2 deveria trazer documentos", tribunal="Falcao", etapa="busca")
    buscar.descartar_reprovada(montar(reprovada))

    assert not janela.exists()


def test_falha_que_nao_reprova_a_pagina_mantem_a_janela(tmp_path):
    janela = tmp_path / "janelas" / "a_b"
    janela.mkdir(parents=True)
    buscar = BuscaNoCheckpoint(
        lambda *_args: {}, cast(Any, None), cast(Any, _CheckpointDeUmaPagina(janela))
    )
    buscar("2024-01-01", "2024-12-31", 1)

    buscar.descartar_reprovada(_parcial_aninhado(requests.ConnectionError("caiu")))

    assert janela.exists()
