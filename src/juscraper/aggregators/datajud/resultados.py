"""O resultado que cada movimento do ramo "Julgamento" registra, pela tabela de movimentos do CNJ."""
from __future__ import annotations

from .movimentos import subir_no_julgamento

#: Categoria de ``resultado`` -> os movimentos que a registram. O código daqui leva junto os que estão abaixo dele
#: na árvore. O julgamento que não cabe em nenhuma (contas eleitorais, conflito de competência, falência) sai com
#: ``resultado`` vazio e com o código e o nome dele.
RESULTADOS: dict[str, tuple[int, ...]] = {
    # O pedido. O ``contraposto`` não conta: vale o que se decidiu do pedido do autor.
    "procedente": (219, 11401, 11402, 11403, 11795, 12329, 15211, 15212),
    "procedente_em_parte": (221, 11404, 11405, 11406, 12330, 15213, 15214),
    "improcedente": (220, 11407, 11408, 11409, 12331),
    "acordo": (466, 12615, 14099),
    "renuncia": (455, 12617),
    "prescricao_ou_decadencia": (471,),
    "sem_resolucao_do_merito": (228, 456, 12319),
    "extincao_da_execucao": (196,),
    # Mandado de segurança, habeas corpus e outros pedidos que se concedem ou denegam.
    "concedido": (210,),
    "concedido_em_parte": (214,),
    "denegado": (212,),
    # Processo penal. A condenação sai como "procedente", o nome que a tabela lhe dá.
    "absolvicao_sumaria": (11876, 11877),
    "extincao_da_punibilidade": (973,),
    # O recurso, inclusive o agravo julgado junto com o recurso especial (12433 e os que estão abaixo dele).
    "provido": (237, 240, 972, 12434, 12439, 12443),
    "provido_em_parte": (238, 241, 12438),
    "nao_provido": (239, 242, 901, 12435, 12440),
    "nao_conhecido": (235, 12436, 12458),
    "seguimento_negado": (236,),
    "prejudicado": (230, 12459),
}

#: Não dizem o resultado do processo, e só aparecem entre os demais julgamentos.
SEM_RESULTADO_PROPRIO: frozenset[int] = frozenset({
    198, 200, 871, 15408,  # Embargos de declaração
    10953,  # Pronúncia: manda o processo ao júri
    12187,  # Homologação de Decisão de Juiz Leigo
    12475,  # Habeas Corpus de ofício: vem junto com o resultado do recurso
})

_RESULTADO_DO_CODIGO = {codigo: resultado for resultado, codigos in RESULTADOS.items() for codigo in codigos}


def resultado_do_movimento(codigo: int | None) -> str | None:
    """A categoria do movimento ou do mais próximo acima dele no ramo "Julgamento"; vazia se nenhum a tem."""
    if codigo == 218:  # "Sem Resolução de Mérito", sem dizer o motivo; os que estão abaixo dele julgam outras coisas
        return "sem_resolucao_do_merito"
    return next((_RESULTADO_DO_CODIGO[c] for c in subir_no_julgamento(codigo) if c in _RESULTADO_DO_CODIGO), None)
