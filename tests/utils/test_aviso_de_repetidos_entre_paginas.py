"""O laço comum sem repasse avisa do item que veio em duas páginas: outro pode ter ficado de fora (#1458)."""
from __future__ import annotations

import warnings

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError
from juscraper.utils.pagination import Contagem, baixar_paginas_pedidas, selecao_de_paginas
from juscraper.utils.pagination.laco import OpcoesDoLaco
from juscraper.utils.pagination.retomada import Retomada

#: Três páginas de dois itens; o 2 vem de novo no lugar do 4, e as 6 linhas batem com o total.
INSTAVEL = [[1, 2], [3, 2], [5, 6]]
AVISO = r"^TJXX: 1 de 6 decisões da busca repetem o de outra página\."


def _baixar(paginas, *, pedidas=None, retomada=None, falha_na: int | None = None) -> list:
    def buscar(pagina: int) -> list:
        if pagina == falha_na:
            raise ConnectionError("queda")
        return list(paginas[pagina - 1])

    return baixar_paginas_pedidas(
        selecao_de_paginas(pedidas), buscar, lambda _: Contagem(n_pags=3, n_resultados=6, resultados_por_pagina=2),
        OpcoesDoLaco(
            tribunal="TJXX", sleep_time=0, itens="decisões", retomada=retomada,
            ler_parcial=lambda lidas: pd.DataFrame({"id": [item for pagina in lidas for item in pagina]}),
            itens_da_pagina=lambda pagina: (len(pagina), pagina),
        ),
    )


def _avisos(*args, **kwargs) -> list[str]:
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        _baixar(*args, **kwargs)
    return [str(aviso.message) for aviso in avisos]


def test_busca_inteira_avisa_e_nao_muda_as_paginas():
    with pytest.warns(UserWarning, match=AVISO):
        assert _baixar(INSTAVEL) == INSTAVEL


@pytest.mark.parametrize(
    "paginas",
    [
        pytest.param([[1, 2], [3, 4], [5, 6]], id="sem-repeticao"),
        pytest.param([[1, 1], [3, 4], [5, 6]], id="copia-na-mesma-pagina"),
        pytest.param([[1, None], [3, None], [5, ""]], id="sem-identificador"),
    ],
)
def test_sem_item_repetido_entre_paginas_nao_avisa(paginas):
    assert _avisos(paginas) == []


def test_paginas_explicitas_nao_avisam():
    assert _avisos(INSTAVEL, pedidas=[1, 2, 3]) == []


def test_aviso_que_vira_erro_leva_todas_as_paginas_e_diz_a_causa():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(ColetaParcialError, match=r"todas as 3 página\(s\) vieram.*repetem o de outra") as erro:
            _baixar(INSTAVEL)
    assert erro.value.resultado["id"].tolist() == [1, 2, 3, 2, 5, 6]


def test_retomada_conta_as_paginas_da_sessao_anterior(tmp_path):
    identidade = {"tribunal": "TJXX", "metodo": "cjsg", "busca": {}}
    primeira = Retomada(tmp_path / "coleta", identidade, None)
    with pytest.raises(ColetaParcialError):
        _baixar(INSTAVEL, retomada=primeira, falha_na=2)
    primeira.fechar()

    segunda = Retomada(tmp_path / "coleta", identidade, None)
    with pytest.warns(UserWarning, match=AVISO):
        _baixar(INSTAVEL, retomada=segunda)
    segunda.fechar()
