"""Guarda da recusa antes da rede: a busca sem critério no portal que a recusa.

Regra em ``CONTRIBUTING.md`` > **Recusa e bloqueio do portal**. Todo endpoint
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
from tests.schemas._registro import INPUT_SCHEMAS, schemas_mapeados

_SONDAGEM = "sondagem de 30/11/2026: a busca sem termo trouxe resultados"

#: Endpoints cujo portal busca sem termo nem filtro.
ACEITA_SEM_CRITERIO: dict[tuple[str, str], str] = {
    ("stf", "contar_decisoes"): _SONDAGEM,
    ("stf", "listar_decisoes"): _SONDAGEM,
    ("stm", "cjsg"): _SONDAGEM,
    ("tjac", "cjsg"): _SONDAGEM,
    ("tjal", "cjsg"): _SONDAGEM,
    ("tjam", "cjsg"): _SONDAGEM,
    ("tjba", "cjsg"): _SONDAGEM,
    ("tjce", "cjsg"): _SONDAGEM,
    ("tjdft", "cjsg"): _SONDAGEM,
    ("tjes", "cjpg"): _SONDAGEM,
    ("tjes", "cjsg"): _SONDAGEM,
    ("tjms", "cjsg"): _SONDAGEM,
    ("tjmt", "cjsg"): _SONDAGEM,
    ("tjpa", "cjsg"): _SONDAGEM,
    ("tjpb", "cjsg"): _SONDAGEM,
    ("tjpr", "cjsg"): _SONDAGEM,
    ("tjrn", "cjsg"): _SONDAGEM,
    ("tjrr", "cjsg"): _SONDAGEM,
    ("tjrs", "cjsg"): _SONDAGEM,
    ("tjsc", "cjsg"): _SONDAGEM,
    ("tjsp", "cjsg"): _SONDAGEM,
    ("tjto", "cjsg"): _SONDAGEM,
    ("falcao", "listar_decisoes"): _SONDAGEM,
}

#: Endpoints em que a exigência de critério não pôde ser medida.
SEM_SONDAGEM: dict[tuple[str, str], str] = {
    ("tjgo", "cjsg"): "o portal exige o token Turnstile, e toda busca sem ele volta vazia",
    ("tjro", "cjsg"): "o WAF serve a página de bloqueio a todo pedido do raspador desde 30/11/2026",
    ("tjto", "cjpg"): "não sondado: o AWS WAF limita o portal a ~4 pedidos a cada 15 minutos",
}

_COM_PESQUISA = [par for par in schemas_mapeados() if "pesquisa" in par.schema.model_fields]
_RECUSAM = [par for par in _COM_PESQUISA if (par.sigla, par.endpoint) not in ACEITA_SEM_CRITERIO | SEM_SONDAGEM]


def test_listas_so_tem_endpoints_de_busca():
    """Entrada que não é endpoint de busca com ``pesquisa`` (renomeado, removido) sai das listas."""
    com_pesquisa = {(par.sigla, par.endpoint) for par in _COM_PESQUISA}
    sobrando = sorted((set(ACEITA_SEM_CRITERIO) | set(SEM_SONDAGEM)) - com_pesquisa)
    assert not sobrando, sobrando
    assert not set(ACEITA_SEM_CRITERIO) & set(SEM_SONDAGEM)
    assert set(INPUT_SCHEMAS) >= com_pesquisa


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
                "(exigir_algum_criterio), como em CONTRIBUTING.md > Recusa e bloqueio do portal."
            )
        else:
            pytest.fail(f"{par.id}: a busca sem critério não levantou ValueError")
        assert not rsps.calls, f"{par.id}: {len(rsps.calls)} requisição(ões) antes da recusa"
