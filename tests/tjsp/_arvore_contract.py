"""O que outros testes usam de ``test_arvore_contract.py``, fora dele para não os acoplar."""

ARVORE_COLUNAS = {"id", "nome", "id_pai", "nivel", "selecionavel", "caminho"}


# (label, chamada, path relativo, campoId esperado)
CASOS = [
    ("classes_2", lambda s: s.listar_classes(), "cjsg/classesTreeSelect.do", "classes"),
    ("assuntos_2", lambda s: s.listar_assuntos(), "cjsg/assuntosTreeSelect.do", "assuntos"),
    ("orgaos_2", lambda s: s.listar_orgaos(), "cjsg/secaoTreeSelect.do", "secoes"),
    ("classes_1", lambda s: s.listar_classes(grau="1"), "cjpg/classeTreeSelect.do", "classes"),
    ("assuntos_1", lambda s: s.listar_assuntos(grau="1"), "cjpg/assuntoTreeSelect.do", "assuntos"),
    ("varas_1", lambda s: s.listar_varas(), "cjpg/varasTreeSelect.do", "varas"),
]


# Um nó selecionável de cada recorte ``samples/arvore/<label>_min.html``,
# com acento no caminho para conferir a decodificação UTF-8: (id, caminho).
NO_ESPERADO = {
    "classes_2": (
        "14734",
        "PROCESSO CRIMINAL > Medidas Cautelares > Medidas Protetivas - Criança e Adolescente (Lei 13.431)",
    ),
    "assuntos_2": ("0", "0 - Assunto não Especificado - Cível"),
    "orgaos_2": ("0-434", "DIREITO PÚBLICO > 1.ª Câmara Direito Público B"),
    "classes_1": ("3703", "JUIZADOS DA INFÂNCIA E DA JUVENTUDE > Seção Administrativa > Inspeção"),
    "assuntos_1": ("5238", "DIREITO CIVIL > Direitos da Personalidade"),
    # Varas: comarca > foro > vara, com id ``<foro>-<vara>``.
    "varas_1": ("81-6570", "Adamantina > Foro de Adamantina > 1ª. Vara Judicial"),
}
