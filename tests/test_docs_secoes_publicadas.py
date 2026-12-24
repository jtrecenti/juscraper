"""Confere parâmetros, retornos e exemplos que a referência do site publica sem avisar quando faltam."""

import textwrap
from functools import cache

import griffe

from tests._api_publicada import e_stub, metodos_publicados, rotulo, secoes
from tests.schemas._docstring_parity import docstring_bullets
from tests.schemas._filtros_docs import filtros

_PREFIXO = {griffe.ParameterKind.var_positional: "*", griffe.ParameterKind.var_keyword: "**"}


def _nomes_em_args(funcao: griffe.Function) -> set[str]:
    """Nomes das entradas de ``Args:``, sem os asteriscos de ``*args``/``**kwargs``."""
    return {
        parametro.name.lstrip("*")
        for secao in secoes(funcao)
        if isinstance(secao, griffe.DocstringSectionParameters)
        for parametro in secao.value
    }


def _principal(funcao: griffe.Function) -> griffe.Function | None:
    """O método principal de um ``*_download``: o mesmo nome sem o sufixo, na mesma classe."""
    if not funcao.name.endswith("_download") or not isinstance(funcao.parent, griffe.Class):
        return None
    principal = funcao.parent.all_members.get(funcao.name.removesuffix("_download"))
    if isinstance(principal, griffe.Alias):
        principal = principal.final_target
    return principal if isinstance(principal, griffe.Function) else None


def _filtros_do_principal(doc: str) -> set[str]:
    """Filtros que a docstring do principal documenta: os bullets ou os campos das seções da página que cita."""
    nomes = set(docstring_bullets(doc))
    for ancora in filtros.ancoras_citadas(doc):
        if secao := filtros.secao_do_schema(ancora):
            nomes |= set(secao.schema.model_fields)
    return nomes


def _documentados(funcao: griffe.Function) -> set[str]:
    """O que a docstring documenta: entradas de ``Args:`` e, num download, também as do principal e os filtros dele."""
    nomes = _nomes_em_args(funcao)
    principal = _principal(funcao)
    if principal is not None:
        nomes |= _nomes_em_args(principal)
        nomes |= _filtros_do_principal(principal.docstring.value if principal.docstring else "")
    return nomes


def args_faltando(funcao: griffe.Function) -> list[str]:
    """Parâmetros da assinatura sem entrada em ``Args:``, com ``*``/``**`` nos variádicos."""
    documentados = _documentados(funcao)
    return [
        _PREFIXO.get(parametro.kind, "") + parametro.name
        for parametro in funcao.parameters
        if parametro.name not in {"self", "cls"} and parametro.name not in documentados
    ]


def falta_returns(funcao: griffe.Function) -> bool:
    """Retorno anotado (e diferente de ``None``) sem seção ``Returns:``."""
    if funcao.returns is None or str(funcao.returns) == "None":
        return False
    return not any(isinstance(secao, griffe.DocstringSectionReturns) for secao in secoes(funcao))


@cache
def _com_docstring_a_conferir() -> tuple[griffe.Function, ...]:
    return tuple(funcao for funcao in metodos_publicados() if not e_stub(funcao))


def test_api_publicada_documenta_cada_parametro_em_args():
    faltas = [
        f"{rotulo(funcao)}: {', '.join(faltando)}"
        for funcao in _com_docstring_a_conferir()
        if (faltando := args_faltando(funcao))
    ]
    assert faltas == [], "parâmetros sem entrada em Args:\n" + "\n".join(faltas)


def test_api_publicada_documenta_o_retorno_anotado():
    faltas = [rotulo(funcao) for funcao in _com_docstring_a_conferir() if falta_returns(funcao)]
    assert faltas == [], "retorno anotado sem seção Returns:\n" + "\n".join(faltas)


def falta_exemplo(funcao: griffe.Function) -> bool:
    """Método principal (nem ``*_parse`` nem ``*_download`` com principal) sem seção ``Examples:``.

    O título ``Exemplo`` é conferido em ``tests/test_docstring_griffe.py``.
    """
    if funcao.name.endswith("_parse") or _principal(funcao) is not None:
        return False
    return not any(isinstance(secao, griffe.DocstringSectionExamples) for secao in secoes(funcao))


def test_metodo_principal_publicado_tem_exemplo():
    faltas = [rotulo(funcao) for funcao in _com_docstring_a_conferir() if falta_exemplo(funcao)]
    assert faltas == [], "método principal publicado sem Examples: Exemplo:\n" + "\n".join(faltas)


def _funcoes(codigo: str) -> dict[str, griffe.Function]:
    with griffe.temporary_visited_module(textwrap.dedent(codigo), docstring_parser="google") as modulo:
        classe = modulo["Raspador"]
        return {nome: membro for nome, membro in classe.members.items() if isinstance(membro, griffe.Function)}


AMOSTRA = '''
class Raspador:
    def cjsg(self, pesquisa: str, paginas=None, **kwargs) -> int:
        """Busca.

        Args:
            pesquisa: Termo.
            paginas: Páginas.
            **kwargs: Filtros:

                * ``relator`` (str | None): Relator.

        Returns:
            O total.
        """

    def cjsg_download(self, pesquisa: str, paginas=None, relator=None, diretorio=None, **kwargs) -> str:
        """Baixa; veja :meth:`cjsg`.

        Args:
            diretorio: Pasta.

        Returns:
            O caminho.
        """

    def cjsg_parse(self, path: str) -> int:
        """Lê os arquivos baixados."""

    def cpopg(self, id_cnj: str) -> int:
        """Stub."""
        raise NotImplementedError("não implementado")
'''


def test_amostra_aponta_o_que_falta():
    funcoes = _funcoes(AMOSTRA)
    assert args_faltando(funcoes["cjsg"]) == []
    assert not falta_returns(funcoes["cjsg"])
    assert falta_exemplo(funcoes["cjsg"])
    assert not falta_exemplo(funcoes["cjsg_parse"])
    assert args_faltando(funcoes["cjsg_parse"]) == ["path"]
    assert falta_returns(funcoes["cjsg_parse"])


def test_download_que_remete_ao_principal_herda_a_documentacao_dele():
    funcoes = _funcoes(AMOSTRA)
    assert args_faltando(funcoes["cjsg_download"]) == []
    sem_principal = _funcoes(AMOSTRA.replace("def cjsg(", "def outro("))
    assert args_faltando(sem_principal["cjsg_download"]) == ["pesquisa", "paginas", "relator", "**kwargs"]
    fora_do_bullet = _funcoes(AMOSTRA.replace("* ``relator`` (str | None): Relator.", "Ver ``relator`` abaixo."))
    assert args_faltando(fora_do_bullet["cjsg_download"]) == ["relator"]


def test_stub_fica_de_fora():
    with griffe.temporary_visited_module(AMOSTRA, docstring_parser="google") as modulo:
        stub, parse = modulo["Raspador.cpopg"], modulo["Raspador.cjsg_parse"]
        assert e_stub(stub)
        assert not e_stub(parse)
