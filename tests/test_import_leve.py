"""Gate de custo de importação (*import bleed*) do pacote, dos schemas e dos módulos L0.

Cada teste roda um subprocesso Python limpo e confere ``sys.modules`` depois do
``import``:

- ``import juscraper`` e ``import juscraper.aggregators`` não podem puxar
  dependências pesadas nem nenhum raspador (``.client``).
- ``import juscraper.schemas`` e os módulos ``MODULOS_L0`` de
  ``tests/_grafo_de_camadas.py`` seguem uma catraca explícita: qualquer
  dependência pesada nova reprova, e remover uma dependência do orçamento sem
  apertar a tabela aqui também reprova (para a Fase 2 travar o ganho ao
  eliminar ``EXCECOES_DE_CAMADA``).
"""

from __future__ import annotations

import functools
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

import juscraper
from juscraper import aggregators
from tests._grafo_de_camadas import MODULOS_L0

DEPENDENCIAS_PESADAS: frozenset[str] = frozenset(
    {
        "lxml",
        "cssselect",
        "pandas",
        "numpy",
        "requests",
        "urllib3",
        "pydantic",
        "tqdm",
        "jwt",
        "playwright",
        "curl_cffi",
    }
)

# Catraca de `import juscraper.schemas`: quando a Fase 2 remover
# `EXCECOES_DE_CAMADA` (desacoplando `schemas/` de `utils/pagination/__init__.py`
# e `utils/params.py`), o teste passa a exigir a retirada das entradas eliminadas.
ORCAMENTO_SCHEMAS: dict[str, str] = {
    "pydantic": "permanente: schemas/ define modelos pydantic da API pública",
    "pandas": "schemas/lote.py (NAO_SAO_COLECAO e assinatura com DataFrame) e transitivo de utils/params.py",
    "numpy": "schemas/types.py (rejeita np.bool_) e transitivo do pandas",
    "lxml": "Fase 2: transitivo de utils/pagination/__init__.py -> core/html.py",
    "cssselect": "Fase 2: transitivo de utils/pagination/__init__.py -> core/html.py",
    "requests": "Fase 2: transitivo de utils/pagination/__init__.py -> core/failures.py -> core/exceptions.py",
    "urllib3": "Fase 2: transitivo do requests",
    "tqdm": "Fase 2: transitivo de utils/pagination/__init__.py -> utils/pagination/laco.py",
}

# Python executa `utils/pagination/__init__.py` antes de qualquer submódulo do pacote.
# Na Fase 2, ao desmontar o barrel ou mover os módulos L0, estas entradas devem sair.
_PESADAS_BARREL_PAGINATION: frozenset[str] = frozenset(
    {
        "cssselect",
        "lxml",
        "numpy",
        "pandas",
        "requests",
        "tqdm",
        "urllib3",
    }
)

# Catraca dos módulos L0 (`MODULOS_L0`): qualquer módulo L0 fora deste mapa tem orçamento vazio.
ORCAMENTO_L0: dict[str, frozenset[str]] = {
    # CredencialRecusadaError herda requests.HTTPError e PrazoTotalEsgotadoError herda requests.Timeout.
    "core/exceptions.py": frozenset({"requests", "urllib3"}),
    "utils/pagination/_identidade.py": _PESADAS_BARREL_PAGINATION,
    "utils/pagination/chamada.py": _PESADAS_BARREL_PAGINATION,
    "utils/pagination/selecao.py": _PESADAS_BARREL_PAGINATION,
}


def _importar(codigo: str) -> set[str]:
    """Devolve os módulos presentes após executar o import em um interpretador novo."""
    script = f"import sys; antes = set(sys.modules); {codigo}; print(' '.join(sys.modules.keys() - antes))"
    resultado = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, encoding="utf-8", check=True,
    )
    return set(resultado.stdout.split())


