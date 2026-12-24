"""Alvo de uma branch e relatório da integração ao vivo.

O ``alvo-pr`` lista os tribunais que uma branch toca, para rodar a integração
localmente; o ``relatorio`` monta a issue no workflow Integração.
"""

import argparse
import ast
import functools
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

AVISO_DE_GERACAO = (
    "<!-- Gerado por scripts/integration_report.py. "
    "Edições manuais são sobrescritas na próxima execução. -->"
)
ABRE_MARCADOR = "<!-- falhas-integracao: "
FECHA_MARCADOR = " -->"
# O corpo de uma issue aceita 65.536 caracteres. Com a rede do runner fora do
# ar todos os testes falham de uma vez, e a tabela inteira passaria do limite.
LIMITE_DE_LINHAS = 100
LIMITE_DA_MENSAGEM = 160
# Códigos de cor ANSI. O nbmake os grava na mensagem, e o pytest troca o ESC,
# que não é válido em XML, pelo texto `#x1B`.
COR_ANSI = re.compile(r"#x1B\[[0-9;]*m")
LINHA_DE_EXCECAO = re.compile(r"^[A-Za-z_][\w.]*: \S")
# Diretórios cujo subdiretório é um tribunal ou agregador. Subdiretório com
# sublinhado na frente (`_esaj`, `_trf`, `_pdpj_sso`) é código de uma família,
# importado por vários tribunais.
FONTES = ("src/juscraper/courts", "src/juscraper/aggregators")
# Código comum: cada módulo (`core/anti_bot.py`) ou subpacote (`utils/pagination/`)
# é uma unidade, como o diretório de um tribunal ou de uma família.
COMUNS = ("src/juscraper/common", "src/juscraper/core", "src/juscraper/utils")
# Os mesmos diretórios como aparecem no nome do módulo (`juscraper.courts`).
PACOTES_DE_FONTE = tuple(fonte.rsplit("/", 1)[1] for fonte in FONTES)
PACOTES_COMUNS = tuple(fonte.rsplit("/", 1)[1] for fonte in COMUNS)
# O nome do tribunal vira caminho e opção de pytest.
NOME_DE_TRIBUNAL = re.compile(r"^[a-z0-9_]+$")


def tribunais_conhecidos(raiz: Path) -> set[str]:
    """Nomes de tribunal e agregador que têm código em ``src/`` e diretório em ``tests/``."""
    nomes = {
        diretorio.name.lstrip("_")
        for fonte in FONTES
        for diretorio in (raiz / fonte).iterdir()
        if diretorio.is_dir()
    }
    return {nome for nome in nomes if NOME_DE_TRIBUNAL.match(nome) and (raiz / "tests" / nome).is_dir()}


def unidade_do_caminho(partes: list[str]) -> str | None:
    """Unidade de um arquivo de ``src/juscraper`` (``courts/_trf``, ``core/anti_bot``), pelas partes do caminho.

    ``partes`` começa em ``src``. Arquivo solto em ``courts/`` ou ``aggregators/``
    (o ``__init__.py``) não é unidade.
    """
    fonte = "/".join(partes[:3])
    if fonte in FONTES and len(partes) >= 5:
        return f"{partes[2]}/{partes[3]}"
    if fonte in COMUNS and len(partes) >= 4:
        return f"{partes[2]}/{partes[3].removesuffix('.py')}"
    return None


def _unidades_do_modulo(modulo: list[str]) -> list[str]:
    """Unidades que um módulo importado executa (``juscraper.courts._trf.download`` → ``courts/_trf``).

    Importar ``juscraper.core.http`` executa também ``core/__init__.py``: o
    módulo de ``common/``, ``core/`` ou ``utils/`` vem junto com o ``__init__`` do pacote.
    """
    if modulo[:1] != ["juscraper"] or len(modulo) < 2:
        return []
    if modulo[1] in PACOTES_COMUNS:
        unidades = [f"{modulo[1]}/__init__"]
        if len(modulo) > 2:
            unidades.append(f"{modulo[1]}/{modulo[2]}")
        return unidades
    if modulo[1] in PACOTES_DE_FONTE and len(modulo) > 2:
        return [f"{modulo[1]}/{modulo[2]}"]
    return []


