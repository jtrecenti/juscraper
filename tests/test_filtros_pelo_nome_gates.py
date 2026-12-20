"""Gates dos filtros pelo nome da opção e da regra de uma data só, em ``courts/`` e ``aggregators/``.

Regra (``docs/_dev/schemas.md`` > **Filtros pelo nome da opção**): o filtro que
recebe o nome de uma opção do formulário ou de um catálogo e manda ao portal o
valor dela resolve o nome por :class:`~juscraper.utils.opcoes.Opcoes`; o filtro
de nomes que aceita vários aceita também um nome solto
(:data:`~juscraper.schemas.NomeOuLista`); e o portal que tem um intervalo de
datas só herda :class:`~juscraper.schemas.UmaDataSoMixin`. Os gates reprovam:

* **Resolvedor próprio.** ``difflib`` (as sugestões do nome desconhecido) e
  :func:`~juscraper.utils.texto.chave_de_comparacao` (a comparação sem acento,
  caixa e espaços) usados num raspador. O uso que não resolve nome de opção fica
  em :data:`PERMITIDOS`, pelo escopo, com o motivo.
* **Cópia da regra de uma data só.** O ``if`` que lê ``data_julgamento_*`` e
  ``data_publicacao_*`` (direto ou por um nome atribuído deles, na mesma
  função) e levanta.
* **Filtro de nomes só de lista.** O campo de ``Input*`` registrado que aceita
  lista, com :data:`~juscraper.schemas.SemItemVazio`, e não aceita texto; o de
  ids, códigos ou valores de domínio fica em :data:`SO_LISTA`, com o motivo.

Fragilidades conhecidas: o gate de resolvedor vê só os dois nomes (a
comparação com ``.casefold()`` ou ``sem_acento`` passa, e a revisão cobre); o
da data, só o ``if`` com ``raise`` na mesma função (o ``model_validator`` que
chama outra função para comparar passa); o de lista não sabe se o campo é de
nomes, e o campo novo de ids que só aceita lista entra em :data:`SO_LISTA`.
O filtro de nome de valor único (``str``) fica fora: o portal aceita um só.
"""
from __future__ import annotations

import ast
import re

import pytest
from pydantic import BaseModel
from pydantic.functional_validators import WrapValidator

from juscraper.schemas import SemItemVazio
from tests._ast_do_pacote import achados_nos_raspadores, fora_das_excecoes, nome_de, nos_com_escopo, nos_da_arvore
from tests.schemas._registro import resolve, schemas_mapeados
from tests.schemas.test_filtro_de_lista_sem_item_vazio import _tem_lista, _tem_str, _tipos_de_entrada

#: Usos de ``chave_de_comparacao`` em raspadores que não resolvem nome de opção:
#: ``(caminho relativo a src/juscraper, escopo) -> motivo``.
PERMITIDOS: dict[tuple[str, str], str] = {
    ("courts/trf3/cjsg_download.py", "_chave_orgao"): (
        "a chave do órgão (com a troca de '1a. seção'), passada a Opcoes por chave="
    ),
    ("courts/trf3/cjsg_schemas.py", "_caso_com_letra_ou_numero"): (
        "recusa no schema o trecho sem chave, que Opcoes(por_trecho=True) acharia em toda opção"
    ),
    ("courts/tjrs/schemas.py", "InputCJSGTJRS._normalizar_secao"): (
        "a seção é Literal; a chave a leva ao valor do Literal, que recusa o resto"
    ),
    ("courts/tjpr/parse.py", "<módulo>"): "lê a ementa pendente na resposta, não um nome digitado",
    ("courts/tjpr/parse.py", "_ementa_pendente"): "lê a ementa pendente na resposta, não um nome digitado",
}

