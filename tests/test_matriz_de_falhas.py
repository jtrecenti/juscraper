"""Matriz de falhas: a decisão pelo tipo da exceção sai só de ``core/failures.py``, e cada ponto a segue.

Sem a matriz, cada lote tinha a sua tupla de exceções e a mesma falha tinha destinos diferentes conforme o
método (o 401 virava linha nos TRFs e propagava no PDPJ). As guardas:

- a tabela ``TABELA_DA_MATRIZ`` é conferida contra
  :func:`~juscraper.core.failures.destino_da_falha` e
  :func:`~juscraper.core.failures.repetir_resolve`, com uma amostra de cada
  classe (``tests/_amostras_de_falha.py``);
- contrato em matriz: cada ponto que classifica roda o código real com cada
  amostra, e o esperado sai das duas funções, nunca escrito à mão por ponto
  (os harnesses ficam em ``tests/_pontos_de_falha_*.py``).

Os gates de AST (todo ``except`` que classifica está em ``PONTOS``, o ``except`` largo, a coleta parcial e os
harnesses) ficam em ``tests/test_matriz_de_falhas_gates.py``.
"""
from __future__ import annotations

import pytest

from juscraper.core import failures
from juscraper.core.failures import (
    MOTIVOS_QUE_ENCERRAM,
    Destino,
    destino_da_falha,
    motivo_falha_ou_inesperada,
    repetir_resolve,
)
from juscraper.core.pecas import PecasEncerradasError
from juscraper.courts._esaj.tentativas import falha_de_transporte_passageira, falha_passageira
from tests._amostras_de_falha import AMOSTRAS, amostra
from tests._matriz_de_falhas import PONTOS

# ---------------------------------------------------------------------------
# A tabela da matriz
# ---------------------------------------------------------------------------

TABELA_DA_MATRIZ: tuple[tuple[tuple[str, ...], Destino, bool], ...] = (
    # (classes, destino no laço de itens, repetir a mesma chamada pode resolver)
    # propaga: nenhum item seguinte passaria (o extra ausente, a credencial de quem usa, a pasta recusada)
    (("ImportError", "ExtraAusenteError"), Destino.PROPAGA, False),
    # o Chromium por instalar também para o lote, mas a mesma chamada segue depois da instalação
    (("NavegadorIndisponivelError",), Destino.PROPAGA, True),
    (("CredencialRecusadaError", "FalhaDeAutenticacaoError", "ErroSsoPdpj"), Destino.PROPAGA, False),
    # o SSO do PJe fora do ar vale para o lote inteiro, mas repetir depois resolve
    (("SsoPdpjIndisponivelError",), Destino.PROPAGA, True),
    (("PastaRecusadaError",), Destino.PROPAGA, False),
    # o laço de cima pode juntá-lo ao próprio (auto-chunk, aliases do DataJud)
    (("ColetaParcialError",), Destino.PROPAGA, False),
    # propaga como toda BaseException que não é Exception; a pasta fica, e a retomada pede a nota
    (("KeyboardInterrupt",), Destino.PROPAGA, True),
    # encerra o lote: os itens seguintes saem com o mesmo motivo, sem pedido
    (("BotChallengeBlockedError", "ErroDeGravacaoError"), Destino.ENCERRA, True),
    # encerra só as peças do processo (o motivo fica fora de MOTIVOS_QUE_ENCERRAM), e o lote segue
    (("PecasEncerradasError",), Destino.ENCERRA, True),
    # linha, com o motivo do status ou da rede
    (("HTTPError 500", "HTTPError 404", "RetryExhaustedError", "Timeout", "ConnectionError"), Destino.LINHA, True),
    # fora dos raspadores com credencial_de_quem_usa, o 401 é a sessão que o portal abre (o captcha do TJMG)
    (("HTTPError 401",), Destino.LINHA, True),
    (("PaginaInesperadaError", "JSONDecodeError"), Destino.LINHA, True),
    # a compressão que o urllib3 instalado não descomprime: repetir resolve depois de instalar o pacote
    (("CompressaoNaoSuportadaError",), Destino.LINHA, True),
    # o motivo está em MOTIVOS_DEFINITIVOS
    (("EntradaInvalidaError",), Destino.LINHA, False),
    # erro de parse, do raspador ou de leitura: resposta_inesperada
    (("KeyError", "OSError", "ValueError"), Destino.LINHA, True),
)
"""Cada classe de ``AMOSTRAS`` uma vez, com o que ``destino_da_falha`` e ``repetir_resolve`` devem dizer.

O contrato em matriz deriva o esperado das duas funções; esta tabela é a conferência independente delas.
Classe nova entra aqui e em ``AMOSTRAS``.
"""


def test_tabela_da_matriz_cobre_cada_amostra_uma_vez():
    classes = [nome for nomes, _, _ in TABELA_DA_MATRIZ for nome in nomes]
    assert sorted(classes) == sorted(AMOSTRAS)


@pytest.mark.parametrize("linha", TABELA_DA_MATRIZ, ids=lambda linha: ", ".join(linha[0]))
def test_tabela_da_matriz_e_a_do_codigo(linha):
    """Cada linha da tabela vale para a amostra de cada classe dela: o destino e se repetir resolve."""
    nomes, destino, repetir = linha
    for nome in nomes:
        exc = amostra(nome)
        assert destino_da_falha(exc) is destino, nome
        assert repetir_resolve(exc) is repetir, nome


def test_motivo_de_quem_encerra_encerra_o_lote():
    """Os motivos das classes de ``Destino.ENCERRA`` encerram o lote, menos o das peças encerradas."""
    for nome in AMOSTRAS:
        exc = amostra(nome)
        if destino_da_falha(exc) is not Destino.ENCERRA:
            continue
        encerra = motivo_falha_ou_inesperada(exc) in MOTIVOS_QUE_ENCERRAM
        assert encerra is not isinstance(exc, PecasEncerradasError), nome


@pytest.mark.parametrize("regra", [falha_passageira, falha_de_transporte_passageira])
def test_tentativa_imediata_e_subconjunto_de_repetir_resolve(regra):
    """A nova tentativa imediata (D5) só aceita o que :func:`repetir_resolve` aceita e não propaga."""
    for nome in AMOSTRAS:
        exc = amostra(nome)
        if regra(exc):
            assert repetir_resolve(exc), nome
            assert destino_da_falha(exc) is not Destino.PROPAGA, nome


# ---------------------------------------------------------------------------
# Contrato em matriz
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("nome", list(AMOSTRAS))
@pytest.mark.parametrize("ponto", sorted(PONTOS))
def test_cada_ponto_segue_a_matriz(ponto, nome, request, monkeypatch):
    """O ponto ``ponto`` com a amostra ``nome`` faz o que o destino e o "repetir resolve" dela mandam."""
    esperado = PONTOS[ponto].esperado(amostra(nome))
    observado = PONTOS[ponto].rodar(amostra(nome), request, monkeypatch)
    if isinstance(esperado, str):
        assert observado == esperado
    else:
        assert observado in esperado


def test_destino_trocado_num_ponto_reprova_a_matriz(request, monkeypatch):
    """Prova de mutação: o ``consultar_processo`` que deixa de propagar o ``ImportError`` reprova o contrato."""
    ponto = PONTOS["utils/consulta_em_lote.py:consultar_processo"]
    monkeypatch.setattr(failures, "falha_propaga", lambda _exc: False)
    exc = amostra("ImportError")
    assert ponto.rodar(exc, request, monkeypatch) != ponto.esperado(amostra("ImportError"))
