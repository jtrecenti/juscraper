"""Gate: teste não usa ``model_construct`` para alcançar recusa de entrada no download.

Regra em ``CONTRIBUTING.md`` > **Schemas pydantic** > **A validação de
entrada fica no schema**. O ``inp`` chega ao download já validado pelo método
público; validação de entrada fica só no schema. ``model_construct`` pula o
schema, e o teste que monta o ``inp`` com ele e espera ``TypeError``,
``ValueError`` ou ``ValidationError`` confere uma recusa que o usuário nunca
alcança, e mantém viva a validação duplicada no download (era assim no TJMT
até o PR da regra). A recusa se confere pelo método público ou pelo próprio
schema.

O gate olha a função de teste que chama ``model_construct`` direto ou por um
ajudante do mesmo módulo e tem ``pytest.raises`` de um desses três tipos ou
de um tipo que chega por parâmetro do teste. O erro que o próprio download
levanta com ``ValueError`` (teto de páginas, opção ambígua do formulário) se
testa com o ``inp`` montado pelo construtor, que valida.
Limite conhecido: ajudante importado de outro módulo não é seguido (o
``filtros`` de ``tests/stf/_collection_helpers.py`` monta o ``inp`` dos testes
de erro do portal, que ficam); erro de entrada levantado com outro tipo
também escapa.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests._ast_do_pacote import argumento_nomeado, nome_chamado

RAIZ_TESTES = Path(__file__).parent
_ERROS_DE_ENTRADA = frozenset({"TypeError", "ValueError", "ValidationError"})


def _chama_model_construct(no: ast.AST) -> bool:
    return any(isinstance(filho, ast.Attribute) and filho.attr == "model_construct" for filho in ast.walk(no))


def _nomes_chamados(no: ast.AST) -> set[str]:
    return {nome for filho in ast.walk(no) if (nome := nome_chamado(filho))}


def _nome_do_tipo(no: ast.expr) -> str | None:
    """``ValueError`` e ``pydantic.ValidationError`` dão o nome da classe; o resto, ``None``."""
    if isinstance(no, ast.Name):
        return no.id
    return no.attr if isinstance(no, ast.Attribute) else None


def _espera_erro_de_entrada(no: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Há ``pytest.raises(X)`` com ``X`` (ou um item da tupla) em :data:`_ERROS_DE_ENTRADA`.

    ``X`` vale na posição ou em ``expected_exception=``. ``X`` que é parâmetro
    do teste (``pytest.raises(exception)``, com o tipo no ``parametrize``)
    também conta: era a forma do TJMT antigo.
    """
    aceitos = _ERROS_DE_ENTRADA | {arg.arg for arg in no.args.args}
    for filho in ast.walk(no):
        if nome_chamado(filho) != "raises":
            continue
        assert isinstance(filho, ast.Call)
        por_nome = argumento_nomeado(filho, "expected_exception")
        esperados = filho.args[:1] + ([por_nome] if por_nome is not None else [])
        for esperado in esperados:
            tipos = esperado.elts if isinstance(esperado, ast.Tuple) else [esperado]
            if any(_nome_do_tipo(tipo) in aceitos for tipo in tipos):
                return True
    return False


def violacoes(arvore: ast.Module, caminho: str) -> list[str]:
    """Funções de teste de ``arvore`` que esperam erro de entrada sobre um ``inp`` sem validação."""
    funcoes = [no for no in ast.walk(arvore) if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef))]
    ajudantes = {no.name for no in funcoes if not no.name.startswith("test_") and _chama_model_construct(no)}
    return [
        f"{caminho}::{no.name}"
        for no in funcoes
        if no.name.startswith("test_")
        and (_chama_model_construct(no) or _nomes_chamados(no) & ajudantes)
        and _espera_erro_de_entrada(no)
    ]


def test_nenhum_teste_alcanca_recusa_de_entrada_com_model_construct():
    achados = [
        achado
        for caminho in sorted(RAIZ_TESTES.rglob("test_*.py"))
        if "model_construct" in (texto := caminho.read_text(encoding="utf-8"))
        for achado in violacoes(ast.parse(texto), str(caminho.relative_to(RAIZ_TESTES)))
    ]
    assert not achados, (
        "Teste monta o inp com model_construct e espera erro de entrada; confira a recusa pelo "
        "método público ou pelo schema (CONTRIBUTING.md > Schemas pydantic):\n" + "\n".join(achados)
    )


_ANTIGO_TJMT = '''
def _inp(pesquisa, **campos):
    return InputCJSGTJMT.model_construct(pesquisa=pesquisa, **campos)

def test_rejects_invalid_pagination_and_type_before_network(kwargs, exception, message):
    with pytest.raises(exception, match=message):
        cjsg_download(_inp("dano moral", **kwargs), request_fn=_NoNetwork())

def test_tamanho_pagina_acima_do_teto_falha_antes_da_rede():
    with pytest.raises(ValueError, match="tamanho_pagina"):
        cjsg_download(_inp("dano moral", tamanho_pagina=10_001), request_fn=_NoNetwork())

def test_direto(valor):
    with pytest.raises((TypeError, ValueError)):
        build(InputX.model_construct(valor=valor))

def test_com_modulo():
    with pytest.raises(pydantic.ValidationError):
        build(InputX.model_construct(valor=1))

def test_por_nome():
    with pytest.raises(expected_exception=ValueError):
        build(InputX.model_construct(valor=1))
'''

_PERMITIDOS = '''
def _inp(**campos):
    return InputX.model_construct(**campos)

def test_payload_sem_validacao():
    assert build(_inp(pesquisa="")) == {}

def test_erro_do_portal():
    with pytest.raises(PaginaInesperadaError):
        baixar(_inp(pesquisa="x"))

def test_recusa_pelo_metodo_publico():
    with pytest.raises(ValidationError):
        scraper.cjsg("x", tamanho_pagina=0)
'''


@pytest.mark.parametrize(
    ("codigo", "esperado"),
    [
        (
            _ANTIGO_TJMT,
            [
                "antigo::test_rejects_invalid_pagination_and_type_before_network",
                "antigo::test_tamanho_pagina_acima_do_teto_falha_antes_da_rede",
                "antigo::test_direto",
                "antigo::test_com_modulo",
                "antigo::test_por_nome",
            ],
        ),
        (_PERMITIDOS, []),
    ],
    ids=["pega-o-tjmt-antigo", "deixa-payload-e-erro-do-portal"],
)
def test_regra_pega_o_padrao_antigo_e_deixa_o_resto(codigo, esperado):
    assert violacoes(ast.parse(codigo), "antigo") == esperado
