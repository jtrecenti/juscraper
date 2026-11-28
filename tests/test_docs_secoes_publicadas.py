"""Gate das seções ``Args:``, ``Returns:`` e ``Raises:`` nas docstrings da API publicada.

O quartodoc monta a tabela de parâmetros com as entradas de ``Args:`` e a de
retorno com ``Returns:``. Parâmetro da assinatura sem entrada não aparece na
tabela, e retorno sem seção some da página, sem aviso no ``quartodoc build``:
o ``cjsg_parse`` do eSAJ saía sem dizer o que recebe, e o ``auth`` do PDPJ, sem
dizer o que devolve. A regra está no CONTRIBUTING, em "Docstrings de métodos
públicos com kwargs".

Duas exceções, por regra e não por lista:

- stub (corpo só com a docstring e ``raise NotImplementedError``): não há o que
  documentar além do aviso de que o endpoint não existe;
- ``*_download`` que remete ao método principal com ``:meth:``: o parâmetro que
  a docstring do principal documenta (entrada de ``Args:`` ou bullet da entrada
  ``**kwargs``) fica documentado lá, para a lista não divergir em dois lugares.
  O ``**kwargs`` do download vale pela entrada ``**kwargs`` do principal.

O método com ``**kwargs`` valida os nomes com o schema e recusa o
desconhecido com ``TypeError``; ``test_api_publicada_documenta_o_typeerror_dos_kwargs``
exige a exceção em ``Raises:``. Além do stub, ficam de fora o ``*_download``
que remete ao principal, onde a exceção está documentada, e os nomes de
``SEM_TYPEERROR``, cada um com o motivo.
"""

import re
import textwrap

import griffe

from tests._api_publicada import Publicado, e_stub, metodos_publicados, secoes

_PREFIXO = {griffe.ParameterKind.var_positional: "*", griffe.ParameterKind.var_keyword: "**"}


def _entradas_de_args(funcao: griffe.Function) -> dict[str, str]:
    """Nome sem asteriscos -> descrição, de cada entrada de ``Args:``."""
    return {
        parametro.name.lstrip("*"): parametro.description
        for secao in secoes(funcao)
        if isinstance(secao, griffe.DocstringSectionParameters)
        for parametro in secao.value
    }


def _principal(funcao: griffe.Function) -> griffe.Function | None:
    """O método principal de um ``*_download`` que remete a ele com ``:meth:``."""
    if not funcao.name.endswith("_download") or not isinstance(funcao.parent, griffe.Class):
        return None
    nome = funcao.name.removesuffix("_download")
    principal = funcao.parent.all_members.get(nome)
    if isinstance(principal, griffe.Alias):
        principal = principal.final_target
    remete = funcao.docstring is not None and re.search(rf":meth:`~?([\w.]+\.)?{nome}`", funcao.docstring.value)
    return principal if isinstance(principal, griffe.Function) and remete else None


def _documentado_no_principal(nome: str, principal: griffe.Function) -> bool:
    """Entrada de ``Args:`` do principal, ou bullet com o nome na entrada ``**kwargs`` dele."""
    entradas = _entradas_de_args(principal)
    if nome.lstrip("*") in entradas:
        return True
    bullets = (linha.strip() for linha in entradas.get("kwargs", "").splitlines())
    return any(linha.startswith("*") and f"``{nome}``" in linha for linha in bullets)


def args_faltando(funcao: griffe.Function) -> list[str]:
    """Parâmetros da assinatura sem entrada em ``Args:``, com ``*``/``**`` nos variádicos."""
    documentados = _entradas_de_args(funcao)
    principal = _principal(funcao)
    faltando = []
    for parametro in funcao.parameters:
        if parametro.name in {"self", "cls"} or parametro.name in documentados:
            continue
        nome = _PREFIXO.get(parametro.kind, "") + parametro.name
        if principal is not None and _documentado_no_principal(nome, principal):
            continue
        faltando.append(nome)
    return faltando


