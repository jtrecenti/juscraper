"""Leitura dos samples, gravados como vieram do portal ou com gzip.

O sample a partir de :data:`LIMIAR` fica no repositório como ``<nome>.gz``. Quem
o lê usa sempre o nome lógico, sem o ``.gz`` (``results_normal_page_01.html``),
e não precisa saber como ele está gravado: :func:`ler_sample` devolve os bytes
do portal, :func:`samples_em` lista os nomes lógicos e :func:`arquivo_do_sample`
dá um caminho legível ao parser que recebe arquivo.

``python -m tests._samples`` comprime os samples grandes que uma captura gravou
sem gzip; ``python -m tests._samples --abrir <nome lógico>`` devolve um deles ao
arquivo comum, para edição ou para o CLI do ``_pseudonimizar``.
"""
from __future__ import annotations

import argparse
import functools
import gzip
import io
import tempfile
from collections.abc import Iterable
from pathlib import Path

TESTS = Path(__file__).parent
GZ = ".gz"

LIMIAR = 16 * 1024
"""Tamanho, em bytes, a partir do qual o sample é comprimido.

Os menores somam 1,7 MB em 425 arquivos e continuam legíveis no diff.
"""

SEM_GZIP = frozenset({
    "tjmt/samples/cjsg/results_normal_page_01.json",
    "tjrj/samples/cjsg/xhr_single_page.json",
    "tjrn/samples/cjsg/decisoes_acordao.json",
    "tjro/samples/cjsg/inteiro_teor_completo.json",
    "tse/samples/cjsg/single_page.json",
})
"""Samples grandes que ficam sem gzip: ``tests/test_campo_de_texto_cru.py`` os lê com ``Path.read_text``."""


def _comprimido(caminho: Path) -> Path:
    return caminho.with_name(caminho.name + GZ)


def nome_logico(arquivo: Path) -> Path:
    """O caminho do sample sem o ``.gz`` da gravação."""
    return arquivo.with_name(arquivo.name.removesuffix(GZ))


def ler_sample(caminho: Path) -> bytes:
    """Os bytes do sample de nome lógico ``caminho``, como o portal os mandou.

    Raises:
        FileNotFoundError: O sample não existe, nem comum nem comprimido.
    """
    try:
        return caminho.read_bytes()
    except FileNotFoundError:
        comprimido = _comprimido(caminho)
        if not comprimido.is_file():
            raise
        return gzip.decompress(comprimido.read_bytes())


def ler_sample_texto(caminho: Path, encoding: str = "utf-8") -> str:
    r"""O sample como ``Path.read_text`` o leria, com ``\r\n`` trocado por ``\n``."""
    return io.TextIOWrapper(io.BytesIO(ler_sample(caminho)), encoding=encoding).read()


def samples_em(pasta: Path, padrao: str = "*") -> list[Path]:
    """Os nomes lógicos, em ordem, dos samples de ``pasta`` que casam com ``padrao``, comprimidos ou não."""
    achados = {*pasta.glob(padrao), *pasta.glob(padrao + GZ)}
    return sorted({nome_logico(arquivo) for arquivo in achados if arquivo.is_file()})


@functools.cache
def _pasta_dos_abertos() -> tempfile.TemporaryDirectory[str]:
    """A pasta temporária do processo, apagada na saída dele."""
    return tempfile.TemporaryDirectory(prefix="samples_abertos_")


def arquivo_do_sample(caminho: Path) -> Path:
    """Um arquivo comum com o conteúdo do sample, para o parser que lê do disco.

    O sample gravado sem gzip é ele mesmo; o comprimido é aberto, com o mesmo
    nome, numa pasta temporária.
    """
    if caminho.is_file():
        return caminho
    aberto = Path(_pasta_dos_abertos().name) / caminho.absolute().relative_to(TESTS)
    if not aberto.is_file():
        aberto.parent.mkdir(parents=True, exist_ok=True)
        aberto.write_bytes(ler_sample(caminho))
    return aberto


def gravados_duas_vezes(raiz: Path = TESTS) -> list[Path]:
    """Os samples com o arquivo comum e o ``.gz``: a captura nova não pode conviver com a antiga."""
    return sorted(
        nome_logico(arquivo) for arquivo in raiz.glob(f"*/samples/**/*{GZ}") if nome_logico(arquivo).is_file()
    )


def comprimir_grandes(raiz: Path = TESTS) -> list[Path]:
    """Troca por ``.gz`` cada sample a partir de :data:`LIMIAR` e o que já tinha ``.gz`` de uma captura antiga."""
    refeitos = []
    for caminho in sorted(raiz.glob("*/samples/**/*")):
        if not caminho.is_file() or caminho.suffix == GZ or caminho.name.startswith("."):
            continue
        comprimido = _comprimido(caminho)
        conteudo = caminho.read_bytes()
        if len(conteudo) >= LIMIAR and caminho.relative_to(raiz).as_posix() not in SEM_GZIP:
            # Sem o horário no cabeçalho, comprimir de novo o mesmo conteúdo dá os mesmos bytes.
            comprimido.write_bytes(gzip.compress(conteudo, 9, mtime=0))
            caminho.unlink()
        elif comprimido.is_file():
            comprimido.unlink()
        else:
            continue
        refeitos.append(caminho)
    return refeitos


def abrir(caminhos: Iterable[Path]) -> None:
    """Devolve cada sample comprimido ao arquivo comum e apaga o ``.gz``."""
    for caminho in caminhos:
        logico = nome_logico(caminho)
        logico.write_bytes(ler_sample(logico))
        _comprimido(logico).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> None:
    """Comprime os samples grandes gravados sem gzip ou, com ``--abrir``, desfaz a compressão."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--abrir", nargs="+", type=Path, default=[], metavar="SAMPLE")
    args = parser.parse_args(argv)
    if args.abrir:
        abrir(args.abrir)
        return
    for caminho in comprimir_grandes():
        print(caminho.relative_to(TESTS))  # noqa: T201 - a saída do comando


if __name__ == "__main__":
    main()
