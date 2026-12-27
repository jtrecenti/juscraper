"""O texto de um RTF, para o campo que o portal mostra com o código do RTF no lugar do texto."""
from __future__ import annotations

import re
from collections.abc import Iterator

from .texto import normalizar_texto

_MARCA = "{\\rtf"
_PARTES = re.compile(
    r"\\(?P<comando>[a-zA-Z]+)(?P<numero>-?\d+)? ?"
    r"|\\'(?P<byte>[0-9a-fA-F]{2})"
    r"|\\(?P<simbolo>[^a-zA-Z])"
    r"|(?P<chave>[{}])"
    r"|(?P<texto>[^\\{}\r\n]+)",
    re.S,
)
# Os grupos que guardam a formatação, e não o texto; ``\*`` marca os que só alguns programas entendem.
_SEM_TEXTO = frozenset({
    "fonttbl", "colortbl", "stylesheet", "info", "pict",
    *(f"{parte}{pagina}" for parte in ("header", "footer") for pagina in ("", "l", "r", "f")),
})
_COMANDOS = dict.fromkeys(("par", "line", "page", "sect", "row"), "\n") | dict.fromkeys(("tab", "cell"), " ") | {
    "lquote": "‘", "rquote": "’", "ldblquote": "“", "rdblquote": "”", "endash": "–", "emdash": "—", "bullet": "•",
}
# A barra antes da quebra de linha é um parágrafo, como ``\par``.
_SIMBOLOS = {"~": " ", "\\": "\\", "{": "{", "}": "}", "_": "-", "\n": "\n", "\r": "\n"}


def rtf_para_texto(texto: str) -> str:
    """O texto do RTF, sem a formatação e com um parágrafo por linha; o que não é RTF volta como veio."""
    if not texto.lstrip().startswith(_MARCA):
        return texto
    saida: list[str] = []
    # O ``\uN`` vem seguido dos caracteres que o substituem em programa antigo, que não são texto a mais: um, ou
    # os que o ``\ucN`` disser.
    substitutos, pular = 1, 0
    for parte in _partes_com_texto(texto):
        if parte["comando"] == "u" and parte["numero"]:
            saida.append(chr(int(parte["numero"]) % 0x10000))
            pular = substitutos
            continue
        if parte["comando"] == "uc":
            substitutos = int(parte["numero"] or 1)
            continue
        trecho = _trecho(parte)
        saida.append(trecho[pular:])
        pular = max(0, pular - len(trecho))
    # O caractere fora do plano básico vem em dois ``\uN``, a juntar num só.
    lido = "".join(saida).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    linhas = (" ".join(linha.split()) for linha in normalizar_texto(lido).split("\n"))
    return "\n".join(linha for linha in linhas if linha)


def _partes_com_texto(texto: str) -> Iterator[re.Match[str]]:
    """As partes do RTF fora das chaves e dos grupos que são só formatação."""
    # Um item por grupo aberto: se o texto dele é só formatação.
    ignorados = [False]
    for parte in _PARTES.finditer(texto):
        if parte["chave"] == "{":
            ignorados.append(ignorados[-1])
        elif parte["chave"]:
            ignorados = ignorados[:-1] or [False]  # a chave a mais, no fim do RTF malformado, não fecha nada
        elif parte["comando"] in _SEM_TEXTO or parte["simbolo"] == "*":
            ignorados[-1] = True
        elif not ignorados[-1]:
            yield parte


def _trecho(parte: re.Match[str]) -> str:
    """O texto de uma parte do RTF; o byte sai como o código dele, que ``normalizar_texto`` lê no windows-1252."""
    if parte["byte"]:
        return chr(int(parte["byte"], 16))
    if parte["simbolo"]:
        return _SIMBOLOS.get(parte["simbolo"], "")
    return parte["texto"] or _COMANDOS.get(parte["comando"], "")
