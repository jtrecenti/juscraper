"""``auto_chunk`` no cjpg do TJSP: o que é só dele (issue #130).

O contrato comum ao cjsg está em ``test_cjsg_auto_chunk_contract.py``, que
roda nos dois métodos. Aqui ficam o dedup por ``cd_documento``, a decisão
(#1089; até então a chave era ``id_processo``, e o processo com decisões em
janelas diferentes ficava só com a primeira), a ``pesquisa`` em cada janela e
o autopreenchimento da data parcial.
"""
import warnings

import pandas as pd
import pytest

import juscraper as jus
from tests.tjsp._cjsg_auto_chunk_contract import _patch_pipeline


def test_auto_chunk_mantem_as_decisoes_do_mesmo_processo_em_janelas_diferentes(tmp_path, mocker):
    """Sentença num ano e embargos de declaração no outro: duas decisões, o mesmo processo (#1089)."""
    janelas = iter([
        pd.DataFrame({"processo": ["1500001-23.2022.8.26.0050"], "cd_documento": ["111"]}),
        pd.DataFrame({"processo": ["1500001-23.2022.8.26.0050"], "cd_documento": ["222"]}),
        pd.DataFrame({"processo": [], "cd_documento": []}),
    ])
    _patch_pipeline(mocker, "cjpg", parse_side_effect=lambda _path: next(janelas))

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        classe=8657, data_disponibilizacao_inicio="01/01/2022", data_disponibilizacao_fim="31/12/2024",
    )

    assert list(df["cd_documento"]) == ["111", "222"]


def test_auto_chunk_mantem_linhas_sem_cd_documento(tmp_path, mocker):
    """A linha sem o identificador não repete outra: as duas ficam."""
    janelas = iter([pd.DataFrame({"processo": ["a"], "cd_documento": [None]})] * 3)
    _patch_pipeline(mocker, "cjpg", parse_side_effect=lambda _path: next(janelas))

    df = jus.scraper("tjsp", download_path=str(tmp_path)).cjpg(
        classe=8657, data_disponibilizacao_inicio="01/01/2022", data_disponibilizacao_fim="31/12/2024",
    )

    assert len(df) == 3


@pytest.mark.parametrize("pesquisa", ["via pesquisa", ""])
def test_pesquisa_long_window_reaches_every_window(tmp_path, mocker, pesquisa):
    """``pesquisa`` em janela longa chega a todas as janelas pela API pública.

    Se o valor se perdesse no orquestrador, cada janela rodaria com
    ``pesquisa=""``, uma busca sem termo que devolve todas as sentenças do
    período.
    """
    download = _patch_pipeline(mocker, "cjpg")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    scraper.cjpg(
        pesquisa=pesquisa, classe="12728",
        data_disponibilizacao_inicio="01/01/2022",
        data_disponibilizacao_fim="31/12/2024",
    )

    # 01/01/2022 -> 31/12/2024 = 1096 dias = 3 janelas de até 366 dias.
    assert download.call_count == 3
    janelas = [call.args[0] for call in download.call_args_list]  # a entrada de cada janela
    assert [janela.pesquisa for janela in janelas] == [pesquisa] * 3
    assert all(janela.classe == "12728" for janela in janelas)


# --- Auto-fill de data parcial (refs bug TJSP cjpg) --------------------------
# Antes: o backend eSAJ recebia ``dadosConsulta.dtFim=`` vazio quando o
# usuário passava só ``data_disponibilizacao_inicio`` e devolvia "tudo desde X até
# hoje", fazendo o paginador iterar sobre dezenas de milhares de páginas.
# Agora: o pipeline autopreenche a data faltante (``_fim=hoje`` ou
# ``_inicio=01/01/1990``) e emite ``UserWarning``.


def test_cjpg_so_data_inicio_completa_o_fim_e_avisa_uma_vez(tmp_path, mocker):
    """Só ``data_disponibilizacao_inicio`` numa janela só: valida uma vez, completa o fim e avisa uma vez.

    O fim completado vai ao ``fins_abertos`` da entrada, que o leva ao manifesto da pasta de ``retomada``.
    """
    download = _patch_pipeline(mocker, "cjpg")
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        scraper.cjpg("dano moral", data_disponibilizacao_inicio="01/04/2026")

    abertos = [aviso for aviso in avisos if "'data_disponibilizacao_fim' não foi informada" in str(aviso.message)]
    assert len(abertos) == 1
    download.assert_called_once()
    inp = download.call_args.args[0]
    assert inp.data_disponibilizacao_inicio == "01/04/2026"
    assert inp.data_disponibilizacao_fim is not None
    assert inp.fins_abertos == {"data_disponibilizacao_fim": inp.data_disponibilizacao_fim}


def test_cjpg_so_data_fim_dispara_auto_chunk_de_1990(tmp_path, mocker):
    """Só ``data_disponibilizacao_fim`` → auto-fill ``_inicio=01/01/1990`` + auto-chunk."""
    counter = {"i": 0}

    def fake_parse(_path):
        counter["i"] += 1
        return pd.DataFrame({"processo": [f"proc-{counter['i']}"]})

    download = _patch_pipeline(mocker, "cjpg", parse_side_effect=fake_parse)
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=r"01/01/1990"):
        df = scraper.cjpg("dano moral", data_disponibilizacao_fim="31/12/1991")

    # 01/01/1990 → 31/12/1991 = 2 anos de calendario = 2 janelas.
    assert download.call_count == 2
    assert len(df) == 2
