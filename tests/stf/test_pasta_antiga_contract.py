"""Pasta antiga da retomada do STF (``version`` 1): lida e retomada até a 0.8.0, com ``DeprecationWarning``.

A coleta nova grava no formato comum; a pasta gravada antes dele segue pelo
código antigo (``_checkpoint.py`` e ``_collection.py``), com as garantias de
antes: a janela incompleta recomeça numa tentativa nova, sem unir as
tentativas, e o checkpoint corrompido ou de outra busca é recusado antes de
requisitar. As pastas antigas são gravadas pelo ``Collection`` direto
(``coletar_no_formato_antigo``), como a 0.6.0 gravava. Sai na 0.8.0.
"""

import copy
import hashlib
import json
from pathlib import Path

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.stf._checkpoint import Checkpoint
from tests._helpers import relogio_do_intervalo
from tests.stf._collection_helpers import (
    Source,
    coletar_no_formato_antigo,
    data_payloads,
    make_rows,
    manifest,
    write_manifest,
)

AVISO = "formato antigo do STF"


@pytest.fixture
def stf():
    return jus.scraper("stf", waf_token="secret-test-token", sleep_time=0)


def retomar(stf, **kwargs):
    """``listar_decisoes`` na pasta antiga: segue pelo código antigo, com ``DeprecationWarning``."""
    with pytest.warns(DeprecationWarning, match=AVISO):
        return stf.listar_decisoes(**kwargs)


@responses.activate
def test_pasta_antiga_completa_e_lida_sem_requisicao_e_com_aviso(stf, tmp_path):
    source = Source(make_rows(3)).install()
    sem_retomada = stf.listar_decisoes(tamanho_pagina=2)
    coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)
    source.payloads.clear()

    with pytest.warns(DeprecationWarning, match=r"formato antigo do STF.*0\.8\.0") as avisos:
        df = stf.listar_decisoes(tamanho_pagina=2, retomada=tmp_path)

    pd.testing.assert_frame_equal(df, sem_retomada)
    assert not source.payloads
    assert str(tmp_path) in str(avisos[0].message)
    assert manifest(tmp_path)["version"] == 1
    assert not (tmp_path / "indice.jsonl").exists()


@responses.activate
def test_manifesto_de_outro_raspador_com_version_nao_e_pasta_antiga_do_stf(stf, tmp_path):
    """O checkpoint do Falcão também tem ``version``: vai ao motor comum, que o recusa, sem o aviso do STF."""
    source = Source(make_rows(1)).install()
    write_manifest(tmp_path, {"version": 1, "identity": {}, "total": 3})
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        stf.listar_decisoes(retomada=tmp_path)
    assert not source.payloads


@responses.activate
def test_resume_matches_uninterrupted_and_restarts_window(stf, tmp_path):
    source = Source(make_rows(6)).install()
    expected = stf.listar_decisoes(tamanho_pagina=2)
    source.payloads.clear()

    def interrupt(body):
        if body["from"] == 2:
            raise RuntimeError("interrupt")

    source.before = interrupt
    with pytest.raises(RuntimeError, match="interrupt"):
        coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)
    original = manifest(tmp_path)
    first = original["root"]["attempts"][0]["pages"][0]
    assert (tmp_path / first["file"]).is_file()
    assert original["root"]["completed_at"] is None

    source.before = None
    source.payloads.clear()
    actual = retomar(stf, tamanho_pagina=2, retomada=tmp_path)
    pd.testing.assert_frame_equal(expected, actual)
    assert data_payloads(source)[0]["from"] == 0
    finished = manifest(tmp_path)
    assert len(finished["root"]["attempts"]) == 2
    assert finished["reference_time"] == original["reference_time"]
    assert (tmp_path / first["file"]).is_file()
    assert "secret-test-token" not in "".join(path.read_text(encoding="utf-8") for path in tmp_path.iterdir())
    origins = {
        body["query"]["function_score"]["functions"][0]["exp"]["julgamento_data"]["origin"] for body in source.payloads
    }
    assert origins == {original["reference_time"]}
    source.payloads.clear()
    pd.testing.assert_frame_equal(actual, retomar(stf, tamanho_pagina=2, retomada=tmp_path))
    assert not source.payloads