def _modulos_importados(arquivo: Path, pacote: list[str]) -> list[list[str]]:
    """Módulos que ``arquivo`` importa, com o nome absoluto; ``from x import y`` conta ``x`` e ``x.y``."""
    modulos = []
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            modulos += [alias.name.split(".") for alias in no.names]
        elif isinstance(no, ast.ImportFrom):
            base = pacote[: len(pacote) - no.level + 1] if no.level else []
            origem = base + (no.module.split(".") if no.module else [])
            modulos += [origem, *([*origem, alias.name] for alias in no.names)]
    return modulos


@functools.cache
def importadores(raiz: Path) -> dict[str, set[str]]:
    """``{unidade: unidades que a importam diretamente}``, lido dos imports de ``src/juscraper``.

    Só entram unidades com arquivo: ``from ...common.caminhos import safe_path_component``
    importa uma função, e não um módulo ``common/caminhos/safe_path_component``. Arquivo
    que não se lê (sintaxe quebrada no meio de uma edição) fica de fora, com aviso.
    """
    unidades = {
        arquivo: unidade
        for arquivo in (raiz / "src" / "juscraper").rglob("*.py")
        if (unidade := unidade_do_caminho(list(arquivo.relative_to(raiz).parts))) is not None
    }
    existentes = set(unidades.values())
    grafo: dict[str, set[str]] = {}
    for arquivo, unidade in unidades.items():
        try:
            modulos = _modulos_importados(arquivo, list(arquivo.relative_to(raiz).parts[1:-1]))
        except (SyntaxError, UnicodeDecodeError) as erro:
            sys.stderr.write(f"Aviso: {arquivo} não foi lido ({erro}); os imports dele ficam fora do alvo.\n")
            continue
        for modulo in modulos:
            for importada in _unidades_do_modulo(modulo):
                if importada in existentes and importada != unidade:
                    grafo.setdefault(importada, set()).add(unidade)
    return grafo


def tribunais_afetados(raiz: Path, unidade: str) -> set[str]:
    """Tribunais e famílias que dependem de ``unidade``, direta ou indiretamente, e ela mesma."""
    grafo = importadores(raiz)
    afetadas, fila = {unidade}, [unidade]
    while fila:
        for importadora in grafo.get(fila.pop(), set()) - afetadas:
            afetadas.add(importadora)
            fila.append(importadora)
    return {
        nome.lstrip("_")
        for fonte, nome in (afetada.split("/") for afetada in afetadas)
        if fonte in PACOTES_DE_FONTE
    }


def alvo_do_pr(arquivos: list[str], raiz: Path) -> list[str]:
    """Devolve os tribunais cujo diretório a branch tocou.

    Conta o diretório do tribunal em ``src/juscraper/courts/`` ou
    ``src/juscraper/aggregators/``, em ``tests/`` e o notebook em
    ``docs/notebooks/``. Mudança no código de uma família ou de um tribunal
    conta também para todo tribunal que o importa, direta ou indiretamente
    (o ``_pje_api`` pelo ``core/anti_bot.py``, por exemplo). Um módulo de
    ``core/`` ou de ``utils/`` conta para os tribunais que o importam enquanto
    eles forem no máximo metade dos conhecidos; acima disso é código comum
    (``core/http.py``), que não aponta tribunal: rodar todos seria a execução
    completa.
    """
    conhecidos = tribunais_conhecidos(raiz)
    tocados: set[str] = set()
    for arquivo in arquivos:
        partes = arquivo.split("/")
        unidade = unidade_do_caminho(partes)
        if unidade is not None:
            afetados = tribunais_afetados(raiz, unidade)
            comum = unidade.split("/")[0] in PACOTES_COMUNS
            if not comum or 2 * len(afetados & conhecidos) <= len(conhecidos):
                tocados |= afetados
        elif partes[0] == "tests" and len(partes) >= 3:
            tocados.add(partes[1])
        elif partes[:2] == ["docs", "notebooks"] and len(partes) == 3 and partes[2].endswith(".ipynb"):
            tocados.add(partes[2].removesuffix(".ipynb"))
    return sorted(tocados & conhecidos)


