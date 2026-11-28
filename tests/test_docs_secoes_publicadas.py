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
  a docstring do principal documenta (entrada de ``Args:`` ou nome entre
  crases, como nos bullets de ``**kwargs``) fica documentado lá, para a lista
  não divergir em dois lugares. O ``**kwargs`` do download vale pela entrada
  ``**kwargs`` do principal.

O método com ``**kwargs`` valida os nomes com o schema e recusa o
desconhecido com ``TypeError``; ``test_api_publicada_documenta_o_typeerror_dos_kwargs``
exige a exceção em ``Raises:``. O ``*_download`` que remete ao principal fica
de fora, como acima.
"""

import textwrap

import griffe

from tests._api_publicada import Publicado, e_stub, metodos_publicados, secoes

_PREFIXO = {griffe.ParameterKind.var_positional: "*", griffe.ParameterKind.var_keyword: "**"}


def _documentados(funcao: griffe.Function) -> set[str]:
    """Nomes das entradas de ``Args:``, com e sem os asteriscos de ``*args``/``**kwargs``."""
    nomes = set()
    for secao in secoes(funcao):
        if isinstance(secao, griffe.DocstringSectionParameters):
            for parametro in secao.value:
                nomes |= {parametro.name, parametro.name.lstrip("*")}
    return nomes


def _principal(funcao: griffe.Function) -> griffe.Function | None:
    """O método principal de um ``*_download`` que remete a ele com ``:meth:``."""
    if not funcao.name.endswith("_download") or funcao.parent is None or funcao.docstring is None:
        return None
    nome = funcao.name.removesuffix("_download")
    principal = funcao.parent.all_members.get(nome) if isinstance(funcao.parent, griffe.Class) else None
    if isinstance(principal, griffe.Alias):
        principal = principal.final_target
    if not isinstance(principal, griffe.Function) or f"`{nome}`" not in funcao.docstring.value:
        return None
    return principal


def _documentado_no_principal(nome: str, principal: griffe.Function) -> bool:
    texto = principal.docstring.value if principal.docstring else ""
    return nome.lstrip("*") in _documentados(principal) or f"``{nome}``" in texto


def args_faltando(funcao: griffe.Function) -> list[str]:
    """Parâmetros da assinatura sem entrada em ``Args:``, com ``*``/``**`` nos variádicos."""
    documentados = _documentados(funcao)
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
    sem_remissao = _funcoes(AMOSTRA.replace("veja :meth:`cjsg`", "veja o principal"))
    assert args_faltando(sem_remissao["cjsg_download"]) == ["pesquisa", "paginas", "relator", "**kwargs"]


def test_stub_fica_de_fora():
    with griffe.temporary_visited_module(AMOSTRA, docstring_parser="google") as modulo:
        stub, parse = modulo["Raspador.cpopg"], modulo["Raspador.cjsg_parse"]
        assert e_stub(stub)
        assert not e_stub(parse)
