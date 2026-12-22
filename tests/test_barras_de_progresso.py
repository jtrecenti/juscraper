"""Gate: toda barra do tqdm em ``src/juscraper`` se fecha na saída do bloco, mesmo quando uma exceção sobe.

A barra aberta que sobe presa ao traceback de uma falha (o local de um frame, o parâmetro do laço de itens) só sai
pelo coletor de lixo, num ciclo de referências. O coletor a retira de ``tqdm._instances`` sem o lock do tqdm, e o
monitor dele (a thread ``tqdm_monitor``) quebra com "Set changed size during iteration" se estiver percorrendo as
barras naquele instante. Na suíte, com ``filterwarnings = error``, o pytest reprova o teste que estiver rodando
(``PytestUnhandledThreadExceptionWarning``), e a falha aparece intermitente, num teste que não tem relação com ela.

A barra é segura em três formas: no ``with`` (``with tqdm(...) as barra:``), no ``for`` (``for x in tqdm(...)``,
que solta o iterador ao desempilhar a exceção e a fecha) ou atribuída a um nome fechado num ``finally`` da mesma
função. ``consultar_em_lote(tqdm(...), ...)`` e ``yield from tqdm(...)`` não são.
"""
import ast

from tests._ast_do_pacote import Funcao, achados_no_pacote, fora_das_excecoes, nome_chamado, nome_de, nos_com_escopo

#: ``caminho -> (ocorrências, motivo)`` da barra aceita fora das três formas. Vazio: o pacote não tem nenhuma.
EXCECOES: dict[str, tuple[int, str]] = {}


def _fechadas_no_finally(funcao: Funcao | None) -> set[str]:
    """Os nomes com ``<nome>.close()`` num ``finally`` de ``funcao``."""
    if funcao is None:
        return set()
    return {
        nome
        for no in ast.walk(funcao)
        if isinstance(no, ast.Try)
        for chamada in (filho for bloco in no.finalbody for filho in ast.walk(bloco))
        if isinstance(chamada, ast.Call)
        and isinstance(chamada.func, ast.Attribute)
        and chamada.func.attr == "close"
        and (nome := nome_de(chamada.func.value))
    }


def barras_sem_fechamento(arvore: ast.AST) -> list[int]:
    """As linhas de ``tqdm(...)`` fora do ``with``, do ``for`` e da atribuição fechada num ``finally``."""
    seguras: set[int] = set()
    barras: list[ast.Call] = []
    for _escopo, no, funcao in nos_com_escopo(arvore):
        if isinstance(no, ast.With | ast.AsyncWith):
            seguras.update(id(item.context_expr) for item in no.items)
        elif isinstance(no, ast.For | ast.AsyncFor):
            seguras.add(id(no.iter))
        elif (
            isinstance(no, ast.Assign)
            and len(no.targets) == 1
            and nome_chamado(no.value) == "tqdm"
            and nome_de(no.targets[0]) in _fechadas_no_finally(funcao)
        ):
            seguras.add(id(no.value))
        if isinstance(no, ast.Call) and nome_chamado(no) == "tqdm":
            barras.append(no)
    return sorted(barra.lineno for barra in barras if id(barra) not in seguras)


def test_toda_barra_de_progresso_se_fecha_na_saida():
    divergencias = fora_das_excecoes(achados_no_pacote(barras_sem_fechamento), EXCECOES)
    assert not divergencias, (
        "Barra do tqdm que não se fecha quando uma exceção sobe: abra-a num `with tqdm(...) as barra:` em volta "
        "do uso (ou itere direto num `for`), ou registre a exceção em EXCECOES com o motivo; o porquê está na "
        f"docstring de tests/test_barras_de_progresso.py. Achados: {divergencias}"
    )


def test_o_gate_ve_a_barra_sem_fechamento():
    soltas = """
def lote(ids):
    return consultar_em_lote(tqdm(ids), laco)
def gerador(ids):
    yield from tqdm(ids)
def solta(ids):
    barra = tqdm(ids)
    for x in barra:
        pass
"""
    assert barras_sem_fechamento(ast.parse(soltas)) == [3, 5, 7]
    seguras = """
def com_with(ids):
    with tqdm(ids) as barra:
        return consultar_em_lote(barra, laco)
def com_for(ids):
    for x in tqdm(ids):
        pass
def com_finally(ids):
    barra = tqdm.tqdm(total=len(ids))
    try:
        pass
    finally:
        barra.close()
"""
    assert barras_sem_fechamento(ast.parse(seguras)) == []