def arquivos_da_branch(raiz: Path, referencia: str) -> list[str]:
    """Arquivos que HEAD mudou desde o ancestral comum com ``referencia``.

    Sem ``--no-renames``, um arquivo movido aparece só no caminho novo, e o
    tribunal de onde ele saiu não roda. Sem ``-z``, o Git põe entre aspas o
    caminho com acento, e o primeiro componente deixa de casar.
    """
    resultado = subprocess.run(
        ["git", "diff", "--no-renames", "--name-only", "-z", f"{referencia}...HEAD"],
        cwd=raiz, check=True, capture_output=True, encoding="utf-8",
    )
    return [arquivo for arquivo in resultado.stdout.split("\0") if arquivo]


def resumir_mensagem(mensagem: str) -> str:
    """Escolhe a linha da mensagem de falha que diz o que aconteceu.

    No pytest a primeira linha já é a exceção. No nbmake a mensagem é o
    traceback da célula, que começa por uma linha de hífens e termina na linha
    ``Tipo: mensagem``; nesse caso vale a última linha nesse formato.
    """
    linhas = [linha.strip() for linha in COR_ANSI.sub("", mensagem).splitlines()]
    uteis = [linha for linha in linhas if any(caractere.isalnum() for caractere in linha)]
    if not uteis:
        return ""
    if any("Traceback (most recent call last)" in linha for linha in uteis):
        excecoes = [linha for linha in uteis if LINHA_DE_EXCECAO.match(linha)]
        if excecoes:
            return excecoes[-1]
    return uteis[0]


def ler_suite(caminho: Path) -> dict | None:
    """Conta os casos de um JUnit do pytest; devolve ``None`` se o arquivo não existe."""
    if not caminho.is_file():
        return None
    resumo: dict = {"passaram": 0, "pulados": 0, "falhas": {}}
    # O arquivo é escrito pelo próprio pytest no job anterior, sem DTD nem
    # entidade. Por isso o parser da biblioteca padrão basta, e este script
    # roda no job que tem permissão de escrita em issues sem instalar nada.
    for caso in ET.parse(caminho).getroot().iter("testcase"):  # noqa: S314 - JUnit do próprio pytest, sem DTD nem entidade
        problema = caso.find("failure")
        if problema is None:
            problema = caso.find("error")
        if problema is not None:
            identificador = f"{caso.get('classname', '')}::{caso.get('name', '')}"
            mensagem = problema.get("message") or (problema.text or "")
            # Teste que falha e depois quebra no teardown sai em dois
            # <testcase> com o mesmo id. Fica a primeira mensagem, a do teste.
            resumo["falhas"].setdefault(identificador, resumir_mensagem(mensagem))
        elif caso.find("skipped") is not None:
            # xfail e o bloqueio anti-bot convertido pelo conftest chegam aqui.
            resumo["pulados"] += 1
        else:
            resumo["passaram"] += 1
    return resumo


