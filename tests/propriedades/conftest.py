"""Perfil do Hypothesis para os testes de propriedade.

Sem prazo por exemplo: a máquina de desenvolvimento costuma rodar várias
suítes ao mesmo tempo, e o prazo padrão de 200 ms reprovaria por lentidão,
não por defeito.
"""
from __future__ import annotations

from hypothesis import settings

settings.register_profile("juscraper", deadline=None, print_blob=True)
settings.load_profile("juscraper")
