"""Leitura e gravação dos samples com gzip (``tests/_samples.py``)."""
from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from tests._samples import (
    LIMIAR,
    SEM_GZIP,
    TESTS,
    abrir,
    arquivo_do_sample,
    comprimir_grandes,
    gravados_duas_vezes,
    ler_sample,
    ler_sample_texto,
    samples_em,
)
from tests._tooling import exigir_sem_sobra

GRANDE = b"<p>a\xe7\xe3o</p>\r\n" * LIMIAR


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    """``samples/cjsg`` de um tribunal com um sample grande e um pequeno, já comprimidos."""
    pasta = tmp_path / "tjxx" / "samples" / "cjsg"
    pasta.mkdir(parents=True)
    (pasta / "grande.html").write_bytes(GRANDE)
    (pasta / "pequeno.html").write_bytes(b"x\r\n")
    assert comprimir_grandes(tmp_path) == [pasta / "grande.html"]
    return pasta


def test_nenhum_sample_gravado_duas_vezes() -> None:
    assert gravados_duas_vezes() == [], "captura nova ao lado da antiga: rode python -m tests._samples"


def test_excecoes_sem_gzip_ainda_valem() -> None:
    grandes = {nome for nome in SEM_GZIP if (TESTS / nome).is_file() and (TESTS / nome).stat().st_size >= LIMIAR}
    exigir_sem_sobra("SEM_GZIP", SEM_GZIP, grandes)


def test_so_o_grande_e_comprimido_e_os_bytes_voltam_iguais(pasta: Path) -> None:
    assert sorted(arquivo.name for arquivo in pasta.iterdir()) == ["grande.html.gz", "pequeno.html"]
    assert ler_sample(pasta / "grande.html") == GRANDE
    assert ler_sample(pasta / "pequeno.html") == b"x\r\n"


def test_nomes_logicos_sem_o_gz(pasta: Path) -> None:
    esperados = [pasta / "grande.html", pasta / "pequeno.html"]
    assert samples_em(pasta) == samples_em(pasta, "*.html") == esperados
    assert samples_em(pasta.parents[2], "*/samples/**/*") == esperados
    assert samples_em(pasta, "*.json") == []


def test_texto_troca_a_quebra_de_linha_como_o_read_text(pasta: Path) -> None:
    abertos = gzip.decompress((pasta / "grande.html.gz").read_bytes())
    (pasta / "comum.txt").write_bytes(abertos)
    assert ler_sample_texto(pasta / "grande.html", "latin-1") == (pasta / "comum.txt").read_text(encoding="latin-1")


def test_sample_ausente_diz_o_nome_logico(pasta: Path) -> None:
    with pytest.raises(FileNotFoundError, match=r"nada\.html'$"):
        ler_sample(pasta / "nada.html")


def test_captura_nova_ao_lado_da_antiga_e_achada_e_refeita(pasta: Path) -> None:
    (pasta / "grande.html").write_bytes(b"agora pequeno")
    assert gravados_duas_vezes(pasta.parents[2]) == [pasta / "grande.html"]
    comprimir_grandes(pasta.parents[2])
    assert gravados_duas_vezes(pasta.parents[2]) == []
    assert ler_sample(pasta / "grande.html") == b"agora pequeno"


def test_comprimir_de_novo_da_os_mesmos_bytes(pasta: Path) -> None:
    antes = (pasta / "grande.html.gz").read_bytes()
    abrir([pasta / "grande.html"])
    assert (pasta / "grande.html").read_bytes() == GRANDE
    assert not (pasta / "grande.html.gz").exists()
    comprimir_grandes(pasta.parents[2])
    assert (pasta / "grande.html.gz").read_bytes() == antes


def test_parser_de_arquivo_recebe_um_arquivo_comum_com_o_mesmo_nome() -> None:
    comprimido = next(TESTS.glob("*/samples/**/*.html.gz"))
    logico = comprimido.with_suffix("")
    aberto = arquivo_do_sample(logico)
    assert aberto.name == logico.name
    assert aberto.read_bytes() == ler_sample(logico)
    comum = TESTS / next(iter(SEM_GZIP))
    assert arquivo_do_sample(comum) == comum
