"""Barra complexidade acima do teto em src/, na ciclomática e na cognitiva, sem lista de exceções.

Teto 15 nas duas métricas, que se complementam: o lizard (CCN) conta caminhos e pega código plano com muitos ramos; o
complexipy (cognitiva) pesa o aninhamento e pega o código aninhado com poucos ramos. As duas são absolutas: toda função
de src/ acima de 15 reprova, nova ou antiga. Não há dispensa: passa-se ao lizard uma lista branca vazia, e
``#lizard forgive`` reprova; o complexipy roda com ``--no-ignore``, e ``# noqa: complexipy`` não vale. Diagnóstico:
``uv run lizard src`` e ``uv run complexipy -i -s desc src``.

O que o gate não mede: o que está fora de função (nível do módulo, corpo de classe, ``lambda`` de módulo) e arquivo de
``src/`` fora do Git (rascunho local). As versões do lizard e do complexipy são fixas no extra ``dev`` e no hook
(``tests/ci_workflows`` reprova se divergirem do ``uv.lock``).
"""

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TETO = 15
ALVO = "src"
# O Lizard aceita dispensa no fonte (#lizard forgives, forgive global) e não
# tem opção que a desligue; o gate reprova a diretiva antes de medir.
DISPENSA_LIZARD = re.compile(r"#\s*lizard\s*forgive", re.IGNORECASE)


def executar_ferramenta(raiz: Path, comando: list[str]) -> subprocess.CompletedProcess[str]:
    """Roda o Lizard ou o Complexipy em UTF-8, também no Windows.

    No Windows, a saída para um pipe usa a página de código (cp1252), que não
    tem os emojis (❌) nem a moldura do Complexipy, e a ferramenta cai com
    ``UnicodeEncodeError``. A largura fixa impede o Complexipy de quebrar o
    caminho e o ``FAILED`` em linhas próprias quando o terminal exporta
    ``COLUMNS`` estreito, o que trocaria o arquivo e a função na mensagem.
    """
    return subprocess.run(
        comando, cwd=raiz, check=False, capture_output=True, encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "COLUMNS": "1000"},
    )


def executar_git(raiz: Path, *argumentos: str) -> str:
    """Executa o Git na raiz do repositório e devolve a saída sem espaços nas pontas."""
    resultado = subprocess.run(["git", *argumentos], cwd=raiz, check=True, capture_output=True)
    return resultado.stdout.decode().strip()


def executavel_complexipy() -> str:
    """Localiza o Complexipy do ambiente do interpretador, porque ele não roda como ``python -m``."""
    vizinho = Path(sys.executable).with_name("complexipy")
    if vizinho.exists():
        return str(vizinho)
    encontrado = shutil.which("complexipy")
    if encontrado is None:
        raise FileNotFoundError("complexipy não está instalado no ambiente do gate.")
    return encontrado


def nao_rastreados(raiz: Path) -> list[str]:
    """Arquivos Python de src/ fora do Git, relativos a src/: rascunho local não entra na medição."""
    saida = executar_git(raiz, "ls-files", "--others", "--", ALVO)
    return [Path(caminho).relative_to(ALVO).as_posix() for caminho in saida.splitlines() if caminho.endswith(".py")]


def conferir_dispensas(raiz: Path) -> list[str]:
    """Reprova dispensa do Lizard em arquivo rastreado de src/."""
    erros = []
    for caminho in executar_git(raiz, "ls-files", "--", ALVO).splitlines():
        if not caminho.endswith(".py"):
            continue
        for numero, linha in enumerate((raiz / caminho).read_text(encoding="utf-8").splitlines(), start=1):
            if DISPENSA_LIZARD.search(linha):
                erros.append(f"{caminho}:{numero}: dispensa do Lizard proibida")
    return erros


def conferir_ciclomatica(raiz: Path, excluidos: list[str]) -> list[str]:
    """Nenhuma função de src/ passa do teto, sem lista de exceções."""
    # Sem -W, o Lizard lê whitelizard.txt da raiz; a lista vazia desliga essa exceção.
    # Pasta temporária, e não NamedTemporaryFile: o Windows não deixa o Lizard
    # abrir o arquivo que o gate ainda mantém aberto.
    with tempfile.TemporaryDirectory() as pasta:
        lista_vazia = Path(pasta, "whitelizard.txt")
        lista_vazia.touch()
        exclusoes = [argumento for caminho in excluidos for argumento in ("-x", f"{ALVO}/{caminho}")]
        resultado = executar_ferramenta(
            raiz, [sys.executable, "-m", "lizard", "-C", str(TETO), "-W", str(lista_vazia), *exclusoes, "-w", ALVO],
        )
    if resultado.returncode == 0:
        return []
    avisos = [linha for linha in resultado.stdout.splitlines() if "warning:" in linha]
    return avisos or [resultado.stdout.strip() or resultado.stderr.strip()]


def falhas_da_cognitiva(saida: str) -> list[str]:
    """As funções reprovadas na saída do Complexipy com ``--failed``, como ``arquivo::função nota``."""
    falhas = []
    arquivo = ""
    for linha in saida.splitlines():
        if linha.strip().endswith(".py"):
            arquivo = linha.strip()
        elif "FAILED" in linha:
            funcao, nota = linha.split()[:2]
            falhas.append(f"{arquivo}::{funcao} {nota}")
    return falhas


def conferir_cognitiva(raiz: Path, excluidos: list[str]) -> list[str]:
    """Nenhuma função de src/ passa do teto, sem dispensa por comentário."""
    exclusoes = [argumento for caminho in excluidos for argumento in ("-e", caminho)]
    comando = [
        executavel_complexipy(), ALVO, "-mx", str(TETO), "--no-ignore", "--failed", "-C", "no", *exclusoes,
    ]
    resultado = executar_ferramenta(raiz, comando)
    if resultado.returncode == 0:
        return []
    # Sem --quiet, que esconderia o que falhou. Se a saída mudar de forma e
    # nenhuma função for reconhecida, ela vai inteira.
    return falhas_da_cognitiva(resultado.stdout) or [(resultado.stdout + resultado.stderr).strip()]


def conferir(raiz: Path) -> list[str]:
    """Roda a conferência das dispensas e os dois controles nos arquivos rastreados de src/."""
    excluidos = nao_rastreados(raiz)
    return conferir_dispensas(raiz) + conferir_ciclomatica(raiz, excluidos) + conferir_cognitiva(raiz, excluidos)


def main() -> int:
    """Executa o mesmo controle no pre-commit e no CI."""
    # A mensagem pode repetir a saída das ferramentas (❌, moldura), que a página de código do Windows não tem.
    for saida in (sys.stdout, sys.stderr):
        if isinstance(saida, io.TextIOWrapper):
            saida.reconfigure(encoding="utf-8")
    raiz = Path(__file__).resolve().parents[1]
    try:
        erros = conferir(raiz)
    except subprocess.CalledProcessError as erro:
        sys.stderr.write(f"Falha ao listar os arquivos de {ALVO}/ no Git: {erro.stderr.decode().strip()}\n")
        return 1
    except FileNotFoundError as erro:
        sys.stderr.write(f"Gate de complexidade sem ferramenta: {erro}\n")
        return 1
    if erros:
        sys.stderr.write(f"Complexidade acima de {TETO}:\n" + "\n".join(erros) + "\n")
        return 1
    sys.stdout.write(f"Complexidade dentro da régua: ciclomática e cognitiva até {TETO} em {ALVO}/.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
