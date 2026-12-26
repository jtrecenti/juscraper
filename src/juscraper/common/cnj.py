"""Funções utilitárias para manipulação de números CNJ (Conselho Nacional de Justiça)."""
import re
from typing import Literal, TypeGuard, TypeVar, overload

_NON_DIGIT_RE = re.compile(r"\D")
_Entrada = TypeVar("_Entrada")

#: Número CNJ formatado (``NNNNNNN-DD.AAAA.J.TR.OOOO``), sem âncoras nem grupos,
#: para compor regexes de parsers (ex.: com prefixo ou grupo de captura).
CNJ_FORMATADO = r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}"
CNJ_FORMATADO_RE = re.compile(CNJ_FORMATADO)


def clean_cnj(numero: str) -> str:
    """Limpa o número do processo, mantendo apenas dígitos.

    Remove pontos, traços, espaços, quebras de linha e qualquer outro
    caractere não-numérico — útil para entradas vindas de CSV/Excel onde
    sobra whitespace.

    Exemplo: ``"0000000-00.0000.0.00.0000 "`` -> ``"00000000000000000000"``
    """
    return _NON_DIGIT_RE.sub("", numero)


#: O número de processo como entrada: dígitos ASCII e os separadores da máscara (``.``, ``-``, ``/``, espaço).
_NUMERO_DE_PROCESSO_RE = re.compile(r"[\d.\-/\s]+", re.ASCII)


def numero_de_processo_valido(numero: object, digitos: tuple[int, ...] = (20,)) -> TypeGuard[str]:
    """Diz se ``numero`` serve de número de processo para uma consulta.

    É texto só com dígitos e os separadores da máscara, com um dos tamanhos de
    ``digitos`` (o CNJ tem 20; o número interno do TJMG, 17). A célula vazia
    (``None``, ``NaN``), o texto em branco e o texto com letras não servem.
    Uma regra só, para o schema (:class:`~juscraper.schemas.NumeroDeProcessoConferido`)
    e para os laços que fazem do item inválido a linha ``entrada_invalida``.
    """
    return (
        isinstance(numero, str)
        and _NUMERO_DE_PROCESSO_RE.fullmatch(numero) is not None
        and len(clean_cnj(numero)) in digitos
    )


def cnj_da_entrada(numero: _Entrada, digitos: tuple[int, ...] = (20,)) -> _Entrada | str:
    """O número válido da coleção de uma consulta só com os dígitos; o inválido como veio.

    O laço da consulta faz do inválido (:func:`numero_de_processo_valido`) a
    linha ``entrada_invalida``, sem pedido, com o valor da entrada no
    ``id_cnj`` (a célula vazia, que o schema já guardou como ``None``, inclusive).
    """
    return clean_cnj(numero) if numero_de_processo_valido(numero, digitos) else numero


def cnj_formatado(numero: _Entrada) -> _Entrada | str:
    """O número válido (:func:`numero_de_processo_valido`) no formato CNJ; o inválido como veio.

    É o número que sai em ``processo``: a entrada ``entrada_invalida`` não
    ganha máscara (``"0000000-00.0000.0.00.0000x"`` fica como foi pedida).
    """
    return format_cnj(numero) if numero_de_processo_valido(numero) else numero


_UFS_NA_ORDEM_DO_CNJ = (
    "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA",
    "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SE", "SP", "TO",
)
"""As UFs pelo código ``TR`` da Justiça Estadual e da Eleitoral (01 a 27).

O código segue a ordem alfabética do nome da UF, não da sigla (Resolução CNJ 65/2008):
Mato Grosso (11), Mato Grosso do Sul (12), Minas Gerais (13).
"""

TRIBUNAL_DO_SEGMENTO: dict[tuple[str, str], str] = {
    ("1", "00"): "STF",
    ("2", "00"): "STJ",
    ("3", "00"): "CNJ",
    **{("4", f"{regiao:02d}"): f"TRF{regiao}" for regiao in range(1, 7)},
    ("5", "00"): "TST",
    **{("5", f"{regiao:02d}"): f"TRT{regiao}" for regiao in range(1, 25)},
    ("6", "00"): "TSE",
    **{("6", f"{codigo:02d}"): f"TRE-{uf}" for codigo, uf in enumerate(_UFS_NA_ORDEM_DO_CNJ, start=1)},
    # As Auditorias das 12 Circunscrições Judiciárias Militares (1º grau da Justiça Militar da União) são do STM.
    ("7", "00"): "STM",
    **{("7", f"{cjm:02d}"): "STM" for cjm in range(1, 13)},
    # No DF, o Tribunal de Justiça é o TJDFT.
    **{
        ("8", f"{codigo:02d}"): "TJDFT" if uf == "DF" else f"TJ{uf}"
        for codigo, uf in enumerate(_UFS_NA_ORDEM_DO_CNJ, start=1)
    },
    # Justiça Militar Estadual: só os três estados com tribunal militar próprio, com o código da UF.
    ("9", "13"): "TJMMG",
    ("9", "21"): "TJMRS",
    ("9", "26"): "TJMSP",
}
"""A sigla do tribunal pelo segmento ``J`` e o tribunal ``TR`` do número CNJ.

É a sigla de :func:`juscraper.scraper` em maiúsculas, quando o juscraper tem o raspador,
e a fonte única do tribunal do número: o DataJud tira dela o alias do índice
(:func:`juscraper.aggregators.datajud.mappings.alias_do_cnj`).
"""


