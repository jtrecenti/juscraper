"""Aviso do ``cjsg`` do eSAJ para a linha com ``data_julgamento`` fora do intervalo pedido.

O filtro de data é aplicado pelo portal, e no TJSP parte dos acórdãos casa com
ele no dia seguinte ao da data mostrada (medido em 30/11/2026: a janela de
01/06/2021 trouxe 8 de 41 acórdãos datados de 31/05/2021). O ``cjsg`` devolve
as linhas como vieram e avisa quantas estão fora, uma vez por busca, contra o
intervalo de quem chamou, e não contra as janelas internas do ``auto_chunk``.

Mocka ``cjsg_download``/``cjsg_parse``, como ``test_cjsg_auto_chunk_contract.py``.
"""
import warnings
from datetime import date

import pandas as pd
import pytest

import juscraper as jus
from juscraper.courts.tjsp.client import TJSPScraper
from juscraper.courts.tjsp.exceptions import DecisoesNoEprocWarning

_AVISO = "data_julgamento fora do intervalo pedido"


def _linhas(*datas: date | None, em_texto: bool = False) -> pd.DataFrame:
    """Linhas do ``cjsg_parse`` do eSAJ, com a data em ``date`` e ``NaT`` a que falta.

    ``em_texto`` dá a página gravada com ``retomada`` antes de a data sair em
    ``date``, em texto ``DD/MM/AAAA``.
    """
    if em_texto:
        valores: list[object] = [d.strftime("%d/%m/%Y") if d else None for d in datas]
    else:
        valores = [d if d else pd.NaT for d in datas]
    return pd.DataFrame({
        "cd_acordao": [f"{i}-{d}" for i, d in enumerate(datas)],
        "data_julgamento": pd.Series(valores, dtype=object),
    })


def _patch(mocker, *tabelas: pd.DataFrame):
    mocker.patch.object(TJSPScraper, "_cjsg_baixar", return_value="/fake/path")
    parse = mocker.patch.object(TJSPScraper, "_cjsg_parse", side_effect=list(tabelas))
    mocker.patch("juscraper.courts._esaj.janelas.shutil.rmtree")
    return parse


def test_avisa_a_linha_fora_do_intervalo_sem_tira_la(tmp_path, mocker):
    """O caso medido: a janela de um dia traz a véspera; a linha fica, e o aviso a conta."""
    _patch(mocker, _linhas(date(2021, 5, 31), date(2021, 6, 1), date(2021, 6, 1)))

    with pytest.warns(UserWarning, match=rf"1 de 3 linhas têm {_AVISO} \(01/06/2021 a 01/06/2021\): 1 antes"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
            "dano moral", data_julgamento_inicio="01/06/2021", data_julgamento_fim="01/06/2021",
        )

    assert len(df) == 3


def test_conta_tambem_a_data_em_texto_da_retomada_antiga(tmp_path, mocker):
    """A página gravada com ``retomada`` antes da troca traz a data em texto, que o aviso ainda lê."""
    _patch(mocker, _linhas(date(2021, 5, 31), date(2021, 6, 1), None, em_texto=True))

    with pytest.warns(UserWarning, match=rf"1 de 3 linhas têm {_AVISO} .*: 1 antes"):
        jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
            "dano moral", data_julgamento_inicio="01/06/2021", data_julgamento_fim="01/06/2021",
        )


@pytest.mark.filterwarnings("ignore:'data_julgamento_fim' não foi informada:UserWarning")
def test_conta_as_duas_pontas_e_aceita_o_limite_aberto(tmp_path, mocker):
    _patch(
        mocker,
        _linhas(date(2021, 5, 31), date(2021, 6, 2), date(2021, 6, 1), None),
        _linhas(date(2026, 5, 31), date(2026, 6, 2)),
    )
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with pytest.warns(UserWarning, match=r"2 de 4 linhas .*: 1 antes do início e 1 depois do fim"):
        scraper.cjsg("dano moral", data_julgamento_inicio="01/06/2021", data_julgamento_fim="01/06/2021")
    # Só o início informado: o fim aberto, que a biblioteca completa com hoje, não conta.
    with pytest.warns(UserWarning, match=r"1 de 2 linhas .*\(01/06/2026 a …\): 1 antes do início e 0 depois"):
        scraper.cjsg("dano moral", data_julgamento_inicio="01/06/2026")


def test_sem_aviso_dentro_do_intervalo_e_sem_datas(tmp_path, mocker):
    _patch(mocker, _linhas(date(2021, 6, 1)), _linhas(date(2019, 1, 1)))
    scraper = jus.scraper("tjsp", download_path=str(tmp_path))

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        # O aviso do eproc tem teste próprio (test_cobertura_eproc_contract.py).
        warnings.filterwarnings("ignore", category=DecisoesNoEprocWarning)
        scraper.cjsg("dano moral", data_julgamento_inicio="01/06/2021", data_julgamento_fim="01/06/2021")
        scraper.cjsg("dano moral")


def test_auto_chunk_confere_uma_vez_contra_o_intervalo_inteiro(tmp_path, mocker):
    """A linha que cruza o limite entre duas janelas internas não avisa; a de fora do intervalo, uma vez só."""
    parse = _patch(
        mocker,
        # 1ª janela (2020): uma linha da véspera do intervalo pedido.
        _linhas(date(2019, 12, 31), date(2020, 6, 1)),
        # 2ª janela (2021): uma linha da véspera da janela, dentro do intervalo pedido.
        _linhas(date(2020, 12, 31), date(2021, 6, 1)),
    )

    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        df = jus.scraper("tjsp", download_path=str(tmp_path)).cjsg(
            "dano moral", data_julgamento_inicio="01/01/2020", data_julgamento_fim="31/12/2021",
        )

    assert parse.call_count == 2
    assert len(df) == 4
    fora = [str(a.message) for a in avisos if _AVISO in str(a.message)]
    assert len(fora) == 1
    assert "1 de 4 linhas" in fora[0]
    assert "(01/01/2020 a 31/12/2021)" in fora[0]
