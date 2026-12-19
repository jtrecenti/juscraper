"""Offline contract tests for ``auto_chunk`` em TJSP cjpg (issue #130).

Mesma estrutura de ``test_cjsg_auto_chunk_contract.py``, com dedup por
``cd_documento``, a decisão (#1089). Até #1089 a chave era ``id_processo``, e
o processo com decisões em janelas diferentes ficava só com a primeira.
"""
import warnings

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.exceptions import DecisoesNoEprocWarning
from tests._helpers import assert_unknown_kwarg_raises


def _patch_pipeline(mocker, parse_side_effect=None, parse_return=None):
    # O mesmo mock faz o ``_cjpg_download`` da busca numa janela só e o ``_cjpg_baixar`` de cada janela.
    download = mocker.patch.object(TJSPScraper, "_cjpg_download", return_value="/fake/path")
    mocker.patch.object(TJSPScraper, "_cjpg_baixar", new=download)
    if parse_side_effect is not None:
        parse = mocker.patch.object(TJSPScraper, "_cjpg_parse", side_effect=parse_side_effect)
    else:
        parse = mocker.patch.object(
            TJSPScraper,
            "_cjpg_parse",
            return_value=parse_return if parse_return is not None
            else pd.DataFrame({"id_processo": ["x"]}),
        )
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")
    return download, parse


def test_auto_chunk_false_long_window_raises(tmp_path):
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.raises(ValueError, match="no máximo 1 ano"):
        scraper.cjpg(
            "dano moral",
            data_julgamento_inicio="01/01/2022",
            data_julgamento_fim="31/12/2024",
            auto_chunk=False,
        )


def test_auto_chunk_default_short_window_is_noop(tmp_path, mocker):
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    df = scraper.cjpg(
        "dano moral",
        data_julgamento_inicio="2024-01-01",
        data_julgamento_fim="2024-12-31",
    )

    assert download.call_count == 1
    assert download.call_args.kwargs["data_julgamento_inicio"] == "01/01/2024"
    assert download.call_args.kwargs["data_julgamento_fim"] == "31/12/2024"
    assert list(df["id_processo"]) == ["x"]


def test_auto_chunk_default_long_window_chunks_and_dedups(tmp_path, mocker):
    counter = {"i": 0}

    def fake_parse(_path):
        counter["i"] += 1
        return pd.DataFrame({"cd_documento": [f"doc-{counter['i']}", "shared"]})

    download, _ = _patch_pipeline(mocker, parse_side_effect=fake_parse)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    df = scraper.cjpg(
        "dano moral",
        data_julgamento_inicio="01/01/2022",
        data_julgamento_fim="31/12/2024",
    )

    assert download.call_count == 3
    assert len(df) == 4
    assert (df["cd_documento"] == "shared").sum() == 1


def test_auto_chunk_mantem_as_decisoes_do_mesmo_processo_em_janelas_diferentes(tmp_path, mocker):
    """Sentença num ano e embargos de declaração no outro: duas decisões, o mesmo processo (#1089)."""
    janelas = iter([
        pd.DataFrame({"id_processo": ["1500001-23.2022.8.26.0050"], "cd_documento": ["111"]}),
        pd.DataFrame({"id_processo": ["1500001-23.2022.8.26.0050"], "cd_documento": ["222"]}),
        pd.DataFrame({"id_processo": [], "cd_documento": []}),
    ])
    _patch_pipeline(mocker, parse_side_effect=lambda _path: next(janelas))

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        classe=8657, data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024",
    )

    assert list(df["cd_documento"]) == ["111", "222"]


def test_auto_chunk_mantem_linhas_sem_cd_documento(tmp_path, mocker):
    """A linha sem o identificador não repete outra: as duas ficam."""
    janelas = iter([pd.DataFrame({"id_processo": ["a"], "cd_documento": [None]})] * 3)
    _patch_pipeline(mocker, parse_side_effect=lambda _path: next(janelas))

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        classe=8657, data_julgamento_inicio="01/01/2022", data_julgamento_fim="31/12/2024",
    )

    assert len(df) == 3


def test_auto_chunk_default_long_window_with_paginas_raises(tmp_path):
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))
    with pytest.raises(ValueError, match=r"auto_chunk.*paginas"):
        scraper.cjpg(
            "dano moral",
            paginas=range(1, 3),
            data_julgamento_inicio="01/01/2022",
            data_julgamento_fim="31/12/2024",
        )


def test_auto_chunk_default_short_window_with_paginas_ok(tmp_path, mocker):
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cjpg(
        "dano moral",
        paginas=range(1, 3),
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/12/2024",
    )

    assert download.call_count == 1
    _, kwargs = download.call_args
    assert kwargs["paginas"] == range(1, 3)


