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
