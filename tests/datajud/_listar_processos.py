"""Dados comuns aos testes de ``listar_processos`` do DataJud."""

#: ``query`` crua do Elasticsearch, que substitui os filtros amigáveis no payload.
QUERY_PERSONALIZADA = {
    "bool": {
        "must_not": [{"exists": {"field": "orgaoJulgador.nome"}}],
        "should": [{"match": {"classe.nome": "tutela"}}],
        "minimum_should_match": 1,
    }
}