def test_auto_chunk_not_propagated_to_download(tmp_path, mocker):
    """`auto_chunk` nao deve aparecer nos kwargs propagados ao schema."""
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cjpg(
        "dano moral",
        data_julgamento_inicio="01/01/2024",
        data_julgamento_fim="31/12/2024",
    )

    download.assert_called_once()
    _, kwargs = download.call_args
    assert "auto_chunk" not in kwargs


def test_data_publicacao_long_window_raises_typeerror_immediately(tmp_path, mocker):
    """`data_publicacao_*` em TJSP cjpg + janela longa = TypeError imediato.

    InputCJPGEsaj nao herda DataPublicacaoMixin (TJSP cjpg nao suporta
    filtro por publicacao). Sem o sniff de schema upfront, o erro viria
    como N janelas falhando em UserWarning. Com o sniff, vira TypeError
    limpo antes de qualquer chamada a cjpg_download.
    """
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    assert_unknown_kwarg_raises(
        scraper.cjpg,
        "data_publicacao_inicio",
        "dano moral",
        valor="01/03/2023",
        data_julgamento_inicio="01/01/2022",
        data_julgamento_fim="31/12/2024",  # > 366 dias -> chunked
    )

    download.assert_not_called()


@pytest.mark.parametrize("pesquisa", ["via pesquisa", ""])
def test_pesquisa_long_window_reaches_every_window(tmp_path, mocker, pesquisa):
    """``pesquisa`` em janela longa chega a todas as janelas pela API pública.

    Se o valor se perdesse no orquestrador, cada janela rodaria com
    ``pesquisa=""``, uma busca sem termo que devolve todas as sentenças do
    período.
    """
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cjpg(
        pesquisa=pesquisa, classe="12728",
        data_julgamento_inicio="01/01/2022",
        data_julgamento_fim="31/12/2024",
    )

    # 01/01/2022 -> 31/12/2024 = 1096 dias = 3 janelas de até 366 dias.
    assert download.call_count == 3
    janelas = [call.args[0] for call in download.call_args_list]  # a entrada de cada janela
    assert [janela.pesquisa for janela in janelas] == [pesquisa] * 3
    assert all(janela.classe == "12728" for janela in janelas)


# --- Auto-fill de data parcial (refs bug TJSP cjpg) --------------------------
# Antes: o backend eSAJ recebia ``dadosConsulta.dtFim=`` vazio quando o
# usuário passava só ``data_julgamento_inicio`` e devolvia "tudo desde X até
# hoje", fazendo o paginador iterar sobre dezenas de milhares de páginas.
# Agora: o pipeline autopreenche a data faltante (``_fim=hoje`` ou
# ``_inicio=01/01/1990``) e emite ``UserWarning``.


def test_cjpg_so_data_inicio_deixa_o_fim_aberto_para_o_download(tmp_path, mocker):
    """Só ``data_julgamento_inicio`` numa janela só: ``cjpg_download`` recebe o fim aberto.

    O pipeline do download o completa com hoje (ou com o fim da primeira
    sessão da pasta de ``retomada``), avisa uma vez e o leva ao manifesto da
    pasta. O auto-chunk só o completa para decidir as janelas, sem aviso.
    """
    download, _ = _patch_pipeline(mocker)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        # O aviso do eproc tem teste próprio (test_cobertura_eproc_contract.py).
        warnings.filterwarnings("ignore", category=DecisoesNoEprocWarning)
        scraper.cjpg("dano moral", data_julgamento_inicio="01/04/2026")

    download.assert_called_once()
    _, kwargs = download.call_args
    assert kwargs["data_julgamento_inicio"] == "01/04/2026"
    assert kwargs["data_julgamento_fim"] is None


def test_cjpg_so_data_fim_dispara_auto_chunk_de_1990(tmp_path, mocker):
    """Só ``data_julgamento_fim`` → auto-fill ``_inicio=01/01/1990`` + auto-chunk."""
    counter = {"i": 0}

    def fake_parse(_path):
        counter["i"] += 1
        return pd.DataFrame({"id_processo": [f"proc-{counter['i']}"]})

    download, _ = _patch_pipeline(mocker, parse_side_effect=fake_parse)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=r"01/01/1990"):
        df = scraper.cjpg("dano moral", data_julgamento_fim="31/12/1991")

    # 01/01/1990 → 31/12/1991 = 2 anos de calendario = 2 janelas.
    assert download.call_count == 2
    assert len(df) == 2
