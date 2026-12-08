"""Marcas dos contratos da pasta antiga de ``retomada`` do Falcao (``version`` 1), lida até a 0.8.0."""
import pytest

#: O começo do ``DeprecationWarning`` da pasta antiga (o ``:`` vira ``.``: ele separa os campos do filtro do pytest).
AVISO_PASTA_ANTIGA = "Falcao. a pasta de retomada .* está no formato antigo do Falcao"

#: ``pytestmark = PASTA_ANTIGA`` nos módulos dos contratos da pasta antiga: toda pasta de ``retomada``, também a
#: vazia, vai ao código antigo (fixture ``pasta_antiga``, no ``conftest.py``), e o aviso não vira erro.
PASTA_ANTIGA = [
    pytest.mark.usefixtures("pasta_antiga"),
    pytest.mark.filterwarnings(f"ignore:{AVISO_PASTA_ANTIGA}:DeprecationWarning"),
]


def na_pasta_antiga(teste):
    """As marcas de :data:`PASTA_ANTIGA` num contrato só, no módulo que também tem contratos da pasta nova."""
    for marca in reversed(PASTA_ANTIGA):
        teste = marca(teste)
    return teste
