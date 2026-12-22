"""Gate: opções de helper vão numa dataclass, não em ``**opcoes: Unpack[TypedDict]``.

Opções com default vão numa ``@dataclass(frozen=True, kw_only=True)`` recebida como um parâmetro só
(``OpcoesDoLaco``, ``OpcoesDoIntervalo``). ``Unpack[...]`` esconde as opções de
``inspect.signature``, repete o padrão de cada uma em três lugares e obriga a checar o nome em execução à mão.
"""
import ast

from tests._ast_do_pacote import achados_no_pacote, fora_das_excecoes, nos_da_arvore

#: ``caminho -> (ocorrências, motivo)`` do ``Unpack`` aceito: só onde nenhuma dataclass serve (``**kwargs`` repassados
#: a uma API de terceiros que o pacote não controla). Vazio: o pacote não tem nenhum.
EXCECOES: dict[str, tuple[int, str]] = {}


def com_unpack(arvore: ast.AST) -> list[int]:
    """As linhas de ``Unpack[...]`` (importado de ``typing`` ou usado como ``typing.Unpack[...]``)."""
    return sorted(
        no.lineno
        for no in nos_da_arvore(arvore)
        if isinstance(no, ast.Subscript)
        and (
            (isinstance(no.value, ast.Name) and no.value.id == "Unpack")
            or (isinstance(no.value, ast.Attribute) and no.value.attr == "Unpack")
        )
    )


def test_opcoes_de_helper_nao_vao_em_unpack():
    divergencias = fora_das_excecoes(achados_no_pacote(com_unpack), EXCECOES)
    assert not divergencias, (
        "Unpack[...] em src/juscraper: agrupe as opções numa @dataclass(frozen=True, kw_only=True) recebida como "
        "um parâmetro só, ou registre a exceção em EXCECOES com o motivo. "
        f"Achados: {divergencias}"
    )


def test_o_gate_ve_o_unpack():
    assert com_unpack(ast.parse("def f(**o: Unpack[T]): ...\ndef g(**o: typing.Unpack[T]): ...")) == [1, 2]
    assert com_unpack(ast.parse("def f(o: Opcoes | None = None): ...")) == []
