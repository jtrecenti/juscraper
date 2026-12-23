"""Exercita o subcomando ``alvo-pr`` de scripts/integration_report.py, sem rede."""

import subprocess
import sys
from pathlib import Path

import pytest

from tests._tooling import carregar_script, executar_main

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "scripts" / "integration_report.py"
MODULO = carregar_script("integration_report_alvo", SCRIPT)


def executar_alvo(raiz, *argumentos):
    if raiz != RAIZ:
        MODULO.importadores.cache_clear()
    return executar_main(MODULO.main, SCRIPT, "alvo-pr", *argumentos, "--raiz", str(raiz))


def test_cli_alvo_pr_executa_em_subprocesso(arvore):
    """Prova de entrada CLI: o script ainda executa ``alvo-pr`` em processo separado."""
    lista = arvore / "arquivos.txt"
    lista.write_text("src/juscraper/courts/tjmt/client.py\n", encoding="utf-8")
    resultado = subprocess.run(
        [sys.executable, str(SCRIPT), "alvo-pr", "--arquivos", str(lista), "--raiz", str(arvore)],
        check=False, capture_output=True, encoding="utf-8",
    )
    assert ler_saida(resultado) == ["tjmt"]


def ler_saida(resultado):
    assert resultado.returncode == 0, resultado.stderr
    saida = dict(linha.split("=", 1) for linha in resultado.stdout.splitlines())
    return saida["tribunais"].split()


def alvo(raiz, arquivos, pasta=None):
    """Roda ``alvo-pr`` e devolve os tribunais a rodar como lista."""
    lista = (pasta or raiz) / "arquivos.txt"
    lista.write_text("\n".join(arquivos) + "\n", encoding="utf-8")
    return ler_saida(executar_alvo(raiz, "--arquivos", str(lista)))


def git(raiz, *argumentos):
    subprocess.run(["git", *argumentos], cwd=raiz, check=True, capture_output=True)


def registrar(raiz, mensagem):
    git(raiz, "add", "-A")
    git(raiz, "commit", "-qm", mensagem)


def alvo_da_branch(raiz):
    """Roda ``alvo-pr --base-ref origin/main`` e devolve os tribunais a rodar."""
    return ler_saida(executar_alvo(raiz, "--base-ref", "origin/main"))


def criar(raiz, caminho, texto=""):
    arquivo = raiz / caminho
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8")


@pytest.fixture
def arvore(tmp_path):
    """Árvore mínima com tribunais e-SAJ e TRF, agregadores, famílias e módulos do core.

    ``core/http.py`` é importado por mais da metade dos tribunais; ``core/anti_bot.py``,
    só pela família ``_trf``, que a família ``_pje_api`` importa.
    """
    http = "from ...core.http import HTTPScraper\n"
    criar(tmp_path, "src/juscraper/core/http.py", "class HTTPScraper: ...\n")
    criar(tmp_path, "src/juscraper/core/anti_bot.py", "BROWSER_HEADERS = {}\n")
    criar(tmp_path, "src/juscraper/courts/_esaj/busca.py", "class EsajSearchScraper: ...\n")
    criar(
        tmp_path, "src/juscraper/courts/_trf/consulta.py",
        "from ...core import anti_bot\nclass TRFConsultaScraper: ...\n",
    )
    criar(tmp_path, "src/juscraper/courts/_pje_api/download.py", "from .._trf.consulta import TRFConsultaScraper\n")
    criar(tmp_path, "src/juscraper/courts/tjsp/client.py", http + "from .._esaj.busca import EsajSearchScraper\n")
    criar(
        tmp_path, "src/juscraper/courts/tjac/client.py",
        http + "from juscraper.courts._esaj.busca import EsajSearchScraper\n",
    )
    # Cita a família só em comentário, sem o ponto de módulo: não importa.
    criar(tmp_path, "src/juscraper/courts/tjmt/client.py", http + "# não usa o _esaj\n")
    criar(tmp_path, "src/juscraper/courts/trf5/client.py", http + "from .._trf.consulta import TRFConsultaScraper\n")
    criar(tmp_path, "src/juscraper/courts/trf1/client.py", http + "from .._pje_api.download import x\n")
    criar(tmp_path, "src/juscraper/courts/__init__.py")
    criar(tmp_path, "src/juscraper/aggregators/_pdpj_sso/sso.py")
    criar(tmp_path, "src/juscraper/aggregators/jusbr/client.py", "from .._pdpj_sso.sso import PdpjSsoMixin\n")
    criar(tmp_path, "src/juscraper/aggregators/datajud/client.py")
    for nome in ("tjsp", "tjac", "tjmt", "trf1", "trf5", "jusbr", "pdpj_sso", "datajud", "core", "utils"):
        criar(tmp_path, f"tests/{nome}/test_x.py")
    return tmp_path


