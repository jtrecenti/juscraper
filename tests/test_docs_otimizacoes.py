"""As otimizações do build do site (``docs/_otimizacoes_sphinx.py`` e o carimbo do ``_gerar.py``) não mudam a saída."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests._docs_referencia import EXIGE_SITE
from tests._tooling import carregar_script

RAIZ = Path(__file__).resolve().parents[1]

CONF = """
import sys
sys.path.insert(0, {docs!r})
import _otimizacoes_sphinx
project = "site"
language = "pt_BR"
extensions = ["myst_nb", "sphinx.ext.autodoc", "sphinx_llm.txt"]
html_theme = "furo"
html_baseurl = "https://exemplo.test/"
html_last_updated_fmt = None
llms_txt_build_parallel = False
llms_txt_full_build = True
def setup(app):
    if {otimizado!r}:
        _otimizacoes_sphinx.ativar(app)
"""

PAGINAS = {
    "index.md": (
        "# Início\n\nColeta de decisões & acórdãos.\n\n"
        "```{toctree}\n:caption: Guias\n\nguia\npasta/index\n```\n\n"
        "```{toctree}\n:hidden:\n:caption: Links\n\nExterno <https://exemplo.test/a?b=1&c=2>\npasta/fundo/folha\n```\n"
    ),
    "guia.md": (
        "---\nmyst:\n  html_meta:\n    description: Descrição do guia\n---\n"
        "# Guia `rápido`\n\nDecisões, decisão.\n"
    ),
    "pasta/index.md": "# Pasta <b>\n\nTribunais e tribunal de justiça.\n\n```{toctree}\n\nirma\nfundo/folha\n```\n",
    "pasta/irma.md": "# Irmã\n\n" + "```python\nx = 1\n```\n\n" * 120 + "Parágrafo depois do prefixo lido.\n",
    "pasta/fundo/folha.md": "# Folha\n\nPágina que entra em dois índices.\n",
    "solta.md": "---\norphan: true\n---\n# Solta\n\nFora da navegação.\n",
}


def _gerar_site(raiz: Path, *, otimizado: bool) -> dict[str, bytes]:
    fonte, saida = raiz / "fonte", raiz / "html"
    for nome, texto in PAGINAS.items():
        (fonte / nome).parent.mkdir(parents=True, exist_ok=True)
        (fonte / nome).write_text(texto, encoding="utf-8")
    (fonte / "conf.py").write_text(CONF.format(docs=str(RAIZ / "docs"), otimizado=otimizado), encoding="utf-8")
    comando = [sys.executable, "-m", "sphinx", "-q", "-b", "html", "-d", str(raiz / "doctrees"), str(fonte), str(saida)]
    rodada = subprocess.run(comando, capture_output=True, encoding="utf-8", check=False)
    assert rodada.returncode == 0, rodada.stderr
    # O .buildinfo é o hash da configuração, e não conteúdo do site.
    return {
        arquivo.relative_to(saida).as_posix(): arquivo.read_bytes()
        for arquivo in saida.rglob("*")
        if arquivo.is_file() and arquivo.name != ".buildinfo"
    }


@pytest.mark.skipif(os.environ.get(EXIGE_SITE) != "1", reason=f"pede o extra docs; {EXIGE_SITE}=1 para rodar")
def test_site_otimizado_sai_igual_ao_do_sphinx_puro(tmp_path):
    puro = _gerar_site(tmp_path / "puro", otimizado=False)
    otimizado = _gerar_site(tmp_path / "otimizado", otimizado=True)
    assert {"pasta/fundo/folha.html", "searchindex.js", "llms.txt", "llms-full.txt"} <= set(puro)
    assert sorted(otimizado) == sorted(puro)
    assert [nome for nome in puro if otimizado[nome] != puro[nome]] == []


def test_carimbo_muda_quando_a_entrada_e_editada_ou_renomeada(tmp_path, monkeypatch):
    gerar = carregar_script("_gerar_do_carimbo", RAIZ / "docs" / "_gerar.py")
    pacote = tmp_path / "src" / "juscraper"
    pacote.mkdir(parents=True)
    modulo = pacote / "a.py"
    modulo.write_text("x = 1\n", encoding="utf-8")
    monkeypatch.setattr(gerar, "RAIZ", tmp_path)
    monkeypatch.setattr(gerar, "ENTRADAS_FIXAS", ())
    original = gerar.assinatura_entradas()
    assert gerar.assinatura_entradas() == original

    renomeado = modulo.rename(pacote / "b.py")
    apos_renomear = gerar.assinatura_entradas()
    assert apos_renomear != original

    renomeado.write_text("x = 10\n", encoding="utf-8")
    assert gerar.assinatura_entradas() != apos_renomear


def test_carimbo_exige_todos_os_arquivos_gerados(tmp_path, monkeypatch):
    gerar = carregar_script("_gerar_do_carimbo", RAIZ / "docs" / "_gerar.py")
    carimbo = tmp_path / ".carimbo.json"
    monkeypatch.setattr(gerar, "DOCS", tmp_path)
    monkeypatch.setattr(gerar, "CARIMBO", carimbo)
    assert not gerar.gerado_atualizado("abc")

    pagina = tmp_path / "pagina.md"
    pagina.write_text("texto", encoding="utf-8")
    carimbo.write_text('{"assinatura": "abc", "arquivos": ["pagina.md"]}', encoding="utf-8")
    assert gerar.gerado_atualizado("abc")
    assert not gerar.gerado_atualizado("outra")
    pagina.unlink()
    assert not gerar.gerado_atualizado("abc")
