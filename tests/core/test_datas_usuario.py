"""Data informada pelo usuário: um caminho só, pelos helpers de ``utils/params.py``.

A conversão sai por ``coerce_brazilian_date`` (ou ``to_br_date``/``to_iso_date``,
que a embrulham) e ``ler_data_usuario``; a validação, por ``validate_intervalo_datas``,
que confere também o limite informado sozinho. Raspador que converte ou valida
à mão diverge das regras (formatos aceitos, mensagem, limite sozinho): o Falcão
e o STF tinham contornos próprios para o limite sozinho, o ComunicaCNJ nenhum,
e o TJGO e o TJMG reescreviam ``AAAA-MM-DD`` por fatiamento.
"""
from __future__ import annotations

import ast
from collections import defaultdict

from juscraper.core.parse_utils import FORMATO_DATA_BR
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_com_escopo

_AREAS = ("courts/", "aggregators/")
_CONVERSORES = frozenset({"coerce_brazilian_date", "to_br_date", "to_iso_date"})
_LEITORES_A_MAO = frozenset({"strptime", "fromisoformat"})

# (arquivo, escopo) que podem escrever ``DD/MM/AAAA`` sem os helpers.
PERMITIDOS = {
    # Data do portal (ISO na resposta) escrita na tabela; não é entrada do usuário.
    ("courts/trf3/parse.py", "_data_iso_para_br"),
}


def _e_formato_br(no: ast.AST) -> bool:
    if isinstance(no, ast.Constant) and isinstance(no.value, str):
        return no.value == FORMATO_DATA_BR
    return isinstance(no, ast.Name) and no.id == "FORMATO_DATA_BR"


def _e_formato_do_backend(no: ast.AST) -> bool:
    """``X.BACKEND_DATE_FORMAT`` ou um nome com ``BACKEND`` (``_FORMATO_BACKEND``)."""
    if isinstance(no, ast.Attribute):
        return no.attr == "BACKEND_DATE_FORMAT"
    return isinstance(no, ast.Name) and "BACKEND" in no.id.upper()


def _fatia(no: ast.AST) -> tuple[object, object] | None:
    if isinstance(no, ast.Subscript) and isinstance(no.slice, ast.Slice):
        return getattr(no.slice.lower, "value", None), getattr(no.slice.upper, "value", None)
    return None


def _escrita_a_mao(no: ast.AST) -> bool:
    """``x.strftime("%d/%m/%Y")`` ou ``f"{t[8:10]}/{t[5:7]}/..."`` (``AAAA-MM-DD`` reescrita por fatias)."""
    if nome_chamado(no) == "strftime" and isinstance(no, ast.Call) and no.args:
        return _e_formato_br(no.args[0])
    if isinstance(no, ast.JoinedStr):
        fatias = {_fatia(parte.value) for parte in no.values if isinstance(parte, ast.FormattedValue)}
        return {(8, 10), (5, 7)} <= fatias
    return False


def _validacao_do_formato_do_backend(no: ast.AST) -> bool:
    """``strptime(valor, FORMATO_DO_BACKEND)``: a conferência de ``validate_intervalo_datas`` refeita."""
    return (
        nome_chamado(no) == "strptime"
        and isinstance(no, ast.Call)
        and len(no.args) >= 2
        and _e_formato_do_backend(no.args[1])
    )


def _violacoes(arvores: dict[str, ast.Module]) -> list[str]:
    violacoes = []
    for caminho, arvore in arvores.items():
        if not caminho.startswith(_AREAS):
            continue
        chamadas: defaultdict[tuple[str, int], set[str]] = defaultdict(set)
        for escopo, no, funcao in nos_com_escopo(arvore):
            local = f"src/juscraper/{caminho}:{getattr(no, 'lineno', '?')} em {escopo}"
            if _escrita_a_mao(no) and (caminho, escopo) not in PERMITIDOS:
                violacoes.append(f"{local}: escreve DD/MM/AAAA à mão; use to_br_date")
            if _validacao_do_formato_do_backend(no):
                violacoes.append(f"{local}: confere o formato à mão; use validate_intervalo_datas")
            nome = nome_chamado(no)
            if funcao is not None and nome:
                chamadas[(escopo, funcao.lineno)].add(nome)
        for (escopo, linha), nomes in chamadas.items():
            local = f"src/juscraper/{caminho}:{linha} em {escopo}"
            if nomes & _CONVERSORES and nomes & _LEITORES_A_MAO:
                violacoes.append(f"{local}: lê à mão a data convertida; use ler_data_usuario")
            if "coerce_brazilian_date" in nomes and "validate_intervalo_datas" in nomes:
                violacoes.append(f"{local}: converte e valida à mão; use converter_intervalo_usuario")
    return violacoes


def test_data_do_usuario_so_pelos_helpers():
    violacoes = _violacoes(arvores_do_pacote())
    assert violacoes == [], (
        "Data do usuário convertida ou validada fora dos helpers de juscraper.utils.params:\n" + "\n".join(violacoes)
    )


# Os contornos que esta regra substituiu, como estavam no código.
_ANTIGOS = {
    "aggregators/falcao/client.py": '''
def _validar_data(valor, nome):
    datetime.strptime(cast(str, valor), _FORMATO_BACKEND)
''',
    "courts/stf/_input.py": '''
def search_input(schema, method, pesquisa, kwargs):
    dates = {k: coerce_brazilian_date(v, schema.BACKEND_DATE_FORMAT) for k, v in dates.items()}
    validate_intervalo_datas(inicio if inicio is not None else fim, fim, formato=schema.BACKEND_DATE_FORMAT)
''',
    "courts/tjmt/download.py": '''
def _to_tjmt_date(value):
    normalized = coerce_brazilian_date(value, "%Y-%m-%d")
    return date.fromisoformat(normalized).isoformat()
''',
    "courts/tjgo/client.py": '''
def _br_date(value):
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return f"{text[8:10]}/{text[5:7]}/{text[0:4]}"
''',
    "utils/params.py": '''
def validate_intervalo_datas(inicio, fim, formato):
    datetime.strptime(inicio, formato)
''',
}


def test_regra_pega_os_contornos_antigos():
    achados = _violacoes({caminho: ast.parse(codigo) for caminho, codigo in _ANTIGOS.items()})
    assert [achado.split(" em ")[1] for achado in achados] == [
        "_validar_data: confere o formato à mão; use validate_intervalo_datas",
        "search_input: converte e valida à mão; use converter_intervalo_usuario",
        "_to_tjmt_date: lê à mão a data convertida; use ler_data_usuario",
        "_br_date: escreve DD/MM/AAAA à mão; use to_br_date",
        "_br_date: escreve DD/MM/AAAA à mão; use to_br_date",
    ]