def ler_falhas_anteriores(caminho: Path | None) -> set[str] | None:
    """Lê a lista gravada no corpo anterior; ``None`` quando ainda não há issue."""
    if caminho is None or not caminho.is_file():
        return None
    texto = caminho.read_text(encoding="utf-8")
    if not texto.strip():
        return None
    # Vale a última ocorrência. O marcador verdadeiro é a última coisa do
    # corpo, e `gravar_falhas` garante que a abertura não se repete dentro
    # dele; uma mensagem de erro que imite o marcador fica antes e é ignorada.
    inicio = texto.rfind(ABRE_MARCADOR)
    fim = texto.find(FECHA_MARCADOR, inicio)
    # Corpo sem marcador, ou com a lista quebrada, foi editado à mão. Tratar
    # como lista vazia faz toda falha atual contar como nova, e o erro fica do
    # lado de avisar.
    if inicio < 0 or fim < 0:
        return set()
    try:
        lista = json.loads(texto[inicio + len(ABRE_MARCADOR):fim])
    except json.JSONDecodeError:
        return set()
    return {item for item in lista if isinstance(item, str)} if isinstance(lista, list) else set()


def gravar_falhas(identificadores: set[str] | dict[str, str]) -> str:
    """Serializa a lista de falhas dentro do comentário HTML que a guarda.

    O id de um teste parametrizado é texto livre. Escapar `<` e `>` impede que
    um `-->` dentro dele feche o comentário antes da hora e que a abertura do
    marcador reapareça dentro da própria lista.
    """
    lista = json.dumps(sorted(identificadores), ensure_ascii=True)
    lista = lista.replace("<", "\\u003c").replace(">", "\\u003e")
    return f"{ABRE_MARCADOR}{lista}{FECHA_MARCADOR}"


def codigo(texto: str, *, em_tabela: bool) -> str:
    """Põe um texto livre num trecho de código.

    Id de teste e mensagem de erro trazem texto do tribunal. Dentro do trecho
    de código o GitHub não interpreta HTML, link nem menção, então um `@nome`
    na mensagem não notifica ninguém. A barra vertical só precisa de escape
    dentro de tabela; numa lista o escape apareceria como barra invertida.
    """
    limpo = " ".join(texto.split()).replace("`", "'")
    if em_tabela:
        limpo = limpo.replace("|", "\\|")
    return f"`{limpo}`" if limpo else ""


def montar_corpo(
    suites: dict[str, dict | None], falhas: dict[str, str], dia: date, execucao: str, fora: list[str],
) -> str:
    """Monta o corpo da issue, com a lista de falhas gravada num comentário HTML."""
    linhas = [
        AVISO_DE_GERACAO,
        "",
        f"Última execução: {dia.strftime('%d/%m/%Y')} ([registro]({execucao})).",
        "",
    ]
    if fora:
        nomes = ", ".join(f"`{nome}`" for nome in sorted(fora))
        linhas += [f"Fora desta execução, porque dão problema só no runner do GitHub: {nomes}.", ""]
    linhas += [
        "| Suíte | Passaram | Falharam | Pulados |",
        "| --- | ---: | ---: | ---: |",
    ]
    for rotulo, resumo in suites.items():
        if resumo is None:
            linhas.append(f"| {rotulo} | não terminou | | |")
        else:
            linhas.append(f"| {rotulo} | {resumo['passaram']} | {len(resumo['falhas'])} | {resumo['pulados']} |")
    linhas.append("")
    if falhas:
        linhas += [f"## Falhas ({len(falhas)})", "", "| Teste | Erro |", "| --- | --- |"]
        ordenadas = sorted(falhas)
        for identificador in ordenadas[:LIMITE_DE_LINHAS]:
            mensagem = " ".join(falhas[identificador].split())[:LIMITE_DA_MENSAGEM]
            linhas.append(f"| {codigo(identificador, em_tabela=True)} | {codigo(mensagem, em_tabela=True)} |")
        if len(ordenadas) > LIMITE_DE_LINHAS:
            linhas += ["", f"Outras {len(ordenadas) - LIMITE_DE_LINHAS} falhas estão no registro da execução."]
    else:
        linhas.append("Nenhuma falha nesta execução.")
    linhas += ["", gravar_falhas(falhas), ""]
    return "\n".join(linhas)


