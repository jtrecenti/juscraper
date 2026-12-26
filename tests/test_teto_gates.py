"""Gate do teto de resultados: o que diz que a contagem parou sai da ``BuscaComTeto``.

Regra: onde a contagem do portal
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
  comum, e a busca que cabe no teto não vai à divisão.

- um segundo gancho de listas na ``BuscaComTeto``: a janela que vira listas
  (o índice do TJMG, o dia subdividido do TJPA) passa só por
  ``listas_da_janela``;
- a partição por faceta fora do helper comum: o raspador que define uma
  função ou classe com "faceta" no nome importa ``juscraper.utils.facetas``,
  onde ficam a escolha do critério, o que fica fora dele e a conferência do
  pedaço (eproc do TJSP e TJPA).

As exceções ficam em ``EXCECOES_PELO_MENOS``, com o número de ocorrências e o
motivo, em ``EXCECOES_DIVISAO_DIRETA`` e em ``LEEM_FACETAS_SEM_PARTIR``, com o
motivo.

Fragilidade: o gate vê só o texto escrito no módulo. "pelo menos" montado por
``%``, ``format`` ou concatenação de outra constante (``"pelo" + " menos "``)
passa; a revisão confere esses casos. O "pelo menos" antes de um número que
não é contagem de resultados (``f"Aguarde pelo menos {minutos} minutos"``)
também reprova: vai para ``EXCECOES_PELO_MENOS``, com o motivo. O gate do tipo
apagado vê só o nome ``ContagemComTeto``: um tipo com os mesmos campos sob
outro nome passa, e a revisão o recusa (um tipo só descreve o teto). O gate da divisão direta vê o nome
``baixar_dividindo_por_data`` importado ou usado no módulo: a divisão chamada por outro nome (um
``getattr``, um alias de outro módulo) passa, e a revisão a recusa.
O gate do gancho de listas vê os campos da ``BuscaComTeto`` cujo nome ou tipo
fala de listas ou de subdivisão. O da faceta vê só o nome das funções e
classes: a partição escrita sem "faceta" no nome passa, e a revisão a recusa.
"""
from __future__ import annotations

import ast
import dataclasses
import itertools
from typing import TypeGuard

from juscraper.utils.divisao import BuscaComTeto
from tests._ast_do_pacote import achados_nos_raspadores, fora_das_excecoes, nome_de, nos_da_arvore

TIPO_APAGADO = "ContagemComTeto"

# caminho -> (ocorrências, motivo)
EXCECOES_PELO_MENOS: dict[str, tuple[int, str]] = {
    "aggregators/datajud/paginacao.py": (
        1,
        ("a contagem do Elasticsearch diz que parou pela relation 'gte' do hits.total, e não por um teto do "
        "raspador; o DataJud não usa BuscaComTeto (cursor que só avança)"),
    ),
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
    reprovados = fora_das_excecoes(achados_nos_raspadores(_linhas_com_pelo_menos), EXCECOES_PELO_MENOS)
    assert not reprovados, (
        f'"pelo menos" montado à mão, ou exceção que não vale mais: {reprovados}. Use busca.descrever(total) ou, no '
        "laço próprio que não monta a busca, descrever_contagem(total, teto_da_contagem) (utils/divisao/busca.py). "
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
        "from juscraper.utils.divisao import baixar_com_teto, baixar_dividindo_por_data\n"
        "baixar_com_teto(busca, None, None, None, OpcoesDaColeta(auto_chunk=True))\n"
        "baixar_dividindo_por_data(busca, None, None)\n"
        "divisao.baixar_dividindo_por_data(busca, None, None)\n"
    )
    assert _linhas_com_a_divisao(ast.parse(codigo)) == [1, 3, 4]


def test_um_gancho_de_listas_na_busca_com_teto():
    """A janela que vira listas tem um gancho só, para o índice do portal e para o dia subdividido.

    Antes, o índice do TJMG (``listas_da_janela``) e o dia do TJPA (``subdividir_dia``, #1158) tinham ganchos e
    caminhos próprios de download, retomada e aviso.
    """
    sobre_listas = sorted(
        campo.name
        for campo in dataclasses.fields(BuscaComTeto)
        if any(palavra in f"{campo.name} {campo.type}".lower() for palavra in ("lista", "subdivi"))
        and campo.name != "lista_acima_do_teto"
    )
    assert sobre_listas == ["listas_da_janela"], (
        f"A BuscaComTeto tem mais de um gancho de listas: {sobre_listas}. A janela que vira listas passa só por "
        "listas_da_janela (JanelaDaColeta.dia é o dia subdividido)."
    )


#: caminho -> motivo
LEEM_FACETAS_SEM_PARTIR: dict[str, str] = {
    "courts/stf/client.py": "listar_facetas mostra as facetas a quem usa; a divisão da coleta é por data",
    "courts/stf/parse.py": "lê as facetas da resposta para o listar_facetas",
    "courts/stf/schemas.py": "os filtros e as colunas do listar_facetas",
    "courts/tjsp/eproc/busca.py": "FiltroDeFacetas leva ao pedido os valores que quem usa escolheu; não parte a busca",
    "courts/tjsp/eproc/raspador.py": "listar_facetas_eproc mostra as facetas a quem usa; quem parte é coleta.py",
    "courts/tjsp/eproc/parse.py": "lê as facetas da resposta; quem parte o pedaço é coleta.py, pelo helper comum",
}

_HELPER_DAS_FACETAS = "juscraper.utils.facetas"


def _faceta_sem_o_helper(arvore: ast.AST) -> list[int]:
    """As linhas das funções e classes com "faceta" no nome, no módulo que não importa o helper comum."""
    nos = nos_da_arvore(arvore)
    importa = any(
        isinstance(no, ast.ImportFrom) and (no.module or "").endswith("utils.facetas") for no in nos
    )
    if importa:
        return []
    return sorted(
        no.lineno
        for no in nos
        if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and "facet" in no.name.lower()
    )


def test_particao_por_faceta_pelo_helper_comum():
    """A escolha da faceta, o que fica fora dela e a conferência do pedaço saem de ``juscraper.utils.facetas``."""
    achados = achados_nos_raspadores(_faceta_sem_o_helper)
    reprovados = {rel: linhas for rel, linhas in achados.items() if rel not in LEEM_FACETAS_SEM_PARTIR}
    sobrando = sorted(LEEM_FACETAS_SEM_PARTIR.keys() - achados.keys())
    assert not reprovados, (
        f"Partição por faceta fora de {_HELPER_DAS_FACETAS}: {reprovados}. Use escolher_faceta, Faceta.fora e "
        "conferir_pedaco; o módulo que só lê as facetas vai em LEEM_FACETAS_SEM_PARTIR, com o motivo."
    )
    assert not sobrando, f"Exceção que não vale mais em LEEM_FACETAS_SEM_PARTIR: {sobrando}; retire-a."


def test_o_gate_reconhece_a_faceta_sem_o_helper():
    """Metateste: a função de faceta reprova sem o import do helper e passa com ele, também relativo."""
    sem = "def _escolher_faceta(f):\n    return f\nclass FacetaQueNaoFecha(Exception):\n    pass\n"
    assert _faceta_sem_o_helper(ast.parse(sem)) == [1, 3]
    com = "from ....utils.facetas import escolher_faceta\n" + sem
    assert _faceta_sem_o_helper(ast.parse(com)) == []
