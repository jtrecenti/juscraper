"""Gate arquitetural: grafo de camadas (DAG), ausência de ciclos e isolamento entre raspadores.

Este módulo é a fonte única da verdade das camadas de ``src/juscraper``:

- **L0 (fundações puras):** ``common/`` (helpers sem rede, sem parser de HTML e sem orquestração de coleta).
- **L1 (infraestrutura):** ``core/`` (rede, HTTP, TLS, WAF, captcha, HTML, arquivos, exceções, matriz de falhas).
- **L2 (contratos):** ``schemas/`` (modelos e tipos pydantic; depende só de L0 e de si mesmo, nunca de L1).
- **L3 (orquestração):** ``utils/`` (coleta, paginação, retomada, lotes, divisão por data, pipeline de parâmetros).
- **L4 (famílias compartilhadas):** ``courts/_*`` (``_esaj``, ``_trf``, ``_pje_api``, ``_cjsg.py``, ``_eproc.py``) e
  ``aggregators/_*``.
- **L5 (raspadores concretos):** ``courts/<tribunal>/`` e ``aggregators/<agregador>/``, isolados entre si.
- **L6 (fachada pública):** ``__init__.py``, ``courts/__init__.py`` e ``aggregators/__init__.py``; ninguém importa dela.

Regras conferidas:

1. Toda aresta (inclusive ``if TYPE_CHECKING``) respeita ``camada(alvo) <= camada(origem)``,
   e L2 (``schemas/``) não importa L1 (infraestrutura).
2. Zero ciclos de arquivo em runtime em todo o pacote.
3. Zero ciclos de arquivo, inclusive ``TYPE_CHECKING``: o módulo de download que recebe o raspador
   o tipa por um ``Protocol`` estrutural (herdeiro de ``RaspadorHTTP``), e não pela classe dele.
4. Isolamento lateral: tribunais irmãos não se importam, agregadores irmãos não se importam,
   famílias irmãs não se importam e ``courts/`` não se cruza com ``aggregators/``.
5. Functional Core nos parsers: módulos ``*parse*.py`` de ``courts/`` e ``aggregators/`` não
   importam ``*download*``, ``core/http.py``, ``core/sessao.py``, ``core/download.py`` nem clientes HTTP
   (``requests``, ``httpx``, ``curl_cffi``, ``playwright``, ``websockets``).
6. Sem módulo satélite só de constantes: o módulo sem função nem classe importado só pela
   própria unidade fragmenta a leitura, e as constantes moram em quem as usa. Fica permitido o
   módulo leve que um ``schemas`` importa (o schema não pode importar o download, ver
   ``tests/test_schemas_sem_modulo_de_pedido.py``) e o que outra unidade importa. O satélite
   pequeno com função ou classe não tem regra (o tamanho que justifica separar varia): junta-se
   por revisão.
7. Schemas leves: módulos ``*schemas*.py`` de ``courts/`` e ``aggregators/`` (L4/L5) não alcançam
   ``core/`` (L1) nem ``utils/`` (L3), direto ou por outro módulo, nem sob ``if TYPE_CHECKING``: o
   contrato da entrada depende só de ``common/``, ``schemas/`` e de módulos leves do pacote, sem lista
   de exceções.
"""

from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path

from tests._ast_do_pacote import Funcao, arvores_do_pacote, nos_da_arvore

CAMADA_FUNDACOES = 0
CAMADA_INFRA = 1
CAMADA_SCHEMAS = 2
CAMADA_ORQUESTRACAO = 3
CAMADA_FAMILIAS = 4
CAMADA_RASPADORES = 5
CAMADA_FACHADA = 6

NOMES_DAS_CAMADAS: dict[int, str] = {
    CAMADA_FUNDACOES: "L0 (fundações)",
    CAMADA_INFRA: "L1 (infraestrutura)",
    CAMADA_SCHEMAS: "L2 (schemas)",
    CAMADA_ORQUESTRACAO: "L3 (orquestração)",
    CAMADA_FAMILIAS: "L4 (famílias)",
    CAMADA_RASPADORES: "L5 (raspadores)",
    CAMADA_FACHADA: "L6 (fachada)",
}

