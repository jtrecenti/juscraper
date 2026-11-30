"""Caracteriza a cobertura das partições antes de retomar um checkpoint."""

from datetime import date

import pytest

from juscraper.courts.stf._checkpoint import Attempt, Checkpoint, Window


@pytest.fixture
def particao():
    return Window(
        lower=date(2026, 1, 1),
        upper=date(2026, 1, 4),
        total_before=4,
        children=[
            Window(lower=date(2026, 1, 1), upper=date(2026, 1, 2)),
            Window(lower=date(2026, 1, 3), upper=date(2026, 1, 4)),
        ],
    )


@pytest.fixture
def checkpoint():
    return Checkpoint(None, resume=False, identity={})


@pytest.mark.parametrize("limites", [(None, None), (date(2026, 1, 1), None), (None, date(2026, 1, 4))])
def test_aceita_cobertura_contigua_com_limites_parciais(checkpoint, particao, limites):
    particao.lower, particao.upper = limites
    checkpoint._validate_partition(particao)


def test_aceita_tentativa_anterior_incompleta(checkpoint, particao):
    particao.attempts = [Attempt(started_at="2026-01-01", total_before=4)]
    checkpoint._validate_partition(particao)


@pytest.mark.parametrize("quantidade", [0, 1, 3])
def test_recusa_numero_de_filhos_diferente_de_dois(checkpoint, particao, quantidade):
    particao.children = [particao.children[0]] * quantidade
    with pytest.raises(ValueError, match=r"^Partição de checkpoint inválida\.$"):
        checkpoint._validate_partition(particao)


@pytest.mark.parametrize("concluida", [False, True])
def test_recusa_particao_sem_contagem_ou_com_tentativa_concluida(checkpoint, particao, concluida):
    if concluida:
        particao.attempts = [Attempt(started_at="2026-01-01", total_before=4, completed_at="2026-01-02")]
    else:
        particao.total_before = None
    with pytest.raises(ValueError, match=r"^Partição sem contagem ou com tentativa concluída\.$"):
        checkpoint._validate_partition(particao)


@pytest.mark.parametrize("indice,campo", [(0, "lower"), (0, "upper"), (1, "lower"), (1, "upper")])
def test_recusa_filho_datado_sem_limites(checkpoint, particao, indice, campo):
    setattr(particao.children[indice], campo, None)
    with pytest.raises(ValueError, match=r"^Partição sem limites\.$"):
        checkpoint._validate_partition(particao)


def test_recusa_residual_no_filho_esquerdo(checkpoint, particao):
    particao.children[0].missing = True
    with pytest.raises(ValueError, match=r"^Partição sem limites\.$"):
        checkpoint._validate_partition(particao)


@pytest.mark.parametrize("inicio_direita", [date(2026, 1, 2), date(2026, 1, 4)])
def test_recusa_sobreposicao_ou_lacuna(checkpoint, particao, inicio_direita):
    particao.children[1].lower = inicio_direita
    with pytest.raises(ValueError, match=r"^Partição com lacuna ou sobreposição\.$"):
        checkpoint._validate_partition(particao)


@pytest.mark.parametrize("campo,valor", [("lower", date(2025, 12, 31)), ("upper", date(2026, 1, 5))])
def test_recusa_limite_da_janela_nao_coberto(checkpoint, particao, campo, valor):
    setattr(particao, campo, valor)
    with pytest.raises(ValueError, match=r"^Partição não cobre os limites da janela\.$"):
        checkpoint._validate_partition(particao)


def test_residual_direito_hoje_nao_confere_limites_da_janela(checkpoint, particao):
    # A coleta nunca grava este estado: só a janela raiz, que não tem limites, é particionada
    # com residual, porque as demais já nascem com as duas datas e são divididas ao meio.
    # O caso fixa o comportamento atual do validador durante a refatoração, não um contrato.
    particao.children[1] = Window(missing=True)
    particao.lower = date(2025, 12, 31)
    checkpoint._validate_partition(particao)


def test_residual_direito_ainda_exige_limites_esquerdos(checkpoint, particao):
    particao.children[1] = Window(missing=True)
    particao.children[0].lower = None
    with pytest.raises(ValueError, match=r"^Partição sem limites\.$"):
        checkpoint._validate_partition(particao)


def test_falha_de_contiguidade_precede_falha_de_cobertura(checkpoint, particao):
    particao.lower = date(2025, 12, 31)
    particao.children[1].lower = date(2026, 1, 4)
    with pytest.raises(ValueError, match=r"^Partição com lacuna ou sobreposição\.$"):
        checkpoint._validate_partition(particao)


def test_falta_de_contagem_precede_numero_de_filhos(checkpoint, particao):
    particao.total_before = None
    particao.children = [particao.children[0]] * 3
    with pytest.raises(ValueError, match=r"^Partição sem contagem ou com tentativa concluída\.$"):
        checkpoint._validate_partition(particao)
