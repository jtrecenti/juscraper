"""As duas instâncias do ``cjsg`` do TJSC, pelos tipos de documento do formulário, e a coluna ``instancia`` (#1457)."""
from __future__ import annotations

from urllib.parse import parse_qs

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.courts._eproc.enderecos import endereco_da_pagina
from juscraper.courts.tjsc.download import CONTROLADOR_URL
from juscraper.courts.tjsc.parse import cjsg_parse_manager
from juscraper.courts.tjsc.schemas import TIPOS_DOCUMENTO, InputCJSGTJSC, instancia_do_tipo
from tests._helpers import corpo_enviado, load_sample, load_sample_bytes


@pytest.mark.parametrize(
    ("filtros", "instancia"),
    [({}, None), ({"turmas_recursais": False}, "segundo_grau"), ({"segundo_grau": False}, "turma_recursal")],
)
@responses.activate
def test_cada_escolha_custa_uma_busca_com_os_tipos_dela(filtros, instancia):
    """Sem escolha, nenhum tipo vai ao portal, que devolve todos."""
    responses.add(
        responses.POST, endereco_da_pagina(CONTROLADOR_URL, 1), body=load_sample_bytes("tjsc", "cjsg/no_results.html")
    )

    jus.scraper("tjsc").cjsg("dano moral", paginas=1, **filtros)

    enviados = parse_qs(corpo_enviado(responses.calls[0].request)).get("selTipoDocumento[]", [])
    codigos = [codigo for tipo, codigo in TIPOS_DOCUMENTO.items() if instancia and instancia_do_tipo(tipo) == instancia]
    assert enviados == codigos
    assert len(responses.calls) == 1


def test_cada_tipo_do_formulario_tem_a_sua_instancia():
    """Cada nome diz de quem é o documento; os três do primeiro grau ficam sem instância."""
    por_instancia: dict[str | None, set[str]] = {}
    for tipo in TIPOS_DOCUMENTO:
        por_instancia.setdefault(instancia_do_tipo(tipo), set()).add(tipo)

    assert por_instancia[None] == {
        "Sentenças", "Despachos/Decisões do Primeiro Grau", "Termos de Audiência do Primeiro Grau",
    }
    assert all("Turma" in tipo for tipo in por_instancia["turma_recursal"])
    assert not any("Turmas Recursais" in tipo for tipo in por_instancia["segundo_grau"])


def test_a_coluna_instancia_acompanha_o_tipo_do_documento():
    df = cjsg_parse_manager([load_sample("tjsc", "cjsg/results_normal_page_01.html", encoding="latin-1")])

    assert df["instancia"].tolist() == [instancia_do_tipo(tipo) for tipo in df["tipo_documento"]]
    assert "turma_recursal" in set(df["instancia"])


@pytest.mark.parametrize("instancia", [{"segundo_grau": False}, {"turmas_recursais": True}])
def test_tipo_documento_nao_combina_com_a_instancia(instancia):
    nome = next(iter(instancia))
    with pytest.raises(ValidationError, match=f"tipo_documento já diz a instância.* não combina com {nome}"):
        InputCJSGTJSC(pesquisa="x", tipo_documento=["Sentenças"], **instancia)
