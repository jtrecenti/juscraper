"""Parametros publicos deprecados ou sem suporte.

Aliases de nome (:func:`pop_deprecated_alias`, :func:`resolve_deprecated_alias`),
valores deprecados (:func:`resolve_deprecated_value`), argumento passado por
posição a parâmetro só nomeado (:func:`posicionais_deprecados`) e o aviso de
parametro ignorado (:func:`warn_unsupported`, deprecada). :func:`resolve_buscar_em`
junta os dois primeiros casos: troca o nome antigo e converte o valor.
:mod:`juscraper.utils.params` reexporta os nomes que ficavam la.
"""
from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Mapping
from typing import Any, ParamSpec, TypeVar, cast

from pydantic import TypeAdapter, ValidationError

from ..core.avisos import avisar

_Valor = TypeVar("_Valor")  # Valor do parâmetro deprecado, devolvido com o tipo de entrada.
_Canonico = TypeVar("_Canonico")  # Valor do parâmetro canônico em ``resolve_deprecated_alias``.
_P = ParamSpec("_P")  # Assinatura do método decorado por ``posicionais_deprecados``.
_R = TypeVar("_R")  # Retorno do método decorado por ``posicionais_deprecados``.

_BOOL = TypeAdapter(bool)
#: Conversao do valor antigo no canonico: mapa, ou funcao que devolve ``None`` para valor desconhecido.
_Valores = Mapping[Any, str] | Callable[[object], "str | None"]


def warn_unsupported(param_name: str, tribunal: str) -> None:
    """Emite ``UserWarning`` avisando que o parâmetro não é suportado e será ignorado.

    Deprecada desde a 0.6.0, com remoção prevista na 0.7.0: parâmetro sem
    suporte levanta ``TypeError`` pelo schema de entrada (``extra="forbid"``).

    Args:
        param_name: Nome do parâmetro.
        tribunal: Sigla do tribunal (ex.: ``"TJDFT"``).
    """
    avisar(
        "warn_unsupported está deprecada e será removida na 0.7.0. Parâmetro sem suporte deve "
        "levantar TypeError, como faz o schema de entrada com extra='forbid'.",
        DeprecationWarning,
    )
    avisar(
        f"O parâmetro '{param_name}' não é suportado pelo {tribunal} e será ignorado.",
        UserWarning,
    )


_POSICIONAIS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
#: Atributo que marca o método embrulhado por :func:`posicionais_deprecados`.
MARCA_POSICIONAIS_DEPRECADOS = "_posicionais_deprecados"