def montar_comentario(atuais: set[str], anteriores: set[str] | None, dia: date, execucao: str) -> str:
    """Devolve o comentário de mudança, ou texto vazio quando a lista não mudou."""
    if anteriores is None or atuais == anteriores:
        return ""
    linhas = [f"A lista de falhas mudou na execução de {dia.strftime('%d/%m/%Y')} ([registro]({execucao}))."]
    for titulo, grupo in (
        ("Passaram a falhar", atuais - anteriores),
        ("Saíram da lista de falhas", anteriores - atuais),
    ):
        if grupo:
            linhas += ["", f"{titulo}:", ""]
            linhas += [f"- {codigo(identificador, em_tabela=False)}" for identificador in sorted(grupo)]
    return "\n".join(linhas) + "\n"


def par_de_suite(valor: str) -> tuple[str, Path]:
    """Converte ``rotulo=caminho`` no par usado pelo relatório."""
    rotulo, separador, caminho = valor.partition("=")
    if not separador or not rotulo or not caminho:
        raise argparse.ArgumentTypeError(f"esperado rotulo=caminho, recebido: {valor}")
    return rotulo, Path(caminho)


def main() -> int:
    """Executa o subcomando pedido na linha de comando."""
    analisador = argparse.ArgumentParser(description=__doc__)
    subcomandos = analisador.add_subparsers(dest="subcomando", required=True)

    alvo = subcomandos.add_parser("alvo-pr", help="imprime tribunais=... a partir dos arquivos da branch")
    origem = alvo.add_mutually_exclusive_group(required=True)
    origem.add_argument("--arquivos", type=Path, help="saída de git diff --name-only")
    origem.add_argument("--base-ref", help="base da branch no Git local; o script roda o git diff a partir dela")
    alvo.add_argument("--raiz", type=Path, default=Path())

    relatorio = subcomandos.add_parser("relatorio", help="monta o corpo da issue e o comentário de mudança")
    relatorio.add_argument("--suite", type=par_de_suite, action="append", required=True)
    relatorio.add_argument("--anterior", type=Path)
    relatorio.add_argument("--corpo", type=Path, required=True)
    relatorio.add_argument("--comentario", type=Path, required=True)
    relatorio.add_argument("--execucao", required=True)
    relatorio.add_argument("--data", type=date.fromisoformat, required=True)
    relatorio.add_argument("--fora", default="", help="nomes separados por espaço que ficaram fora da execução")

    argumentos = analisador.parse_args()
    if argumentos.subcomando == "alvo-pr":
        if argumentos.arquivos is not None:
            arquivos = argumentos.arquivos.read_text(encoding="utf-8").splitlines()
        else:
            try:
                arquivos = arquivos_da_branch(argumentos.raiz, argumentos.base_ref)
            except subprocess.CalledProcessError as erro:
                sys.stderr.write(
                    f"Falha ao consultar a base Git: {erro.stderr.strip()}\n"
                    "Atualize a referência com git fetch ou informe outra --base-ref.\n",
                )
                return 1
        sys.stdout.write(f"tribunais={' '.join(alvo_do_pr(arquivos, argumentos.raiz))}\n")
        return 0

    suites = {rotulo: ler_suite(caminho) for rotulo, caminho in argumentos.suite}
    falhas: dict[str, str] = {}
    for rotulo, resumo in suites.items():
        if resumo is None:
            # Suíte que não terminou entra na lista para que a mudança de
            # estado (passou a não terminar, voltou a terminar) gere comentário.
            falhas[f"{rotulo}: a suíte não terminou"] = "sem JUnit; ver o registro da execução"
        else:
            falhas.update(resumo["falhas"])
    argumentos.corpo.write_text(
        montar_corpo(suites, falhas, argumentos.data, argumentos.execucao, argumentos.fora.split()), encoding="utf-8",
    )
    anteriores = ler_falhas_anteriores(argumentos.anterior)
    argumentos.comentario.write_text(
        montar_comentario(set(falhas), anteriores, argumentos.data, argumentos.execucao), encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