def tribunal_do_cnj(numero: object) -> str | None:
    """A sigla do tribunal do número CNJ (20 dígitos, com ou sem máscara), como ``"TJSP"`` ou ``"TRF1"``.

    Lê o segmento ``J`` e o tribunal ``TR`` de ``NNNNNNN-DD.AAAA.J.TR.OOOO``
    (:data:`TRIBUNAL_DO_SEGMENTO`). ``None`` quando o número não serve
    (:func:`numero_de_processo_valido`) ou o par não é de um tribunal.
    O dígito verificador não é conferido. É o que o número diz: o processo que mudou de tribunal está em
    :func:`tribunais_do_cnj`.
    """
    if not numero_de_processo_valido(numero):
        return None
    digitos = clean_cnj(numero)
    return TRIBUNAL_DO_SEGMENTO.get((digitos[13], digitos[14:16]))


#: ``J.TR`` e o começo da unidade ``OOOO`` da Seção Judiciária de Minas Gerais no TRF1.
_MINAS_NO_TRF1 = "40138"


def da_justica_federal_de_minas(numero: object) -> bool:
    """Diz se o número é da Seção Judiciária de Minas Gerais no tempo do TRF1 (``4.01.38xx``).

    Minas passou ao TRF6 em 19/08/2022, e os processos mantiveram o número. Os que começaram no 2º grau
    (``4.01.0000``) e nas turmas recursais (``4.01.9...``) não dizem o estado, e saem ``False``.
    """
    return numero_de_processo_valido(numero) and clean_cnj(numero)[13:].startswith(_MINAS_NO_TRF1)


def tribunais_do_cnj(numero: object) -> tuple[str, ...]:
    """As siglas dos tribunais que podem ter o processo, na ordem em que vale a pena procurar.

    É só a de :func:`tribunal_do_cnj`, menos na Justiça Federal de Minas (:func:`da_justica_federal_de_minas`):
    ``("TRF6", "TRF1")``, porque quase todos foram para o TRF6, e parte só está no TRF1. Vazia quando o número não
    é de um tribunal.
    """
    if da_justica_federal_de_minas(numero):
        return ("TRF6", "TRF1")
    tribunal = tribunal_do_cnj(numero)
    return () if tribunal is None else (tribunal,)


def split_cnj(numero: str) -> dict:
    """Divide um número de processo CNJ (limpo ou formatado) em suas partes.

    Espera um número com 20 dígitos (após limpeza) ou no formato NNNNNNN-DD.AAAA.J.TR.OOOO.
    Retorna um dicionário com as partes: num, dv, ano, justica, tribunal, orgao.
    """
    numero_limpo = clean_cnj(numero)
    if len(numero_limpo) != 20:
        raise ValueError(
            f"Número CNJ '{numero}' inválido. Após limpeza, deve ter 20 dígitos, mas tem {len(numero_limpo)}."
        )

    return {
        "num": numero_limpo[:7],
        "dv": numero_limpo[7:9],
        "ano": numero_limpo[9:13],
        "justica": numero_limpo[13:14],
        "tribunal": numero_limpo[14:16],
        "orgao": numero_limpo[16:]
    }


def comecou_no_tribunal(numero: str) -> bool:
    """Diz se o número CNJ é de processo que começou no 2º grau (unidade ``0000``) ou na turma recursal (``9...``).

    É a regra da Resolução CNJ 65/2008 para o campo ``OOOO``. O recurso que mantém o número do 1º grau
    tem a unidade de origem dele, e aqui sai ``False``.
    """
    orgao: str = split_cnj(numero)["orgao"]
    return orgao == "0000" or orgao.startswith("9")


@overload
def format_cnj(numero: str, *, strict: Literal[True] = ...) -> str: ...


@overload
def format_cnj(numero: str | None, *, strict: bool = ...) -> str | None: ...


def format_cnj(numero: str | None, *, strict: bool = True) -> str | None:
    """Formata um número de processo CNJ para o padrão NNNNNNN-DD.AAAA.J.TR.OOOO.

    Args:
        numero: Número CNJ bruto (com ou sem máscara). Aceita ``None`` ou
            string vazia apenas quando ``strict=False``.
        strict: Se ``True`` (default), levanta ``ValueError`` quando ``numero``
            não tem 20 dígitos após limpeza — comportamento histórico. Se
            ``False``, retorna o input sem alterar quando ele não pode ser
            formatado — útil para parsers cujos resultados misturam números
            formatados, brutos e ocasionalmente vazios (TJRN/TJRO/TJRR;
            refs #201, #194).

    Returns:
        String no formato canônico. Quando ``strict=False`` e o número não
            puder ser formatado, retorna o input original (``None``, vazio,
            não-string ou sem 20 dígitos).
    """
    if not strict:
        if not numero or not isinstance(numero, str):
            return numero
        if len(clean_cnj(numero)) != 20:
            return numero
    elif not isinstance(numero, str):
        raise TypeError(
            f"format_cnj espera str em strict=True, recebido {type(numero).__name__}. "
            "Use strict=False para aceitar None/vazio."
        )
    partes = split_cnj(numero)  # split_cnj lida com a limpeza interna
    return f"{partes['num']}-{partes['dv']}.{partes['ano']}.{partes['justica']}.{partes['tribunal']}.{partes['orgao']}"
