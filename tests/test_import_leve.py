"""Gate de custo de importação (*import bleed*) do pacote, dos schemas e dos módulos L0.

Cada teste roda um subprocesso Python limpo e confere ``sys.modules`` depois do
``import``:

- ``import juscraper`` e ``import juscraper.aggregators`` não podem puxar
  dependências pesadas nem nenhum raspador (``.client``).
- ``import juscraper.schemas`` segue uma catraca explícita de dependências
  pesadas (apenas ``pydantic``); qualquer nova dependência pesada reprova,
  assim como manter uma já eliminada.
- ``juscraper.scraper(sigla)`` não carrega o ``pandas``, o ``numpy``, o ``lxml``,
  o ``cssselect`` nem o ``tqdm``; nos raspadores já migrados (``comunica_cnj``,
  ``datajud``, ``falcao``, ``stf``, ``stm``, ``tjba``, ``tjdft``, ``tjes``,
  ``tjgo``, ``tjmg``, ``tjpb``, ``tjpe``, ``tjpi``, ``tjpr``, ``tjrj``, ``tjrn``,
  ``tjro``, ``tjrr``, ``tjrs``, ``tjto``, ``trf1``, ``trf3``, ``trf5``, ``trf6``,
  ``tse`` e toda a família eSAJ), a criação também não carrega ``requests``,
  ``urllib3``, ``pydantic``, ``jwt``, ``websockets`` nem ``importlib.metadata``.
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
        "websockets",
    }
)

# Catraca de `import juscraper.schemas`: só dependências inerentes aos contratos.
ORCAMENTO_SCHEMAS: dict[str, str] = {
    "pydantic": "permanente: schemas/ define modelos pydantic da API pública",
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


_RASPADORES_SEM_PESADAS: tuple[str, ...] = (
    "cnj",
    "comunica_cnj",
    "datajud",
    "falcao",
    "stf",
    "stm",
    "tjac",
    "tjal",
    "tjam",
    "tjba",
    "tjce",
    "tjdft",
    "tjes",
    "tjgo",
    "tjmg",
    "tjms",
    "tjpb",
    "tjpe",
    "tjpi",
    "tjpr",
    "tjrj",
    "tjrn",
    "tjro",
    "tjrr",
    "tjrs",
    "tjsp",
    "tjto",
    "trf1",
    "trf3",
    "trf5",
    "trf6",
    "tse",
)
_PESADAS_SEMPRE_ADIADAS: frozenset[str] = frozenset({"pandas", "numpy", "lxml", "cssselect", "tqdm"})


def _pesadas_na_criacao(siglas: Iterable[str]) -> set[str]:
    """Dependências pesadas (e ``importlib.metadata``) carregadas ao criar ``siglas`` num processo novo."""
    criacoes = "; ".join(f"juscraper.scraper({sigla!r})" for sigla in siglas)
    carregados = _importar(f"import juscraper; {criacoes}")
    pesadas = _clientes_e_pesadas(carregados)[1]
    return pesadas | ({"importlib.metadata"} if "importlib.metadata" in carregados else set())


def test_criar_raspador_nao_carrega_o_pandas() -> None:
    siglas = sorted(juscraper._SCRAPERS)  # noqa: SLF001 - não há lista pública das siglas
    # Com a união das criações limpa, cada uma é limpa; o processo por sigla só roda para nomear a culpada.
    if _pesadas_na_criacao(siglas) & _PESADAS_SEMPRE_ADIADAS:
        culpadas = {
            sigla: sorted(pesadas)
            for sigla in siglas
            if (pesadas := _pesadas_na_criacao([sigla]) & _PESADAS_SEMPRE_ADIADAS)
        }
        pytest.fail(
            f"a criação carrega dependência adiada ({sorted(_PESADAS_SEMPRE_ADIADAS)}): {culpadas}; "
            "importe-as de juscraper.common.sob_demanda"
        )


def test_criar_raspador_migrado_nao_carrega_pesadas() -> None:
    if _pesadas_na_criacao(_RASPADORES_SEM_PESADAS):
        culpadas = {
            sigla: sorted(pesadas)
            for sigla in _RASPADORES_SEM_PESADAS
            if (pesadas := _pesadas_na_criacao([sigla]))
        }
        pytest.fail(f"a criação do raspador migrado carregou dependência pesada ou importlib.metadata: {culpadas}")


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


def test_pandas_sob_demanda_e_o_proprio_pandas() -> None:
    assert sob_demanda.pd.DataFrame is pandas.DataFrame
    assert sob_demanda.np.integer is numpy.integer
    nome = "atributo_inexistente"
    with pytest.raises(AttributeError, match=nome):
        getattr(sob_demanda.pd, nome)


def test_barra_desligada_nao_carrega_tqdm() -> None:
    carregados = _importar(
        "from juscraper.common.sob_demanda import tqdm, tqdm_auto; "
        "assert list(tqdm([1, 2], disable=True)) == [1, 2]; "
        "bar = tqdm_auto(total=2, disable=True); "
        "bar.update(1); bar.set_description('x'); bar.set_postfix(a=1); bar.close(); "
        "assert list(bar) == []"
    )
    assert "tqdm" not in {m.partition(".")[0] for m in carregados}


def test_descritores_sob_demanda_fixam_na_classe_declarante() -> None:
    chamadas = 0

    def fabricar() -> dict[str, int]:
        nonlocal chamadas
        chamadas += 1
        return {"n": chamadas}

    class Base:
        valor = sob_demanda.valor_sob_demanda(fabricar)
        escopo = sob_demanda.atributo_sob_demanda("juscraper.common.escopo:EscopoDoCjsg")

    class Filha(Base):
        pass

    assert Filha().valor == {"n": 1}
    assert Base.valor == {"n": 1}
    assert chamadas == 1
    assert Filha.escopo.__name__ == "EscopoDoCjsg"
    assert Base.escopo is Filha.escopo


@pytest.mark.parametrize("rel", MODULOS_L0)
def test_import_modulo_l0(rel: str) -> None:
    # O orçamento de L0 é vazio: com a união dos imports limpa, cada módulo é limpo.
    if _clientes_e_pesadas(_carregados_l0()) != (set(), set()):
        _conferir_orcamento(_modulo_l0(rel), frozenset())
