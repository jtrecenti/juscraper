"""Propriedades da limpeza de texto: ``normalizar_texto``, ``clean_html`` e ``html_para_texto``."""
from __future__ import annotations

import html
import re

from hypothesis import example, given
from hypothesis import strategies as st

from juscraper.common.texto import clean_html, html_para_texto, normalizar_texto

_CONTROLES = tuple(chr(codigo) for codigo in range(0x20) if chr(codigo) not in "\t\n\r")
_SUJEIRA = (*_CONTROLES, "\r", "\xa0", "\x7f", "\xad", "\u200b", "\u200c", "\u200d", "\u200e", "\u2060", "\ufeff")
_TEXTO_SUJO = st.lists(st.one_of(st.characters(), st.sampled_from(["\r\n", *_SUJEIRA, "\n"]))).map("".join)
# O que some: o ``"\r\x00\n"`` dá uma quebra só.
_SEM_LINHA = re.compile(r"[\x00-\x08\x0e-\x1f\x7f\xad\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_PALAVRA = st.text(alphabet=st.characters(categories=["L", "N"]), min_size=1, max_size=12)
_INLINE = st.sampled_from(["b", "i", "u", "em", "strong", "span", "font", "a", "sup"])
_BLOCO = st.sampled_from(["p", "div", "li", "h3", "tr", "blockquote"])
_ESCONDIDO = st.sampled_from(["<!--{}-->", "<style>{}</style>", "<script>{}</script>", "<title>{}</title>"])


@example("\r\x0c")  # a quebra de página depois do ``\r`` são duas quebras, e não um ``\r\n``
@given(_TEXTO_SUJO)
def test_normalizar_texto_tira_a_sujeira_e_mantem_os_paragrafos(texto: str) -> None:
    r"""Sai sem ``\r``, ``\xa0``, invisíveis e controles, com uma quebra por fim de linha, e é idempotente.

    Corrigido em cc630cb6 e 43aa92d9: ``\xa0``, ``\r``, hífen discricionário e
    largura zero chegavam à saída de eSAJ, TJBA, TJDFT, STF, Falcão e outros, e
    a busca por ``"art. 14"`` não achava ``"art.\xa014"``.
    """
    normalizado = normalizar_texto(texto)
    assert not any(caractere in normalizado for caractere in _SUJEIRA)
    assert normalizado.count("\n") == len(re.findall(r"\r\n?|[\n\f\x0b]", _SEM_LINHA.sub("", texto)))
    assert normalizar_texto(normalizado) == normalizado


@given(st.one_of(st.none(), st.integers(), st.floats(allow_nan=True), st.binary()))
def test_normalizar_texto_devolve_o_que_nao_e_texto_intacto(valor: object) -> None:
    """``None``, ``NaN``, números e bytes da coluna passam sem alteração."""
    assert normalizar_texto(valor) is valor


@given(_PALAVRA, _PALAVRA, _INLINE)
def test_tag_inline_some_sem_deixar_espaco(antes: str, depois: str, tag: str) -> None:
    """``<b>dano</b>,`` vira ``dano,``: a tag inline não separa as letras que a cercam.

    Corrigido em e98acfe6: ``clean_html`` trocava toda tag por espaço, e o
    texto saía ``"dano ,"``.
    """
    fonte = f"<{tag}>{html.escape(antes)}</{tag}>{html.escape(depois)}"
    assert clean_html(fonte) == antes + depois
    assert html_para_texto(fonte) == antes + depois


@given(st.lists(_PALAVRA, min_size=1, max_size=5), _BLOCO)
def test_bloco_vira_paragrafo(paragrafos: list[str], tag: str) -> None:
    """Cada bloco vira uma linha em ``html_para_texto`` e um trecho separado por espaço em ``clean_html``.

    Corrigido em 0d47441f: a ementa vinda de HTML perdia as quebras de
    parágrafo (TJAP, TJMG, TJRN, TJRO, TJMT, TJSC, Falcão).
    """
    fonte = "".join(f"<{tag}>{html.escape(paragrafo)}</{tag}>" for paragrafo in paragrafos)
    assert html_para_texto(fonte) == "\n".join(paragrafos)
    assert clean_html(fonte) == " ".join(paragrafos)


@given(_ESCONDIDO, st.text(alphabet="abcdefghij", min_size=4, max_size=20))
def test_conteudo_que_o_navegador_nao_mostra_nao_vaza(molde: str, escondido: str) -> None:
    """Comentário, ``<style>``, ``<script>`` e ``<title>`` saem com o conteúdo.

    Corrigido em e98acfe6 e 0d47441f: o XML de estilos do Word num comentário
    virava ``"Normal 0 21 false ..."`` na ementa do TJAP, e o CSS do
    ``<style>`` virava texto no TJRN.
    """
    fonte = f"<p>ANTES</p>{molde.format(escondido)}<p>DEPOIS</p>"
    assert html_para_texto(fonte) == "ANTES\nDEPOIS"
    assert clean_html(fonte) == "ANTES DEPOIS"


@given(st.integers(min_value=0, max_value=999), st.sampled_from(["<", "< ", "<=", "<<"]))
def test_sinal_de_menor_que_nao_abre_tag_fica(numero: int, sinal: str) -> None:
    """``"(<18 anos)"`` fica como está: só ``<`` seguido de letra, ``/``, ``!`` ou ``?`` e letra abre tag (e98acfe6)."""
    texto = f"(idade {sinal}{numero} anos)"
    assert clean_html(texto) == " ".join(texto.split())


@given(st.text(min_size=1))
def test_saida_tem_espacos_normalizados_para_qualquer_entrada(fonte: str) -> None:
    """Para qualquer texto: ``clean_html`` dá uma linha só, e ``html_para_texto`` linhas não vazias e aparadas.

    É o contrato que os parsers dos tribunais assumem ao comparar e buscar no
    texto, e que as correções de e98acfe6 e 0d47441f mudaram de lugar.
    """
    uma_linha = clean_html(fonte)
    assert uma_linha is not None
    assert uma_linha == " ".join(uma_linha.split())
    assert not any(caractere in uma_linha for caractere in _SUJEIRA)
    paragrafos = html_para_texto(fonte)
    assert paragrafos is not None
    for linha in paragrafos.split("\n") if paragrafos else []:
        assert linha
        assert linha == " ".join(linha.split())
