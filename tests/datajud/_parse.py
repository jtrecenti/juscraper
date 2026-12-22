"""O que outros testes usam de ``test_parse.py``, fora dele para não os acoplar."""

# Formato do item de ``movimentos`` da API pública do DataJud (código e nome TPU, data e complementos).
MOVIMENTO = {
    "codigo": 26,
    "nome": "Distribuição",
    "dataHora": "2017-03-02T10:52:26.000Z",
    "complementosTabelados": [{"codigo": 2, "valor": 1, "nome": "sorteio", "descricao": "tipo_de_distribuicao"}],
}
