"""Testes de :mod:`juscraper.utils.texto`.

:func:`~juscraper.utils.texto.para_ascii` substitui o ``unidecode``;
:func:`~juscraper.utils.texto.sem_acento` é a fonte única da remoção de
acentos, e :func:`~juscraper.utils.texto.chave_de_comparacao` a da chave
que compara o texto digitado com os nomes do portal; os dois gates no fim
deste arquivo conferem isso.
"""

import ast
import unicodedata
from collections.abc import Callable
from typing import TypeGuard

import pytest

from juscraper.utils.texto import chave_de_comparacao, para_ascii, sem_acento, valores_da_lista
from tests._ast_do_pacote import arvores_do_pacote, nome_chamado, nos_da_arvore

#: Blocos em que ``para_ascii`` promete o mesmo resultado do ``unidecode``:
#: Latin-1, Latin Extended-A, Pontuação Geral e os símbolos avulsos da tabela.
_AVULSOS = [0x192, 0x2103, 0x2122, 0x2190, 0x2192, *range(0x2260, 0x2266)]
_COBERTOS = [
    chr(c)
    for c in [*range(0xA0, 0x180), *range(0x2000, 0x2070), *_AVULSOS]
    if unicodedata.category(chr(c)) != "Cn"
]


def test_para_ascii_igual_ao_unidecode_nos_blocos_cobertos() -> None:
    # O unidecode fica só no extra dev, como referência; o pacote não depende dele.
    unidecode = pytest.importorskip("unidecode").unidecode
    diferentes = {ch: (para_ascii(ch), unidecode(ch)) for ch in _COBERTOS if para_ascii(ch) != unidecode(ch)}
    assert diferentes == {}


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        # Rótulos do cjsg do eSAJ, que viram nome de coluna.
        ("Órgão julgador", "Orgao julgador"),
        ("Data de publicação", "Data de publicacao"),
        ("Nº do processo", "No do processo"),
        # Nomes de caso do TRF3, com aspas e travessões tipográficos.
        ("“GUERRILHA DO ARAGUAIA”", '"GUERRILHA DO ARAGUAIA"'),
        ("CASOS BRASILEIROS – PROVIDÊNCIAS", "CASOS BRASILEIROS - PROVIDENCIAS"),
        ("CORTE IDH", "CORTE IDH"),
        # Acento agudo usado como apóstrofo não vira espaço.
        ("D´Avila", "D'Avila"),
        # Seção do TJRS.
        ("Cível", "Civel"),
        # Fora dos blocos cobertos vale a decomposição; sem equivalente, sai.
        ("ﬁm", "fim"),
        ("a☃b", "ab"),
        ("", ""),
    ],
)
def test_para_ascii(texto: str, esperado: str) -> None:
    assert para_ascii(texto) == esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Órgão julgador", "Orgao julgador"),
        ("CRISTÓVÃO SUTER", "CRISTOVAO SUTER"),
        ("àâêôüÀÂÊÔÜ", "aaeouAAEOU"),
        ("Ação", "Acao"),
        ("DECISÃO", "DECISAO"),
        # "ª" e "º" não são acento: ficam (``para_ascii`` daria "2a" e "no").
        ("2ª Câmara Cível", "2ª Camara Civel"),
        ("nº do processo", "nº do processo"),
        # Caixa, aspas e travessões ficam como estão.
        ("“Cível” – ß", "“Civel” – ß"),
        ("", ""),
    ],
)
def test_sem_acento(texto: str, esperado: str) -> None:
    assert sem_acento(texto) == esperado


@pytest.mark.parametrize(
    ("digitado", "do_portal"),
    [
        # Relator do TJRR: espaço duplo e nas pontas, acento e caixa mista.
        ("  Cristóvão   suter ", "CRISTÓVÃO SUTER"),
        # Caso do TRF3: espaço duplo, aspas e travessão tipográficos no portal.
        ('corte idh - caso gomes lund e outros ("guerrilha do araguaia")',
         "CORTE  IDH - CASO GOMES LUND E OUTROS (“GUERRILHA DO ARAGUAIA”)"),
        ("casos brasileiros - providencias", "CASOS BRASILEIROS – PROVIDÊNCIAS"),
        # Órgão do TRF3: "ª" digitado como "a".
        ("11a turma recursal de sao paulo", "11ª TURMA RECURSAL DE SÃO PAULO"),
        # Seção do TJRS.
        (" CÍVEL ", "civel"),
    ],
)
def test_chave_de_comparacao_casa_o_digitado_com_o_do_portal(digitado: str, do_portal: str) -> None:
    assert chave_de_comparacao(digitado) == chave_de_comparacao(do_portal)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("  CRISTÓVÃO   Suter ", "cristovao suter"),
        ("2ª Câmara\tCível", "2a camara civel"),
        ("“Straße” – nº 1", '"strasse" - no 1'),
        # Sem equivalente em ASCII, a chave fica vazia.
        (" ☃ ", ""),
        ("", ""),
    ],
)
def test_chave_de_comparacao(texto: str, esperado: str) -> None:
    assert chave_de_comparacao(texto) == esperado


def _fora_de_utils_texto(predicado: Callable[[ast.AST], TypeGuard[ast.expr | ast.stmt]]) -> list[str]:
    """``modulo:linha`` de cada nó do pacote, fora de ``utils/texto.py``, em que ``predicado`` vale."""
    return [
        f"{modulo}:{no.lineno}"
        for modulo, arvore in arvores_do_pacote().items()
        if modulo != "utils/texto.py"
        for no in nos_da_arvore(arvore)
        if predicado(no)
    ]


_FORMAS_QUE_TIRAM_ACENTO = {"NFD", "NFKD"}