@pytest.mark.parametrize(
    ("arquivos", "esperado"),
    [
        (["src/juscraper/courts/tjmt/client.py"], ["tjmt"]),
        (["tests/tjmt/samples/cjsg.json"], ["tjmt"]),
        (["docs/notebooks/tjmt.ipynb"], ["tjmt"]),
        (["src/juscraper/aggregators/datajud/client.py"], ["datajud"]),
        # A família conta para quem a importa, e não para quem só a cita.
        (["src/juscraper/courts/_esaj/busca.py"], ["tjac", "tjsp"]),
        # Família importada por outra família conta para os tribunais das duas.
        (["src/juscraper/courts/_trf/consulta.py"], ["trf1", "trf5"]),
        (["src/juscraper/courts/_pje_api/download.py"], ["trf1"]),
        # Módulo do core usado por poucos tribunais conta para eles, também pela família.
        (["src/juscraper/core/anti_bot.py"], ["trf1", "trf5"]),
        # A família de agregador tem diretório de teste próprio, que também roda.
        (["src/juscraper/aggregators/_pdpj_sso/sso.py"], ["jusbr", "pdpj_sso"]),
        (["src/juscraper/courts/tjmt/client.py", "tests/tjsp/test_x.py"], ["tjmt", "tjsp"]),
    ],
)
def test_alvo_e_o_tribunal_cujo_diretorio_o_pr_tocou(arvore, arquivos, esperado):
    assert alvo(arvore, arquivos) == esperado


@pytest.mark.parametrize(
    "arquivos",
    [
        # Importado por mais da metade dos tribunais: é a execução completa.
        ["src/juscraper/core/http.py"],
        # Todo import de ``core.x`` executa o ``core/__init__.py``.
        ["src/juscraper/core/__init__.py"],
        # Módulo do core que nenhum tribunal importa.
        ["src/juscraper/core/novo.py"],
        ["src/juscraper/courts/__init__.py"],
        ["tests/core/test_x.py", "tests/utils/test_x.py"],
        ["tests/test_release_date_filter.py", "tests/_helpers.py"],
        ["docs/notebooks/README.md", "CHANGELOG.md"],
        # Diretório novo sem teste não é tribunal que se saiba rodar.
        ["src/juscraper/courts/tjzz/client.py"],
        # O workflow e o script não rodam localmente: não há autoteste.
        [".github/workflows/integration.yml", "scripts/integration_report.py"],
    ],
)
def test_codigo_comum_nao_aponta_tribunal(arvore, arquivos):
    assert alvo(arvore, arquivos) == []


def test_arquivo_com_sintaxe_quebrada_nao_derruba_o_alvo(arvore):
    criar(arvore, "src/juscraper/courts/tjmt/quebrado.py", "def x(:\n")
    lista = arvore / "arquivos.txt"
    lista.write_text("src/juscraper/core/anti_bot.py\n", encoding="utf-8")

    resultado = executar_alvo(arvore, "--arquivos", str(lista))

    assert ler_saida(resultado) == ["trf1", "trf5"]
    assert "quebrado.py não foi lido" in resultado.stderr