def posicionais_deprecados(metodo: Callable[_P, _R]) -> Callable[_P, _R]:
    """Aceita por posição, com ``DeprecationWarning``, os parâmetros só nomeados de ``metodo``.

    Para os métodos públicos cujos booleanos (e os parâmetros depois deles)
    passaram a só nomeados na 0.6.0: o ``*`` da assinatura vai antes do
    primeiro booleano, e quem ainda passa esses argumentos por posição recebe
    o aviso e a chamada segue como antes, com os valores atribuídos aos
    parâmetros só nomeados na ordem da assinatura. Remoção prevista na 0.7.0,
    quando a posição passa a dar ``TypeError``.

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
            f"Passar {', '.join(nomes)} por posição a {nome_metodo}() está deprecado e deixa de "
            f"funcionar na 0.7.0. Passe por nome, como {nomes[0]}=...",
            DeprecationWarning,
        )
        return chamar(*args[:n_posicionais], **kwargs)

    setattr(envoltorio, MARCA_POSICIONAIS_DEPRECADOS, True)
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
    sentinel: object = None,  # pylint: disable=redefined-builtin  # ``sentinel`` é builtin no Python 3.15
) -> _Canonico | _Valor:
    """Tira o alias ``old`` de ``kwargs`` e o combina com ``current_value``.

    Centraliza o padrão repetido em cada raspador que deprecou um
    parâmetro (refs #93): ``pop_deprecated_alias``, checagem de colisão e
    reatribuição.

    - Alias ausente em ``kwargs``: retorna ``current_value`` inalterado.
    - Alias presente e ``current_value == sentinel`` (canonico nao
      setado pelo usuario): emite ``DeprecationWarning`` e retorna o
      valor do alias.
    - Ambos setados: levanta ``ValueError`` explicando a colisao **sem
      emitir o ``DeprecationWarning``** — o uso esta errado (conflito), nao
      e o caso de uso "alias funcionando ainda" que o warning sinaliza.

    ``sentinel`` descreve o "nao setado" do parametro canonico:
    ``None`` para ``X | None``, ``""`` para ``str = ""``. Kw-only
    pra forcar o autor a pensar sobre o default do seu metodo.
    """
    if old not in kwargs:
        return current_value
    if current_value != sentinel:
        kwargs.pop(old)
        raise ValueError(
            f"Não é possível passar '{new}' e '{old}' ao mesmo tempo. Use apenas '{new}'."
        )
    return _pop_alias(kwargs, old, new)


def resolve_deprecated_value(valor: _Valor, substitutos: Mapping[str, _Valor], mensagem: str) -> _Valor:
    """Troca um valor deprecado de parametro pelo substituto, com ``DeprecationWarning``.

    Contraparte de ``resolve_deprecated_alias`` para valores: o nome do
    parametro continua, mas um valor aceito antes (``votacao="Unanime"`` no
    TJAP, ``id_instancia=2`` no TJGO) passa a ir ao backend como outro.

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


def buscar_em_de_inteiro_teor(valor: object) -> str | None:
    """Converte ``inteiro_teor``, alias deprecado de ``buscar_em`` no STF e no TJDFT.

    Le o valor como o schema lia o ``bool`` antigo (``True``, ``1``,
    ``"true"``...). ``None`` quando o valor nao e booleano.
    """
    try:
        return "inteiro_teor" if _BOOL.validate_python(valor) else "ementa"
    except ValidationError:
        return None


def _converter(valores: _Valores, valor: object) -> str | None:
    if callable(valores):
        return valores(valor)
    try:
        return valores.get(valor)
    except TypeError:  # valor sem hash: o schema o recusa
        return None


def resolve_buscar_em(
    kwargs: dict[str, Any],
    antigo: str,
    buscar_em: object = None,
    valores: _Valores | None = None,
) -> None:
    """Grava em ``kwargs["buscar_em"]`` o valor de ``buscar_em`` ou do nome antigo, convertido.

    ``buscar_em`` diz onde procurar ``pesquisa`` (``"ementa"`` ou
    ``"inteiro_teor"``; ver ``docs/api-conventions.qmd``). Os tribunais que
    escolhiam o campo com outro nome (``campo``, ``query_scope``,
    ``inteiro_teor``) e outros valores (``"E"``/``"I"``, ``"inteiroTeor"``,
    ``True``/``False``) aceitam o nome antigo como alias deprecado.
    ``valores`` converte o valor antigo no canonico: um mapa ou uma funcao
    que devolve ``None`` para valor que nao conhece. Sem ``valores``, os
    valores sao os mesmos.

    - ``buscar_em`` vem no argumento, quando e parametro explicito do metodo
      (sentinela ``None``), ou em ``kwargs``, quando chega por ``**kwargs``.
    - ``antigo`` presente: sai de ``kwargs`` e o valor convertido vira
      ``buscar_em``, com ``DeprecationWarning``. Valor que ``valores`` nao
      conhece segue igual, para o schema recusa-lo.
    - ``antigo`` e ``buscar_em`` juntos: ``ValueError``, sem aviso, como em
      :func:`resolve_deprecated_alias`.
    - Valor antigo no argumento ``buscar_em`` (o parametro antigo passado
      por posicao, como ``cjsg("dano", 1, "I")`` no TJSC): convertido, com
      ``DeprecationWarning``. ``buscar_em`` vindo de ``kwargs`` nao e
      convertido: nesses metodos o nome antigo nunca foi posicional.

    O schema do tribunal valida o resultado, e sem ``buscar_em`` nem
    ``antigo`` vale o default dele.
    """
    do_argumento = buscar_em is not None
    if not do_argumento:
        buscar_em = kwargs.pop("buscar_em", None)
    if antigo in kwargs:
        if buscar_em is not None:
            kwargs.pop(antigo)
            raise ValueError(
                f"Não é possível passar 'buscar_em' e '{antigo}' ao mesmo tempo. Use apenas 'buscar_em'."
            )
        buscar_em = _valor_do_alias(antigo, kwargs.pop(antigo), valores)
    elif do_argumento and valores is not None:
        buscar_em = _valor_antigo_em_buscar_em(antigo, buscar_em, valores)
    if buscar_em is not None:
        kwargs["buscar_em"] = buscar_em


def _valor_do_alias(antigo: str, valor: object, valores: _Valores | None) -> object:
    """Converte o valor do alias, com aviso; o aviso so sugere valor que a conversao conhece."""
    novo = valor if valores is None else _converter(valores, valor)
    if valores is None:
        sugestao = "Use 'buscar_em', com o mesmo valor."
    elif novo is None:
        sugestao = "Use 'buscar_em'."
    else:
        sugestao = f"Use buscar_em={novo!r} em vez de {antigo}={valor!r}."
    avisar(f"O parâmetro '{antigo}' está deprecado. {sugestao}", DeprecationWarning)
    return valor if novo is None else novo


def _valor_antigo_em_buscar_em(antigo: str, buscar_em: object, valores: _Valores) -> object:
    """Converte, com aviso, o valor antigo passado em ``buscar_em`` (o parametro antigo por posicao).

    Com funcao de conversao (``inteiro_teor``), so ``bool``: a leitura frouxa
    do pydantic faria ``buscar_em="1"`` valer, em vez do ``ValidationError``.
    """
    if callable(valores) and not isinstance(buscar_em, bool):
        return buscar_em
    novo = _converter(valores, buscar_em)
    if novo is None or novo == buscar_em:
        return buscar_em
    avisar(
        f"buscar_em={buscar_em!r} é valor do parâmetro deprecado '{antigo}'. Use buscar_em={novo!r}.",
        DeprecationWarning,
    )
    return novo
