"""Ajudantes dos contratos da pasta própria do ``cpopg``/``cposg`` composto.

O composto baixa em ``<download_path>/<metodo>_composto/<data>_<sufixo>`` e apaga
só essa pasta ao terminar (:func:`juscraper.courts._esaj.download.pasta_da_chamada`).
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace


def pasta_da_chamada_fixa(raiz: Path, mocker, metodo: str) -> Path:
    """A pasta que o composto cria para a chamada, já existente, para o teste pôr arquivos nela."""
    pasta = raiz / f"{metodo}_composto" / "fixa"
    pasta.mkdir(parents=True)
    # Só o ``tempfile`` de ``download.py``: o ``mkdtemp`` do resto do processo fica intacto.
    mocker.patch("juscraper.courts._esaj.download.tempfile", SimpleNamespace(mkdtemp=lambda **_: str(pasta)))
    return pasta


def pastas_da_chamada(raiz: Path, metodo: str) -> list[Path]:
    """As pastas de chamada que sobraram em ``raiz``; a pasta ``<metodo>_composto`` vazia pode ficar."""
    composto = raiz / f"{metodo}_composto"
    return sorted(composto.iterdir()) if composto.is_dir() else []


def arquivos_alheios(raiz: Path, metodo: str) -> dict[Path, str]:
    """Um download anterior do mesmo CNJ e um arquivo do usuário, que o composto não pode ler nem apagar."""
    anterior = raiz / metodo / "10001497120248260346" / "10001497120248260346_ANTIGO.html"
    anterior.parent.mkdir(parents=True)
    anterior.write_text("download anterior", encoding="utf-8")
    proprio = raiz / "planilha.csv"
    proprio.write_text("a,b\n", encoding="utf-8")
    return {anterior: "download anterior", proprio: "a,b\n"}


def intactos(alheios: dict[Path, str]) -> bool:
    """Os arquivos de :func:`arquivos_alheios` continuam com o conteúdo que tinham."""
    return {caminho: caminho.read_text(encoding="utf-8") for caminho in alheios} == alheios
