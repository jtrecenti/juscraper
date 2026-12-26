"""Guarda da origem dos samples: cada ``tests/<sigla>/samples/`` sai de um script de captura.

Sample é resposta real do portal, gravada pelo ``dump`` de um script de
``tests/fixtures/capture/``: ``<sigla>.py``, que cobre a pasta inteira, ou
``<sigla>_<endpoint>.py`` para cada ``samples/<endpoint>/``. A pasta de samples
sem script entra em ``SEM_SCRIPT``, com o motivo: a lista só encolhe, e
``test_excecoes_ainda_valem`` tira a pasta que ganhou script ou perdeu os
samples. Saída esperada do parser (golden) não é resposta de portal e fica fora
de ``samples/`` (como ``tests/tjsp/esperados/``); quem a acusa é o registro de
``tests/schemas/_output_columns.py``, em que todo arquivo da pasta é lido pelo
parser ou ignorado com motivo.
"""

from __future__ import annotations

from pathlib import Path

from tests._ast_do_pacote import RAIZ_TESTES
from tests._samples import samples_em

#: ``{"<pasta de tests/>": "<motivo>"}``: pastas com samples e sem script de captura.
SEM_SCRIPT: dict[str, str] = {
    "_trf": (
        "detalhe do PJe da família (TRF5, TJPE) capturado do TRF3 em ee7eeecb8, antes de o TRF3 "
        "passar à API JSON; nenhum script recaptura do TRF3"
    ),
    "pdpj": "captura com credencial gov.br, feita fora de script",
}


def sem_script(raiz: Path = RAIZ_TESTES) -> list[str]:
    """Pastas de ``raiz`` com samples sem ``<pasta>.py`` nem ``<pasta>_<endpoint>.py`` em ``fixtures/capture/``.

    Arquivo oculto (``.DS_Store``), que o git não guarda, não conta como sample.
    """
    capture = raiz / "fixtures" / "capture"
    endpoints = {
        arquivo.relative_to(raiz).parts[:3:2]
        for arquivo in samples_em(raiz, "*/samples/**/*")
        if not arquivo.name.startswith(".")
    }
    return sorted({
        pasta
        for pasta, endpoint in endpoints
        if not (capture / f"{pasta}.py").is_file() and not (capture / f"{pasta}_{endpoint}.py").is_file()
    })


def excecoes_vencidas(excecoes: dict[str, str], raiz: Path = RAIZ_TESTES) -> list[str]:
    """Exceções cuja pasta já tem script de captura ou não tem mais samples."""
    return sorted(set(excecoes) - set(sem_script(raiz)))


def test_toda_pasta_de_samples_tem_script_de_captura() -> None:
    sem_origem = sorted(set(sem_script()) - set(SEM_SCRIPT))
    assert sem_origem == [], (
        "samples sem script de captura: grave-os por tests/fixtures/capture/<sigla>.py "
        "(ou <sigla>_<endpoint>.py), que pseudonimiza pelo dump, ou ponha a pasta em SEM_SCRIPT com o motivo"
    )


def test_excecoes_ainda_valem() -> None:
    assert excecoes_vencidas(SEM_SCRIPT) == [], "tire de SEM_SCRIPT a pasta que ganhou script ou perdeu os samples"


def _escrever(raiz: Path, arquivos: list[str]) -> None:
    for nome in arquivos:
        caminho = raiz / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_text("", encoding="utf-8")


def test_script_da_sigla_ou_do_endpoint_aceita(tmp_path: Path) -> None:
    _escrever(
        tmp_path,
        [
            "tjxx/samples/cjsg/a.html",
            "tjxx/samples/cpopg/b.html",
            "tjyy/samples/cpopg/b.html",
            "tjww/samples/.DS_Store",
            "fixtures/capture/tjxx.py",
            "fixtures/capture/tjyy_cpopg.py",
        ],
    )
    assert sem_script(tmp_path) == []


def test_sigla_nova_sem_script_reprova(tmp_path: Path) -> None:
    """Nem o script de outro endpoint (``tjxx_cpopg.py``), nem o de outra sigla, cobre ``tjxx/samples/cjsg/``."""
    _escrever(
        tmp_path,
        [
            "tjxx/samples/cpopg/a.html",
            "tjxx/samples/cjsg/b.html",
            "fixtures/capture/tjxx_cpopg.py",
            "fixtures/capture/tjxx_sso.py",
            "fixtures/capture/tjyy.py",
        ],
    )
    assert sem_script(tmp_path) == ["tjxx"]


def test_excecao_que_nao_vale_mais_reprova(tmp_path: Path) -> None:
    _escrever(tmp_path, ["pdpj/samples/existe/true.json", "fixtures/capture/pdpj.py", "tjxx/samples/cjsg/a.html"])
    # ``pdpj`` ganhou script; ``tjww`` nunca teve samples; ``tjxx`` segue sem script.
    assert excecoes_vencidas({"pdpj": "m", "tjww": "m", "tjxx": "m"}, tmp_path) == ["pdpj", "tjww"]