def _tabela_de_acentos(no: ast.Call) -> bool:
    """``str.maketrans({...})`` com letra acentuada entre as chaves."""
    return any(
        isinstance(chave, ast.Constant) and isinstance(chave.value, str) and sem_acento(chave.value) != chave.value
        for tabela in no.args
        if isinstance(tabela, ast.Dict)
        for chave in tabela.keys
    )


def _tira_acento_a_mao(no: ast.AST) -> TypeGuard[ast.Call | ast.Attribute | ast.ImportFrom | ast.Import]:
    """Decomposição NFD/NFKD, ``combining``, tabela de acentos ou ``unicodedata`` com outro nome.

    Vale para ``unicodedata.normalize`` e para o ``.str.normalize`` do pandas.
    NFC e NFKC compõem o texto sem tirar acento e ficam liberadas. O apelido
    (``import unicodedata as ud``) é reprovado por esconder as chamadas.
    """
    if isinstance(no, ast.Import):
        return any(alias.name == "unicodedata" and alias.asname for alias in no.names)
    if isinstance(no, ast.ImportFrom):
        return no.module == "unicodedata" and any(alias.name == "combining" for alias in no.names)
    if isinstance(no, ast.Attribute):
        return no.attr == "combining" and isinstance(no.value, ast.Name) and no.value.id == "unicodedata"
    if not isinstance(no, ast.Call):
        return False
    if nome_chamado(no) == "maketrans":
        return _tabela_de_acentos(no)
    return (
        nome_chamado(no) == "normalize"
        and bool(no.args)
        and isinstance(no.args[0], ast.Constant)
        and no.args[0].value in _FORMAS_QUE_TIRAM_ACENTO
    )


def test_decomposicao_unicode_so_em_utils_texto() -> None:
    """A remoção de acento (NFD, NFKD, ``combining``, tabela de letras) só aparece em ``utils/texto.py``.

    Remover acento é :func:`sem_acento` (NFD, mantém "ª" e "º"); levar a ASCII
    é :func:`para_ascii` (NFKD). A mesma remoção já esteve escrita à mão no
    TJMT, no TJRR e no cpopg do TJSP, e numa tabela de seis letras no TJSC.
    """
    assert _fora_de_utils_texto(_tira_acento_a_mao) == []


def _chave_de_comparacao_a_mao(no: ast.AST) -> TypeGuard[ast.Call]:
    """Qualquer ``.casefold()``, ou ``.lower()`` com ``para_ascii``/``sem_acento`` no receptor."""
    if not (isinstance(no, ast.Call) and isinstance(no.func, ast.Attribute) and no.func.attr in {"lower", "casefold"}):
        return False
    return no.func.attr == "casefold" or any(
        nome_chamado(sub) in {"para_ascii", "sem_acento"} for sub in ast.walk(no.func.value)
    )


def test_chave_de_comparacao_so_em_utils_texto() -> None:
    """Comparar texto sem caixa nem acento é :func:`chave_de_comparacao`, não ``casefold``/``lower`` à mão.

    Todo ``casefold`` fora de ``utils/texto.py`` é reprovado; o ``lower``, só
    quando ``para_ascii`` ou ``sem_acento`` está na mesma expressão
    (``para_ascii(x).strip().lower()``, ``" ".join(sem_acento(x).split()).lower()``).
    O gate pega as formas óbvias: um ``lower`` em outra linha, ou sem tirar
    acento, passa, e a revisão continua valendo.

    O TJRR, o TRF3 e o TJRS montavam cada um a sua chave (só sem acento sem
    juntar espaços, ASCII com espaços juntados, ASCII só com ``strip``), e o
    nome com espaço duplo casava num e não no outro. ``.upper()`` fica
    liberado: o TJMT monta em maiúsculas o valor que a API casa, e não uma
    chave. ``.lower()`` sobre texto que não passou por ``para_ascii`` ou
    ``sem_acento`` (rótulo que vira nome de coluna, sigla de tribunal) também.
    """
    assert _fora_de_utils_texto(_chave_de_comparacao_a_mao) == []


_OPCOES = {"Cristóvão Suter": 1, "JOSÉ SILVA": 2, "JOSE  SILVA": 3}


def _ausentes(fora: list[str]) -> str:
    return f"fora da lista: {fora}"


def _ambiguo(nome: str, candidatos: list[str]) -> str:
    return f"{nome} ambíguo: {candidatos}"


def test_valores_da_lista_casa_pela_chave_e_devolve_o_valor() -> None:
    assert valores_da_lista(["cristovao  SUTER "], _OPCOES, ausentes=_ausentes, ambiguo=_ambiguo) == [1]


def test_valores_da_lista_o_nome_exato_escolhe_entre_rotulos_de_mesma_chave() -> None:
    assert valores_da_lista(["JOSE  SILVA"], _OPCOES, ausentes=_ausentes, ambiguo=_ambiguo) == [3]


def test_valores_da_lista_recusa_o_ambiguo() -> None:
    with pytest.raises(ValueError, match=r"jose silva ambíguo: \['JOSÉ SILVA', 'JOSE  SILVA'\]"):
        valores_da_lista(["jose silva"], _OPCOES, ausentes=_ausentes, ambiguo=_ambiguo)


def test_valores_da_lista_recusa_os_ausentes_juntos_e_nao_casa_por_trecho() -> None:
    with pytest.raises(ValueError, match=r"fora da lista: \['Cristóvão', 'Fulano'\]"):
        valores_da_lista(["Cristóvão", "Fulano", "cristovao suter"], _OPCOES, ausentes=_ausentes, ambiguo=_ambiguo)
