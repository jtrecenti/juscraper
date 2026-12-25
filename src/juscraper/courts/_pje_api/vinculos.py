"""O ``vinculos`` da consulta pública do PJe pela API JSON (TRF1 e TRF3), nos dois graus.

A API aponta outros processos em dois lugares: a busca do número no 2º grau, que traz o recurso com o número do
processo de origem, e o ``numeroProcessoReferencia`` do ``/dados``, que o processo derivado traz com o número do
principal. O ``numeroProcessoReferencia`` nulo, ou igual ao próprio número, não quer dizer que não há vínculo.
"""
from __future__ import annotations

from typing import Any

from ...common.cnj import cnj_formatado, comecou_no_tribunal
from ...common.datas import ler_data_iso, to_br_date
from .parse import _texto


def vinculos_dos_dados(brutos: list[dict[str, Any]], id_cnj: str, fonte: str) -> list[dict[str, Any]]:
    """O que o ``fonte`` diz de ``id_cnj``, dos brutos de :func:`~.download.baixar_dados_do_numero`.

    O processo achado no ``cposg`` com o número dado no 1º grau é o recurso dele; o de número dado no tribunal
    (o agravo de instrumento) é o próprio pedido.
    """
    recursos = brutos if fonte == "cposg" and not comecou_no_tribunal(id_cnj) else []
    return [
        *(
            {
                "sentido": "derivado",
                "processo_vinculado": id_cnj,
                # Sem ``id_vinculado``: o ``idProcesso`` do mesmo processo muda a cada busca (25/12/2026).
                "classe": _texto(bruto["busca"].get("classe")),
                "relacao": "Resultado da busca pelo número",
                "data": _data_br(_dados(bruto).get("dataDistribuicao")),
            }
            for bruto in recursos
        ),
        *(
            {"sentido": "principal", "processo_vinculado": numero, "relacao": "Processo referência"}
            # Dois recursos do mesmo número trazem a mesma referência.
            for numero in dict.fromkeys(map(_referencia, brutos))
            if numero and numero != id_cnj
        ),
    ]


def _dados(bruto: dict[str, Any]) -> dict[str, Any]:
    dados: dict[str, Any] = bruto["dados"].get("result") or {}
    return dados


def _referencia(bruto: dict[str, Any]) -> str | None:
    numero: str | None = cnj_formatado(_texto(_dados(bruto).get("numeroProcessoReferencia")))
    return numero


def _data_br(valor: object) -> str | None:
    """A data ISO da API como ``DD/MM/AAAA``, o formato de ``tabela_de_vinculos``."""
    data = ler_data_iso(valor, com_hora=True)
    return None if data is None else to_br_date(f"{data:%Y-%m-%d}")