@responses.activate
def test_crash_between_page_and_manifest_preserves_orphan(stf, tmp_path, monkeypatch):
    source = Source(make_rows(3)).install()
    save = Checkpoint.save

    def crash(store):
        if store.manifest.root.attempts and store.manifest.root.attempts[-1].pages:
            raise RuntimeError("after page")
        save(store)

    with monkeypatch.context() as patch:
        patch.setattr(Checkpoint, "save", crash)
        with pytest.raises(RuntimeError, match="after page"):
            coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)
    files = set(tmp_path.glob("*.json")) - {tmp_path / "manifest.json"}
    assert len(files) == 1
    assert not manifest(tmp_path)["root"]["attempts"][0]["pages"]
    source.payloads.clear()
    df = retomar(stf, tamanho_pagina=2, retomada=tmp_path)
    assert len(df) == 3
    assert data_payloads(source)[0]["from"] == 0
    assert all(path.exists() for path in files)


@responses.activate
def test_resume_does_not_union_abandoned_attempt(stf, tmp_path):
    source = Source(make_rows(4)).install()
    source.before = lambda body: (_ for _ in ()).throw(RuntimeError("stop")) if body["from"] == 2 else None
    with pytest.raises(RuntimeError):
        coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)
    old_id = source.rows[0]["id"]
    source.rows[0] = dict(source.rows[0], id="replacement")
    source.before = None
    df = retomar(stf, tamanho_pagina=2, retomada=tmp_path)
    assert set(df.id) == {row["id"] for row in source.rows}
    assert old_id not in set(df.id)
    assert any(
        old_id in path.read_text(encoding="utf-8") for path in tmp_path.glob("*.json") if path.name != "manifest.json"
    )


@pytest.mark.parametrize("change", [{"pesquisa": "different"}, {"tamanho_pagina": 1}, {"paginas": [1]}])
@responses.activate
def test_incompatible_resume_before_http(stf, tmp_path, change):
    source = Source(make_rows(2)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path)
    source.payloads.clear()
    with pytest.raises(PastaRecusadaError, match="incompatível"):
        retomar(stf, retomada=tmp_path, **change)
    assert not source.payloads


@responses.activate
def test_checkpoint_from_score_order_contract_is_rejected_before_http(stf, tmp_path):
    source = Source(make_rows(2)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path)
    antigo = manifest(tmp_path)
    antigo["identity"]["contract"] = "exact-counts-disjoint-days-score-id-v1"
    write_manifest(tmp_path, antigo)
    source.payloads.clear()
    with pytest.raises(ValueError, match="incompatível"):
        retomar(stf, retomada=tmp_path)
    assert not source.payloads


@pytest.mark.parametrize(
    "corruption", ["json", "version", "missing_root", "page", "checksum", "path", "total", "pages", "unknown"]
)
@responses.activate
def test_corrupt_checkpoint_rejected_before_http(stf, tmp_path, corruption):
    source = Source(make_rows(3)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path, tamanho_pagina=2)
    state = manifest(tmp_path)
    attempt = state["root"]["attempts"][-1]
    page = attempt["pages"][0]
    if corruption == "json":
        (tmp_path / "manifest.json").write_text("{", encoding="utf-8")
    elif corruption == "page":
        (tmp_path / page["file"]).rename(tmp_path / "missing-page")
    elif corruption == "checksum":
        (tmp_path / page["file"]).write_text("[]", encoding="utf-8")
    else:
        if corruption == "version":
            state["version"] = 99
        elif corruption == "missing_root":
            state.pop("root")
        elif corruption == "path":
            page["file"] = "../outside.json"
        elif corruption == "total":
            attempt["total_after"] = 99
        elif corruption == "pages":
            attempt["pages"].pop()
        elif corruption == "unknown":
            state["unexpected"] = True
        write_manifest(tmp_path, state)
    source.payloads.clear()
    # O manifesto ilegível não é do formato antigo: o motor comum o recusa, sem o aviso.
    chamar = stf.listar_decisoes if corruption == "json" else lambda **kwargs: retomar(stf, **kwargs)
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        chamar(retomada=tmp_path, tamanho_pagina=2)
    assert not source.payloads


@pytest.mark.parametrize("corruption", ["duplicate", "content", "symlink", "window_total", "missing_attempt"])
@responses.activate
def test_checkpoint_structural_corruption_before_http(stf, tmp_path, corruption):
    source = Source(make_rows(4)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path, tamanho_pagina=2)
    state = manifest(tmp_path)
    attempt = state["root"]["attempts"][-1]
    page = attempt["pages"][0]
    if corruption == "duplicate":
        attempt["pages"].append(copy.deepcopy(page))
    elif corruption == "content":
        data = b"{}"
        (tmp_path / page["file"]).write_bytes(data)
        page["sha256"] = hashlib.sha256(data).hexdigest()
    elif corruption == "symlink":
        original = tmp_path / page["file"]
        target = tmp_path / "saved-page"
        original.rename(target)
        original.symlink_to(target)
    elif corruption == "window_total":
        state["root"]["total_before"] = state["root"]["total_after"] = 99
    else:
        state["root"]["attempts"] = []
    write_manifest(tmp_path, state)
    source.payloads.clear()
    with pytest.raises(PastaRecusadaError, match="corrompido"):
        retomar(stf, retomada=tmp_path, tamanho_pagina=2)
    assert not source.payloads


