"""Contratos das cópias que o TJES guarda da mesma decisão: mesmo processo e ``id_bin``, outro ``id`` (#1459)."""
import json
import warnings

import pytest
import responses

import juscraper as jus
from juscraper.courts.tjes.exceptions import DecisoesRepetidasWarning
from tests._helpers import load_sample
from tests.tjes._cjsg_contract import BASE, TAMANHO_DOS_SAMPLES

pytestmark = pytest.mark.usefixtures("pausas")

SENTENCAS = "cjpg/results_normal_page_01.json"
MONOCRATICAS = "cjsg/results_pje2g_mono_page_01.json"


def _documentos(sample: str) -> list[dict]:
    documentos: list[dict] = json.loads(load_sample("tjes", sample))["docs"]
    return documentos


def _responder(sample: str, *paginas: list[dict]) -> None:
    """Registra as ``paginas`` como a busca inteira, com os demais campos da resposta do ``sample``."""
    resposta = json.loads(load_sample("tjes", sample))
    total = sum(len(docs) for docs in paginas)
    for docs in paginas:
        responses.get(BASE, json={**resposta, "docs": docs, "total": total, "total_pages": len(paginas)})


def _chaves(docs: list[dict]) -> set[tuple]:
    return {(doc["nr_processo"], doc["id_bin"]) for doc in docs}


@pytest.mark.parametrize("com_pasta", [False, True])
@responses.activate
def test_cjpg_completo_traz_cada_sentenca_uma_vez(tmp_path, com_pasta):
    """As cópias saem também quando caem em páginas diferentes e quando a tabela vem da pasta de ``retomada``."""
    docs = _documentos(SENTENCAS)
    # Ímpares e pares em páginas diferentes: as cópias, vizinhas no sample, se separam.
    _responder(SENTENCAS, docs[::2], docs[1::2])
    extras = {"retomada": tmp_path} if com_pasta else {}

    with pytest.warns(DecisoesRepetidasWarning, match=r"TJES cjpg: 4 de 20 linha\(s\) são cópias.*saíram da tabela"):
        df = jus.scraper("tjes").cjpg("obrigacao de fazer", tamanho_pagina=10, **extras)

    assert set(zip(df["processo"], df["id_bin"], strict=True)) == _chaves(docs)
    assert len(df) == 16
    assert list(df.index) == list(range(16))


@pytest.mark.parametrize("invertida", [False, True])
@responses.activate
def test_fica_a_linha_com_a_localizacao(invertida):
    """Uma das cópias vem sem ``localizacao``, ora a primeira, ora a segunda."""
    docs = _documentos(SENTENCAS)[:: -1 if invertida else 1]
    _responder(SENTENCAS, docs)

    with pytest.warns(DecisoesRepetidasWarning):
        df = jus.scraper("tjes").cjpg("obrigacao de fazer", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    com_localizacao = {(doc["nr_processo"], doc["id_bin"]) for doc in docs if doc.get("localizacao")}
    na_tabela = df[df["localizacao"].notna()]
    assert set(zip(na_tabela["processo"], na_tabela["id_bin"], strict=True)) == com_localizacao
    # A ordem é a do portal.
    ids = [doc["id"] for doc in docs]
    assert [ids.index(i) for i in df["id"]] == sorted(ids.index(i) for i in df["id"])


@responses.activate
def test_cjsg_completo_tira_as_copias_das_monocraticas():
    docs = _documentos(MONOCRATICAS)
    _responder(MONOCRATICAS, docs)

    with pytest.warns(DecisoesRepetidasWarning, match=r"TJES cjsg: 3 de 20 linha\(s\) são cópias"):
        df = jus.scraper("tjes").cjsg("dano moral", core="pje2g_mono", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == len(_chaves(docs)) == 17


@pytest.mark.parametrize(
    ("metodo", "sample", "extras", "n_copias"),
    [("cjpg", SENTENCAS, {}, 4), ("cjsg", MONOCRATICAS, {"core": "pje2g_mono"}, 3)],
)
@responses.activate
def test_com_paginas_as_copias_ficam_e_o_aviso_as_conta(metodo, sample, extras, n_copias):
    docs = _documentos(sample)
    _responder(sample, docs)
    tjes = jus.scraper("tjes")

    with pytest.warns(DecisoesRepetidasWarning, match=rf"{n_copias} de 20 linha\(s\) .*continuam na tabela"):
        df = getattr(tjes, metodo)("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **extras)

    assert list(df["id"]) == [doc["id"] for doc in docs]


@responses.activate
def test_a_linha_sem_id_bin_nunca_e_copia():
    """Sem o documento, duas decisões do mesmo processo não se distinguem de cópias: ficam as duas."""
    docs = [{**doc, "id_bin": None} for doc in _documentos(SENTENCAS)]
    _responder(SENTENCAS, docs)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjes").cjpg("obrigacao de fazer", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20


@responses.activate
def test_o_texto_diferente_nao_e_copia():
    """O mesmo ``id_bin`` com outro texto não foi visto; se vier, a coleta completa não perde a decisão."""
    docs = _documentos(SENTENCAS)
    docs = [{**doc, "inteiro_teor": f"{doc['inteiro_teor']} {posicao}"} for posicao, doc in enumerate(docs)]
    _responder(SENTENCAS, docs)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjes").cjpg("obrigacao de fazer", tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == 20


@pytest.mark.parametrize(
    ("core", "sample"),
    [
        ("pje2g", "cjsg/results_normal_page_01.json"),
        ("legado", "cjsg/results_legado_page_01.json"),
        ("turma_recursal_legado", "cjsg/results_turma_recursal_numeros_curtos.json"),
    ],
)
@responses.activate
def test_os_demais_cores_saem_como_vem_sem_aviso(core, sample):
    """Os legados não têm ``id_bin``: o sample da Turma Recursal repete processo, em decisões de datas diferentes."""
    docs = _documentos(sample)
    _responder(sample, docs)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        df = jus.scraper("tjes").cjsg("recurso", core=core, tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert len(df) == len(docs)
