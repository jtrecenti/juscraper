"""Decisões distintas do ``cjpg`` do eSAJ contra o total anunciado, com novas passadas (#1089).

O portal falso (``tests/_esaj/_portal_cjpg.py``) monta cada página com as
linhas reais dos samples de cada tribunal, na ordem que o roteiro de cada busca manda:
a ordem instável do portal põe uma decisão em duas páginas vizinhas e deixa
outra de fora, com o número de linhas igual ao total (medição de 16/12/2026
em #1089, 04/09/2023, ação penal ordinária: 13 de 531 decisões de fora numa
de três passadas).
"""
from __future__ import annotations

import warnings
from typing import Any

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError
from juscraper.courts._esaj.schemas import MAX_PASSADAS, InputCJPGEsaj
from juscraper.utils.pagination import identidade_da_busca
from tests._esaj._portal_cjpg import SEM_LINK, TRIBUNAIS, N, PortalFalso

pytestmark = pytest.mark.usefixtures("pausas")

ESTAVEL = {1: list(range(10)), 2: list(range(10, 20)), 3: [20]}
# A decisão 9 aparece também na página 2, e a 19 fica de fora: 21 linhas, 20 distintas.
EMBARALHADA = {1: list(range(10)), 2: [9, *range(10, 19)], 3: [20]}


def _cjpg(tribunal: str, tmp_path, **kwargs) -> pd.DataFrame:
    scraper = jus.scraper(tribunal, download_path=str(tmp_path), sleep_time=0)
    dia: dict[str, Any] = {"data_disponibilizacao_inicio": "04/09/2023", "data_disponibilizacao_fim": "04/09/2023"}
    df = scraper.cjpg(classe=8657, **dia, **kwargs)
    assert isinstance(df, pd.DataFrame)
    return df


def _sem_aviso(tribunal: str, tmp_path, **kwargs) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("error", UserWarning)
        return _cjpg(tribunal, tmp_path, **kwargs)


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate
def test_decisao_deixada_de_fora_pela_ordem_instavel_vem_na_nova_passada(tribunal, tmp_path):
    portal = PortalFalso(tribunal, [EMBARALHADA, ESTAVEL])

    df = _sem_aviso(tribunal, tmp_path)

    assert portal.buscas == 2
    assert len(df) == N
    assert df["cd_documento"].is_unique


@pytest.mark.parametrize("tribunal", TRIBUNAIS)
@responses.activate
def test_busca_completa_na_primeira_passada_nao_abre_outra(tribunal, tmp_path):
    portal = PortalFalso(tribunal, [ESTAVEL])

    df = _sem_aviso(tribunal, tmp_path)

    assert portal.buscas == 1
    assert len(df) == N


@responses.activate
def test_decisao_listada_duas_vezes_na_mesma_pagina_nao_abre_outra_passada(tmp_path):
    """O portal lista a mesma decisão duas vezes numa página, e o total a conta duas vezes (#1089, página 26)."""
    portal = PortalFalso("tjsp", [{1: list(range(10)), 2: [*range(10, 19), 18], 3: [20]}])

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 1
    assert len(df) == N - 1
    assert df["cd_documento"].is_unique


@responses.activate
def test_passada_sem_nada_novo_para_e_avisa_quantas_faltam(tmp_path):
    portal = PortalFalso("tjsp", [EMBARALHADA, EMBARALHADA])

    aviso = r"anunciou 21 resultado\(s\), e 20 decisão\(ões\) distinta\(s\) vieram depois de 2 passada\(s\).*faltam 1"
    with pytest.warns(UserWarning, match=aviso):
        df = _cjpg("tjsp", tmp_path)

    assert portal.buscas == 2
    assert len(df) == N - 1
    assert df["cd_documento"].is_unique


@responses.activate
def test_para_no_limite_de_passadas_e_avisa(tmp_path):
    # Cada passada traz uma decisão nova, e ainda falta uma depois da última.
    passadas = [
        {1: list(range(10)), 2: [7, 8, 9, *range(10, 17)], 3: [20]},  # 0..16 e 20: faltam 17, 18 e 19
        {1: list(range(10)), 2: [8, 9, *range(10, 18)], 3: [20]},  # + 17
        {1: list(range(10)), 2: [9, *range(10, 19)], 3: [20]},  # + 18
    ]
    portal = PortalFalso("tjsp", passadas)

    with pytest.warns(UserWarning, match=rf"depois de {MAX_PASSADAS} passada"):
        df = _cjpg("tjsp", tmp_path)

    assert portal.buscas == MAX_PASSADAS
    assert len(df) == N - 1