@pytest.fixture
def repositorio(arvore):
    """A árvore num Git com ``origin/main`` na base e HEAD numa branch própria."""
    git(arvore, "init", "-q", "-b", "main")
    for chave, valor in (
        ("core.hooksPath", "/dev/null"), ("user.name", "Teste"),
        ("user.email", "teste@example.com"), ("commit.gpgsign", "false"),
    ):
        git(arvore, "config", chave, valor)
    registrar(arvore, "Base")
    git(arvore, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(arvore, "switch", "-qc", "feature")
    return arvore


def test_base_ref_conta_os_dois_lados_de_um_arquivo_movido(repositorio):
    git(repositorio, "mv", "tests/tjac/test_x.py", "tests/tjmt/test_movido.py")
    registrar(repositorio, "Move teste do TJAC para o TJMT")

    assert alvo_da_branch(repositorio) == ["tjac", "tjmt"]


def test_base_ref_le_caminho_com_acento(repositorio):
    criar(repositorio, "tests/tjsp/samples/decisão.html")
    registrar(repositorio, "Sample com acento no nome")

    assert alvo_da_branch(repositorio) == ["tjsp"]


def test_base_ref_ignora_o_que_a_main_ganhou_depois_da_branch(repositorio):
    criar(repositorio, "tests/tjmt/test_novo.py")
    registrar(repositorio, "Branch toca o TJMT")
    git(repositorio, "switch", "-q", "main")
    criar(repositorio, "tests/tjsp/test_novo.py")
    registrar(repositorio, "Main toca o TJSP")
    git(repositorio, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repositorio, "switch", "-q", "feature")

    assert alvo_da_branch(repositorio) == ["tjmt"]


def test_base_ref_inexistente_falha_com_orientacao(repositorio):
    resultado = executar_alvo(repositorio, "--base-ref", "referencia-inexistente")

    assert resultado.returncode == 1
    assert "git fetch" in resultado.stderr


def test_nome_que_nao_e_diretorio_simples_nao_passa(arvore):
    criar(arvore, "src/juscraper/courts/tj-x/client.py")
    criar(arvore, "tests/tj-x/test_x.py")

    assert alvo(arvore, ["src/juscraper/courts/tj-x/client.py", "tests/tj-x/test_x.py"]) == []


def test_todo_notebook_e_todo_tribunal_do_repositorio_tem_alvo(tmp_path):
    """Notebook ou tribunal novo sem diretório em tests/ ficaria fora do alvo da branch."""
    notebooks = sorted(caminho.stem for caminho in (RAIZ / "docs" / "notebooks").glob("*.ipynb"))
    tribunais = sorted(
        caminho.name
        for fonte in ("courts", "aggregators")
        for caminho in (RAIZ / "src" / "juscraper" / fonte).iterdir()
        if caminho.is_dir() and not caminho.name.startswith("_")
    )

    for nome in notebooks + tribunais:
        assert alvo(RAIZ, [f"docs/notebooks/{nome}.ipynb", f"tests/{nome}/x.py"], pasta=tmp_path) == [nome], nome


def test_familias_reais_apontam_seus_tribunais(tmp_path):
    esaj = alvo(RAIZ, ["src/juscraper/courts/_esaj/x.py"], pasta=tmp_path)
    trf = alvo(RAIZ, ["src/juscraper/courts/_trf/x.py"], pasta=tmp_path)
    pje_api = alvo(RAIZ, ["src/juscraper/courts/_pje_api/x.py"], pasta=tmp_path)

    assert {"tjsp", "tjal", "tjce"} <= set(esaj)
    assert {"trf5", "tjpe"} <= set(trf)
    assert {"trf1", "trf3"} <= set(pje_api)


def test_modulos_reais_do_core(tmp_path):
    """O helper anti-bot aponta quem o usa pelas famílias; o ``core/http.py``, usado por todos, não aponta."""
    anti_bot = alvo(RAIZ, ["src/juscraper/core/anti_bot.py"], pasta=tmp_path)
    http = alvo(RAIZ, ["src/juscraper/core/http.py"], pasta=tmp_path)

    assert {"trf1", "trf3", "trf5", "tjpe"} <= set(anti_bot)
    assert http == []