MODULOS_L6: frozenset[str] = frozenset(
    {
        "__init__.py",
        "aggregators/__init__.py",
        "courts/__init__.py",
    }
)

CLIENTES_HTTP_PROIBIDOS_EM_PARSE: frozenset[str] = frozenset(
    {"requests", "httpx", "curl_cffi", "playwright", "websockets"}
)
MODULOS_IO_PROIBIDOS_EM_PARSE: frozenset[str] = frozenset({"core/http.py", "core/sessao.py", "core/download.py"})

_CAMADA_POR_TOPO: dict[str, int] = {
    "common": CAMADA_FUNDACOES,
    "core": CAMADA_INFRA,
    "schemas": CAMADA_SCHEMAS,
    "utils": CAMADA_ORQUESTRACAO,
}


def camada_de(rel: str) -> int:
    """Devolve o nível da camada (0 a 6) para o caminho relativo a ``src/juscraper``."""
    if rel in MODULOS_L6:
        return CAMADA_FACHADA
    topo = rel.split("/", 1)[0]
    if topo in _CAMADA_POR_TOPO:
        return _CAMADA_POR_TOPO[topo]
    if topo in {"courts", "aggregators"}:
        partes = rel.split("/")
        return CAMADA_FAMILIAS if len(partes) == 2 or partes[1].startswith("_") else CAMADA_RASPADORES
    raise ValueError(f"Módulo sem camada declarada: {rel}")


def unidade_de(rel: str) -> str:
    """Identificador da unidade de isolamento (ex.: ``courts/tjsp``, ``courts/_esaj``, ``core``)."""
    partes = rel.split("/")
    if len(partes) == 1:
        return "(raiz)"
    if partes[0] in {"courts", "aggregators"}:
        if len(partes) == 2:
            return f"{partes[0]}/{Path(partes[1]).stem}"
        return f"{partes[0]}/{partes[1]}"
    return partes[0]


def _modulo_de(rel: str) -> str:
    partes = list(Path(rel).with_suffix("").parts)
    if partes == ["__init__"]:
        return "juscraper"
    if partes[-1] == "__init__":
        partes = partes[:-1]
    return "juscraper." + ".".join(partes)


def _e_type_checking(teste: ast.expr) -> bool:
    return (isinstance(teste, ast.Name) and teste.id == "TYPE_CHECKING") or (
        isinstance(teste, ast.Attribute) and teste.attr == "TYPE_CHECKING"
    )


def _imports_com_contexto(arvore: ast.Module) -> list[tuple[ast.Import | ast.ImportFrom, bool]]:
    """Lista ``(no_import, em_type_checking)`` preservando se o import fica sob ``if TYPE_CHECKING``."""
    achados: list[tuple[ast.Import | ast.ImportFrom, bool]] = []

    def visitar(no: ast.AST, *, em_tc: bool) -> None:
        if isinstance(no, ast.Import | ast.ImportFrom):
            achados.append((no, em_tc))
            return
        if isinstance(no, ast.If):
            ramifica_tc = _e_type_checking(no.test)
            for stmt in no.body:
                visitar(stmt, em_tc=em_tc or ramifica_tc)
            for stmt in no.orelse:
                visitar(stmt, em_tc=em_tc)
            return
        for filho in ast.iter_child_nodes(no):
            visitar(filho, em_tc=em_tc)

    visitar(arvore, em_tc=False)
    return achados


def _alvos_do_import(
    rel: str,
    no: ast.Import | ast.ImportFrom,
    mod_para_rel: dict[str, str],
) -> set[str]:
    """Resolve um ``import`` ou ``from ... import ...`` para os caminhos relativos internos em ``mod_para_rel``."""
    modulo_atual = _modulo_de(rel)
    pacote_atual = modulo_atual.split(".") if rel.endswith("__init__.py") else modulo_atual.split(".")[:-1]

    candidatos: list[str] = []
    if isinstance(no, ast.Import):
        candidatos = [alias.name for alias in no.names]
    else:
        if no.level > 0:
            base_partes = pacote_atual[: len(pacote_atual) - (no.level - 1)]
            base = ".".join(base_partes + (no.module.split(".") if no.module else []))
        else:
            base = no.module or ""
        encontrou_submodulo = False
        for alias in no.names:
            sub = f"{base}.{alias.name}" if base else alias.name
            if sub in mod_para_rel:
                candidatos.append(sub)
                encontrou_submodulo = True
        if not encontrou_submodulo and base:
            candidatos.append(base)

    resolvidos: set[str] = set()
    for nome in candidatos:
        if nome in mod_para_rel:
            resolvidos.add(mod_para_rel[nome])
        elif nome.startswith("juscraper."):
            partes = nome.split(".")
            for fim in range(len(partes), 0, -1):
                prefixo = ".".join(partes[:fim])
                if prefixo in mod_para_rel:
                    resolvidos.add(mod_para_rel[prefixo])
                    break
    resolvidos.discard(rel)
    return resolvidos


