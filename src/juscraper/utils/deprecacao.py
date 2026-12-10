"""Ferramentas para deprecar parâmetros públicos.

Aliases de nome (:func:`pop_deprecated_alias`, :func:`resolve_deprecated_alias`),
valores deprecados (:func:`resolve_deprecated_value`) e argumento passado por
posição a parâmetro só nomeado (:func:`posicionais_deprecados`), conforme a
política de deprecação do ``CONTRIBUTING.md``. :mod:`juscraper.utils.params`
reexporta os nomes que ficavam lá.
"""
from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Mapping
from typing import Any, ParamSpec, TypeVar, cast

from ..core.avisos import avisar

_Valor = TypeVar("_Valor")  # Valor do parâmetro deprecado, devolvido com o tipo de entrada.
_Canonico = TypeVar("_Canonico")  # Valor do parâmetro canônico em ``resolve_deprecated_alias``.
_P = ParamSpec("_P")  # Assinatura do método decorado por ``posicionais_deprecados``.
_R = TypeVar("_R")  # Retorno do método decorado por ``posicionais_deprecados``.

_POSICIONAIS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


def posicionais_deprecados(metodo: Callable[_P, _R]) -> Callable[_P, _R]:
    """Aceita por posição, com ``DeprecationWarning``, os parâmetros só nomeados de ``metodo``.

    Para o método público cujos parâmetros passam a só nomeados: o ``*`` da
    assinatura vai antes do primeiro deles, e quem ainda os passa por posição
    recebe o aviso e a chamada segue como antes, com os valores atribuídos aos
    parâmetros só nomeados na ordem da assinatura. Ao fim do ciclo de
    deprecação, tirar o decorador; a posição passa a dar ``TypeError``.

    Args:
        metodo: Método público decorado; o primeiro argumento é ``self``.

    Returns:
        O método com a mesma assinatura, que converte os posicionais a mais.

    Raises:
        TypeError: Há mais argumentos posicionais do que parâmetros que os
            aceitavam, ou um deles vem também por nome.
    """
    parametros = inspect.signature(metodo).parameters.values()
    n_posicionais = sum(p.kind in _POSICIONAIS for p in parametros)
    nomeados = [p.name for p in parametros if p.kind is inspect.Parameter.KEYWORD_ONLY]
    chamar: Callable[..., _R] = metodo

    @functools.wraps(metodo)
    def envoltorio(*args: Any, **kwargs: Any) -> _R:
        extras = args[n_posicionais:]
        if not extras:
            return chamar(*args, **kwargs)
        nome_metodo = f"{type(args[0]).__name__}.{metodo.__name__}"
        if len(extras) > len(nomeados):
            raise TypeError(
                f"{nome_metodo}() aceita no máximo {n_posicionais + len(nomeados) - 1} argumentos "
                f"posicionais, mas recebeu {len(args) - 1}."
            )
        nomes = nomeados[: len(extras)]
        repetido = next((nome for nome in nomes if nome in kwargs), None)
        if repetido is not None:
            raise TypeError(f"{nome_metodo}() recebeu mais de um valor para '{repetido}'.")
        kwargs.update(zip(nomes, extras, strict=True))
        avisar(
            f"Passar {', '.join(nomes)} por posição a {nome_metodo}() está deprecado e vai deixar de "
            f"funcionar. Passe por nome, como {nomes[0]}=...",
            DeprecationWarning,
        )
        return chamar(*args[:n_posicionais], **kwargs)

    return cast("Callable[_P, _R]", envoltorio)


def avisar_alias_deprecado(old: str, new: str) -> None:
    """Emite o ``DeprecationWarning`` de alias de nome: ``old`` está deprecado, use ``new``."""
    avisar(f"O parâmetro '{old}' está deprecado. Use '{new}' em vez disso.", DeprecationWarning)


def _pop_alias(kwargs: dict[str, _Valor], old: str, new: str) -> _Valor:
    """Tira de ``kwargs`` o alias ``old``, que o chamador já sabe presente, e avisa que virou ``new``."""
    value = kwargs.pop(old)
    avisar_alias_deprecado(old, new)
    return value


