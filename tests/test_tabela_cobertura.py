"""Confere a cobertura do README e da documentação contra o código.

A tabela é gerada por ``scripts/tabela_cobertura.py``. Quando um tribunal ou
endpoint entra, sai ou vira stub, ``test_documentacao_em_dia`` reprova até o
script ser rodado de novo.
"""

import json
from pathlib import Path

import pytest

from tests._helpers import classe_da_sigla
from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]
tabela_cobertura = carregar_script("tabela_cobertura", RAIZ / "scripts" / "tabela_cobertura.py")


def test_documentacao_em_dia():
    assert tabela_cobertura.main(["--check"]) == 0, "rode `uv run python scripts/tabela_cobertura.py`"


@pytest.mark.parametrize("sigla", ["tjac", "tjce"])
@pytest.mark.parametrize("alteracao", ["metodo_vira_stub", "metodo_novo_em_linha_no"])
def test_notebook_manual_detecta_divergencia_da_cobertura(sigla, alteracao, monkeypatch, capsys):
    """A tabela manual não pode afirmar disponibilidade contrária ao código."""
    grupos = tabela_cobertura.cobertura()
    metodos = grupos["tribunais"][sigla]
    if alteracao == "metodo_vira_stub":
        metodos.remove(next(m for m in metodos if m.startswith("baixar_acordaos")))
    else:
        metodos.append("cjpg")
    # Isola a prova dos notebooks: a tabela de docs/tribunais.md também mudaria.
    monkeypatch.setattr(tabela_cobertura, "cobertura", lambda: grupos)
    monkeypatch.setattr(tabela_cobertura, "substituir", lambda texto, *_: texto)

    assert tabela_cobertura.main(["--check"]) == 1
    assert f"docs/notebooks/{sigla}.ipynb" in capsys.readouterr().err


@pytest.mark.parametrize("sigla", ["tjac", "tjce"])
def test_notebook_manual_detecta_linha_omitida(sigla, tmp_path, monkeypatch, capsys):
    """Nestas duas tabelas completas, omitir um método disponível reprova."""
    original = tabela_cobertura.NOTEBOOKS_MANUAIS[sigla]
    notebook = json.loads(original.read_text(encoding="utf-8"))
    notebook["cells"][0]["source"] = [
        linha for linha in notebook["cells"][0]["source"] if "baixar_acordao" not in linha
    ]
    alterado = tmp_path / f"{sigla}.ipynb"
    alterado.write_text(json.dumps(notebook), encoding="utf-8")
    monkeypatch.setattr(tabela_cobertura, "NOTEBOOKS_MANUAIS", {sigla: alterado})
    monkeypatch.setattr(tabela_cobertura, "substituir", lambda texto, *_: texto)
    monkeypatch.setattr(tabela_cobertura, "RAIZ", tmp_path)

    assert tabela_cobertura.main(["--check"]) == 1
    assert sigla in capsys.readouterr().err


def test_notebook_manual_ignora_exemplo_fora_da_tabela(tmp_path, monkeypatch):
    original = tabela_cobertura.NOTEBOOKS_MANUAIS["tjac"]
    notebook = json.loads(original.read_text(encoding="utf-8"))
    notebook["cells"][0]["source"].append("\nExample prose: | cjsg | No |\n")
    alterado = tmp_path / "tjac.ipynb"
    alterado.write_text(json.dumps(notebook), encoding="utf-8")
    monkeypatch.setattr(tabela_cobertura, "NOTEBOOKS_MANUAIS", {"tjac": alterado})

    assert tabela_cobertura.notebooks_divergentes(tabela_cobertura.cobertura()) == []


def test_notebook_manual_reprova_linha_com_disponibilidade_invalida(tmp_path, monkeypatch):
    original = tabela_cobertura.NOTEBOOKS_MANUAIS["tjac"]
    notebook = json.loads(original.read_text(encoding="utf-8"))
    notebook["cells"][0]["source"] = [
        linha.replace("| cjpg    | No", "| cjpg    | Maybe") for linha in notebook["cells"][0]["source"]
    ]
    assert any("Maybe" in linha for linha in notebook["cells"][0]["source"])
    alterado = tmp_path / "tjac.ipynb"
    alterado.write_text(json.dumps(notebook), encoding="utf-8")
    monkeypatch.setattr(tabela_cobertura, "NOTEBOOKS_MANUAIS", {"tjac": alterado})

    assert tabela_cobertura.notebooks_divergentes(tabela_cobertura.cobertura()) == [alterado]


class _Exemplos:
    def stub_com_docstring(self):
        """Não implementado."""
        raise NotImplementedError("sem consulta")

    def stub_sem_chamada(self):
        raise NotImplementedError

    def valida_e_consulta(self, valor):
        if valor is None:
            raise NotImplementedError("ramo de validação")
        return valor

    def levanta_outra_excecao(self):
        raise ValueError("não é stub")


@pytest.mark.parametrize(
    ("nome", "esperado"),
    [
        ("stub_com_docstring", True),
        ("stub_sem_chamada", True),
        ("valida_e_consulta", False),
        ("levanta_outra_excecao", False),
    ],
)
def test_e_stub(nome, esperado):
    assert tabela_cobertura.e_stub(getattr(_Exemplos, nome)) is esperado


def test_auxiliares_existem():
    """Nome da lista única de auxiliares que nenhum raspador registrado implementa (fora stub) sai da lista."""
    raspadores = [classe_da_sigla(sigla) for sigla in tabela_cobertura.REGISTRO]
    sobram = {
        nome
        for nome in tabela_cobertura.AUXILIARES
        if not any((m := getattr(r, nome, None)) is not None and not tabela_cobertura.e_stub(m) for r in raspadores)
    }
    assert not sobram, f"AUXILIARES cita métodos que nenhum raspador tem (remover): {sorted(sobram)}"


