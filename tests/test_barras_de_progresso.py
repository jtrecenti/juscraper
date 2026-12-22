"""Gate: toda barra do tqdm em ``src/juscraper`` se fecha na saída do bloco, mesmo quando uma exceção sobe.

A barra aberta que sobe presa ao traceback de uma falha (o local de um frame, o argumento de uma função) só sai
pelo coletor de lixo, num ciclo de referências. O coletor a retira de ``tqdm._instances`` sem o lock do tqdm, e o
monitor dele (a thread ``tqdm_monitor``) quebra com "Set changed size during iteration" se estiver percorrendo as
barras naquele instante. Na suíte, com ``filterwarnings = error``, o pytest reprova o teste que estiver rodando
(``PytestUnhandledThreadExceptionWarning``): uma falha intermitente, num teste sem relação com ela.

A barra é segura no ``with`` (``with tqdm(...) as barra:``) ou iterada direto num ``for`` (``for x in tqdm(...)``,
que solta o iterador ao desempilhar a exceção). O laço de itens comum abre a própria barra:
``consultar_em_lote(..., descricao=...)``. O gate só vê onde a barra nasce: o gerador que a segura precisa, ele
também, se fechar na saída (``closing``, como as tarefas de ``utils/pagination/laco.py``).
"""
import ast

from tests._ast_do_pacote import achados_no_pacote, fora_das_excecoes, nome_chamado, nos_da_arvore

#: ``caminho -> (ocorrências, motivo)`` da barra aceita fora do ``with`` e do ``for``. Vazio: não há nenhuma.
EXCECOES: dict[str, tuple[int, str]] = {}


def barras_sem_fechamento(arvore: ast.AST) -> list[int]:
    """As linhas de ``tqdm(...)`` fora do ``with`` e do ``for``."""
    nos = nos_da_arvore(arvore)
    seguras = {id(item.context_expr) for no in nos if isinstance(no, ast.With | ast.AsyncWith) for item in no.items}
    seguras |= {id(no.iter) for no in nos if isinstance(no, ast.For | ast.AsyncFor)}
    return sorted(
        no.lineno for no in nos if isinstance(no, ast.Call) and nome_chamado(no) == "tqdm" and id(no) not in seguras
    )


def test_toda_barra_de_progresso_se_fecha_na_saida():
    divergencias = fora_das_excecoes(achados_no_pacote(barras_sem_fechamento), EXCECOES)
    assert not divergencias, (
        "Barra do tqdm que não se fecha quando uma exceção sobe: abra-a num `with tqdm(...) as barra:` em volta "
        "do uso (ou itere direto num `for`; no laço de itens, passe `descricao=` a `consultar_em_lote`), ou "
        "registre a exceção em EXCECOES com o motivo. O porquê está na docstring de "
        f"tests/test_barras_de_progresso.py. Achados: {divergencias}"
    )


def test_o_gate_ve_a_barra_sem_fechamento():
    soltas = """
def lote(ids):
    return consultar_em_lote(tqdm(ids), laco)
def gerador(ids):
    yield from tqdm(ids)
def solta(ids):
    barra = tqdm.tqdm(ids)
    for x in barra:
        pass
"""
    assert barras_sem_fechamento(ast.parse(soltas)) == [3, 5, 7]
    seguras = """
def com_with(ids):
    with tqdm(ids) as barra:
        return f(barra)
def com_for(ids):
    for x in tqdm(ids):
        pass
"""
    assert barras_sem_fechamento(ast.parse(seguras)) == []