def pop_deprecated_alias(kwargs: dict[str, _Valor], old: str, new: str) -> _Valor | None:
    """Tira ``old`` de ``kwargs``, emite ``DeprecationWarning`` e devolve o valor.

    Devolve ``None`` quando o alias está ausente. Os raspadores a usam para
    aceitar o nome antigo de um parâmetro por um ciclo de versões depois de
    renomeá-lo para o canônico (refs #93, unificação de nomes de entrada e saída).
    """
    if old not in kwargs:
        return None
    return _pop_alias(kwargs, old, new)


def resolve_deprecated_alias(
    kwargs: dict[str, _Valor],
    old: str,
    new: str,
    current_value: _Canonico,
    *,
    nao_setado: object = None,
) -> _Canonico | _Valor:
    """Tira o alias ``old`` de ``kwargs`` e o combina com ``current_value``.

    Centraliza o padrão repetido em cada raspador que deprecou um
    parâmetro (refs #93): ``pop_deprecated_alias``, checagem de colisão e
    reatribuição.

    - Alias ausente em ``kwargs``: retorna ``current_value`` inalterado.
    - Alias presente e ``current_value == nao_setado`` (canonico nao
      setado pelo usuario): emite ``DeprecationWarning`` e retorna o
      valor do alias.
    - Ambos setados: levanta ``ValueError`` explicando a colisao **sem
      emitir o ``DeprecationWarning``** — o uso esta errado (conflito), nao
      e o caso de uso "alias funcionando ainda" que o warning sinaliza.

    ``nao_setado`` é o valor do parametro canonico quando o usuario nao o passa:
    ``None`` para ``X | None``, ``""`` para ``str = ""``. Kw-only
    pra forcar o autor a pensar sobre o default do seu metodo.
    """
    if old not in kwargs:
        return current_value
    if current_value != nao_setado:
        kwargs.pop(old)
        raise ValueError(
            f"Não é possível passar '{new}' e '{old}' ao mesmo tempo. Use apenas '{new}'."
        )
    return _pop_alias(kwargs, old, new)


def resolve_deprecated_value(valor: _Valor, substitutos: Mapping[str, _Valor], mensagem: str) -> _Valor:
    """Troca um valor deprecado de parametro pelo substituto, com ``DeprecationWarning``.

    Contraparte de ``resolve_deprecated_alias`` para valores: o nome do
    parametro continua, mas um valor aceito antes passa a ir ao backend como
    outro.

    - ``str(valor)`` fora de ``substitutos``: retorna ``valor`` inalterado, sem aviso.
    - ``str(valor)`` em ``substitutos``: emite ``DeprecationWarning`` por
      :func:`~juscraper.core.avisos.avisar` e retorna o substituto.

    A busca por ``str(valor)`` faz ``2`` e ``"2"`` valerem pela mesma chave,
    sem casar ``2.0`` nem ``True``. ``mensagem`` e um template de
    :meth:`str.format` com ``{antigo}`` (o ``valor`` recebido) e ``{novo}``;
    aceita conversoes como ``{antigo!r}``.

    Returns:
        O substituto, ou ``valor`` quando ele nao esta deprecado.
    """
    chave = str(valor)
    if chave not in substitutos:
        return valor
    novo = substitutos[chave]
    avisar(mensagem.format(antigo=valor, novo=novo), DeprecationWarning)
    return novo


def resolver_checkpoint_deprecado(kwargs: dict[str, Any]) -> None:
    """Troca em ``kwargs`` os parâmetros antigos do checkpoint do STF e do Falcão por ``retomada``.

    ``checkpoint_dir`` é alias deprecado de ``retomada``, com o mesmo valor
    (os dois juntos levantam ``ValueError``). ``resume`` é deprecado e
    ignorado: a pasta com o checkpoint da mesma busca é retomada sempre.
    Cada um emite ``DeprecationWarning``.
    """
    retomada = resolve_deprecated_alias(kwargs, "checkpoint_dir", "retomada", kwargs.get("retomada"))
    if retomada is not None:
        kwargs["retomada"] = retomada
    if "resume" in kwargs:
        kwargs.pop("resume")
        avisar(
            "O parâmetro 'resume' está deprecado e é ignorado: com 'retomada', a pasta com a coleta da mesma "
            "busca é sempre retomada, e a pasta vazia ou ausente começa uma coleta nova.",
            DeprecationWarning,
        )
