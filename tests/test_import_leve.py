"""Gate de custo de importação (*import bleed*) do pacote, dos schemas e dos módulos L0.

Cada teste roda um subprocesso Python limpo e confere ``sys.modules`` depois do
``import``:

- ``import juscraper`` e ``import juscraper.aggregators`` não podem puxar
  dependências pesadas nem nenhum raspador (``.client``).
- ``import juscraper.schemas`` segue uma catraca explícita de dependências
  pesadas (apenas ``pydantic``); qualquer nova dependência pesada reprova,
  assim como manter uma já eliminada.
- ``juscraper.scraper(sigla)`` não carrega o ``pandas`` nem o ``numpy``, que
  ``juscraper.common.sob_demanda`` traz no primeiro uso; as siglas de
  ``COM_PANDAS_NA_CRIACAO`` ainda carregam, e a lista só diminui.
- Todos os módulos L0 (``src/juscraper/common/``) têm orçamento vazio: zero
  dependências pesadas no import.
"""

from __future__ import annotations

import functools
import subprocess
import sys
from collections.abc import Iterable
from importlib.metadata import version
from pathlib import Path

import numpy
import pandas
import pytest

import juscraper
from juscraper import aggregators
from juscraper.common import sob_demanda
from tests._ast_do_pacote import arquivos_do_pacote

MODULOS_L0: tuple[str, ...] = tuple(rel for _, rel in arquivos_do_pacote() if rel.startswith("common/"))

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

# Catraca de `import juscraper.schemas`: só dependências inerentes aos contratos.
ORCAMENTO_SCHEMAS: dict[str, str] = {
    "pydantic": "permanente: schemas/ define modelos pydantic da API pública",
}

_IMPORT_DIRETO = "os módulos do raspador importam o pandas direto, e não por common/sob_demanda.py"
#: Raspadores que ainda carregam o pandas na criação. A lista só diminui.
COM_PANDAS_NA_CRIACAO: dict[str, str] = dict.fromkeys(
    ("tjmg", "tjmt", "tjpa", "tjpe", "tjpi", "tjrn", "trf6"), _IMPORT_DIRETO
)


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


_L0_MODULOS: tuple[str, ...] = tuple(_modulo_l0(rel) for rel in MODULOS_L0)


@functools.lru_cache(maxsize=1)
def _carregados_l0() -> set[str]:
    """Importa todos os módulos L0 num só subprocesso; se a união for limpa, cada um é limpo."""
    imports = "; ".join(f"import {modulo}" for modulo in _L0_MODULOS)
    return _importar(imports)


def _clientes_e_pesadas(carregados: set[str]) -> tuple[set[str], set[str]]:
    """Os raspadores e as dependências pesadas entre os módulos ``carregados``."""
    clientes = {m for m in carregados if m.startswith("juscraper.") and m.endswith(".client")}
    return clientes, {m.partition(".")[0] for m in carregados} & DEPENDENCIAS_PESADAS


def _conferir_orcamento(modulo: str, esperadas: frozenset[str]) -> None:
    clientes, pesadas = _clientes_e_pesadas(_importar(f"import {modulo}"))
    assert not clientes, f"{modulo} carregou raspadores: {clientes}"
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


def _criar(siglas: Iterable[str]) -> set[str]:
    """O ``pandas`` e o ``numpy`` que a criação dos raspadores ``siglas``, num processo novo, carregou."""
    criacoes = "; ".join(f"juscraper.scraper({sigla!r})" for sigla in siglas)
    return _clientes_e_pesadas(_importar(f"import juscraper; {criacoes}"))[1] & {"pandas", "numpy"}


def test_criar_raspador_nao_carrega_o_pandas() -> None:
    siglas = juscraper._SCRAPERS.keys()  # noqa: SLF001 - não há lista pública das siglas
    leves = sorted(siglas - COM_PANDAS_NA_CRIACAO)
    # Com a união das criações limpa, cada uma é limpa; o processo por sigla só roda para nomear a culpada.
    if _criar(leves):
        culpadas = [sigla for sigla in leves if _criar([sigla])]
        pytest.fail(f"a criação carrega o pandas ou o numpy: {culpadas}; importe-os de juscraper.common.sob_demanda")


def test_validar_a_busca_nao_carrega_o_pandas() -> None:
    # O caminho dos ``*_download``: conferir se o valor é do numpy não pode carregar o numpy.
    carregados = _importar(
        "from juscraper.courts.tjrj.schemas import InputCJSGTJRJ; InputCJSGTJRJ(pesquisa='x', ano_inicio=2024); "
        "from juscraper.courts.stm.schemas import InputMovimentacoesSTM; "
        "InputMovimentacoesSTM(id_processo=['1'])"
    )
    assert not _clientes_e_pesadas(carregados)[1] & {"pandas", "numpy"}


def test_tipos_carregados(monkeypatch: pytest.MonkeyPatch) -> None:
    assert sob_demanda.tipos_carregados("numpy", "bool_") == (numpy.bool_,)
    assert sob_demanda.tipos_carregados("numpy", "inexistente") == ()
    monkeypatch.delitem(sys.modules, "numpy")
    assert sob_demanda.tipos_carregados("numpy", "bool_") == ()


@pytest.mark.parametrize("sigla", COM_PANDAS_NA_CRIACAO)
def test_excecao_ainda_carrega_o_pandas(sigla: str) -> None:
    assert _criar([sigla]), f"tire {sigla} de COM_PANDAS_NA_CRIACAO: a criação já não carrega o pandas"


def test_pandas_sob_demanda_e_o_proprio_pandas() -> None:
    assert sob_demanda.pd.DataFrame is pandas.DataFrame
    assert sob_demanda.np.integer is numpy.integer
    nome = "atributo_inexistente"
    with pytest.raises(AttributeError, match=nome):
        getattr(sob_demanda.pd, nome)


@pytest.mark.parametrize("rel", MODULOS_L0)
def test_import_modulo_l0(rel: str) -> None:
    # O orçamento de L0 é vazio: com a união dos imports limpa, cada módulo é limpo.
    if _clientes_e_pesadas(_carregados_l0()) != (set(), set()):
        _conferir_orcamento(_modulo_l0(rel), frozenset())
