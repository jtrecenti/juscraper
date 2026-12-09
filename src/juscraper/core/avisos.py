"""Avisos do juscraper apontam para o código de quem chamou a biblioteca.

``warnings.warn`` atribui o aviso ao quadro da pilha indicado por
``stacklevel``, contado a partir de quem chama ``warn``. Contado à mão, o
número muda sempre que um helper ou um decorador entra no caminho, e o aviso
passa a apontar para uma linha do próprio juscraper. :func:`avisar` procura o
primeiro quadro fora do pacote e entrega esse nível a ``warnings.warn``. Os
quadros do pydantic também são pulados: o aviso de um validador do schema
(:class:`~juscraper.schemas.DownloadPecasMixin`) sai de dentro da validação,
chamada pelo juscraper ou por quem monta o schema.
"""
from __future__ import annotations

import inspect
import warnings
from collections.abc import Callable, Sequence
from pathlib import Path

import pydantic

_RAIZES_PULADAS = (Path(__file__).resolve().parent.parent, Path(pydantic.__file__).resolve().parent)


def _dentro_do_pacote(arquivo: str) -> bool:
    caminho = Path(arquivo).resolve()
    return any(caminho.is_relative_to(raiz) for raiz in _RAIZES_PULADAS)


def avisar(mensagem: str, categoria: type[Warning] = UserWarning) -> None:
    """Emite ``mensagem`` atribuída ao primeiro quadro fora do ``juscraper`` e do ``pydantic``.

    Args:
        mensagem: Texto do aviso.
        categoria: Classe do aviso. Default ``UserWarning``.
    """
    # Nível 2 é quem chamou esta função; cada quadro do pacote acima dele
    # empurra a atribuição um nível para cima.
    nivel = 2
    atual = inspect.currentframe()
    quadro = atual.f_back if atual is not None else None
    while quadro is not None and _dentro_do_pacote(quadro.f_code.co_filename):
        quadro = quadro.f_back
        nivel += 1
    warnings.warn(mensagem, categoria, stacklevel=nivel)


def listar_com_resto(primeiros: Sequence[str], total: int, resto: Callable[[int], str] = str) -> str:
    """Os ``primeiros`` de ``total`` itens, separados por vírgula, e ``" e mais <n>"`` quando há mais.

    O corte "e mais N" das mensagens que listam páginas (``utils/pagination/selecao.py``),
    arquivos (``utils/pagination/retomada.py``) e dias (``utils/divisao_por_data.py``);
    cada uma escolhe quantos lista. ``resto`` escreve o número que sobra, com a
    unidade quando ela muda com ele (``"1 dia"``, ``"3 dias"``). A lista de falhas
    (``core.failures.exemplos_do_aviso``) separa por ponto e vírgula e tem corte próprio.
    """
    listados = ", ".join(primeiros)
    return f"{listados} e mais {resto(total - len(primeiros))}" if total > len(primeiros) else listados
