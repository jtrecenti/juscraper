"""Propriedades de número CNJ, sufixo do TJSC e componente de caminho."""
from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from juscraper.common.caminhos import safe_path_component
from juscraper.common.cnj import CNJ_FORMATADO, clean_cnj, format_cnj
from juscraper.core.html import css_first, parse_html
from juscraper.courts.tjsc.parse import _raw_process_number

_DIGITOS_CNJ = st.text(alphabet="0123456789", min_size=20, max_size=20)
_SEPARADORES = st.text(alphabet=" .-/\n\t", max_size=3)
_COMPONENTE_SEGURO = st.from_regex(r"[A-Za-z0-9._-]+", fullmatch=True).filter(lambda s: s not in {".", ".."})


@st.composite
def _cnj_com_ruido(draw: st.DrawFn) -> tuple[str, str]:
    """Os 20 dígitos e o mesmo número com separadores arbitrários entre eles, como vem de planilha."""
    digitos = draw(_DIGITOS_CNJ)
    sujo = "".join(draw(_SEPARADORES) + digito for digito in digitos) + draw(_SEPARADORES)
    return digitos, sujo


@given(_cnj_com_ruido())
def test_format_cnj_formata_qualquer_numero_de_20_digitos(cnj: tuple[str, str]) -> None:
    """Qualquer grafia dos 20 dígitos sai na máscara canônica e com os mesmos dígitos.

    Guarda a limpeza de whitespace vindo de CSV/Excel em ``clean_cnj`` e a
    formatação idempotente usada pelos parsers.
    """
    digitos, sujo = cnj
    formatado = format_cnj(sujo)
    assert re.fullmatch(CNJ_FORMATADO, formatado)
    assert clean_cnj(formatado) == digitos
    assert format_cnj(formatado) == formatado


@given(st.one_of(st.none(), st.text()))
def test_format_cnj_nao_estrito_nunca_levanta(numero: str | None) -> None:
    """``strict=False`` devolve intacto o que não tem 20 dígitos, em vez de levantar.

    Os parsers do TJRN, TJRO e TJRR recebem números formatados, crus e vazios
    misturados, e um só número fora do padrão derrubava a página (refs #194, #201).
    """
    resultado = format_cnj(numero, strict=False)
    if numero is None or len(clean_cnj(numero)) != 20:
        assert resultado is numero
    else:
        assert resultado is not None
        assert clean_cnj(resultado) == clean_cnj(numero)


_NUMERO_TJSC = st.one_of(
    st.from_regex(CNJ_FORMATADO, fullmatch=True),
    # Número antigo, fora do padrão CNJ, que ``format_cnj(strict=False)`` devolve cru.
    st.from_regex(r"\d{4}\.\d{2}\.\d{2}\.\d{6}-\d", fullmatch=True),
)


@given(_NUMERO_TJSC, st.sampled_from(["/TJSC", "/SC"]), st.sampled_from(["link", "texto"]))
def test_tjsc_numero_do_processo_sai_sem_sufixo(numero: str, sufixo: str, forma: str) -> None:
    """O número do TJSC sai sem ``/TJSC`` ou ``/SC``, com ou sem link e no formato antigo também.

    Corrigido em 9a90bd5a: o sufixo saía só do número no padrão CNJ, e o
    número antigo ficava com ``/TJSC`` na coluna ``processo``.
    """
    com_link = forma == "link"
    if not com_link and sufixo == "/SC":  # ``/SC`` sem link não foi observado no portal.
        sufixo = "/TJSC"
    texto = f"{numero}{sufixo}"
    html = f'<div><a class="numero-processo">{texto}</a></div>' if com_link else f"<div><span>{texto}</span></div>"
    tag = css_first(parse_html(html), "div")
    assert tag is not None
    assert _raw_process_number(tag) == numero


@given(_COMPONENTE_SEGURO)
def test_safe_path_component_aceita_o_identificador_legitimo(valor: str) -> None:
    """Identificador só com ``[A-Za-z0-9._-]`` (sem ser ``.`` ou ``..``) passa intacto."""
    assert safe_path_component(valor) == valor


@given(st.one_of(st.text(), st.integers(), st.none()))
def test_safe_path_component_nunca_sai_do_diretorio(valor: object) -> None:
    r"""O componente aceito fica dentro do diretório de download, sem separador, ``..`` nem controle.

    Corrigido em 2755a3ec (#269): ``cdProcesso``/``cdAcordao`` da resposta do
    tribunal iam direto para o caminho de escrita, e ``../x`` gravava fora do
    diretório. A propriedade pegou também o fim de linha: ``$`` aceita um
    ``\n`` no fim, e ``"..\n"`` passava.
    """
    try:
        componente = safe_path_component(valor)
    except ValueError:
        return
    assert re.fullmatch(r"[A-Za-z0-9._-]+", componente)
    assert componente not in {".", ".."}
    base = Path("/download")
    assert Path(os.path.normpath(base / componente)).parent == base


@pytest.mark.parametrize("valor", ["..\n", "abc\n", "x/../y", "", ".", ".."])
def test_safe_path_component_recusa_os_contraexemplos(valor: str) -> None:
    """Os contraexemplos já achados ficam fixos, sem depender do sorteio."""
    with pytest.raises(ValueError, match="inválido para uso em path"):
        safe_path_component(valor)
