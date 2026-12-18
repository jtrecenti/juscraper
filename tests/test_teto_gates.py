"""Gate do teto de resultados: o que diz que a contagem parou sai da ``BuscaComTeto``.

Regra (docs/_dev/paginacao.md > **Definição de pronto da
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

- o raspador que usa ``baixar_dividindo_por_data`` direto, e não por
  ``baixar_com_teto``: é ali que a página 1 decide entre a divisão e o laço
  comum, e a busca que cabe no teto não vai à divisão (item 8).

Em todo o pacote, o gate reprova também o valor formatado antes de
"primeiras" (``f"as {teto} primeiras páginas"``): com teto 1 (o eproc do
TJSP), o texto sairia "as 1 primeiras páginas". As páginas do teto saem de
``_as_primeiras_paginas`` (``utils/pagination/teto.py``). Ficam fora a
constante em maiúsculas (``{RESULTADOS_POR_PAGINA} primeiras``), que não muda,
e "primeiros" (``os {busca.alcance} primeiros``), que conta resultados: o
alcance de um portal nunca é um resultado só.

As exceções ficam em ``EXCECOES_PELO_MENOS``, com o número de ocorrências e o
motivo, e em ``EXCECOES_DIVISAO_DIRETA``, com o motivo.

Fragilidade: o gate vê só o texto escrito no módulo. "pelo menos" montado por
``%``, ``format`` ou concatenação de outra constante (``"pelo" + " menos "``)
passa; a revisão confere esses casos. O "pelo menos" antes de um número que
não é contagem de resultados (``f"Aguarde pelo menos {minutos} minutos"``)
também reprova: vai para ``EXCECOES_PELO_MENOS``, com o motivo. O gate do tipo
apagado vê só o nome ``ContagemComTeto``: um tipo com os mesmos campos sob
outro nome passa, e a revisão o recusa pelo item "Um tipo só descreve o teto"
de docs/_dev/paginacao.md. O gate da divisão direta vê o nome ``baixar_dividindo_por_data``
importado ou usado no módulo: a divisão chamada por outro nome (um
``getattr``, um alias de outro módulo) passa, e a revisão a recusa pelo item 8.
"""
from __future__ import annotations

import ast
import itertools
from typing import TypeGuard

from tests._ast_do_pacote import achados_nos_raspadores, arvores_do_pacote, nome_de, nos_da_arvore

TIPO_APAGADO = "ContagemComTeto"

# caminho -> (ocorrências, motivo)
EXCECOES_PELO_MENOS: dict[str, tuple[int, str]] = {
    "aggregators/datajud/paginacao.py": (
        1,
        "a contagem do Elasticsearch diz que parou pela relation 'gte' do hits.total, e não por um teto do "
        "raspador; o DataJud não usa BuscaComTeto (cursor que só avança)",
    ),
}

# caminho -> (ocorrências, motivo)
EXCECOES_PRIMEIRAS: dict[str, tuple[int, str]] = {
    "utils/pagination/teto.py": (1, "o próprio _as_primeiras_paginas, que põe o teto 1 no singular"),
}

DIVISAO = "baixar_dividindo_por_data"

# caminho -> motivo
EXCECOES_DIVISAO_DIRETA: dict[str, str] = {}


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
    achados = achados_nos_raspadores(
        lambda arvore: [no.lineno for no in nos_da_arvore(arvore) if _usa_o_tipo_apagado(no)]
    )
    assert not achados, (
        f"{TIPO_APAGADO} num raspador: {achados}. Declare o teto na BuscaComTeto (teto_da_contagem) e avise "
        "por busca.avisar_contagem_no_teto, também no laço sem divisão."
    )


def test_pelo_menos_sai_da_busca_com_teto():
    """O "pelo menos" dos avisos sai de ``BuscaComTeto.descrever`` (ou ``descrever_contagem``)."""
    contagem = achados_nos_raspadores(_linhas_com_pelo_menos)
    # Também as exceções sem ocorrência: a que sobra sai da lista.
    reprovados = {
        rel: contagem.get(rel, [])
        for rel in contagem.keys() | EXCECOES_PELO_MENOS.keys()
        if len(contagem.get(rel, [])) != EXCECOES_PELO_MENOS.get(rel, (0, ""))[0]
    }
    assert not reprovados, (
        f'"pelo menos" montado à mão, ou exceção que não vale mais: {reprovados}. Use busca.descrever(total) ou, no '
        "laço próprio que não monta a busca, descrever_contagem(total, teto_da_contagem) (utils/busca_com_teto.py). "
        "Exceção deliberada vai em EXCECOES_PELO_MENOS, com o número de ocorrências e o motivo."
    )


def test_o_gate_reconhece_o_pelo_menos_a_mao():
    """Metateste: as formas reprovadas e as que passam."""
    reprovadas = ['f"pelo menos {total}"', 'f"tem pelo menos {n} resultados"', '"pelo menos "']
    aceitas = ['f"{busca.descrever(total)} resultados"', '"Aguarde pelo menos 10 minutos."', 'f"ao menos {n}"']
    assert all(_pelo_menos_a_mao(ast.parse(codigo, mode="eval").body) for codigo in reprovadas)
    assert not any(_pelo_menos_a_mao(ast.parse(codigo, mode="eval").body) for codigo in aceitas)
    tipo = ast.parse('_TETO = pagination.ContagemComTeto("TJXX", 30, "data_julgamento")\nclass ContagemComTeto: ...')
    assert sum(map(_usa_o_tipo_apagado, ast.walk(tipo))) == 2
    assert _linhas_com_pelo_menos(ast.parse('x = f"pelo menos {n}"\ny = "pelo menos " if parou else ""')) == [1, 2]


