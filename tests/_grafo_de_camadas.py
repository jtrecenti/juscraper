"""Fundações compartilhadas pelos testes do grafo e do custo de importação."""

from tests._ast_do_pacote import arquivos_do_pacote

MODULOS_L0: frozenset[str] = frozenset(rel for _, rel in arquivos_do_pacote() if rel.startswith("common/"))
