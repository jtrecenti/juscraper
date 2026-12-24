"""O que outros testes usam de ``test_celula.py``, fora dele para não os acoplar."""

import numpy as np
import pandas as pd

# (valor, vazia, texto): a célula da tabela de entrada como o pandas a entrega.
CELULAS = [
    (None, True, ""),
    (float("nan"), True, ""),
    (np.nan, True, ""),
    (np.float32("nan"), True, ""),
    (pd.NA, True, ""),
    (pd.NaT, True, ""),
    ("", True, ""),
    ("  ", True, ""),
    (" 123 ", False, "123"),
    (np.float32(3834193.0), False, "3834193"),
    (np.float64(3834193.0), False, "3834193"),
    (3834193.0, False, "3834193"),
    (np.int64(3834193), False, "3834193"),
    (3834193, False, "3834193"),
    (1.5, False, "1.5"),
    (np.float32(1.5), False, "1.5"),
    # O ``float32`` só guarda inteiros exatos até 2 ** 24: acima, o valor pode ser o vizinho do código
    # (20401627 vira 20401628) e fica com o texto do ``float``, que nenhum código aceita; a grafia
    # (``20401628.0`` ou ``2.0401628e+07``) muda com a versão do numpy.
    (np.float32(16777215), False, "16777215"),
    (np.float32(20401627), False, str(np.float32(20401627))),
    (float(2**53 - 1), False, "9007199254740991"),
    (float(2**53), False, "9007199254740992.0"),
    (-7, False, "-7"),
    (True, False, None),
    (False, False, None),
    (np.True_, False, None),
    (["1"], False, "['1']"),
]
