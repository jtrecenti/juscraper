"""O total do cjsg do STM lido na página inteira, quando o contador ou o aviso não abrem com o ``div`` esperado.

O total é lido primeiro num trecho a partir da abertura literal do ``div``; com
os atributos em outra ordem, a abertura não aparece e a leitura vai para a
página inteira, com os mesmos seletores, padrões e aviso de busca vazia.
"""
from __future__ import annotations

from juscraper.courts.stm.download import total_de_documentos
from tests._helpers import load_sample, trocar


def test_contador_com_as_classes_em_outra_ordem_e_lido_na_pagina_inteira():
    html = load_sample("stm", "cjsg/results_normal_page_01.html")

    reordenado = trocar(html, '<div class="row message">', '<div class="message row">')

    assert total_de_documentos(reordenado) == total_de_documentos(html) == 205


def test_aviso_de_busca_vazia_com_as_classes_em_outra_ordem_e_lido_na_pagina_inteira():
    html = load_sample("stm", "cjsg/no_results.html")

    reordenado = trocar(html, '<div class="alert alert-danger', '<div class="alert-danger alert')

    assert total_de_documentos(reordenado) == 0
