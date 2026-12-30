"""Gate da pasta completa: todo método público com ``retomada`` tem cenário, teste que o cobre ou motivo.

O método está em uma de três listas: ``CENARIOS`` (``tests/_retomada_pasta_completa.py``; um portal simulado grava a
pasta, a chamada se repete e ``responses.calls`` tem de ficar vazio, em ``tests/test_retomada_pasta_completa.py``),
``COBERTOS`` (outro teste já confere a repetição sem requisição, com o nome dele) ou ``SEM_CENARIO`` (o motivo de não
haver portal simulado: dívida declarada, e não isenção). O download que só entrega a entrada ao lote comum
(``so_entrega_ao_lote``, pelo fonte) dispensa as três: quem lê a pasta é o lote, com cenário.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from tests._retomada_pasta_completa import CENARIOS, entregues_ao_lote, so_entrega_ao_lote
from tests.schemas._registro import INPUT_SCHEMAS, resolve

_LOTE = "test_retomada_contract.py::test_lote_interrompido_retoma_so_o_que_falta_e_da_o_mesmo_resultado"
_CJSG_DE_PASTA = "test_retomada_contract.py::test_cjsg_retoma_da_ultima_pagina_e_reabre_sem_rede"

COBERTOS: dict[tuple[str, str], str] = {
    ("tjsp", "cpopg"): _LOTE,
    ("tjsp", "cposg"): _LOTE,
    ("tjmg", "cposg"): _LOTE,
    ("trf1", "cpopg"): _LOTE,
    ("trf6", "cpopg"): _LOTE,
    ("trf6", "vinculos"): "trf6/test_vinculos_contract.py::test_retomada_da_a_mesma_tabela_e_completa_nao_pede_nada",
    ("jusbr", "cpopg"): _LOTE,
    ("tjms", "baixar_acordaos"): _LOTE,
    ("pdpj", "documentos"): _LOTE,
    ("stm", "cjsg"): _CJSG_DE_PASTA,
    ("tjdft", "cjsg"): _CJSG_DE_PASTA,
    ("tse", "cjsg"): "tse/test_hcaptcha.py::test_retomada_grava_a_pasta_na_thread_de_quem_chama",
    ("tjsp", "cjsg"): "tjsp/test_cjsg_retomada_contract.py::test_cjsg_completo_nao_abre_a_busca_de_novo",
    ("stf", "listar_decisoes"): (
        "stf/test_listar_decisoes_retomada_contract.py::test_interrupcao_e_retomada_sem_repetir_paginas"
    ),
    ("stf", "listar_noticias"): "stf/test_noticias_contract.py::test_retomada_da_a_mesma_tabela_sem_pedido_novo",
    ("tjsc", "listar_diario"): (
        "tjsc/test_listar_diario_contract.py::test_retomada_da_a_mesma_tabela_sem_pedido_novo"
    ),
    ("falcao", "listar_decisoes"): (
        "falcao/test_listar_decisoes_retomada_contract.py::"
        "test_interrupcao_e_retomada_sem_repetir_dao_a_coleta_sem_retomada"
    ),
    ("cnj", "listar_atos"): "cnj/test_atos_contract.py::test_pagina_ate_a_ultima_e_retoma",
    ("cnj", "detalhar_atos"): "cnj/test_atos_contract.py::test_falhas_viram_linha_e_a_pasta_nao_repete_pedido",
    ("comunica_cnj", "listar_comunicacoes"): (
        "comunica_cnj/test_listar_comunicacoes_retomada_contract.py::test_paginas_pedidas_com_retomada_dao_a_mesma_tabela"
    ),
    ("pdpj", "pesquisa"): "pdpj/test_pesquisa_retomada_contract.py::test_busca_concluida_nao_e_pedida_de_novo",
}

# Dívida de cenário: método com `retomada` ainda sem portal simulado de pasta completa, com o motivo. Está vazia de
# propósito (todo método tem cenário ou teste em COBERTOS); dívida nova entra aqui, com o motivo real.
SEM_CENARIO: dict[tuple[str, str], str] = {}


METODOS = sorted(
    chave for chave, (modulo, classe) in INPUT_SCHEMAS.items() if "retomada" in resolve(modulo, classe).model_fields
)


def test_todo_metodo_com_retomada_tem_cenario_cobertura_ou_motivo():
    listados = [*CENARIOS, *COBERTOS, *SEM_CENARIO]
    repetidos = sorted({chave for chave in listados if listados.count(chave) > 1})
    assert not repetidos, f"Método em mais de uma lista (CENARIOS, COBERTOS, SEM_CENARIO): {repetidos}"
    sem_lista = set(METODOS) - set(listados)
    faltam = sorted(sem_lista - entregues_ao_lote(sem_lista))
    assert not faltam, (
        "Método com retomada= sem a trava de pasta completa (a coleta completa volta da pasta sem requisição): "
        "monte o cenário em CENARIOS, "
        f"aponte o teste que a confere em COBERTOS ou registre o motivo em SEM_CENARIO. {faltam}"
    )
    fora = sorted(set(listados) - set(METODOS))
    assert not fora, f"Método sem retomada= em alguma lista (CENARIOS, COBERTOS, SEM_CENARIO): {fora}"
    sumidos = sorted(
        teste for teste in set(COBERTOS.values())
        if f"def {teste.split('::')[1]}(" not in (Path(__file__).parent / teste.split("::")[0]).read_text("utf-8")
    )
    assert not sumidos, f"Teste de COBERTOS que não existe mais (renomeado ou apagado): {sumidos}"


_ENTRADA = "inp = InputX(cjsg=cjsg, diretorio=diretorio, retomada=retomada)"


@pytest.mark.parametrize(
    ("corpo", "aceito"),
    [
        ((_ENTRADA, "return baixar_do_cjsg(self.baixar, inp, LOTE, Chamada('X', 'm'))"), True),
        ((_ENTRADA, "chamada = Chamada('X', 'm')", "return baixar_em_lote(t, b, LOTE, chamada, inp=inp)"), True),
        ((_ENTRADA, "return baixar_em_lote(t, b, LOTE, chamada)"), False),
        ((_ENTRADA, "return baixar_em_lote(t, b, LOTE, chamada, inp=None)"), False),
        ((_ENTRADA, "self._abrir_sessao()", "return baixar_do_cjsg(self.baixar, inp, LOTE, chamada)"), False),
        ((_ENTRADA, "chamada = self._abrir_sessao()", "return baixar_do_cjsg(self.baixar, inp, LOTE, chamada)"), False),
        (("inp = InputX(cjsg=cjsg, diretorio=diretorio)", "return baixar_do_cjsg(b, inp, LOTE, chamada)"), False),
        ((_ENTRADA, "return [self.baixar(linha) for linha in inp.cjsg]"), False),
    ],
    ids=[
        "do_cjsg", "em_lote", "sem_inp", "inp_none", "pedido_antes", "pedido_na_atribuicao", "sem_retomada", "sem_lote",
    ],
)
def test_o_gate_so_aceita_quem_entrega_a_pasta_ao_lote(corpo, aceito):
    codigo = "\n    ".join(["def baixar_acordaos(self, cjsg, diretorio=None, *, retomada=None):", *corpo])
    assert so_entrega_ao_lote(codigo) is aceito
