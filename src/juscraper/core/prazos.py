"""Validação pura de prazos HTTP e erro de compressão não suportada, sem importar ``requests`` nem ``urllib3``."""
from __future__ import annotations

import math
import numbers
from typing import TypeVar

from juscraper.core.exceptions import _RecriaSemInit
from juscraper.core.failures import MOTIVO_COMPRESSAO_NAO_SUPORTADA, ErroComMotivo

_T = TypeVar("_T")


def numero_positivo(valor: object) -> bool:
    """Diz se ``valor`` é número real positivo e finito (numpy incluso); ``bool`` fica de fora."""
    if isinstance(valor, bool) or not isinstance(valor, numbers.Real):
        return False
    # ``isfinite`` barra ``inf``, que passaria em ``> 0`` e faria o ``requests``
    # levantar ``OverflowError`` só na hora da requisição. O ``float`` levanta
    # ``OverflowError`` para inteiro que não cabe nele, e esse valor é recusado
    # do mesmo jeito.
    try:
        como_float = float(valor)
    except OverflowError:
        return False
    return math.isfinite(como_float) and como_float > 0


def timeout_valido(valor: object, *, aceita_none: bool = True) -> bool:
    """Diz se ``valor`` é um ``timeout`` que o ``requests`` aplica como prazo.

    Vale número positivo e finito de segundos ou o par ``(conexão, leitura)``,
    em tupla ou lista. ``None``, sozinho ou num lado do par, desliga o prazo no
    ``requests``; ``aceita_none=False`` o recusa para quem não pode esperar
    indefinidamente.
    """

    def _parte_valida(parte: object) -> bool:
        return (aceita_none and parte is None) or numero_positivo(parte)

    if isinstance(valor, (list, tuple)):
        return len(valor) == 2 and all(_parte_valida(parte) for parte in valor)
    return _parte_valida(valor)


def timeout_em_tupla(valor: _T | list[float]) -> _T | tuple[float, float]:
    """``valor`` com o par ``(conexão, leitura)`` em lista convertido em tupla; o resto volta como veio."""
    return (valor[0], valor[1]) if isinstance(valor, list) else valor


_COMO_DESCOMPRIMIR: dict[str, str] = {
    "br": "pip install 'urllib3[brotli]'",
    "zstd": "pip install -U 'urllib3[zstd]'",
}
"""O comando que faz o urllib3 descomprimir cada codificação (o urllib3 1.x não descomprime ``zstd``)."""


class CompressaoNaoSuportadaError(_RecriaSemInit, ErroComMotivo):
    """A resposta veio comprimida numa codificação que o urllib3 instalado não descomprime.

    Sem ela, o urllib3 entregaria o corpo comprimido cru (``br`` sem o
    brotli, ``zstd`` sem suporte) e o parser falharia sem dizer a causa.
    Medição de 18/12/2026: nenhum portal que recebia ``br`` respondia com ele, mas o servidor pode
    mandá-lo só em parte dos pedidos (a consulta pública do ``cpopg`` do TJPE respondia sem compressão).
    Levantada por :func:`~juscraper.core.sessao.conferir_compressao`; vira a linha
    :data:`~juscraper.core.failures.MOTIVO_COMPRESSAO_NAO_SUPORTADA`. Não é
    ``requests.RequestException``, e não é repetida.

    Attributes:
        url: Endereço da resposta.
        content_encoding: O cabeçalho ``Content-Encoding`` como veio.
        nao_suportadas: As codificações do cabeçalho que o urllib3 instalado
            não descomprime, em minúsculas.
    """

    motivo = MOTIVO_COMPRESSAO_NAO_SUPORTADA

    def __init__(self, url: str, content_encoding: str, nao_suportadas: tuple[str, ...]) -> None:
        """Guarda a resposta recusada e diz, na mensagem, o que instalar; argumentos em ``Attributes``."""
        self.url = url
        self.content_encoding = content_encoding
        self.nao_suportadas = nao_suportadas
        como = [
            f"{codificacao}: {_COMO_DESCOMPRIMIR.get(codificacao, 'nenhum pacote do urllib3 a descomprime')}"
            for codificacao in nao_suportadas
        ]
        super().__init__(
            f"A resposta de {url} veio comprimida (Content-Encoding {content_encoding!r}) numa codificação que "
            f"o urllib3 instalado não descomprime; o corpo não foi lido. {'; '.join(como)}."
        )
