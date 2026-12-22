"""Propriedades da leitura de datas: a do portal (estrita) e a do usuário (tolerante)."""
from __future__ import annotations

import warnings
from datetime import UTC, date, datetime

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from juscraper.core.parse_utils import ler_data_br
from juscraper.utils.params import (
    OpcoesDoIntervalo,
    coerce_brazilian_date,
    fill_open_ended_dates,
    ler_data_usuario,
    to_br_date,
    validate_intervalo_datas,
)

_DATAS = st.dates(min_value=date(1900, 1, 1), max_value=date(2100, 12, 31))
_DIGITOS_LARGOS = str.maketrans("0123456789", "０１２３４５６７８９")
# Os formatos de ``_ACCEPTED_DATE_FORMATS``, escritos à mão para o teste não depender do ``strftime`` da plataforma.
_GRAFIAS_DO_USUARIO = {
    "DD/MM/AAAA": lambda d: f"{d.day:02d}/{d.month:02d}/{d.year:04d}",
    "DD-MM-AAAA": lambda d: f"{d.day:02d}-{d.month:02d}-{d.year:04d}",
    "AAAA-MM-DD": lambda d: f"{d.year:04d}-{d.month:02d}-{d.day:02d}",
    "AAAA/MM/DD": lambda d: f"{d.year:04d}/{d.month:02d}/{d.day:02d}",
}


def _br(dia: date) -> str:
    return f"{dia.day:02d}/{dia.month:02d}/{dia.year:04d}"


@given(_DATAS, st.text(alphabet=" \t\n", max_size=2), st.text(alphabet=" \t\n", max_size=2))
def test_ler_data_br_le_toda_data_dd_mm_aaaa(dia: date, antes: str, depois: str) -> None:
    """Toda data em ``DD/MM/AAAA`` volta como a mesma ``date``, com espaço nas pontas ou não (a9339d08)."""
    assert ler_data_br(f"{antes}{_br(dia)}{depois}") == dia


@given(_DATAS, st.integers(0, 23), st.integers(0, 59), st.one_of(st.none(), st.integers(0, 59)))
def test_ler_data_br_so_aceita_hora_quando_pedida(dia: date, hora: int, minuto: int, segundo: int | None) -> None:
    """``DD/MM/AAAA HH:MM[:SS]`` só é data com ``com_hora=True``, e a hora não muda o dia (a9339d08)."""
    texto = f"{_br(dia)} {hora:02d}:{minuto:02d}" + ("" if segundo is None else f":{segundo:02d}")
    assert ler_data_br(texto, com_hora=True) == dia
    assert ler_data_br(texto) is None


@given(_DATAS)
def test_ler_data_br_recusa_dia_mes_ou_ano_curto(dia: date) -> None:
    """``"1/2/2024"`` e ``"01/02/24"`` saem ``None``, e não uma data adivinhada.

    Corrigido em a9339d08: o Falcão lia ``"1/2/24"`` como o ano 24, e o
    ``strptime`` aceitava dia e mês com um dígito, ao contrário do eSAJ.
    """
    assert ler_data_br(f"{dia.day:02d}/{dia.month:02d}/{dia.year % 100:02d}") is None
    if dia.day < 10 or dia.month < 10:
        assert ler_data_br(f"{dia.day}/{dia.month}/{dia.year}") is None


@given(_DATAS)
def test_ler_data_br_recusa_digitos_fora_do_ascii(dia: date) -> None:
    r"""``"２４/０９/２０２５"`` sai ``None``: ``\d`` sem ``re.ASCII`` aceitava dígito de largura total (1f69be6a)."""
    assert ler_data_br(_br(dia).translate(_DIGITOS_LARGOS)) is None


@given(st.one_of(st.text(), st.integers(), st.none(), st.floats()))
def test_ler_data_br_nunca_levanta(valor: object) -> None:
    """Qualquer valor de célula vira ``date`` ou ``None``; ``"31/02/2024"`` não derruba o parser."""
    lida = ler_data_br(valor)
    assert lida is None or isinstance(lida, date)