#: Campos de lista sem texto solto: ``"Classe.campo" -> motivo``.
SO_LISTA: dict[str, str] = {
    "InputCJSGTJRR.orgao_julgador": "códigos do órgão (``PRIMEIRA_TURMA_CIVEL``), sem tipo",
    "InputCJSGTJBA.orgaos": "ids do órgão, sem tipo (int ou str)",
    "InputCJSGTJBA.classe": "ids da classe, sem tipo (int ou str)",
    "InputCJSGTJRO.tipo": "valores de domínio do índice, sem tipo",
    "InputCJSGTJRO.instancia": "valores de domínio do índice, sem tipo",
    "InputListarProcessosDataJud.assunto": "códigos TPU (int ou str)",
    "InputContarProcessosDataJud.assunto": "códigos TPU (int ou str)",
    "InputListarProcessosDataJud.movimentos_codigo": "códigos TPU inteiros",
    "InputContarProcessosDataJud.movimentos_codigo": "códigos TPU inteiros",
}

_RESOLVEDOR = frozenset({"chave_de_comparacao", "get_close_matches", "difflib"})
_JULGAMENTO = re.compile(r"^data_julgamento_")
_PUBLICACAO = re.compile(r"^data_publicacao_")


def _uso_de_resolvedor(no: ast.AST) -> str | None:
    """``"difflib"`` no import dele; o nome de :data:`_RESOLVEDOR` lido em ``no``; ``None`` no resto."""
    if isinstance(no, ast.Import) and any(alias.name == "difflib" for alias in no.names):
        return "difflib"
    if isinstance(no, ast.ImportFrom) and no.module == "difflib":
        return "difflib"
    if isinstance(no, (ast.Name, ast.Attribute)) and nome_de(no) in _RESOLVEDOR:
        return nome_de(no)
    return None


def resolvedores(arvore: ast.Module) -> list[tuple[int, str, str]]:
    """``(linha, escopo, nome)`` de cada uso de ``difflib`` ou ``chave_de_comparacao`` em ``arvore``.

    Conta o nome lido (``Name``/``Attribute``) e o ``import`` de ``difflib``; a
    importação de ``chave_de_comparacao`` não conta, só o uso.
    """
    return [
        (no.lineno, escopo, nome)
        for escopo, no, _ in nos_com_escopo(arvore)
        if (nome := _uso_de_resolvedor(no)) is not None and isinstance(no, ast.stmt | ast.expr)
    ]


def _datas_lidas(no: ast.AST, nomes: dict[str, set[str]]) -> set[str]:
    """``"julgamento"``/``"publicacao"`` que ``no`` lê, direto ou por um nome de ``nomes``."""
    lidas: set[str] = set()
    for filho in ast.walk(no):
        if isinstance(filho, ast.Attribute):
            if _JULGAMENTO.match(filho.attr):
                lidas.add("julgamento")
            if _PUBLICACAO.match(filho.attr):
                lidas.add("publicacao")
        elif isinstance(filho, ast.Name):
            lidas |= nomes.get(filho.id, set())
    return lidas


def _nomes_das_datas(funcao: ast.AST) -> dict[str, set[str]]:
    """Os nomes atribuídos em ``funcao`` a partir de uma data, com as datas que cada um lê."""
    nomes: dict[str, set[str]] = {}
    for no in ast.walk(funcao):
        if isinstance(no, ast.Assign) and (lidas := _datas_lidas(no.value, nomes)):
            for alvo in no.targets:
                if isinstance(alvo, ast.Name):
                    nomes[alvo.id] = nomes.get(alvo.id, set()) | lidas
    return nomes


def _levanta(no: ast.If) -> bool:
    return any(isinstance(filho, ast.Raise) for corpo in no.body for filho in ast.walk(corpo))


def copias_da_regra_de_datas(arvore: ast.Module) -> list[int]:
    """As linhas dos ``if`` que leem as duas datas e levantam (a regra de :class:`UmaDataSoMixin`)."""
    funcoes = [no for no in nos_da_arvore(arvore) if isinstance(no, ast.FunctionDef | ast.AsyncFunctionDef)]
    return [
        no.lineno
        for funcao in funcoes
        for nomes in (_nomes_das_datas(funcao),)
        for no in ast.walk(funcao)
        if isinstance(no, ast.If) and _datas_lidas(no.test, nomes) == {"julgamento", "publicacao"} and _levanta(no)
    ]