@responses.activate
def test_cross_window_duplicate_never_marks_root_complete(stf, tmp_path, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._collection.MAX_REGISTROS", 4)
    monkeypatch.setattr("juscraper.courts.stf.download.MAX_REGISTROS", 4)
    rows = make_rows(6)
    rows[1]["id"] = rows[0]["id"]
    source = Source(rows).install()
    with pytest.raises(ValueError, match="duplicados entre janelas"):
        coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)
    state = manifest(tmp_path)
    assert state["root"]["completed_at"] is None
    assert state["root"]["children"][0]["completed_at"] is None
    source.payloads.clear()
    with pytest.raises(ValueError, match="duplicados entre janelas"):
        retomar(stf, tamanho_pagina=2, retomada=tmp_path)
    assert not source.payloads


@responses.activate
def test_completed_windows_are_not_refetched_on_resume(stf, tmp_path, monkeypatch):
    monkeypatch.setattr("juscraper.courts.stf._collection.MAX_REGISTROS", 2)
    source = Source(make_rows(4)).install()

    def interrupt(body):
        query = json.dumps(body["query"])
        if body["size"] and "02011988" in query:
            raise RuntimeError("stop")

    source.before = interrupt
    with pytest.raises(RuntimeError):
        coletar_no_formato_antigo(stf, retomada=tmp_path)
    first = manifest(tmp_path)["root"]["children"][0]["children"][0]
    assert first["completed_at"]
    source.before = None
    source.payloads.clear()
    assert len(retomar(stf, retomada=tmp_path)) == 4
    assert all("01011988" not in json.dumps(body["query"]) for body in data_payloads(source))
    assert manifest(tmp_path)["root"]["children"][0]["children"][0]["completed_at"] == first["completed_at"]


@responses.activate
def test_checkpoint_lock_rejects_parallel_resume_before_http(stf, tmp_path):
    source = Source(make_rows(2)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path)
    state = manifest(tmp_path)
    store = Checkpoint(tmp_path, identity=state["identity"])
    source.payloads.clear()
    try:
        with pytest.raises(PastaRecusadaError, match="em uso"):
            retomar(stf, retomada=tmp_path)
        assert not source.payloads
    finally:
        store.close()


@responses.activate
@pytest.mark.usefixtures("copia_da_trava")
def test_retomada_no_mesmo_processo_com_copia_da_trava_aberta(stf, tmp_path):
    """A cópia da trava que um filho de ``fork`` herda não recusa a retomada no mesmo processo."""
    Source(make_rows(2)).install()
    coletar_no_formato_antigo(stf, retomada=tmp_path)

    assert len(retomar(stf, retomada=tmp_path)) == 2


@responses.activate
def test_manifest_replace_failure_keeps_previous_progress(stf, tmp_path, monkeypatch):
    Source(make_rows(3)).install()
    replace = Path.replace

    def fail_after_page(path, target):
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["root"]["attempts"] and state["root"]["attempts"][-1]["pages"]:
            raise OSError("replace failed")
        return replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_after_page)
        with pytest.raises(OSError, match="replace failed"):
            coletar_no_formato_antigo(stf, retomada=tmp_path)
    state = manifest(tmp_path)
    assert not state["root"]["attempts"][-1]["pages"]
    assert list(tmp_path.glob("manifest-*.tmp"))
    assert len(retomar(stf, retomada=tmp_path)) == 3


@responses.activate
def test_pausa_de_sleep_time_entre_as_buscas_da_pasta_antiga(tmp_path, mocker):
    """Cada busca depois da primeira (contagem, páginas, recontagem) sai a ``sleep_time`` da anterior.

    Três decisões em páginas de duas: a contagem, as páginas 1 e 2 e a
    recontagem que fecha a janela, quatro buscas e três pausas.
    """
    pausas = relogio_do_intervalo(mocker)
    source = Source(make_rows(3)).install()
    stf = jus.scraper("stf", waf_token="secret-test-token", sleep_time=0.25)

    df = coletar_no_formato_antigo(stf, tamanho_pagina=2, retomada=tmp_path)

    assert len(df) == 3
    assert len(source.payloads) == 4
    assert pausas == [0.25, 0.25, 0.25]
