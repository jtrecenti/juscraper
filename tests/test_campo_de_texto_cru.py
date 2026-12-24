"""O campo de texto cru da API que não é texto sai vazio, com aviso, sem derrubar a página (#1358).

Os parsers mandam o campo a ``texto_em_linhas`` ou ``html_para_texto``, que
levantavam ``TypeError`` com ``True``, número ou objeto. Agora passam antes por
:func:`juscraper.common.texto.campo_de_texto`: o campo sai ``None``, com um
``UserWarning`` que diz o campo e o registro, e o resto da linha sai como sempre.
O TJDFT tem o teste próprio, com a amostra, em ``tests/tjdft/test_cjsg_inteiro_teor.py``.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

import pytest

from juscraper.courts.tjmt.parse import cjsg_parse as tjmt_parse
from juscraper.courts.tjrj.parse import cjsg_parse as tjrj_parse
from juscraper.courts.tjrn.parse import cjsg_parse_manager as tjrn_parse
from juscraper.courts.tjro.parse import cjsg_parse_manager as tjro_parse
from juscraper.courts.tse.parse import cjsg_parse as tse_parse


def _hits(source: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"hits": {"hits": [{"_id": "1", "_source": source}]}}]


def _linha(parse: Callable[[list], Any], paginas: list) -> dict[str, Any]:
    resultado = parse(paginas)
    linha = resultado[0] if isinstance(resultado, list) else resultado.iloc[0].to_dict()
    return cast("dict[str, Any]", linha)


# (parser, páginas com o campo que não é texto, campo no aviso, coluna vazia, (coluna que segue, valor dela))
_CASOS = {
    # O 2º grau do SAJ lê o relator do ``inteiro_teor`` cru, que também não pode levantar.
    "tjrn-inteiro_teor": (
        tjrn_parse,
        _hits({"numero_processo": "P1", "sistema": "SAJ", "grau": 2, "inteiro_teor": True, "ementa": "<p>E.</p>"}),
        "inteiro_teor", "inteiro_teor", ("ementa", "E."),
    ),
    "tjrn-ementa": (
        tjrn_parse,
        _hits({"numero_processo": "P1", "ementa": 7, "inteiro_teor": "<p>T.</p>"}),
        "ementa", "ementa", ("inteiro_teor", "T."),
    ),
    "tjro-ds_modelo_documento": (
        tjro_parse,
        _hits({"nr_processo": "P1", "tipo": "ACORDAO", "ds_modelo_documento": True, "ds_nome": "RELATOR"}),
        "ds_modelo_documento", "inteiro_teor", ("relator", "RELATOR"),
    ),
    "tjmt-documento": (
        tjmt_parse,
        [{"success": True, "value": {"resultados": [
            {"numeroUnicoFormatado": "P1", "tipo": "Acordao", "documento": True, "conteudo": "E."}
        ]}}],
        "documento", "inteiro_teor", ("ementa", "E."),
    ),
    "tjmt-conteudo": (
        tjmt_parse,
        [{"success": True, "value": {"resultados": [
            {"numeroUnicoFormatado": "P1", "tipo": "Acordao", "documento": "T.", "conteudo": {"x": 1}}
        ]}}],
        "conteudo", "ementa", ("inteiro_teor", "T."),
    ),
    "tse-textoEmenta": (
        tse_parse,
        [{"numeroUnicoFormatado": "P1", "textoEmenta": True, "textoDecisao": "<p>D.</p>"}],
        "textoEmenta", "ementa", ("decisao", "D."),
    ),
    "tjrj-TextoSemFormat": (
        tjrj_parse,
        [{"DocumentosConsulta": [{"NumProcCnj": "P1", "TextoSemFormat": True, "NomeMagRel": "RELATOR"}]}],
        "TextoSemFormat/Texto", "ementa", ("relator", "RELATOR"),
    ),
}


@pytest.mark.parametrize(("parse", "paginas", "campo", "vazia", "segue"), _CASOS.values(), ids=_CASOS)
def test_campo_que_nao_e_texto_sai_vazio_com_aviso(parse, paginas, campo, vazia, segue):
    with pytest.warns(UserWarning, match=rf"campo {campo} do registro P1 veio como"):
        linha = _linha(parse, paginas)

    coluna, valor = segue
    assert linha[vazia] in (None, "")
    assert linha[coluna] == valor