def test_nenhum_resolvedor_de_nome_fora_do_comum():
    achados = achados_nos_raspadores(resolvedores)
    fora = {
        caminho: [(linha, escopo, nome) for linha, escopo, nome in lista if (caminho, escopo) not in PERMITIDOS]
        for caminho, lista in achados.items()
    }
    fora = {caminho: lista for caminho, lista in fora.items() if lista}
    assert not fora, (
        "Filtro pelo nome da opção resolve por juscraper.utils.opcoes.Opcoes, e não com difflib ou "
        f"chave_de_comparacao no raspador (docs/_dev/schemas.md > Filtros pelo nome da opção): {fora}"
    )


def test_permitidos_ainda_valem():
    achados = achados_nos_raspadores(resolvedores)
    usados = {(caminho, escopo) for caminho, lista in achados.items() for _, escopo, _ in lista}
    assert set(PERMITIDOS) <= usados, f"Exceções sem uso, a retirar: {set(PERMITIDOS) - usados}"


def test_regra_de_uma_data_so_so_no_mixin():
    achados = achados_nos_raspadores(copias_da_regra_de_datas)
    assert not fora_das_excecoes(achados, {}), (
        "O portal com um intervalo de datas só herda juscraper.schemas.UmaDataSoMixin, sem cópia da regra: "
        f"{achados}"
    )


def _so_lista() -> list[str]:
    campos = set()
    for mapeado in schemas_mapeados():
        schema: type[BaseModel] = resolve(mapeado.modulo, mapeado.classe)
        for campo, info in schema.model_fields.items():
            marcado = any(isinstance(meta, WrapValidator) and meta is SemItemVazio for meta in info.metadata)
            tipos = _tipos_de_entrada(info)
            if marcado and any(_tem_lista(t) for t in tipos) and not any(_tem_str(t) for t in tipos):
                campos.add(f"{schema.__name__}.{campo}")
    return sorted(campos)


def test_filtro_de_lista_aceita_um_nome_solto():
    """O filtro de nomes que aceita vários aceita também um: ``relator="Fulano"`` como ``["Fulano"]``."""
    so_lista = set(_so_lista())
    assert so_lista == set(SO_LISTA), (
        "Filtro de nomes que aceita lista usa juscraper.schemas.NomeOuLista, que aceita também o nome solto; "
        f"campo de ids ou códigos vai em SO_LISTA com o motivo. Sem texto: {sorted(so_lista - set(SO_LISTA))}; "
        f"exceções que não valem mais: {sorted(set(SO_LISTA) - so_lista)}"
    )


@pytest.mark.parametrize(
    "codigo",
    [
        "def f(inp):\n    if inp.data_julgamento_inicio and inp.data_publicacao_fim:\n        raise ValueError\n",
        (
            "def f(self):\n    j = self.data_julgamento_inicio or self.data_julgamento_fim\n"
            "    p = self.data_publicacao_inicio\n    if j and p:\n        raise ValueError('x')\n"
        ),
    ],
)
def test_gate_de_datas_pega_a_copia(codigo: str):
    assert copias_da_regra_de_datas(ast.parse(codigo))


@pytest.mark.parametrize(
    "codigo",
    [
        # Escolher o par que vai ao portal não é a regra.
        "def f(inp):\n    p = inp.data_publicacao_inicio\n    return p or inp.data_julgamento_inicio\n",
        # O TJPA levanta só pela data de julgamento e avisa pela de publicação.
        (
            "def f(self):\n    i = self.data_julgamento_inicio\n    if i:\n        raise ValueError\n"
            "    if self.data_publicacao_inicio:\n        avisar('x')\n"
        ),
    ],
)
def test_gate_de_datas_deixa_o_resto(codigo: str):
    assert not copias_da_regra_de_datas(ast.parse(codigo))


@pytest.mark.parametrize(
    "codigo",
    [
        "import difflib\n",
        "from difflib import get_close_matches\n",
        "def f(n, ops):\n    return [o for o in ops if chave_de_comparacao(o) == chave_de_comparacao(n)]\n",
    ],
)
def test_gate_de_resolvedor_pega_o_proprio(codigo: str):
    assert resolvedores(ast.parse(codigo))


def test_gate_de_resolvedor_ignora_o_import_da_chave():
    assert not resolvedores(ast.parse("from juscraper.utils.texto import chave_de_comparacao\n"))
