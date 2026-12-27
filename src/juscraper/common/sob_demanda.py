"""Dependências pesadas carregadas no primeiro uso, e não na criação do raspador.

``from juscraper.common.sob_demanda import np, pd`` vale por ``import numpy as np`` e
``import pandas as pd``: ``pd.DataFrame`` carrega o pandas na primeira leitura e, daí em diante, é
um atributo comum do módulo. ``tqdm`` e ``tqdm_auto`` adiam o ``tqdm`` até uma barra ativa ser
aberta (com ``disable=True``, a barra vazia evita o import mesmo em coletas de uma página).

O módulo que os usa na importação (a base de uma classe, um alias de tipo como
``dict[str, pd.DataFrame]`` ou a anotação sem ``from __future__ import annotations``) anula o ganho
para todo raspador que o carrega; ``tests/test_import_leve.py`` reprova.

Para conferir se um valor é de um módulo opcional ou tardio sem carregá-lo, há :func:`tipos_carregados`.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterable, Iterator
from importlib import import_module
from types import ModuleType
from typing import TYPE_CHECKING, Any, Generic, TypeVar

_T = TypeVar("_T")

if TYPE_CHECKING:
    import jwt
    import lxml.html as lxml_html
    import numpy as np
    import pandas as pd
    import pydantic
    import requests
    from lxml import etree as lxml_etree
    from tqdm import tqdm
    from tqdm.auto import tqdm as tqdm_auto

    def modulo_sob_demanda(nome: str) -> ModuleType:
        """Proxy de módulo para ``nome``, importado só na primeira leitura de atributo."""
        return import_module(nome)
else:

    class _ModuloSobDemanda(ModuleType):
        """Repassa os atributos do módulo de mesmo nome, importado na primeira leitura."""

        def __getattr__(self, nome: str) -> object:
            valor = getattr(import_module(self.__name__), nome)
            # O atributo guardado dispensa o ``__getattr__`` nas leituras seguintes, que caem em laços por célula.
            setattr(self, nome, valor)
            return valor

    class _ModuloDinamico(ModuleType):
        """Repassa os atributos do módulo sob demanda sem cacheá-los, para patches em testes continuarem valendo."""

        def __getattr__(self, nome: str) -> object:
            modulo = sys.modules.get(self.__name__) or import_module(self.__name__)
            return getattr(modulo, nome)

    np = _ModuloSobDemanda("numpy")
    pd = _ModuloSobDemanda("pandas")
    jwt = _ModuloDinamico("jwt")
    lxml_html = _ModuloDinamico("lxml.html")
    lxml_etree = _ModuloDinamico("lxml.etree")
    pydantic = _ModuloDinamico("pydantic")
    requests = _ModuloDinamico("requests")

    class _BarraDesligada:
        """Iterável e gerenciador de contexto para ``tqdm(..., disable=True)`` sem carregar o ``tqdm``."""

        def __init__(self, iterable: Iterable[object] | None = None) -> None:
            self._iterable = iterable

        def __enter__(self) -> _BarraDesligada:
            return self

        def __exit__(self, *_exc: object) -> None:
            return None

        def __iter__(self) -> Iterator[object]:
            return iter(self._iterable) if self._iterable is not None else iter(())

        def update(self, _n: float = 1) -> None:
            return None

        def close(self) -> None:
            return None

        def set_description(self, *_args: object, **_kwargs: object) -> None:
            return None

        def set_postfix(self, *_args: object, **_kwargs: object) -> None:
            return None

    def _abrir_barra(modulo: str, args: tuple[Any, ...], kwargs: dict[str, Any]) -> object:
        if kwargs.get("disable"):
            return _BarraDesligada(args[0] if args else kwargs.get("iterable"))
        construtor = vars(import_module(modulo))["tqdm"]
        return construtor(*args, **kwargs)

    def tqdm(*args: Any, **kwargs: Any) -> object:
        """Abre ``tqdm.tqdm`` sob demanda; com ``disable=True``, evita carregar o pacote."""
        return _abrir_barra("tqdm", args, kwargs)

    def tqdm_auto(*args: Any, **kwargs: Any) -> object:
        """Abre ``tqdm.auto.tqdm`` sob demanda; com ``disable=True``, evita carregar o pacote."""
        return _abrir_barra("tqdm.auto", args, kwargs)

    def modulo_sob_demanda(nome: str) -> ModuleType:
        """Proxy de módulo para ``nome``, importado só na primeira leitura de atributo."""
        return _ModuloDinamico(nome)


class _AtributoSobDemanda(Generic[_T]):
    """Descritor de classe que resolve um valor na primeira leitura e o fixa na classe declarante."""

    def __init__(self, resolver: Callable[[], _T]) -> None:
        self._resolver = resolver
        self._alvo = ""

    def __set_name__(self, _dono: type, nome: str) -> None:
        self._alvo = nome

    def __get__(self, _instancia: object, dono: type | None = None) -> _T:
        valor = self._resolver()
        if dono is not None and self._alvo:
            for classe in dono.__mro__:
                if vars(classe).get(self._alvo) is self:
                    setattr(classe, self._alvo, valor)
                    break
        return valor


def atributo_sob_demanda(destino: str) -> _AtributoSobDemanda[Any]:
    """Descritor de classe para ``"modulo:simbolo"``, importado só na primeira leitura do atributo."""
    modulo, simbolo = destino.split(":", 1)
    return _AtributoSobDemanda(lambda: getattr(import_module(modulo), simbolo))


def valor_sob_demanda(fabrica: Callable[[], _T]) -> _AtributoSobDemanda[_T]:
    """Descritor de classe que calcula ``fabrica()`` na primeira leitura e fixa o resultado na classe."""
    return _AtributoSobDemanda(fabrica)


__all__ = [
    "atributo_sob_demanda",
    "jwt",
    "lxml_etree",
    "lxml_html",
    "modulo_sob_demanda",
    "np",
    "pd",
    "pydantic",
    "requests",
    "tipos_carregados",
    "tqdm",
    "tqdm_auto",
    "valor_sob_demanda",
]


def tipos_carregados(modulo: str, *nomes: str) -> tuple[type, ...]:
    """Os tipos ``nomes`` de ``modulo``, para o ``isinstance``; nenhum se ele não foi carregado.

    Sem o módulo carregado, não existe valor de um tipo dele, e ``np.bool_`` o carregaria só para
    responder que não. O tipo que falta (outra thread ainda importa o módulo) fica de fora pelo mesmo motivo.
    """
    carregado = sys.modules.get(modulo)
    return tuple(getattr(carregado, nome) for nome in nomes if hasattr(carregado, nome))