def _modulo_l0(rel: str) -> str:
    caminho = Path(rel).with_suffix("")
    if caminho.name == "__init__":
        caminho = caminho.parent
    return "juscraper." + ".".join(caminho.parts)


_L0_ORCAMENTO_VAZIO: tuple[str, ...] = tuple(
    _modulo_l0(rel) for rel in sorted(MODULOS_L0) if not ORCAMENTO_L0.get(rel)
)


@functools.lru_cache(maxsize=1)
def _carregados_l0_vazios() -> set[str]:
    """Importa todos os L0 de orçamento vazio num só subprocesso; se a união for limpa, cada um é limpo."""
    imports = "; ".join(f"import {modulo}" for modulo in _L0_ORCAMENTO_VAZIO)
    return _importar(imports)


def _conferir_orcamento(modulo: str, esperadas: frozenset[str], carregados: set[str] | None = None) -> None:
    if carregados is None:
        carregados = _importar(f"import {modulo}")
    clientes = {m for m in carregados if m.startswith("juscraper.") and m.endswith(".client")}
    assert not clientes, f"{modulo} carregou raspadores: {clientes}"
    pesadas = {m.partition(".")[0] for m in carregados} & DEPENDENCIAS_PESADAS
    assert not pesadas - esperadas, f"{modulo} passou a carregar {pesadas - esperadas}"
    assert not esperadas - pesadas, f"Retire {esperadas - pesadas} do orçamento de {modulo}"


@pytest.mark.parametrize("modulo", ["juscraper", "juscraper.aggregators"])
def test_import_leve(modulo: str) -> None:
    carregados = _importar(f"import {modulo}")
    assert "importlib.metadata" not in carregados
    assert not {m for m in carregados if m.endswith(".client")}
    assert not {m.partition(".")[0] for m in carregados} & DEPENDENCIAS_PESADAS
    assert {m for m in carregados if m.startswith("juscraper.")} == {modulo} - {"juscraper"}


def test_versao_sob_demanda() -> None:
    assert "__version__" in dir(juscraper)
    assert juscraper.__version__ == version("juscraper")
    assert juscraper.version is version
    assert not hasattr(juscraper, "atributo_inexistente")


@pytest.mark.parametrize(("nome", "sigla"), [("DatajudScraper", "datajud"), ("JusbrScraper", "jusbr")])
def test_exporta_apenas_o_agregador_pedido(nome: str, sigla: str) -> None:
    cliente = f"juscraper.aggregators.{sigla}.client"
    carregados = _importar(f"from juscraper.aggregators import {nome}")
    assert {m for m in carregados if m.startswith("juscraper.") and m.endswith(".client")} == {cliente}
    classe = getattr(aggregators, nome)
    assert (classe.__module__, classe.__name__) == (cliente, nome)


def test_api_dos_agregadores() -> None:
    assert aggregators.__all__ == ["DatajudScraper", "JusbrScraper"]
    assert set(aggregators.__all__) <= set(dir(aggregators))
    nome = "NaoExiste"
    with pytest.raises(AttributeError, match=nome):
        getattr(aggregators, nome)


def test_import_schemas() -> None:
    _conferir_orcamento("juscraper.schemas", frozenset(ORCAMENTO_SCHEMAS))


@pytest.mark.parametrize("rel", sorted(MODULOS_L0))
def test_import_modulo_l0(rel: str) -> None:
    modulo = _modulo_l0(rel)
    esperadas = ORCAMENTO_L0.get(rel, frozenset())
    if not esperadas:
        uniao = _carregados_l0_vazios()
        clientes = {m for m in uniao if m.startswith("juscraper.") and m.endswith(".client")}
        pesadas = {m.partition(".")[0] for m in uniao} & DEPENDENCIAS_PESADAS
        if not clientes and not pesadas:
            return
    _conferir_orcamento(modulo, esperadas)


def test_orcamento_l0_so_lista_modulos_l0() -> None:
    assert set(ORCAMENTO_L0) <= MODULOS_L0
