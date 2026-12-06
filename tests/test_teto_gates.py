"""Gate do teto de resultados: o que diz que a contagem parou sai da ``BuscaComTeto``.

Regra (CONTRIBUTING > **Seleção de páginas** > **Definição de pronto da
paginação**, item 8, **Teto e divisão por data**): onde a contagem do portal
para é o campo ``BuscaComTeto.teto_da_contagem``, e dele saem o texto "pelo
menos N" (``BuscaComTeto.descrever``, ou ``descrever_contagem`` no laço próprio
que avisa sem montar a busca) e o aviso da contagem parada no teto
(``BuscaComTeto.avisar_contagem_no_teto``), com ou sem divisão por data.

O gate reprova, nos raspadores (``courts/`` e ``aggregators/``):

- um tipo à parte com o tribunal, o teto e o rótulo da busca (``ContagemComTeto``,
  apagado no fechamento da área), definido ou chamado;
- o "pelo menos" montado à mão: o trecho literal que termina em "pelo menos"
  antes de um valor formatado (``f"pelo menos {total}"``) ou a constante
  ``"pelo menos "`` solta, que vai concatenada ao número.

As exceções ficam em ``EXCECOES_PELO_MENOS``, com o número de ocorrências e o motivo.

Fragilidade: o gate vê só o texto escrito no módulo. "pelo menos" montado por
``%``, ``format`` ou concatenação de outra constante (``"pelo" + " menos "``)
passa; a revisão confere esses casos. O "pelo menos" antes de um número que
não é contagem de resultados (``f"Aguarde pelo menos {minutos} minutos"``)
também reprova: vai para ``EXCECOES_PELO_MENOS``, com o motivo. O gate do tipo
apagado vê só o nome ``ContagemComTeto``: um tipo com os mesmos campos sob
outro nome passa, e a revisão o recusa pelo item "Um tipo só descreve o teto"
do CONTRIBUTING.
"""
from __future__ import annotations

import ast
import itertools
from typing import TypeGuard

from tests._ast_do_pacote import arvores_do_pacote, nome_de, nos_da_arvore

PASTAS = ("courts/", "aggregators/")
TIPO_APAGADO = "ContagemComTeto"

# caminho -> (ocorrências, motivo)
EXCECOES_PELO_MENOS: dict[str, tuple[int, str]] = {
    "aggregators/datajud/paginacao.py": (
        1,
        "a contagem do Elasticsearch diz que parou pela relation 'gte' do hits.total, e não por um teto do "
        "raspador; o DataJud não usa BuscaComTeto (cursor que só avança)",
    ),
}


def _dos_raspadores() -> dict[str, ast.Module]:
    return {rel: arvore for rel, arvore in arvores_do_pacote().items() if rel.startswith(PASTAS)}


def _linhas_com_pelo_menos(arvore: ast.AST) -> list[int]:
    """As linhas em que ``arvore`` monta "pelo menos"; o trecho de um f-string conta só pelo f-string."""
    dentro_de_fstring = {
        id(parte) for no in nos_da_arvore(arvore) if isinstance(no, ast.JoinedStr) for parte in no.values
    }
    return [no.lineno for no in nos_da_arvore(arvore) if id(no) not in dentro_de_fstring and _pelo_menos_a_mao(no)]


def _pelo_menos_a_mao(no: ast.AST) -> TypeGuard[ast.expr]:
    """Se ``no`` monta "pelo menos" antes de um número: ``f"pelo menos {n}"`` ou a constante ``"pelo menos "``."""
    if isinstance(no, ast.JoinedStr):
        return any(
            isinstance(parte, ast.Constant)
            and isinstance(parte.value, str)
            and parte.value.rstrip().endswith("pelo menos")
            and isinstance(seguinte, ast.FormattedValue)
            for parte, seguinte in itertools.pairwise(no.values)
        )
    return isinstance(no, ast.Constant) and isinstance(no.value, str) and no.value.strip() == "pelo menos"


def _usa_o_tipo_apagado(no: ast.AST) -> TypeGuard[ast.stmt | ast.expr]:
    return (isinstance(no, ast.ClassDef) and no.name == TIPO_APAGADO) or (
        isinstance(no, ast.Call) and nome_de(no.func) == TIPO_APAGADO
    )


def test_sem_tipo_a_parte_para_a_contagem_no_teto():
    """O tribunal, o teto e o rótulo da contagem parada vêm da ``BuscaComTeto``, não de um tipo repetido."""
    achados = [
        f"{rel}:{no.lineno}"
        for rel, arvore in _dos_raspadores().items()
        for no in nos_da_arvore(arvore)
        if _usa_o_tipo_apagado(no)
    ]
    assert not achados, (
        f"{TIPO_APAGADO} num raspador: {achados}. Declare o teto na BuscaComTeto (teto_da_contagem) e avise "
        "por busca.avisar_contagem_no_teto, também no laço sem divisão."
    )


def test_pelo_menos_sai_da_busca_com_teto():
    """O "pelo menos" dos avisos sai de ``BuscaComTeto.descrever`` (ou ``descrever_contagem``)."""
    contagem: dict[str, list[int]] = {}
    for rel, arvore in _dos_raspadores().items():
        if linhas := _linhas_com_pelo_menos(arvore):
            contagem[rel] = linhas
    reprovados = {
        rel: linhas for rel, linhas in contagem.items()
        if len(linhas) != EXCECOES_PELO_MENOS.get(rel, (0, ""))[0]
    }
    assert not reprovados, (
        f'"pelo menos" montado à mão: {reprovados}. Use busca.descrever(total) ou, no laço próprio que não monta '
        "a busca, descrever_contagem(total, teto_da_contagem) (utils/busca_com_teto.py). Exceção deliberada vai "
        "em EXCECOES_PELO_MENOS, com o número de ocorrências e o motivo."
    )


def test_excecoes_ainda_existem():
    """Cada exceção aponta para um arquivo que ainda monta o texto: a que sobra sai da lista."""
    sobrando = [rel for rel in EXCECOES_PELO_MENOS if rel not in _dos_raspadores()]
    assert not sobrando, f"Exceções de arquivos que não existem mais: {sobrando}"


def test_o_gate_reconhece_o_pelo_menos_a_mao():
    """Metateste: as formas reprovadas e as que passam."""
    reprovadas = ['f"pelo menos {total}"', 'f"tem pelo menos {n} resultados"', '"pelo menos "']
    aceitas = ['f"{busca.descrever(total)} resultados"', '"Aguarde pelo menos 10 minutos."', 'f"ao menos {n}"']
    assert all(_pelo_menos_a_mao(ast.parse(codigo, mode="eval").body) for codigo in reprovadas)
    assert not any(_pelo_menos_a_mao(ast.parse(codigo, mode="eval").body) for codigo in aceitas)
    tipo = ast.parse('_TETO = pagination.ContagemComTeto("TJXX", 30, "data_julgamento")\nclass ContagemComTeto: ...')
    assert sum(map(_usa_o_tipo_apagado, ast.walk(tipo))) == 2
    assert _linhas_com_pelo_menos(ast.parse('x = f"pelo menos {n}"\ny = "pelo menos " if parou else ""')) == [1, 2]
