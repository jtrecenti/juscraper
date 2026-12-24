"""O que outros testes usam de ``test_canonical_types.py``, fora dele para não os acoplar."""

from __future__ import annotations

# Sinonimos deprecados: aparecer num schema concreto Input/Output e bug.
# Mensagem explica o canonico para facilitar a correcao.
DEPRECATED_SYNONYMS: dict[str, str] = {
    "magistrado": "relator",
    "relatora": "relator",
    "nr_processo": "numero_processo (Input) / processo (Output)",
    "numero_unico": "processo (Output)",
    "numero_cnj": "numero_processo (Input) / id_cnj em consulta CNJ",
    "classe_cnj": "classe",
    "classe_judicial": "classe",
    "assunto_cnj": "assunto",
    "assunto_principal": "assunto",
    # refs #232 — singular canonico para IDs de filtro de busca (cjpg/cjsg).
    "classes": "classe",
    "assuntos": "assunto",
    "varas": "vara",
    # Onde procurar ``pesquisa``. ``inteiro_teor`` fica de fora: e coluna de
    # texto integral no Output de TRF3 e TJPI.
    "campo": "buscar_em",
    "query_scope": "buscar_em",
    # #12: os nomes da fonte que saíam nas tabelas, com o canônico das buscas dos tribunais.
    # ``vara`` fica de fora: é o filtro de vara no Input do cjpg (ver ``SINONIMOS`` em
    # ``tests/test_classe_assunto_orgao.py``).
    "serventia": "orgao_julgador",
    "nomeOrgao": "orgao_julgador",
    "nomeClasse": "classe",
}
