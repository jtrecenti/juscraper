"""Decisões do TJSP que a busca de jurisprudência do eSAJ não traz: as dadas no eproc.

O TJSP passa as competências para o eproc em ciclos desde 31/03/2025
(cronograma em https://www.tjsp.jus.br/eproc). O processo novo dessas
competências nasce no eproc, o antigo é levado para lá aos poucos, e as decisões
dadas no eproc não aparecem no ``cjpg`` nem no ``cjsg`` do eSAJ, que seguem no ar
com o resto do tribunal. A medição está em ``docs/condutas-dos-sistemas.md``,
"Tribunal que troca de sistema". O ``fonte="ambos"`` (ou ``"eproc"``) do ``cjpg``
e do ``cjsg`` do TJSP busca também no eproc (:mod:`juscraper.courts.tjsp.eproc`),
e aí o aviso não sai.

O aviso não tenta adivinhar a área pela classe ou pela vara: avisa toda busca
cujo intervalo de julgamento chega ao primeiro dia de eproc da instância.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from functools import cache
from typing import TYPE_CHECKING, Any, Literal

from ...common.datas import ler_data_usuario
from ...common.sob_demanda import pydantic

if TYPE_CHECKING:
    from pydantic import TypeAdapter


@cache
def _validador_bool() -> TypeAdapter[bool]:
    return pydantic.TypeAdapter(bool)


# Primeiro dia de eproc de cada instância, pelas notícias do TJSP de 13/02/2025
# (1º ciclo: JEC e turmas cíveis do Colégio Recursal) e de 11/06/2025 (2º ciclo:
# cível de 1º e 2º grau).
_INSTANCIAS: dict[str, tuple[date, str]] = {
    "cjpg": (
        date(2025, 3, 31),
        ("no primeiro grau, o Juizado Especial Cível desde 31/03/2025, o cível desde 21/07/2025 "
        "e a Fazenda Pública de 24/08 a 16/11/2026"),
    ),
    "turmas_recursais": (
        date(2025, 3, 31),
        "no Colégio Recursal, as turmas cíveis desde 31/03/2025 e as da Fazenda Pública desde 24/08/2026",
    ),
    "segundo_grau": (
        date(2025, 7, 21),
        "no segundo grau, o direito privado desde 21/07/2025 e o direito público desde 24/08/2026",
    ),
}


def _instancias_do_cjsg(filtros: Mapping[str, Any]) -> tuple[str, ...]:
    """As chaves de :data:`_INSTANCIAS` que a busca do ``cjsg`` cobre; vazia com o valor que o schema recusa."""
    # Lido como o schema lê: ``"false"`` é ``False``.
    validador = _validador_bool()
    try:
        if (antigo := filtros.get("baixar_sg")) is not None:
            return ("segundo_grau",) if validador.validate_python(antigo) else ("turmas_recursais",)
        return tuple(
            nome for nome in ("turmas_recursais", "segundo_grau") if validador.validate_python(filtros.get(nome, True))
        )
    except pydantic.ValidationError:
        return ()


def aviso_fora_do_esaj(endpoint: Literal["cjsg", "cjpg"], filtros: Mapping[str, Any]) -> str | None:
    """O aviso de que parte das decisões pedidas está só no eproc, ou ``None`` quando a busca termina antes dele.

    Args:
        endpoint: ``"cjpg"`` ou ``"cjsg"``.
        filtros: Os filtros da chamada, ainda sem validação. ``segundo_grau`` e
            ``turmas_recursais`` (ou ``baixar_sg``, o nome antigo) escolhem as
            instâncias do ``cjsg``; com as duas, vale o primeiro início. Sem
            a data final (``data_disponibilizacao_fim`` no ``cjpg``), a busca vai até hoje. O fim ou a instância
            ilegível fica para o schema recusar, sem aviso.

    Returns:
        A mensagem do ``UserWarning``, ou ``None``.
    """
    instancias = ("cjpg",) if endpoint == "cjpg" else _instancias_do_cjsg(filtros)
    if not instancias:
        return None
    inicio_do_eproc = min(_INSTANCIAS[instancia][0] for instancia in instancias)
    no_eproc = "; ".join(_INSTANCIAS[instancia][1] for instancia in instancias)
    # Sem fim, a busca vai até hoje, que já passou de todo início do eproc.
    fim_pedido = filtros.get("data_disponibilizacao_fim" if endpoint == "cjpg" else "data_julgamento_fim")
    if fim_pedido is not None and ((fim := ler_data_usuario(fim_pedido)) is None or fim < inicio_do_eproc):
        return None
    return (
        f"TJSP: desde {inicio_do_eproc:%d/%m/%Y}, parte das decisões é dada no eproc, e o {endpoint} do eSAJ "
        f"não as traz. Decidem no eproc, {no_eproc}; os processos antigos dessas áreas estão sendo levados para lá. "
        f'Para buscar também no eproc, use {endpoint}(..., fonte="ambos"); só nele, fonte="eproc". '
        "A medição está em https://jtrecenti.github.io/juscraper/condutas-dos-sistemas.html."
    )