@pytest.mark.parametrize("max_passadas", [1])
@responses.activate
def test_max_passadas_limita_as_novas_passadas(max_passadas, tmp_path):
    portal = PortalFalso("tjsp", [EMBARALHADA] * max_passadas)

    with pytest.warns(UserWarning, match=rf"depois de {max_passadas} passada"):
        df = _cjpg("tjsp", tmp_path, max_passadas=max_passadas)

    assert portal.buscas == max_passadas
    assert len(df) == N - 1


@responses.activate
def test_max_passadas_maior_vai_alem_do_padrao(tmp_path):
    # Cada passada traz uma decisão nova; com o padrão, faltaria uma.
    passadas = [
        {1: list(range(10)), 2: [6, 7, 8, 9, *range(10, 16)], 3: [20]},  # faltam 16 a 19
        {1: list(range(10)), 2: [7, 8, 9, *range(10, 17)], 3: [20]},  # + 16
        {1: list(range(10)), 2: [8, 9, *range(10, 18)], 3: [20]},  # + 17
        {1: list(range(10)), 2: [9, *range(10, 19)], 3: [20]},  # + 18
        ESTAVEL,  # + 19
    ]
    portal = PortalFalso("tjsp", passadas)

    df = _sem_aviso("tjsp", tmp_path, max_passadas=5)

    assert portal.buscas == 5
    assert len(df) == N


@pytest.mark.parametrize("max_passadas", [0, 11])
@responses.activate
def test_max_passadas_fora_de_1_a_10_e_recusado_sem_pedido(max_passadas, tmp_path):
    with pytest.raises(ValidationError, match="max_passadas"):
        _cjpg("tjsp", tmp_path, max_passadas=max_passadas)

    assert len(responses.calls) == 0


@pytest.mark.parametrize(
    ("outros", "sem_efeito"),
    [({"paginas": 1}, "paginas"), ({"count_only": True}, "count_only=True")],
)
def test_max_passadas_sem_efeito_avisa(outros, sem_efeito):
    with pytest.warns(UserWarning, match=rf"max_passadas=2 não tem efeito com {sem_efeito}"):
        InputCJPGEsaj(classe="8657", max_passadas=2, **outros)


def test_max_passadas_fica_fora_da_busca_da_retomada():
    """A pasta de ``retomada`` de antes desta opção continua valendo: ela não muda o que a busca pede."""
    padrao = identidade_da_busca(InputCJPGEsaj(classe="8657"), tribunal="TJSP", metodo="cjpg")
    outra = identidade_da_busca(InputCJPGEsaj(classe="8657", max_passadas=5), tribunal="TJSP", metodo="cjpg")

    assert outra == padrao
    assert "max_passadas" not in padrao["busca"]


@responses.activate
def test_pagina_vazia_no_meio_abre_a_busca_de_novo(tmp_path):
    """Depois de erros 500, o eSAJ esquece a busca da sessão, e a página seguinte vem vazia (tjsp-criminal)."""
    portal = PortalFalso("tjsp", [{**ESTAVEL, 2: ["vazia", list(range(10, 20))]}, ESTAVEL])

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 2  # a segunda é a nova consulta da sessão perdida
    assert portal.paginas_pedidas == [(1, 2), (2, 2), (2, 3)]
    assert len(df) == N


@responses.activate
def test_pagina_com_erro_500_fixo_nao_abre_nova_passada_e_a_coleta_e_parcial(tmp_path):
    """Página que responde 500 em toda tentativa (tjsp-criminal: 28/09/2012, classe 8657, página 12).

    As decisões dela saem da conta: as novas passadas não a pedem, e a leitura
    já a cobra no ``ColetaParcialError``. Sem o desconto, cada página assim
    fazia uma passada inteira a mais pela busca.
    """
    portal = PortalFalso("tjsp", [{**ESTAVEL, 2: "500"}])

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*faltam")
        with pytest.raises(ColetaParcialError) as excecao:
            _cjpg("tjsp", tmp_path)

    assert portal.buscas == 1
    assert len(excecao.value.resultado) == N - 10