def _extrair_arestas(arvores: dict[str, ast.Module]) -> list[tuple[str, str, bool]]:
    """Devolve todas as arestas ``(origem, destino, em_type_checking)`` internas do grafo."""
    mod_para_rel = {_modulo_de(rel): rel for rel in arvores}
    arestas: list[tuple[str, str, bool]] = []
    for rel, arvore in sorted(arvores.items()):
        vistos: dict[str, bool] = {}
        for no, em_tc in _imports_com_contexto(arvore):
            for alvo in _alvos_do_import(rel, no, mod_para_rel):
                # Se existe import em runtime E em TYPE_CHECKING, conta como runtime (em_tc=False).
                vistos[alvo] = vistos.get(alvo, True) and em_tc
        for alvo, em_tc in sorted(vistos.items()):
            arestas.append((rel, alvo, em_tc))
    return arestas


def _sccs(adj: dict[str, set[str]]) -> list[list[str]]:
    """Componentes fortemente conexos com 2 ou mais nós (Tarjan)."""
    indice = 0
    pilha: list[str] = []
    na_pilha: set[str] = set()
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    ciclos: list[list[str]] = []

    def visitar(v: str) -> None:
        nonlocal indice
        indices[v] = lowlink[v] = indice
        indice += 1
        pilha.append(v)
        na_pilha.add(v)
        for w in sorted(adj.get(v, ())):
            if w not in indices:
                visitar(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in na_pilha:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = pilha.pop()
                na_pilha.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                ciclos.append(sorted(comp))

    for no in sorted(adj):
        if no not in indices:
            visitar(no)
    return ciclos


def _ciclos_em_runtime(arvores: dict[str, ast.Module]) -> list[list[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    for origem, destino, em_tc in _extrair_arestas(arvores):
        if not em_tc:
            adj[origem].add(destino)
    return _sccs(adj)


def _ciclos_com_type_checking(arvores: dict[str, ast.Module]) -> list[list[str]]:
    """Os ciclos de arquivo considerando todo o grafo (inclusive ``TYPE_CHECKING``)."""
    adj: dict[str, set[str]] = defaultdict(set)
    for origem, destino, _ in _extrair_arestas(arvores):
        adj[origem].add(destino)
    return _sccs(adj)


def _e_modulo_de_raspador(rel: str, papel: str) -> bool:
    """``rel`` é um módulo ``*<papel>*.py`` (``parse``, ``schemas``) de ``courts/`` ou ``aggregators/``."""
    topo = rel.split("/", 1)[0]
    return topo in {"courts", "aggregators"} and papel in Path(rel).stem


def _externos_do_import(no: ast.Import | ast.ImportFrom) -> set[str]:
    if isinstance(no, ast.Import):
        return {alias.name.split(".", 1)[0] for alias in no.names}
    if no.level == 0 and no.module:
        return {no.module.split(".", 1)[0]}
    return set()


def _violacoes_parser_com_io(arvores: dict[str, ast.Module]) -> list[str]:
    """As importações de HTTP ou download nos módulos ``*parse*.py`` de raspadores, como ``origem -> alvo``."""
    violacoes: list[str] = []

    mod_para_rel = {_modulo_de(rel): rel for rel in arvores}
    for rel, arvore in sorted(arvores.items()):
        if not _e_modulo_de_raspador(rel, "parse"):
            continue
        alvos_proibidos: set[str] = set()
        for no, _ in _imports_com_contexto(arvore):
            for ext in _externos_do_import(no):
                if ext in CLIENTES_HTTP_PROIBIDOS_EM_PARSE:
                    alvos_proibidos.add(ext)
            for alvo in _alvos_do_import(rel, no, mod_para_rel):
                if alvo in MODULOS_IO_PROIBIDOS_EM_PARSE or "download" in Path(alvo).stem:
                    alvos_proibidos.add(alvo)
        violacoes.extend(f"{rel} -> {alvo}" for alvo in sorted(alvos_proibidos))
    return violacoes


def _violacoes_schema_pesado(arvores: dict[str, ast.Module]) -> list[str]:
    """Os ``*schemas*.py`` de L4/L5 que alcançam ``core/`` ou ``utils/``, direto ou por outro módulo de L4/L5.

    Cada violação sai como ``schema -> alvo``, com o caminho quando passa por outro módulo.
    """
    adj: dict[str, set[str]] = defaultdict(set)
    for origem, destino, _ in _extrair_arestas(arvores):
        adj[origem].add(destino)
    violacoes: list[str] = []
    for schema in sorted(rel for rel in arvores if _e_modulo_de_raspador(rel, "schemas")):
        caminho: dict[str, list[str]] = {schema: [schema]}
        pendentes = [schema]
        while pendentes:
            atual = pendentes.pop()
            for alvo in sorted(adj.get(atual, ())):
                if alvo in caminho:
                    continue
                caminho[alvo] = [*caminho[atual], alvo]
                if camada_de(alvo) in {CAMADA_INFRA, CAMADA_ORQUESTRACAO}:
                    violacoes.append(" -> ".join(caminho[alvo]))
                elif camada_de(alvo) in {CAMADA_FAMILIAS, CAMADA_RASPADORES}:
                    # ``common/`` e ``schemas/`` já não alcançam L1 nem L3 pela regra 1.
                    pendentes.append(alvo)
    return violacoes


def _violacoes_de_camada(arvores: dict[str, ast.Module]) -> list[str]:
    """Devolve as inversões de camada (e ``schemas/`` importando L1) encontradas."""
    violacoes: list[str] = []

    for origem, destino, em_tc in _extrair_arestas(arvores):
        co, cd = camada_de(origem), camada_de(destino)
        inversao = cd > co
        schema_em_infra = co == CAMADA_SCHEMAS and cd == CAMADA_INFRA
        if not (inversao or schema_em_infra):
            continue
        tipo = "TYPE_CHECKING" if em_tc else "runtime"
        violacoes.append(
            f"{origem} [{NOMES_DAS_CAMADAS[co]}] -> {destino} [{NOMES_DAS_CAMADAS[cd]}] ({tipo})"
        )

    return violacoes


def _violacoes_de_isolamento(arvores: dict[str, ast.Module]) -> list[str]:
    """Proíbe imports entre raspadores irmãos, entre famílias irmãs e entre ``courts/`` e ``aggregators/``."""
    violacoes: list[str] = []
    for origem, destino, em_tc in _extrair_arestas(arvores):
        co, cd = camada_de(origem), camada_de(destino)
        if co not in {CAMADA_FAMILIAS, CAMADA_RASPADORES} or cd not in {CAMADA_FAMILIAS, CAMADA_RASPADORES}:
            continue
        topo_o, topo_d = origem.split("/", 1)[0], destino.split("/", 1)[0]
        uo, ud = unidade_de(origem), unidade_de(destino)
        if uo == ud:
            continue
        # Único cruzamento permitido: raspador concreto (L5) -> família compartilhada (L4) do mesmo lado.
        if co == CAMADA_RASPADORES and cd == CAMADA_FAMILIAS and topo_o == topo_d:
            continue
        tipo = "TYPE_CHECKING" if em_tc else "runtime"
        violacoes.append(f"{origem} ({uo}) -> {destino} ({ud}) ({tipo})")
    return violacoes


def _satelites_so_de_constantes(arvores: dict[str, ast.Module]) -> list[str]:
    """Módulos sem função nem classe importados só pela própria unidade, e por nenhum ``schemas``.

    ``__init__.py`` fica de fora: é o pacote, e não um satélite.
    """
    importadores: defaultdict[str, set[str]] = defaultdict(set)
    for origem, destino, _ in _extrair_arestas(arvores):
        importadores[destino].add(origem)
    return [
        f"{rel} <- {', '.join(sorted(importadores[rel]))}"
        for rel, arvore in sorted(arvores.items())
        if not rel.endswith("__init__.py")
        and importadores[rel]
        and all(unidade_de(origem) == unidade_de(rel) for origem in importadores[rel])
        and not any("schemas" in Path(origem).stem for origem in importadores[rel])
        and not any(isinstance(no, Funcao | ast.ClassDef) for no in nos_da_arvore(arvore))
    ]


def test_sem_ciclos_de_arquivo_em_runtime() -> None:
    ciclos = _ciclos_em_runtime(arvores_do_pacote())
    assert not ciclos, "Ciclos de import em runtime encontrados:\n" + "\n".join(
        " <-> ".join(ciclo) for ciclo in ciclos
    )


def test_sem_ciclos_de_arquivo_inclusive_type_checking() -> None:
    ciclos = _ciclos_com_type_checking(arvores_do_pacote())
    assert not ciclos, (
        "Ciclos de arquivo encontrados (inclusive TYPE_CHECKING); quebre com Protocol ou extraindo constantes:\n"
        + "\n".join(" <-> ".join(ciclo) for ciclo in ciclos)
    )


def test_parsers_sem_http_ou_download() -> None:
    violacoes = _violacoes_parser_com_io(arvores_do_pacote())
    assert not violacoes, (
        "Módulo *parse*.py importa HTTP ou download (Functional Core: mova o pedido para download/client):\n"
        + "\n".join(violacoes)
    )


def test_schemas_de_raspador_sem_core_nem_utils() -> None:
    violacoes = _violacoes_schema_pesado(arvores_do_pacote())
    assert not violacoes, (
        "Schema de raspador importa core/ ou utils/; o contrato da entrada vem de common/ ou schemas/ "
        "(mova o helper puro para lá):\n" + "\n".join(violacoes)
    )


def test_camadas_sem_inversao() -> None:
    violacoes = _violacoes_de_camada(arvores_do_pacote())
    assert not violacoes, (
        "Inversão de camada (ou schemas/ importando infraestrutura L1); "
        "extraia o contrato/helper para L0 ou L2, ou inverta com Protocol:\n" + "\n".join(violacoes)
    )


def test_isolamento_entre_unidades() -> None:
    violacoes = _violacoes_de_isolamento(arvores_do_pacote())
    assert not violacoes, (
        "Acoplamento lateral proibido entre raspadores ou famílias (extraia para core/, utils/ ou _familia/):\n"
        + "\n".join(violacoes)
    )


def test_sem_satelite_so_de_constantes() -> None:
    satelites = _satelites_so_de_constantes(arvores_do_pacote())
    assert not satelites, (
        "Módulo só de constantes importado só pela própria unidade; mova as constantes para quem as usa "
        "(se um importador importa o outro, para o importado):\n"
        + "\n".join(satelites)
    )


def test_gate_pega_satelite_so_de_constantes() -> None:
    """Prova do vermelho: reprova o satélite da própria unidade; o do schema, o de outra unidade e o com função, não."""
    ficticias = {
        "courts/trf9/client.py": ast.parse(
            "from .constantes import A\nfrom .do_schema import B\nfrom .._familia.constantes import C\n"
        ),
        "courts/trf9/cjsg_download.py": ast.parse("from .constantes import A\nfrom .funcoes import f\n"),
        "courts/trf9/constantes.py": ast.parse("A = 1\n"),
        "courts/trf9/do_schema.py": ast.parse("B = 2\n"),
        "courts/trf9/schemas.py": ast.parse("from .do_schema import B\n"),
        "courts/trf9/funcoes.py": ast.parse("def f():\n    return 1\n"),
        "courts/trf9/__init__.py": ast.parse("X = 1\n"),
        "courts/__init__.py": ast.parse("from .trf9 import X\n"),
        "courts/_familia/constantes.py": ast.parse("C = 3\n"),
    }
    assert _satelites_so_de_constantes(ficticias) == [
        "courts/trf9/constantes.py <- courts/trf9/cjsg_download.py, courts/trf9/client.py"
    ]


def test_gate_pega_inversoes_ciclos_e_acoplamento_lateral() -> None:
    """Prova do vermelho: confirma que o gate falha fechado para cada classe de violação."""
    ficticias = {
        "__init__.py": ast.parse(
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from juscraper.courts.tjsp.client import A\n"
        ),
        "common/avisos.py": ast.parse("from juscraper.core.http import RequestFn\n"),
        "core/http.py": ast.parse("from juscraper import __version__\n"),
        "core/failures.py": ast.parse(
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from juscraper.utils.pagination.retomada import R\n"
        ),
        "utils/pagination/retomada.py": ast.parse("from juscraper.core.failures import X\n"),
        "schemas/types.py": ast.parse("from juscraper.core.http import Y\n"),
        "courts/stf/schemas.py": ast.parse("from .download import LIMITE\n"),
        "courts/trf3/cjsg_schemas.py": ast.parse(
            "from ...utils.params import informado\n"
            "from ...common.avisos import avisar\n"
            "from typing import TYPE_CHECKING\n"
            "if TYPE_CHECKING:\n"
            "    from juscraper.core.http import Y\n"
        ),
        "courts/trf3/schemas.py": ast.parse("from ...common.avisos import avisar\n"),
        "courts/trf6/schemas.py": ast.parse("from .constantes import LIMITE\n"),
        "courts/trf6/constantes.py": ast.parse("from ...utils.params import x\n"),
        "utils/params.py": ast.parse(""),
        "courts/stf/download.py": ast.parse(
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .schemas import S\n"
        ),
        "courts/tjpr/parse.py": ast.parse(
            "import requests\nfrom juscraper.core.http import RequestFn\nfrom .download import x\n"
        ),
        "courts/tjpr/download.py": ast.parse(
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from .client import TJPR\n"
        ),
        "courts/tjpr/client.py": ast.parse("from .download import x\n"),
        "courts/tjsp/client.py": ast.parse(
            "from juscraper.courts.tjba.client import B\n"
            "from juscraper.aggregators.datajud.client import D\n"
        ),
        "courts/tjba/client.py": ast.parse("from juscraper.courts.tjsp.client import A\n"),
        "courts/_esaj/base.py": ast.parse("from juscraper.courts._trf.base import T\n"),
        "courts/_trf/base.py": ast.parse(""),
        "aggregators/datajud/client.py": ast.parse(""),
    }

    assert _ciclos_em_runtime(ficticias) == [["courts/tjba/client.py", "courts/tjsp/client.py"]]

    ciclos_tc = _ciclos_com_type_checking(ficticias)
    assert ["core/failures.py", "utils/pagination/retomada.py"] in ciclos_tc
    assert ["courts/stf/download.py", "courts/stf/schemas.py"] in ciclos_tc
    assert ["courts/tjpr/client.py", "courts/tjpr/download.py"] in ciclos_tc

    assert _violacoes_parser_com_io(ficticias) == [
        "courts/tjpr/parse.py -> core/http.py",
        "courts/tjpr/parse.py -> courts/tjpr/download.py",
        "courts/tjpr/parse.py -> requests",
    ]

    assert _violacoes_schema_pesado(ficticias) == [
        "courts/trf3/cjsg_schemas.py -> core/http.py",
        "courts/trf3/cjsg_schemas.py -> utils/params.py",
        "courts/trf6/schemas.py -> courts/trf6/constantes.py -> utils/params.py",
    ]

    violacoes = _violacoes_de_camada(ficticias)
    assert any("common/avisos.py" in v and "core/http.py" in v for v in violacoes)
    assert any("core/http.py" in v and "__init__.py" in v for v in violacoes)
    assert any("core/failures.py" in v and "utils/pagination/retomada.py" in v for v in violacoes)
    assert any("schemas/types.py" in v and "core/http.py" in v for v in violacoes)

    laterais = _violacoes_de_isolamento(ficticias)
    assert any("courts/tjsp/client.py" in v and "courts/tjba/client.py" in v for v in laterais)
    assert any("courts/tjsp/client.py" in v and "aggregators/datajud/client.py" in v for v in laterais)
    assert any("courts/_esaj/base.py" in v and "courts/_trf/base.py" in v for v in laterais)
