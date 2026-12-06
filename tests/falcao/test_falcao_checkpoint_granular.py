"""Unidade da pasta antiga de retomada do Falcao (``_checkpoint``, lida até a 0.8.0): manifesto, divisão e mensagens.

Os contratos de ``test_falcao_checkpoint_contract`` passam pelo raspador; aqui
ficam os casos que o teste de mutação mostrou sem conferência: manifesto fora
do formato em um campo só, a mensagem que lista os parâmetros diferentes e a
divisão retomada com a pasta da janela já criada.
"""
import json
import re
from pathlib import Path

import pytest

from juscraper.aggregators.falcao import _checkpoint
from juscraper.aggregators.falcao.download import build_pesquisa_params, gravar_json, identidade_da_busca
from juscraper.aggregators.falcao.schemas import InputListarDecisoesFalcao
from tests.falcao.test_falcao_contract import _sample

_IDENTIDADE = identidade_da_busca(
    build_pesquisa_params(
        InputListarDecisoesFalcao(pesquisa="dano moral", colecao="acordaos"), session_id="_abc1234", pagina=1
    )
)


def _manifesto(pasta: Path, **campos) -> None:
    manifesto = {"version": 1, "identity": _IDENTIDADE, "total": 20, **campos}
    (pasta / _checkpoint.MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")


def _pagina(pasta: Path, nome: str) -> None:
    gravar_json(pasta / nome, _sample("acordaos"))


@pytest.fixture
def abrir():
    """Abre o checkpoint da pasta e, no fim do teste, o fecha, liberando a trava."""
    abertos: list[_checkpoint.Checkpoint] = []

    def abrir_checkpoint(pasta: Path) -> _checkpoint.Checkpoint:
        abertos.append(_checkpoint.Checkpoint(pasta, _IDENTIDADE))
        return abertos[-1]

    yield abrir_checkpoint
    for checkpoint in abertos:
        checkpoint.fechar()


@pytest.mark.parametrize(
    "campos",
    [
        # Cada campo sozinho fora do formato já recusa o manifesto.
        {"total": "20"},
        {"version": 2},
        {"identity": ["colecao"]},
        {"divisao": {"fim": "2024-01-04"}},
    ],
    ids=["total-texto", "versao", "identidade-lista", "divisao-sem-concluida"],
)
def test_manifesto_fora_do_formato_levanta(tmp_path, campos):
    _manifesto(tmp_path, **campos)

    with pytest.raises(ValueError, match="manifesto fora do formato esperado"):
        _checkpoint.Checkpoint(tmp_path, _IDENTIDADE)


def test_busca_diferente_lista_so_os_parametros_que_mudaram(tmp_path):
    """Um parâmetro mudado e um acrescentado aparecem; os iguais, não."""
    _manifesto(tmp_path)
    nova = {**_IDENTIDADE, "texto": "horas extras", "tribunais": "TST"}
    mensagem = (
        f"A pasta de retomada {tmp_path} guarda outra busca "
        "(parâmetros do backend que diferem: texto, tribunais). Repita os mesmos filtros ou use outra pasta."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        _checkpoint.Checkpoint(tmp_path, nova)


def test_pasta_com_outros_arquivos_orienta(tmp_path):
    (tmp_path / "outro.txt").write_text("x", encoding="utf-8")
    mensagem = (
        f"A pasta de retomada {tmp_path} tem arquivos que não são de uma coleta do Falcao; "
        "use uma pasta vazia ou nova."
    )

    with pytest.raises(ValueError, match=f"^{re.escape(mensagem)}$"):
        _checkpoint.Checkpoint(tmp_path, _IDENTIDADE)


def test_busca_dividida_nao_conta_as_paginas_da_raiz_como_gravadas(tmp_path, abrir):
    """As páginas da raiz de uma busca dividida não seguem a numeração dela: a retomada não pula nenhuma."""
    _manifesto(tmp_path, divisao={"fim": "2024-01-04", "concluida": True})
    _pagina(tmp_path, "acordaos_0001.json")

    assert abrir(tmp_path).gravadas == set()


def test_dividir_move_a_pagina_1_para_a_janela_ja_criada_e_limpa_a_raiz(tmp_path, abrir):
    """Retomada depois de uma queda: a pasta da primeira janela já existe."""
    checkpoint = abrir(tmp_path)
    _pagina(tmp_path, "acordaos_0001.json")
    _pagina(tmp_path, "acordaos_0002.json")
    checkpoint.gravadas = {1, 2}
    checkpoint.pasta_da_janela("1900-01-01", "2024-01-04").mkdir(parents=True)

    checkpoint.dividir("2024-01-04", inicio_da_busca="1900-01-01")

    assert not list(tmp_path.glob("acordaos_*.json"))
    assert checkpoint.gravadas == set()
    assert checkpoint.pagina_da_janela("1900-01-01", "2024-01-04", 1) == _sample("acordaos")


@pytest.mark.parametrize("com_pagina_1", [True, False])
def test_dividir_sem_inicio_nao_reaproveita_a_pagina_1(tmp_path, abrir, com_pagina_1):
    """Sem ``inicio_da_busca`` (janela de um dia), a página 1 é pedida de novo: nada vai para ``janelas/``."""
    checkpoint = abrir(tmp_path)
    if com_pagina_1:
        _pagina(tmp_path, "acordaos_0001.json")

    checkpoint.dividir("2024-01-04", inicio_da_busca=None)

    assert not (tmp_path / _checkpoint.JANELAS).exists()
    assert not list(tmp_path.glob("acordaos_*.json"))
