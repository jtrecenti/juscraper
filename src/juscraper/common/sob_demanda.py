"""O pandas e o numpy carregados no primeiro uso, e não na criação do raspador.

``from juscraper.common.sob_demanda import np, pd`` vale por ``import numpy as np`` e
``import pandas as pd``: ``pd.DataFrame`` carrega o pandas na primeira leitura e, daí em diante, é
um atributo comum do módulo. Os dois são quase metade do tempo de ``jus.scraper("tjsp")``, e só a
montagem da tabela, no fim da coleta, precisa deles.

O módulo que os usa na importação (a base de uma classe, um alias de tipo como
``dict[str, pd.DataFrame]`` ou a anotação sem ``from __future__ import annotations``) anula o ganho
para todo raspador que o carrega; ``tests/test_import_leve.py`` reprova.

Para conferir se um valor é do pandas ou do numpy sem carregá-los, há :func:`tipos_carregados`.
"""

from __future__ import annotations

import sys
from importlib import import_module
from types import ModuleType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np
    import pandas as pd
else:

    class _ModuloSobDemanda(ModuleType):
        """Repassa os atributos do módulo de mesmo nome, importado na primeira leitura."""

        def __getattr__(self, nome: str) -> object:
            valor = getattr(import_module(self.__name__), nome)
            # O atributo guardado dispensa o ``__getattr__`` nas leituras seguintes, que caem em laços por célula.
            setattr(self, nome, valor)
            return valor

    np = _ModuloSobDemanda("numpy")
    pd = _ModuloSobDemanda("pandas")

__all__ = ["np", "pd", "tipos_carregados"]


def tipos_carregados(modulo: str, *nomes: str) -> tuple[type, ...]:
    """Os tipos ``nomes`` de ``modulo``, para o ``isinstance``; nenhum se ele não foi carregado.

    Sem o módulo carregado, não existe valor de um tipo dele, e ``np.bool_`` o carregaria só para
    responder que não. O tipo que falta (outra thread ainda importa o módulo) fica de fora pelo mesmo motivo.
    """
    carregado = sys.modules.get(modulo)
    return tuple(getattr(carregado, nome) for nome in nomes if hasattr(carregado, nome))