@given(_DATAS, st.sampled_from(sorted(_GRAFIAS_DO_USUARIO)))
def test_data_do_usuario_chega_ao_backend_no_formato_dele(dia: date, grafia: str) -> None:
    """Toda grafia aceita da data do usuário sai em ``DD/MM/AAAA`` para o formulário.

    Corrigido em d454c7e0 e 62ed0bbb: formulários do eSAJ, do PJe, do TJDFT,
    do TJTO e do TJRN ignoram a data ISO sem avisar e buscam sem filtro.
    """
    texto = _GRAFIAS_DO_USUARIO[grafia](dia)
    assert ler_data_usuario(texto) == dia
    assert to_br_date(texto) == _br(dia)
    assert coerce_brazilian_date(dia, "%Y-%m-%d") == dia.isoformat()
    assert coerce_brazilian_date(datetime(dia.year, dia.month, dia.day, 13, 5, tzinfo=UTC), "%d/%m/%Y") == _br(dia)


@given(st.text().filter(lambda texto: ler_data_usuario(texto) is None))
def test_data_ilegivel_do_usuario_passa_intacta_para_a_validacao(texto: str) -> None:
    """O texto ilegível volta intacto, e ``validate_intervalo_datas`` levanta com o formato esperado."""
    assert to_br_date(texto) == texto
    if texto:
        with pytest.raises(ValueError, match="Formato esperado"):
            validate_intervalo_datas(texto, None)


def _aniversario(dia: date) -> date:
    """O primeiro dia que o eSAJ recusa como fim da janela começada em ``dia``; 29/02 conta como 28/02."""
    return date(dia.year + 1, dia.month, 28 if (dia.month, dia.day) == (2, 29) else dia.day)


@given(_DATAS, st.integers(min_value=0, max_value=800))
@example(date(2024, 2, 29), 364)  # fim em 27/02/2025: vale
@example(date(2024, 2, 29), 365)  # fim em 28/02/2025: recusado
@example(date(2023, 3, 1), 366)  # fim em 01/03/2024, depois de um 29/02: recusado
def test_janela_de_um_ano_de_calendario(inicio: date, dias: int) -> None:
    """Com ``max_anos=1``, a janela vale só com o fim antes do aniversário do início.

    Corrigido em 533d52a1: o eSAJ recusa com 404 o fim que alcança a mesma
    data do ano seguinte, e as janelas de 366 dias passavam no cliente e
    caíam no servidor (TJAC: 1 acórdão em vez de 46).
    """
    fim = date.fromordinal(inicio.toordinal() + dias)
    if fim < _aniversario(inicio):
        validate_intervalo_datas(_br(inicio), _br(fim), OpcoesDoIntervalo(max_anos=1))
    else:
        with pytest.raises(ValueError, match="aniversário"):
            validate_intervalo_datas(_br(inicio), _br(fim), OpcoesDoIntervalo(max_anos=1))


@given(_DATAS, st.integers(min_value=1, max_value=400))
def test_inicio_depois_do_fim_levanta_antes_da_requisicao(fim: date, dias: int) -> None:
    """Início depois do fim levanta no cliente, em vez de virar erro de seletor depois da requisição (b027dbe1)."""
    inicio = date.fromordinal(fim.toordinal() + dias)
    with pytest.raises(ValueError, match="posterior"):
        validate_intervalo_datas(_br(inicio), _br(fim), OpcoesDoIntervalo(max_dias=None))


@given(st.one_of(st.none(), _DATAS.map(_br)), st.one_of(st.none(), _DATAS.map(_br)))
def test_limite_aberto_e_completado_com_aviso(inicio: str | None, fim: str | None) -> None:
    """Com um só limite, o outro é completado e sai um ``UserWarning``; a segunda chamada não muda nada.

    Corrigido em da84d730: o TJSP cjpg mandava ``dtFim=`` vazio, o eSAJ
    devolvia tudo desde o início até hoje, e o paginador seguia por dezenas
    de milhares de páginas.
    """
    datas = {"data_julgamento_inicio": inicio, "data_julgamento_fim": fim}
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        fill_open_ended_dates(datas)
    assert len(avisos) == ((inicio is None) != (fim is None))
    assert (datas["data_julgamento_inicio"] is None) == (datas["data_julgamento_fim"] is None)
    if inicio is not None:
        assert datas["data_julgamento_inicio"] == inicio
    if fim is not None:
        assert datas["data_julgamento_fim"] == fim
    antes = dict(datas)
    fill_open_ended_dates(datas)  # Sem aviso: o ``filterwarnings = error`` da suíte o tornaria erro.
    assert datas == antes
