"""Data informada pelo usuário: um caminho só, pelos helpers de ``utils/params.py``.

A conversão sai por ``coerce_brazilian_date`` (ou ``to_br_date``/``to_iso_date``,
que a embrulham) e ``ler_data_usuario``; a validação, por ``validate_intervalo_datas``,
que confere também o limite informado sozinho, e as duas juntas, por
``converter_intervalo_usuario``. Raspador que converte ou valida à mão diverge das
regras (formatos aceitos, mensagem, limite sozinho): o Falcão e o STF tinham
contornos próprios para o limite sozinho, o ComunicaCNJ nenhum, o TJGO e o TJMG
reescreviam ``AAAA-MM-DD`` por fatiamento, e o validador de schema do DataJud lia
as datas com ``date.fromisoformat``, que só aceita ISO.

Depois do pipeline, a data já está no ``BACKEND_DATE_FORMAT``: o TJRO, o TJPI, o
TJPA e o TJBA a passavam de novo por ``to_iso_date``, e o TJTO por ``to_br_date``,
sem efeito e escondendo o formato do portal.

``strptime`` e ``fromisoformat`` não aparecem em ``courts/`` nem em
``aggregators/``, nem em validador de schema: a data do usuário é lida pelos
helpers acima, e a do portal, por ``ler_data_br`` (``core/test_datas_br.py``).
Ficam de fora só as leituras de ``PERMITIDOS``, que não são da data do usuário.
"""
from __future__ import annotations

import ast
from collections import defaultdict

from tests._ast_do_pacote import (
    CONVERSORES_DA_DATA_DO_USUARIO,
    arvores_do_pacote,
    e_formato_br,
    nome_chamado,
    nos_com_escopo,
)

_AREAS = ("courts/", "aggregators/")
_LEITORES_A_MAO = frozenset({"strptime", "fromisoformat"})

# (arquivo, escopo) que podem ler data com ``strptime``/``fromisoformat`` ou
# escrever ``DD/MM/AAAA`` sem os helpers: nenhum lê a data crua do usuário.
PERMITIDOS = {
    # Data do portal (ISO na resposta) escrita na tabela.
    ("courts/trf3/parse.py", "_data_iso_para_br"): "data do portal",
    # ``data_disponibilizacao`` da resposta, em ISO; fora dele, a linha fica sem data.
    ("aggregators/comunica_cnj/client.py", "_data_disponibilizacao"): "data do portal",
    # Estado que a própria coleta gravou no checkpoint (instante de referência e janelas em ISO).
    ("courts/stf/_checkpoint.py", "Checkpoint._open"): "checkpoint gravado pela biblioteca",
    ("courts/stf/_checkpoint.py", "Checkpoint._validar_limites"): "checkpoint gravado pela biblioteca",
    ("courts/stf/_checkpoint.py", "Checkpoint._validar_cobertura_particao"): "checkpoint gravado pela biblioteca",
    # Limites da agregação devolvida pelo portal.
    ("courts/stf/_collection.py", "_bound"): "data do portal",
    # Janelas da divisão em ISO e o filtro ``DDMMAAAA`` que ``converter_intervalo_usuario`` já deixou.
    ("courts/stf/_collection.py", "Collection.payload"): "janela da divisão",
    ("courts/stf/_collection.py", "Collection.split"): "janela da divisão",
    ("courts/stf/_collection.py", "Collection._input_date"): "data já convertida no formato do backend",
}


def _fatia(no: ast.AST) -> tuple[object, object] | None:
    if isinstance(no, ast.Subscript) and isinstance(no.slice, ast.Slice):
        return getattr(no.slice.lower, "value", None), getattr(no.slice.upper, "value", None)
    return None


def _escrita_a_mao(no: ast.AST) -> bool:
    """``x.strftime("%d/%m/%Y")`` ou ``f"{t[8:10]}/{t[5:7]}/..."`` (``AAAA-MM-DD`` reescrita por fatias)."""
    if nome_chamado(no) == "strftime" and isinstance(no, ast.Call) and no.args:
        return e_formato_br(no.args[0])
    if isinstance(no, ast.JoinedStr):
        fatias = {_fatia(parte.value) for parte in no.values if isinstance(parte, ast.FormattedValue)}
        return {(8, 10), (5, 7)} <= fatias
    return False


def _reconversao(no: ast.AST) -> bool:
    """``to_iso_date(inp.x)``: converte de novo o que o pipeline já deixou no ``BACKEND_DATE_FORMAT``."""
    return (
        nome_chamado(no) in CONVERSORES_DA_DATA_DO_USUARIO
        and isinstance(no, ast.Call)
        and any(isinstance(arg, ast.Attribute) and getattr(arg.value, "id", None) == "inp" for arg in no.args)
    )


def _violacoes(arvores: dict[str, ast.Module]) -> list[str]:
    violacoes = []
    for caminho, arvore in arvores.items():
        if not caminho.startswith(_AREAS):
            continue
        chamadas: defaultdict[tuple[str, int], set[str]] = defaultdict(set)
        for escopo, no, funcao in nos_com_escopo(arvore):
            local = f"src/juscraper/{caminho}:{getattr(no, 'lineno', '?')} em {escopo}"
            permitido = (caminho, escopo) in PERMITIDOS
            nome = nome_chamado(no)
            if _escrita_a_mao(no) and not permitido:
                violacoes.append(f"{local}: escreve DD/MM/AAAA à mão; use to_br_date")
            if nome in _LEITORES_A_MAO and not permitido:
                violacoes.append(
                    f"{local}: lê data com {nome}; use converter_intervalo_usuario ou ler_data_usuario"
                )
            if _reconversao(no):
                violacoes.append(f"{local}: reconverte a data do schema; declare o formato no BACKEND_DATE_FORMAT")
            if funcao is not None and nome:
                chamadas[(escopo, funcao.lineno)].add(nome)
        for (escopo, linha), nomes in chamadas.items():
            local = f"src/juscraper/{caminho}:{linha} em {escopo}"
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
    "aggregators/datajud/schemas.py": '''
class _InputFiltrosDataJud(BaseModel):
    @model_validator(mode="after")
    def _validar_formato_datas(self):
        date.fromisoformat(valor)
''',
    "courts/tjro/client.py": '''
def cjsg_download(self, pesquisa, paginas, **kwargs):
    return cjsg_download_manager(data_julgamento_inicio=to_iso_date(inp.data_julgamento_inicio) or "")
''',
    "courts/tjgo/client.py": '''
def _br_date(value):
    if hasattr(value, "strftime"):
        return value.strftime("%d/%m/%Y")
    return f"{text[8:10]}/{text[5:7]}/{text[0:4]}"
''',
}


def test_regra_pega_os_contornos_antigos():
    achados = _violacoes({caminho: ast.parse(codigo) for caminho, codigo in _ANTIGOS.items()})
    assert [achado.split(" em ")[1] for achado in achados] == [
        "_validar_data: lê data com strptime; use converter_intervalo_usuario ou ler_data_usuario",
        "search_input: converte e valida à mão; use converter_intervalo_usuario",
        "_to_tjmt_date: lê data com fromisoformat; use converter_intervalo_usuario ou ler_data_usuario",
        "_InputFiltrosDataJud._validar_formato_datas: lê data com fromisoformat; "
        "use converter_intervalo_usuario ou ler_data_usuario",
        "cjsg_download: reconverte a data do schema; declare o formato no BACKEND_DATE_FORMAT",
        "_br_date: escreve DD/MM/AAAA à mão; use to_br_date",
        "_br_date: escreve DD/MM/AAAA à mão; use to_br_date",
    ]