def falta_returns(funcao: griffe.Function) -> bool:
    """Retorno anotado (e diferente de ``None``) sem seção ``Returns:``."""
    if funcao.returns is None or str(funcao.returns) == "None":
        return False
    return not any(isinstance(secao, griffe.DocstringSectionReturns) for secao in secoes(funcao))


# Caminho do griffe -> motivo.
SEM_TYPEERROR = {
    "juscraper.scraper": "repassa ``**kwargs`` ao construtor do raspador, que é quem os valida",
}


def falta_typeerror(funcao: griffe.Function) -> bool:
    """Método com ``**kwargs`` sem ``TypeError`` em ``Raises:`` (fora o download que remete ao principal)."""
    if not any(p.kind is griffe.ParameterKind.var_keyword for p in funcao.parameters) or _principal(funcao):
        return False
    return not any(
        str(excecao.annotation) == "TypeError"
        for secao in secoes(funcao)
        if isinstance(secao, griffe.DocstringSectionRaises)
        for excecao in secao.value
    )


def _com_docstring_a_conferir() -> list[Publicado]:
    return [publicado for publicado in metodos_publicados() if not e_stub(publicado.objeto)]


def test_api_publicada_documenta_cada_parametro_em_args():
    faltas = [
        f"{publicado.rotulo}: {', '.join(faltando)}"
        for publicado in _com_docstring_a_conferir()
        if (faltando := args_faltando(publicado.objeto))
    ]
    assert faltas == [], "parâmetros sem entrada em Args:\n" + "\n".join(faltas)


def test_api_publicada_documenta_o_retorno_anotado():
    faltas = [publicado.rotulo for publicado in _com_docstring_a_conferir() if falta_returns(publicado.objeto)]
    assert faltas == [], "retorno anotado sem seção Returns:\n" + "\n".join(faltas)


def test_api_publicada_documenta_o_typeerror_dos_kwargs():
    faltas = [
        publicado.rotulo
        for publicado in _com_docstring_a_conferir()
        if publicado.objeto.path not in SEM_TYPEERROR and falta_typeerror(publicado.objeto)
    ]
    assert faltas == [], "**kwargs sem TypeError em Raises:\n" + "\n".join(faltas)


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


def test_amostra_aponta_parametro_e_retorno_que_faltam():
    funcoes = _funcoes(AMOSTRA)
    assert args_faltando(funcoes["cjsg"]) == []
    assert not falta_returns(funcoes["cjsg"])
    assert args_faltando(funcoes["cjsg_parse"]) == ["path"]
    assert falta_returns(funcoes["cjsg_parse"])
    assert falta_typeerror(funcoes["cjsg"])
    raises = "            O total.\n\n        Raises:\n            TypeError: Kwarg desconhecido.\n"
    com_raises = _funcoes(AMOSTRA.replace("            O total.\n", raises))
    assert not falta_typeerror(com_raises["cjsg"])


def test_download_que_remete_ao_principal_herda_a_documentacao_dele():
    funcoes = _funcoes(AMOSTRA)
    assert args_faltando(funcoes["cjsg_download"]) == []
    assert not falta_typeerror(funcoes["cjsg_download"])
    sem_remissao = _funcoes(AMOSTRA.replace("veja :meth:`cjsg`", "veja ``cjsg``"))
    assert args_faltando(sem_remissao["cjsg_download"]) == ["pesquisa", "paginas", "relator", "**kwargs"]
    so_no_alias = _funcoes(AMOSTRA.replace("* ``relator`` (str | None): Relator.", "Ver ``relator`` abaixo."))
    assert args_faltando(so_no_alias["cjsg_download"]) == ["relator"]


def test_stub_fica_de_fora():
    with griffe.temporary_visited_module(AMOSTRA, docstring_parser="google") as modulo:
        stub, parse = modulo["Raspador.cpopg"], modulo["Raspador.cjsg_parse"]
        assert e_stub(stub)
        assert not e_stub(parse)