def _numero_antes_de_primeiras(no: ast.AST) -> TypeGuard[ast.JoinedStr]:
    """Se ``no`` é f-string com um valor que varia logo antes de " primeiras" (não a constante em maiúsculas)."""
    return isinstance(no, ast.JoinedStr) and any(
        isinstance(valor, ast.FormattedValue)
        and not (isinstance(valor.value, ast.Name) and valor.value.id.isupper())
        and isinstance(seguinte, ast.Constant)
        and isinstance(seguinte.value, str)
        and seguinte.value.startswith(" primeiras")
        for valor, seguinte in itertools.pairwise(no.values)
    )


def test_primeiras_paginas_do_teto_no_singular():
    """O "as N primeiras páginas" do teto sai de ``_as_primeiras_paginas``, que diz "a primeira página" com teto 1."""
    contagem = {
        rel: linhas
        for rel, arvore in arvores_do_pacote().items()
        if (linhas := [no.lineno for no in nos_da_arvore(arvore) if _numero_antes_de_primeiras(no)])
    }
    reprovados = {
        rel: contagem.get(rel, [])
        for rel in contagem.keys() | EXCECOES_PRIMEIRAS.keys()
        if len(contagem.get(rel, [])) != EXCECOES_PRIMEIRAS.get(rel, (0, ""))[0]
    }
    assert not reprovados, (
        f'"{{n}} primeiras" montado à mão, ou exceção que não vale mais: {reprovados}. Com n = 1, o texto sai '
        '"as 1 primeiras"; use _as_primeiras_paginas (utils/pagination/teto.py). Exceção deliberada vai em '
        "EXCECOES_PRIMEIRAS, com o número de ocorrências e o motivo."
    )


def test_o_gate_reconhece_o_numero_antes_de_primeiras():
    """Metateste: o valor que varia antes de "primeiras" reprova; a constante, "primeiros" e o singular passam."""
    reprovadas = ['f"as {teto} primeiras páginas"', 'f"só as {busca.ultima_pagina} primeiras"']
    aceitas = ['"a primeira página"', 'f"as {MAX} primeiras"', 'f"os {alcance} primeiros"', 'f"as primeiras {n}"']
    assert all(_numero_antes_de_primeiras(ast.parse(codigo, mode="eval").body) for codigo in reprovadas)
    assert not any(_numero_antes_de_primeiras(ast.parse(codigo, mode="eval").body) for codigo in aceitas)


def _linhas_com_a_divisao(arvore: ast.AST) -> list[int]:
    """As linhas em que ``arvore`` importa ou usa ``baixar_dividindo_por_data``."""
    return sorted({
        no.lineno
        for no in nos_da_arvore(arvore)
        if (isinstance(no, ast.ImportFrom) and any(alias.name == DIVISAO for alias in no.names))
        or (isinstance(no, ast.Name | ast.Attribute) and nome_de(no) == DIVISAO)
    })


def test_busca_abaixo_do_teto_nao_vai_a_divisao():
    """O raspador baixa a busca com teto por ``baixar_com_teto``, em que a página 1 decide entre a divisão e o laço.

    Só a busca que passa do alcance vai à divisão. Antes, TJBA, TJMT, TJPA, TJPB e TJRO (por
    ``baixar_com_teto``) e o ComunicaCNJ e o Falcão (direto) mandavam à divisão também a busca que cabia no
    teto, com outra pasta de retomada e outro laço de páginas.
    """
    usos = achados_nos_raspadores(_linhas_com_a_divisao)
    reprovados = {rel: linhas for rel, linhas in usos.items() if rel not in EXCECOES_DIVISAO_DIRETA}
    sobrando = sorted(EXCECOES_DIVISAO_DIRETA.keys() - usos.keys())
    assert not reprovados, (
        f"{DIVISAO} direto num raspador: {reprovados}. Declare a BuscaComTeto e chame baixar_com_teto, que divide "
        "só a busca que passa do alcance. Exceção deliberada vai em EXCECOES_DIVISAO_DIRETA, com o motivo."
    )
    assert not sobrando, f"Exceção que não vale mais em EXCECOES_DIVISAO_DIRETA: {sobrando}; retire-a."


def test_o_gate_reconhece_a_divisao_direta():
    """Metateste: o import e a chamada, solta ou pelo módulo, reprovam; ``baixar_com_teto`` passa."""
    codigo = (
        "from juscraper.utils.divisao_por_data import baixar_com_teto, baixar_dividindo_por_data\n"
        "baixar_com_teto(busca, None, None, None, auto_chunk=True)\n"
        "baixar_dividindo_por_data(busca, None, None)\n"
        "divisao_por_data.baixar_dividindo_por_data(busca, None, None)\n"
    )
    assert _linhas_com_a_divisao(ast.parse(codigo)) == [1, 3, 4]
