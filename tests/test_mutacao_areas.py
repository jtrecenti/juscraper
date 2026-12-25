"""Gate: os testes e os ``fora`` das áreas de ``scripts/mutacao.py`` existem.

O ``--deselect`` de um nó que não existe passa calado: o teste renomeado volta a rodar na área e, se lê o
fonte, trava a rodada antes do primeiro mutante (``failed to collect stats``). O arquivo que saiu de
``testes`` tira da área os mutantes que só ele matava. O id de parametrização (``[...]``) não é conferido.

Toda área que muta raspador de tribunal roda ``TESTES_COMUNS_TRIBUNAIS`` inteira (``_area_de_tribunal`` monta), sem
tirar nó dela pelo ``fora``: sem um contrato comum, a área mede menos do que a suíte confere, e a cópia do contrato em
``tests/<sigla>/`` volta a parecer necessária. O gate fica num ``*_gates.py``, que o script ignora em toda área; o
``fora`` que aponta para um deles sobra.
"""

import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests._ast_do_pacote import arvore_do_teste, nomes_do_modulo
from tests._saidas_guardadas import VARIAVEL_DA_MUTACAO
from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]
MUTACAO = carregar_script("mutacao_areas", RAIZ / "scripts" / "mutacao.py")


def _existe(caminho: str) -> bool:
    """``caminho`` é um arquivo ou diretório da raiz, ou ``arquivo::nome`` com o nome no nível do módulo."""
    arquivo, _, no = caminho.partition("::")
    if not (RAIZ / arquivo).exists():
        return False
    return not no or no.split("[", 1)[0] in nomes_do_modulo(arvore_do_teste(arquivo.removeprefix("tests/")))


def test_todo_teste_e_todo_fora_das_areas_existe():
    ausentes = [
        f"{nome}.{chave}: {caminho}"
        for nome, area in MUTACAO.AREAS.items()
        for chave in ("testes", "fora")
        for caminho in area[chave]
        if not _existe(caminho)
    ]

    assert ausentes == []


def test_existe_reprova_arquivo_e_no_que_sairam():
    assert _existe("tests/test_mutacao_areas.py")
    assert _existe("tests/test_mutacao_areas.py::test_todo_teste_e_todo_fora_das_areas_existe")
    assert _existe("tests/test_mutacao_areas.py::test_existe_reprova_arquivo_e_no_que_sairam[parametro]")
    assert not _existe("tests/nao_existe.py")
    assert not _existe("tests/test_mutacao_areas.py::test_que_saiu")


def test_toda_area_de_tribunal_roda_os_testes_comuns():
    comuns = set(MUTACAO.TESTES_COMUNS_TRIBUNAIS)

    faltas = {}
    for nome, area in MUTACAO.AREAS.items():
        if not any(caminho.startswith("src/juscraper/courts/") for caminho in area["mutar"]):
            continue
        tirados = [no for no in area["fora"] if no.startswith(tuple(comuns))]
        falta = {
            "comuns que não roda": sorted(comuns - set(area["testes"])),
            "comuns tirados pelo fora": sorted(tirados),
        }
        if any(falta.values()):
            faltas[nome] = falta

    assert faltas == {}, "Monte a área de tribunal com _area_de_tribunal e não tire contrato comum pelo fora."


def test_nenhuma_area_nomeia_um_gate():
    """O ``--ignore-glob`` tira os ``*_gates.py`` só da varredura das pastas.

    O gate nomeado em ``testes`` (inclusive pelos comuns) é coletado mesmo
    assim e para a rodada; nomeado no ``fora``, sobra.
    """
    em_gates = [
        f"{nome}.{chave}: {no}"
        for nome, area in MUTACAO.AREAS.items()
        for chave in ("testes", "fora")
        for no in area[chave]
        if no.partition("::")[0].endswith("_gates.py")
    ]
    assert em_gates == [], "Tire da área o *_gates.py: a pasta que o contém já basta, e o script o ignora."


def test_todo_tribunal_e_mutado_com_os_proprios_testes():
    """Cada pacote de ``courts/`` está no ``mutar`` de uma área que roda também ``tests/<pacote>``, se existir."""
    faltas = []
    for pacote in sorted((RAIZ / "src" / "juscraper" / "courts").glob("*/__init__.py")):
        nome = pacote.parent.name
        areas = [area for area in MUTACAO.AREAS.values() if f"src/juscraper/courts/{nome}/*" in area["mutar"]]
        testes = RAIZ / "tests" / nome
        if not areas or (testes.is_dir() and not any(f"tests/{nome}" in area["testes"] for area in areas)):
            faltas.append(nome)

    assert faltas == [], "Ponha o tribunal novo (pacote e tests/<sigla>) numa área de AREAS em scripts/mutacao.py."


def test_a_mutacao_desliga_as_saidas_guardadas(monkeypatch):
    """Sem a variável no ambiente antes do mutmut, o contrato que lê a saída guardada não mata mutante."""
    visto = []

    def config():
        visto.append(os.environ.get(VARIAVEL_DA_MUTACAO))
        raise SystemExit

    mutmut, configuracao = ModuleType("mutmut"), ModuleType("mutmut.configuration")
    monkeypatch.setattr(mutmut, "__version__", MUTACAO.VERSAO_MUTMUT, raising=False)
    monkeypatch.setattr(configuracao, "config", config, raising=False)
    monkeypatch.setitem(sys.modules, "mutmut", mutmut)
    monkeypatch.setitem(sys.modules, "mutmut.configuration", configuracao)
    monkeypatch.setattr(sys, "argv", ["mutacao.py", "utils-core", "run"])
    monkeypatch.setenv(VARIAVEL_DA_MUTACAO, "")

    with pytest.raises(SystemExit):
        MUTACAO.main()

    assert visto == ["1"]
