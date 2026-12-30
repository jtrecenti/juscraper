"""Guarda da recusa antes da rede: a busca sem critério no portal que a recusa.

O portal que recusa a busca sem termo ou sem campo tem a exigência conferida no
``model_validator`` do schema, por ``exigir_algum_criterio`` (``schemas/cjsg.py``), antes de
qualquer requisição: sem ela, a recusa vira "página inesperada", "captcha expirado" ou busca
vazia. Todo endpoint
de busca com ``pesquisa`` (os ``Input*`` de ``tests/schemas/_registro.py``)
está num dos grupos:

- :data:`ACEITA_SEM_CRITERIO`: o portal busca sem termo nem filtro, com a
  sondagem que o mostrou;
- :data:`SEM_SONDAGEM`: a exigência não pôde ser medida, com o motivo;
- os demais recusam a chamada sem critério com ``ValueError`` (o
  ``ValidationError`` do schema é subclasse dele), sem nenhuma requisição.

Endpoint novo entra no terceiro grupo: se ele for à rede com a busca vazia, o
teste reprova até a sondagem dizer em qual grupo ele fica.
"""
from __future__ import annotations

import pytest
import responses

import juscraper as jus
from tests.schemas._registro import schemas_mapeados

_SONDAGEM = "sondagem de 30/11/2026: a busca sem termo trouxe resultados"

#: Endpoints cujo portal busca sem termo nem filtro.
ACEITA_SEM_CRITERIO: dict[tuple[str, str], str] = dict.fromkeys(
    (
        ("stf", "contar_decisoes"),
        ("stf", "listar_facetas"),
        ("stf", "listar_decisoes"),
        ("stm", "cjsg"),
        ("tjac", "cjsg"),
        ("tjal", "cjsg"),
        ("tjam", "cjsg"),
        ("tjba", "cjsg"),
        ("tjce", "cjsg"),
        ("tjdft", "cjsg"),
        ("tjes", "cjpg"),
        ("tjes", "cjsg"),
        ("tjms", "cjsg"),
        ("tjmt", "cjsg"),
        ("tjpa", "cjsg"),
        ("tjpb", "cjsg"),
        ("tjpr", "cjsg"),
        ("tjrn", "cjsg"),
        ("tjrr", "cjsg"),
        ("tjrs", "cjsg"),
        ("tjsc", "cjsg"),
        ("tjsp", "cjsg"),
        ("tjto", "cjsg"),
        ("falcao", "contar_por_tribunal"),
        ("falcao", "listar_decisoes"),
    ),
    _SONDAGEM,
)
ACEITA_SEM_CRITERIO[("stf", "listar_noticias")] = (
    "sondagem de 27/12/2026: a API sem termo nem período traz as 65.550 notícias"
)
ACEITA_SEM_CRITERIO[("tjsc", "listar_diario")] = (
    "sondagem de 28/12/2026: sem termo, o diário traz todas as páginas da edição, do caderno ou do período"
)
ACEITA_SEM_CRITERIO[("stm", "listar_processos")] = (
    "sondagem de 05/12/2026: a aba de processos sem termo nem filtro trouxe os 159.701 processos"
)
ACEITA_SEM_CRITERIO[("cnj", "listar_atos")] = "sondagem de 28/12/2026: a busca sem filtro trouxe 678 páginas de 10 atos"

ACEITA_SEM_CRITERIO |= dict.fromkeys(
    [("trf2", "cjsg"), ("trf4", "cjsg"), ("trf4", "cjpg")],
    "sondagem de 26/12/2026: a busca sem termo nem filtro trouxe o acervo inteiro (7,6 milhões no TRF4)",
)

#: Endpoints em que a exigência de critério não pôde ser medida.
SEM_SONDAGEM: dict[tuple[str, str], str] = {
    ("tjro", "cjsg"): "não sondado: o WAF bloqueia o IP por minutos depois de poucos pedidos seguidos (18/12/2026)",
    ("tjto", "cjpg"): "não sondado: o AWS WAF limita o portal a ~4 pedidos a cada 15 minutos",
}

_COM_PESQUISA = [par for par in schemas_mapeados() if "pesquisa" in par.schema.model_fields]
_CLASSIFICADOS = set(ACEITA_SEM_CRITERIO) | set(SEM_SONDAGEM)
_RECUSAM = [par for par in _COM_PESQUISA if (par.sigla, par.endpoint) not in _CLASSIFICADOS]


def test_listas_so_tem_endpoints_de_busca():
    """Entrada que não é endpoint de busca com ``pesquisa`` (renomeado, removido) sai das listas."""
    com_pesquisa = {(par.sigla, par.endpoint) for par in _COM_PESQUISA}
    sobrando = sorted(_CLASSIFICADOS - com_pesquisa)
    assert not sobrando, sobrando
    assert not set(ACEITA_SEM_CRITERIO) & set(SEM_SONDAGEM)


@pytest.mark.parametrize("par", _RECUSAM, ids=[par.id for par in _RECUSAM])
def test_busca_sem_criterio_e_recusada_antes_da_rede(par, mocker):
    """Sem termo nem filtro, o endpoint levanta ``ValueError`` e não faz requisição."""
    mocker.patch("time.sleep")  # o retry de quem vai à rede não espera
    metodo = getattr(jus.scraper(par.sigla), par.endpoint)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        try:
            metodo(pesquisa="   ")
        except ValueError:
            pass
        except Exception as exc:  # noqa: BLE001 - a mensagem diz o que fazer com qualquer outro desfecho
            pytest.fail(
                f"{par.id}: a busca sem critério saiu {type(exc).__name__} ({exc}). Se o portal a aceita, "
                "ponha o endpoint em ACEITA_SEM_CRITERIO com a sondagem; se a recusa, confira no schema "
                "(exigir_algum_criterio), para a recusa sair antes da rede, com os parâmetros que bastam."
            )
        else:
            pytest.fail(f"{par.id}: a busca sem critério não levantou ValueError")
        assert not rsps.calls, f"{par.id}: {len(rsps.calls)} requisição(ões) antes da recusa"
