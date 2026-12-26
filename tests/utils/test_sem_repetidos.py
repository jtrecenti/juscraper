"""``sem_repetidos``: a regra das linhas repetidas entre janelas, também nas passadas do ``cjpg``."""
from __future__ import annotations

import pandas as pd

from juscraper.core.tabelas import sem_repetidos


def test_tira_a_repetida_e_fica_a_primeira():
    tabela = pd.DataFrame({"cd_documento": ["1", "2", "1"], "pagina": [1, 1, 2]})

    assert sem_repetidos(tabela, "cd_documento").to_dict("list") == {"cd_documento": ["1", "2"], "pagina": [1, 1]}


def test_com_tupla_so_repete_a_linha_igual_em_todas_as_colunas():
    tabela = pd.DataFrame({"cd_acordao": ["1", "1", "1", None, None], "cd_foro": ["0", "9061", "0", "0", "0"]})

    assert sem_repetidos(tabela, ("cd_acordao", "cd_foro"))["cd_foro"].tolist() == ["0", "9061", "0", "0"]
    assert len(sem_repetidos(tabela[["cd_acordao"]], ("cd_acordao", "cd_foro"))) == 3


def test_linha_sem_a_chave_fica():
    """Sem o identificador, nada diz que a linha repete outra (``None``, ``NaN`` e vazio)."""
    tabela = pd.DataFrame({"cd_documento": [None, None, float("nan"), "", " ", "1", "1"]})

    assert list(sem_repetidos(tabela, "cd_documento")["cd_documento"].fillna("-")) == ["-", "-", "-", "", " ", "1"]


def test_sem_a_coluna_vem_como_veio():
    tabela = pd.DataFrame({"id_processo": ["a", "a"]})

    assert sem_repetidos(tabela, "cd_documento") is tabela