@responses.activate
def test_linha_sem_link_de_inteiro_teor_nao_abre_nova_passada(tmp_path):
    """A linha sem o ``name`` do link entra no total e não tem chave: contá-la como falta abria passadas à toa."""
    portal = PortalFalso("tjsp", [{**ESTAVEL, 3: [SEM_LINK]}])

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 1
    assert len(df) == N


@responses.activate
def test_paginas_pedidas_nao_abrem_nova_passada(tmp_path):
    portal = PortalFalso("tjsp", [EMBARALHADA])

    df = _sem_aviso("tjsp", tmp_path, paginas=range(1, 4))

    assert portal.buscas == 1
    assert len(df) == N - 1  # a repetida sai na leitura, e a de fora não é cobrada


@responses.activate
def test_pagina_de_captcha_numa_nova_passada_e_recusada_como_na_primeira(tmp_path):
    """A página com as linhas e a mensagem de captcha (HTTP 200) não entra em nenhuma passada.

    Antes, só a primeira passada a recusava: a nova a gravava, e a leitura da
    pasta levantava ``ColetaParcialError`` por ela.
    """
    portal = PortalFalso("tjsp", [EMBARALHADA, {**ESTAVEL, 2: ("captcha", list(range(10, 20)))}, ESTAVEL])

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 3
    assert len(df) == N


@responses.activate
def test_pagina_recusada_na_primeira_passada_e_pedida_de_novo(tmp_path):
    """A página que chegou e a conferência recusou (aqui, de captcha) é passageira: a nova passada a traz.

    Antes, a recusada ficava com a marca, fora das novas passadas, e a coleta
    saía parcial mesmo com o portal entregando a página na busca seguinte.
    """
    portal = PortalFalso("tjsp", [{**ESTAVEL, 2: ("captcha", list(range(10, 20)))}, ESTAVEL])

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 2
    assert len(df) == N
    assert df["cd_documento"].is_unique


@responses.activate
def test_pagina_recusada_alem_da_busca_reaberta_nao_encerra_as_passadas(tmp_path):
    """A busca reaberta com menos páginas não pede a recusada, e a passada sem nada novo não encerra as passadas."""
    portal = PortalFalso(
        "tjsp", [{**ESTAVEL, 3: ("captcha", [20])}, {1: ESTAVEL[1], 2: ESTAVEL[2]}, ESTAVEL], totais={2: N - 1},
    )

    df = _sem_aviso("tjsp", tmp_path)

    assert portal.buscas == 3
    assert len(df) == N


@pytest.mark.parametrize("caminho", [{}, {"retomada": "coleta"}], ids=["sem-retomada", "retomada"])
@responses.activate
def test_pagina_1_sem_as_linhas_anunciadas_para_a_busca(caminho, tmp_path):
    """A página 1 abre a busca: sem as linhas que o total anuncia, ``PaginaInesperadaError`` sobe antes de tudo.

    Quem a confere é a contagem (``paginas_da_busca``), antes do laço de
    páginas; por isso o laço das passadas nunca a transforma em marca.
    """
    if caminho:
        caminho = {"retomada": str(tmp_path / caminho["retomada"])}
    portal = PortalFalso("tjsp", [{**ESTAVEL, 1: []}])

    with pytest.raises(PaginaInesperadaError):
        _cjpg("tjsp", tmp_path, **caminho)

    assert portal.paginas_pedidas == []


@responses.activate
def test_pagina_recusada_que_nao_volta_certa_fica_na_coleta_parcial(tmp_path):
    portal = PortalFalso("tjsp", [{**ESTAVEL, 2: ("captcha", list(range(10, 20)))}] * MAX_PASSADAS)

    with warnings.catch_warnings():
        warnings.filterwarnings("error", message=".*faltam")
        with pytest.raises(ColetaParcialError, match="página 2 recusada"):
            _cjpg("tjsp", tmp_path)

    assert portal.buscas == MAX_PASSADAS


@responses.activate
def test_com_retomada_a_pagina_vazia_abre_a_busca_de_novo(tmp_path):
    """Com ``retomada``, a sessão que perdeu a busca também é refeita, e a coleta não para na página vazia."""
    portal = PortalFalso("tjsp", [{**ESTAVEL, 2: ["vazia", list(range(10, 20))]}, ESTAVEL])

    df = _sem_aviso("tjsp", tmp_path, retomada=str(tmp_path / "coleta"))

    assert portal.buscas == 2
    assert portal.paginas_pedidas == [(1, 2), (2, 2), (2, 3)]
    assert len(df) == N