def test_heranca_e_stubs_na_cobertura():
    grupos = tabela_cobertura.cobertura()
    # TJAC herda o cpopg do mixin eSAJ, o cjsg da base eSAJ e o download de acórdão da base de movimentação.
    assert grupos["tribunais"]["tjac"] == [
        "cpopg", "cposg", "cjsg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo", "vinculos",
    ]
    # TJAL, idem, com a consulta de 2º grau em cposg5/ (#467).
    assert grupos["tribunais"]["tjal"] == [
        "cpopg", "cposg", "cjsg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo", "vinculos",
    ]
    # TJAM, idem, com a consulta de 2º grau em cposgcr/ (#468).
    assert grupos["tribunais"]["tjam"] == [
        "cpopg", "cposg", "cjsg", "baixar_acordao_por_processo", "baixar_acordaos_por_processo", "vinculos",
    ]
    # TJMG implementa cposg; o cpopg dele é stub.
    assert grupos["tribunais"]["tjmg"] == [
        "cposg", "cjsg", "cjpg", "baixar_acordao", "baixar_acordaos", "baixar_sentenca", "baixar_sentencas",
        "vinculos",
    ]
    # TRF1 recebe o cpopg, o cposg e o vinculos da base ``_pje_api``.
    assert grupos["tribunais"]["trf1"] == ["cpopg", "cposg", "vinculos"]
    assert set(grupos["tribunais"]) | set(grupos["agregadores"]) == set(tabela_cobertura.REGISTRO)


def test_check_reprova_tabela_desatualizada(tmp_path, monkeypatch):
    arquivo = tmp_path / "tribunais.md"
    readme = tmp_path / "README.md"
    antigo = f"antes\n{tabela_cobertura.INICIO}\n| velho |\n{tabela_cobertura.FIM}\ndepois\n"
    arquivo.write_text(antigo, encoding="utf-8")
    readme.write_text(antigo, encoding="utf-8")
    monkeypatch.setattr(tabela_cobertura, "README", readme)
    monkeypatch.setattr(tabela_cobertura, "RAIZ", tmp_path)
    monkeypatch.setattr(tabela_cobertura, "PAGINA", arquivo)

    assert tabela_cobertura.main(["--check"]) == 1
    assert arquivo.read_text(encoding="utf-8") == readme.read_text(encoding="utf-8") == antigo

    assert tabela_cobertura.main([]) == 0
    texto = arquivo.read_text(encoding="utf-8")
    assert texto.startswith("antes\n")
    assert texto.endswith("\ndepois\n")
    baixados = "baixar_acordao, baixar_acordaos, baixar_sentenca, baixar_sentencas, vinculos"
    assert f"| TJMG     | cposg, cjsg, cjpg, {baixados} |" in texto
    resumo = readme.read_text(encoding="utf-8")
    assert resumo.startswith("antes\n")
    assert resumo.endswith("\ndepois\n")
    assert "TJMG" in next(linha for linha in resumo.splitlines() if "`cposg`" in linha)
    assert "TJMG" not in next(linha for linha in resumo.splitlines() if "`cpopg`" in linha)
    assert tabela_cobertura.main(["--check"]) == 0
    readme.write_text(antigo, encoding="utf-8")
    assert tabela_cobertura.main(["--check"]) == 1


def test_marcadores_ausentes(tmp_path):
    with pytest.raises(SystemExit, match="marcadores"):
        tabela_cobertura.substituir("sem marcadores", "bloco", tmp_path / "x.md")


def test_json(capsys):
    assert tabela_cobertura.main(["--json"]) == 0
    saida = json.loads(capsys.readouterr().out)
    assert saida == tabela_cobertura.em_exibicao(tabela_cobertura.cobertura())
    # Na ordem e com os nomes das tabelas: STF primeiro, TRFs no fim, agregadores com o nome exibido.
    metodos_stf = [
        "baixar_peca", "baixar_pecas", "contar_decisoes", "listar_dados_abertos", "listar_decisoes",
        "listar_facetas", "listar_pecas",
    ]
    assert saida["tribunais"][0] == {"sigla": "stf", "nome": "STF", "metodos": metodos_stf}
    metodos_stj = ["atualizar_espelhos", "baixar_acordao", "baixar_acordaos", "contar_decisoes", "listar_decisoes"]
    assert saida["tribunais"][1] == {"sigla": "stj", "nome": "STJ", "metodos": metodos_stj}
    # Os catálogos ``listar_*`` do TSE são auxiliares e ficam fora da linha.
    metodos_tse = ["cjsg", "baixar_inteiro_teor", "baixar_inteiros_teores"]
    assert saida["tribunais"][2] == {"sigla": "tse", "nome": "TSE", "metodos": metodos_tse}
    metodos_stm = [
        "cjsg",
        "baixar_inteiro_teor",
        "baixar_inteiros_teores",
        "baixar_modais",
        "listar_processos",
        "listar_sessoes",
        "movimentacoes",
        "pautas",
    ]
    assert saida["tribunais"][3] == {"sigla": "stm", "nome": "STM", "metodos": metodos_stm}
    assert saida["tribunais"][-1]["sigla"] == "trf6"
    metodos_trf3 = ["cpopg", "cposg", "cjsg", "baixar_acordao", "baixar_acordaos", "vinculos"]
    assert {"sigla": "trf3", "nome": "TRF3", "metodos": metodos_trf3} in saida["tribunais"]
    assert {"sigla": "comunica_cnj", "nome": "ComunicaCNJ", "metodos": ["listar_comunicacoes"]} in saida["agregadores"]
