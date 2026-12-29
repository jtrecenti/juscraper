"""Gera, a partir do código, as tabelas de cobertura do README e da documentação.

Uso, na raiz do repositório::

    uv run python scripts/tabela_cobertura.py           # reescreve as tabelas
    uv run python scripts/tabela_cobertura.py --check   # só confere; sai com 1 se divergir
    uv run python scripts/tabela_cobertura.py --json    # imprime a cobertura em JSON, para outros repositórios

A fonte dos raspadores é ``juscraper._SCRAPERS``, o mesmo registro que
``jus.scraper()`` consulta. Cada classe é inspecionada depois de resolvida a
herança (``_esaj``, ``_trf`` e mixins), e um método entra na tabela quando é
público, é um endpoint de consulta e não é stub. Stub é o método cujo corpo,
tirada a docstring, é só ``raise NotImplementedError(...)``: os tribunais o
mantêm para a assinatura uniforme, mas ele não faz consulta nenhuma.

O README agrupa os tribunais por consulta. A página ``docs/tribunais.md``
lista todos os métodos por tribunal e agregador. Nos dois arquivos, só muda
o trecho entre os marcadores ``INICIO`` e ``FIM``.
``tests/test_tabela_cobertura.py`` roda o modo ``--check``.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import inspect
import json
import re
import sys
import textwrap
from collections.abc import Callable
from pathlib import Path

import juscraper

RAIZ = Path(__file__).resolve().parents[1]
PAGINA = RAIZ / "docs" / "tribunais.md"
README = RAIZ / "README.md"
CONSULTAS = {
    "cjsg": "Jurisprudência de 2º grau",
    "cjpg": "Julgados de 1º grau",
    "cpopg": "Processos de 1º grau pelo número",
    "cposg": "Processos de 2º grau pelo número",
}
# Só as tabelas manuais com o mesmo contrato de métodos e disponibilidade.
# As demais incluem filtros, notas ou listas parciais e exigem regra própria.
NOTEBOOKS_MANUAIS = {
    "tjac": RAIZ / "docs" / "notebooks" / "tjac.ipynb",
    "tjce": RAIZ / "docs" / "notebooks" / "tjce.ipynb",
}
_LINHA_METODO = re.compile(r"\|\s*([a-z_]+(?:\s*/\s*[a-z_]+)*)\s*\|\s*(Yes|No)\s*\|")
INICIO = "<!-- tabela-cobertura:inicio | scripts/tabela_cobertura.py -->"
FIM = "<!-- tabela-cobertura:fim -->"

# Os quatro endpoints dos tribunais saem nesta ordem; os demais, em ordem alfabética depois deles.
ORDEM_CANONICA = ("cpopg", "cposg", "cjsg", "cjpg")

# Métodos públicos que não são consulta, pelo nome, que tem o mesmo papel em toda a
# biblioteca. São a lista única: a tabela de cobertura, a guarda de integração
# (``tests/test_integracao_por_endpoint.py``), o inventário de ``status.toml``
# (``tests/test_status_documentacao.py``) e o registro de schemas
# (``tests/schemas/_registro.py``) leem daqui; ``tests/test_tabela_cobertura.py``
# reprova o nome que nenhum raspador tem mais.
CONFIGURACAO = frozenset({"close", "set_download_path", "set_verbose"})
AUTENTICACAO = frozenset({"auth", "auth_govbr"})
# As listas de valores aceitos nos filtros (família eSAJ e eproc do TJSP) e os catálogos do TSE.
LISTAS_DE_VALORES = frozenset(
    {
        "listar_assuntos",
        "listar_classes",
        "listar_comarcas",
        "listar_eleicoes",
        "listar_facetas_eproc",
        "listar_juizes_prolatores",
        "listar_normas",
        "listar_orgaos",
        "listar_relatores",
        "listar_varas",
    }
)
# Reorganizam uma tabela já baixada, sem consultar a fonte.
SOBRE_A_TABELA = frozenset({"tabela_movimentos", "tabela_resultados"})
AUXILIARES = CONFIGURACAO | AUTENTICACAO | LISTAS_DE_VALORES | SOBRE_A_TABELA
# ``*_download`` e ``*_parse`` são as etapas separadas de um endpoint que já aparece na linha.
SUFIXOS_DE_ETAPA = ("_download", "_parse")

# O registro que ``jus.scraper()`` consulta: um raspador fora dele não é público.
REGISTRO: dict[str, str] = juscraper._SCRAPERS  # noqa: SLF001  # pylint: disable=protected-access  # o registro não tem API pública

# Nome exibido dos agregadores; os tribunais usam a sigla em maiúsculas.
NOMES_AGREGADORES = {
    "cnj": "CNJ",
    "comunica_cnj": "ComunicaCNJ",
    "datajud": "Datajud",
    "falcao": "Falcao",
    "jusbr": "JusBR",
    "pdpj": "PDPJ",
}


def e_stub(metodo: Callable[..., object]) -> bool:
    """Diz se o corpo do método, sem a docstring, é só ``raise NotImplementedError``.

    A leitura é pela árvore sintática, e não pela busca do texto no código,
    porque um método implementado pode levantar ``NotImplementedError`` num
    ramo de validação e continuaria fora da tabela.
    """
    funcao = inspect.unwrap(metodo)
    try:
        fonte = textwrap.dedent(inspect.getsource(funcao))
    except (OSError, TypeError):
        return False
    definicao = ast.parse(fonte).body[0]
    if not isinstance(definicao, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    corpo = definicao.body
    if isinstance(corpo[0], ast.Expr) and isinstance(corpo[0].value, ast.Constant):
        corpo = corpo[1:]
    if len(corpo) != 1 or not isinstance(corpo[0], ast.Raise):
        return False
    excecao = corpo[0].exc
    if isinstance(excecao, ast.Call):
        excecao = excecao.func
    return isinstance(excecao, ast.Name) and excecao.id == "NotImplementedError"


def endpoints(classe: type) -> list[str]:
    """Lista os endpoints implementados da classe, na ordem de exibição."""
    nomes = []
    for nome in dir(classe):
        if nome.startswith("_") or not nome.islower() or nome in AUXILIARES or nome.endswith(SUFIXOS_DE_ETAPA):
            continue
        metodo = getattr(classe, nome)
        if not isinstance(inspect.getattr_static(classe, nome), property) and callable(metodo) and not e_stub(metodo):
            nomes.append(nome)
    return sorted(
        nomes,
        key=lambda nome: (
            ORDEM_CANONICA.index(nome) if nome in ORDEM_CANONICA else len(ORDEM_CANONICA),
            nome,
        ),
    )


def cobertura() -> dict[str, dict[str, list[str]]]:
    """Agrupa ``{sigla: endpoints}`` em ``tribunais`` e ``agregadores``, pelo pacote da classe."""
    grupos: dict[str, dict[str, list[str]]] = {"tribunais": {}, "agregadores": {}}
    for sigla, caminho in REGISTRO.items():
        modulo, nome = caminho.split(":")
        classe: type = getattr(importlib.import_module(modulo), nome)
        grupo = "agregadores" if classe.__module__.startswith("juscraper.aggregators.") else "tribunais"
        grupos[grupo][sigla] = endpoints(classe)
    return grupos


def _chave_tribunal(sigla: str) -> tuple[int, str]:
    # STF, TSE e STM, depois os TJs e por fim os TRFs; sigla de outro ramo vai para o fim.
    prefixos = ("stf", "tse", "stm", "tj", "trf")
    for posicao, prefixo in enumerate(prefixos):
        if sigla.startswith(prefixo):
            return (posicao, sigla)
    return (len(prefixos), sigla)


def _tabela(cabecalho: tuple[str, str], linhas: list[tuple[str, str]]) -> list[str]:
    largura = max(len(cabecalho[0]), *(len(nome) for nome, _ in linhas))
    saida = [
        f"| {cabecalho[0]:<{largura}} | {cabecalho[1]} |",
        f"|{'-' * (largura + 2)}|{'-' * (len(cabecalho[1]) + 2)}|",
    ]
    saida += [f"| {nome:<{largura}} | {metodos} |" for nome, metodos in linhas]
    return saida


def em_exibicao(grupos: dict[str, dict[str, list[str]]]) -> dict[str, list[dict[str, object]]]:
    """Ordena cada grupo como nas tabelas e acrescenta o nome exibido.

    É a forma do ``--json``: quem consome a cobertura em outro repositório
    recebe a ordem e os nomes prontos, sem repetir ``_chave_tribunal`` nem
    ``NOMES_AGREGADORES``.
    """
    tribunais = sorted(grupos["tribunais"].items(), key=lambda item: _chave_tribunal(item[0]))
    agregadores = sorted(grupos["agregadores"].items())
    return {
        "tribunais": [{"sigla": sigla, "nome": sigla.upper(), "metodos": metodos} for sigla, metodos in tribunais],
        "agregadores": [
            {"sigla": sigla, "nome": NOMES_AGREGADORES.get(sigla, sigla), "metodos": metodos}
            for sigla, metodos in agregadores
        ],
    }


def _linhas(raspadores: list[dict[str, object]]) -> list[tuple[str, str]]:
    linhas = []
    for raspador in raspadores:
        metodos = raspador["metodos"]
        if not isinstance(metodos, list):
            raise TypeError(f"metodos de {raspador['sigla']} deveria ser lista: {metodos!r}")
        linhas.append((str(raspador["nome"]), ", ".join(metodos)))
    return linhas


def bloco(grupos: dict[str, dict[str, list[str]]]) -> str:
    """Monta o bloco Markdown com as duas tabelas, entre os marcadores."""
    exibidos = em_exibicao(grupos)
    tribunais = _linhas(exibidos["tribunais"])
    agregadores = _linhas(exibidos["agregadores"])
    linhas = [
        INICIO,
        "",
        "### Tribunais Disponíveis",
        "",
        *_tabela(("Tribunal", "Funcionalidades Disponíveis"), tribunais),
        "",
        "### Agregadores Disponíveis",
        "",
        *_tabela(("Nome", "Funcionalidades Disponíveis"), agregadores),
        "",
        FIM,
    ]
    return "\n".join(linhas)


def resumo(tribunais: dict[str, list[str]]) -> str:
    """Mostra onde fazer cada consulta, sem repetir no README o catálogo por tribunal."""
    siglas = sorted(tribunais, key=_chave_tribunal)
    linhas = [INICIO, "", "| Consulta | Método | Tribunais |", "| --- | --- | --- |"]
    for metodo, consulta in CONSULTAS.items():
        fontes = ", ".join(sigla.upper() for sigla in siglas if metodo in tribunais[sigla])
        linhas.append(f"| {consulta} | `{metodo}` | {fontes} |")
    return "\n".join([*linhas, "", FIM])


def substituir(texto: str, novo_bloco: str, caminho: Path) -> str:
    """Troca o trecho entre ``INICIO`` e ``FIM`` (inclusive) por ``novo_bloco``."""
    if texto.count(INICIO) != 1 or texto.count(FIM) != 1:
        raise SystemExit(f"{caminho}: os marcadores da tabela de cobertura devem aparecer uma vez cada.")
    antes, resto = texto.split(INICIO)
    _, depois = resto.split(FIM)
    return antes + novo_bloco + depois


def notebooks_divergentes(grupos: dict[str, dict[str, list[str]]]) -> list[Path]:
    """Confere as linhas de métodos das tabelas manuais de TJAC e TJCE."""
    divergentes = []
    for sigla, caminho in NOTEBOOKS_MANUAIS.items():
        notebook = json.loads(caminho.read_text(encoding="utf-8"))
        inicio = "".join(notebook["cells"][0]["source"])
        linhas_texto = inicio.splitlines()
        cabecalho = next((i for i, linha in enumerate(linhas_texto) if linha.startswith("| Feature |")), None)
        if cabecalho is None:
            divergentes.append(caminho)
            continue
        linhas = []
        linha_invalida = False
        for linha in linhas_texto[cabecalho + 2:]:
            if not linha.startswith("|"):
                break
            match = _LINHA_METODO.fullmatch(linha)
            if match is None:
                linha_invalida = True
                break
            linhas.append(match.groups())
        metodos = set(grupos["tribunais"][sigla])
        positivos = {metodo.strip() for nomes, estado in linhas if estado == "Yes" for metodo in nomes.split("/")}
        negativos = {metodo.strip() for nomes, estado in linhas if estado == "No" for metodo in nomes.split("/")}
        if linha_invalida or not linhas or positivos != metodos or negativos & metodos:
            divergentes.append(caminho)
    return divergentes


def main(argumentos: list[str] | None = None) -> int:
    """Reescreve as tabelas, ou só confere com ``--check``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--check", action="store_true", help="não grava; sai com 1 se algum arquivo divergir")
    modo.add_argument("--json", action="store_true", help="só imprime a cobertura em JSON")
    opcoes = parser.parse_args(argumentos)
    grupos = cobertura()
    if opcoes.json:
        sys.stdout.write(json.dumps(em_exibicao(grupos), ensure_ascii=False, indent=2) + "\n")
        return 0
    divergentes = []
    for caminho, tabela in ((README, resumo(grupos["tribunais"])), (PAGINA, bloco(grupos))):
        texto = caminho.read_text(encoding="utf-8")
        atualizado = substituir(texto, tabela, caminho)
        if atualizado != texto:
            divergentes.append(caminho.relative_to(RAIZ).as_posix())
            if not opcoes.check:
                caminho.write_text(atualizado, encoding="utf-8")
    if opcoes.check:
        notebooks = notebooks_divergentes(grupos)
        if divergentes:
            sys.stderr.write(
                f"Tabela de cobertura desatualizada em: {', '.join(divergentes)}"
                ". Rode `uv run python scripts/tabela_cobertura.py`.\n"
            )
        if notebooks:
            sys.stderr.write(
                "Tabela manual de notebook divergente em: "
                + ", ".join(caminho.relative_to(RAIZ).as_posix() for caminho in notebooks)
                + ". Corrija só as linhas dos métodos afetados.\n"
            )
        return int(bool(divergentes or notebooks))
    return 0


if __name__ == "__main__":
    sys.exit(main())
