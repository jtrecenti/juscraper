"""Dados de teste do ``cjsg`` do TJRN usados por mais de um arquivo."""

#: Filtros sem ementa (sentenças, decisões de 1º grau e monocráticas de "TJ", "TR"
#: ou do PJe), em que o termo na ementa daria 0 resultados no portal.
FILTROS_SEM_EMENTA = [
    {"decisoes": "Sentença"},
    {"grau": "1"},
    {"decisoes": "Decisão", "grau": "1"},
    {"decisoes": "Decisão", "jurisdicoes": "TJ"},
    {"decisoes": "Decisão", "jurisdicoes": "TR"},
    {"decisoes": "Decisão", "jurisdicoes": "TR", "grau": "2"},
    {"decisoes": "Decisão", "sistema": "PJE"},
]
