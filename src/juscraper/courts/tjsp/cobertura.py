"""Decisões do TJSP que a busca de jurisprudência do eSAJ não traz: as dadas no eproc.

O TJSP passa as competências para o eproc em ciclos desde 31/03/2025
(cronograma em https://www.tjsp.jus.br/eproc). O processo novo dessas
competências nasce no eproc, o antigo é levado para lá aos poucos, e as decisões
dadas no eproc não aparecem no ``cjpg`` nem no ``cjsg`` do eSAJ, que seguem no ar
com o resto do tribunal. A medição está em ``docs/condutas-dos-sistemas.qmd``,
"Tribunal que troca de sistema". O ``fonte="ambos"`` (ou ``"eproc"``) do ``cjpg``
e do ``cjsg`` do TJSP busca também no eproc (:mod:`juscraper.courts.tjsp.eproc`),
e aí o aviso não sai.

O aviso não tenta adivinhar a área pela classe ou pela vara: avisa toda busca
cujo intervalo de julgamento chega ao primeiro dia de eproc da instância.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from pydantic import TypeAdapter, ValidationError

from ...utils.params import ler_data_usuario

_BOOL = TypeAdapter(bool)

# Primeiro dia de eproc de cada instância, pelas notícias do TJSP de 13/02/2025
# (1º ciclo: JEC e turmas cíveis do Colégio Recursal) e de 11/06/2025 (2º ciclo:
# cível de 1º e 2º grau).
_INSTANCIAS: dict[str, tuple[date, str]] = {
    "cjpg": (
        date(2025, 3, 31),
        ("no primeiro grau, o Juizado Especial Cível desde 31/03/2025, o cível desde 21/07/2025 "
        "e a Fazenda Pública de 24/08 a 16/11/2026"),
    ),
    "colegio_recursal": (
        date(2025, 3, 31),
        "no Colégio Recursal, as turmas cíveis desde 31/03/2025 e as da Fazenda Pública desde 24/08/2026",
    ),
    "segundo_grau": (
        date(2025, 7, 21),
        "no segundo grau, o direito privado desde 21/07/2025 e o direito público desde 24/08/2026",
    ),
}


def aviso_fora_do_esaj(endpoint: Literal["cjsg", "cjpg"], filtros: Mapping[str, Any]) -> str | None:
    """O aviso de que parte das decisões pedidas está só no eproc, ou ``None`` quando a busca termina antes dele.

    Args:
        endpoint: ``"cjpg"`` ou ``"cjsg"``.
        filtros: Os filtros da chamada, ainda sem validação. ``baixar_sg`` escolhe
            a instância do ``cjsg``; sem ``data_julgamento_fim``, a busca vai até
            hoje. O fim ou o ``baixar_sg`` ilegível fica para o schema recusar, sem aviso.

    Returns:
        A mensagem do ``UserWarning``, ou ``None``.
    """
    if endpoint == "cjpg":
        instancia = "cjpg"
    else:
        # Lido como o schema lê (``"false"`` é ``False``); o valor que ele recusa fica sem aviso.
        try:
            segundo_grau = _BOOL.validate_python(filtros.get("baixar_sg", True))
        except ValidationError:
            return None
        instancia = "segundo_grau" if segundo_grau else "colegio_recursal"
    inicio_do_eproc, no_eproc = _INSTANCIAS[instancia]
    # Sem fim, a busca vai até hoje, que já passou de todo início do eproc.
    fim_pedido = filtros.get("data_julgamento_fim")
    if fim_pedido is not None and ((fim := ler_data_usuario(fim_pedido)) is None or fim < inicio_do_eproc):
        return None
    return (
        f"TJSP: desde {inicio_do_eproc:%d/%m/%Y}, parte das decisões é dada no eproc, e o {endpoint} do eSAJ "
        f"não as traz. Decidem no eproc, {no_eproc}; os processos antigos dessas áreas estão sendo levados para lá. "
        f'Para buscar também no eproc, use {endpoint}(..., fonte="ambos"); só nele, fonte="eproc". '
        "A medição está em https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html."
    )
