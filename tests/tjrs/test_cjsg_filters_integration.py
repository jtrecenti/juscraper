"""Prova ao vivo de que cada filtro do ``cjsg`` do TJRS restringe o resultado.

O contrato offline (``test_cjsg_filters_contract.py``) confere só que o filtro
chega ao body. Aqui, para cada filtro, a mesma pesquisa roda sem e com ele: o
total com o filtro (``response.numFound``) precisa ser positivo e menor que o
total sem, e os documentos da primeira página precisam trazer o valor filtrado
no campo bruto do Solr (a lista inteira, nos campos multivalorados, e não só o
primeiro valor que o parser guarda).

Classe, assunto, órgão julgador, relator e tipo de processo usam os valores
conferidos na auditoria de 17/12/2026 (#1127), os quatro primeiros como código
``cod_*``, que é o que o portal aceita. Cada um tem o seu teste, com o filtro
pelo nome na chamada, que é o que a guarda de ``tests/test_integracao_por_endpoint.py``
conta. A seção e os intervalos de data, que a guarda não pede aqui, seguem
num teste parametrizado.

O ``www.tjrs.jus.br`` não aceita conexão de IP de datacenter (timeout de
conexão); rode de IP residencial. ``--log-cli-level=INFO`` mostra a tabela
filtro -> total sem e com o filtro -> documentos conferidos, e o ``q`` que o
Solr recebeu (o portal acrescenta o filtro ao ``q``, não usa ``fq``)::

    uv run pytest -m integration tests/tjrs/test_cjsg_filters_integration.py --log-cli-level=INFO
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

import pytest

from juscraper.courts.tjrs.client import TJRSScraper
from juscraper.courts.tjrs.download import _RESPOSTA
from juscraper.courts.tjrs.exceptions import SemInteiroTeorDoEprocWarning
from tests._filtros_ao_vivo import total_da_pagina_1

pytestmark = pytest.mark.integration

logger = logging.getLogger(__name__)

PESQUISA = "dano moral"
"""Termo das buscas; em 18/12/2026, 633.166 resultados sem filtro."""

#: Filtro -> (kwargs do ``cjsg``, campos brutos que precisam conter o valor filtrado).
FILTROS: dict[str, tuple[dict[str, str], tuple[str, ...]]] = {
    "secao": ({"secao": "crime"}, ("secao",)),
    "data_julgamento": (
        {"data_julgamento_inicio": "01/03/2024", "data_julgamento_fim": "31/03/2024"},
        ("data_julgamento",),
    ),
    "data_publicacao": (
        {"data_publicacao_inicio": "01/03/2024", "data_publicacao_fim": "31/03/2024"},
        ("data_publicacao",),
    ),
}

#: Intervalo, em ISO, dos filtros de data acima.
INTERVALO_DATAS = ("2024-03-01", "2024-03-31")


def _valores(doc: dict[str, Any], campos: tuple[str, ...]) -> list[object]:
    valores: list[object] = []
    for campo in campos:
        valor = doc.get(campo)
        valores.extend(v for v in (valor if isinstance(valor, list) else [valor]) if v is not None)
    return valores


def _igual_a(esperado: str) -> Callable[[list[object]], bool]:
    """Algum valor é ``esperado``, sem diferenciar maiúsculas (a seção vem como ``CRIME``)."""
    return lambda valores: any(str(v).casefold() == esperado.casefold() for v in valores)


def _no_intervalo(valores: list[object]) -> bool:
    """Alguma data cai em ``INTERVALO_DATAS``.

    ``2024-03-01T03:00:00Z`` é a meia-noite de Brasília em UTC: a data é o prefixo.
    """
    inicio, fim = INTERVALO_DATAS
    return any(inicio <= str(v)[:10] <= fim for v in valores)


@pytest.fixture(scope="module")
def scraper() -> TJRSScraper:
    return TJRSScraper()


@pytest.fixture(scope="module")
def total_sem_filtro(scraper: TJRSScraper) -> int:
    return total_da_pagina_1(_RESPOSTA, scraper.cjsg_download(PESQUISA, paginas=1))


def _confere_restricao(
    nome: str, com: list | str, total_sem: int, campos: tuple[str, ...], casa: Callable[[list[object]], bool]
) -> None:
    """O total com o filtro cai, e todo documento da página 1 tem, num dos ``campos`` brutos, valor que ``casa``."""
    total_com = total_da_pagina_1(_RESPOSTA, com)
    assert isinstance(com, list)
    bruto = com[0]
    docs: list[dict[str, Any]] = bruto["response"]["docs"]
    fora = [
        {campo: doc.get(campo) for campo in ("numero_processo", *campos)}
        for doc in docs
        if not casa(_valores(doc, campos))
    ]
    q = bruto.get("responseHeader", {}).get("params", {}).get("q")
    logger.info(
        "TJRS cjsg %s: sem=%s com=%s conferidos=%s/%s q=%s",
        nome, total_sem, total_com, len(docs) - len(fora), len(docs), q,
    )
    assert 0 < total_com < total_sem, f"{nome}: o filtro não restringiu ({total_com} de {total_sem})"
    assert docs
    assert not fora, f"{nome}: documentos sem o valor filtrado: {fora}"


def test_filtro_classe(scraper: TJRSScraper, total_sem_filtro: int) -> None:
    """A classe 198 (Apelação): 379.161 de 633.166 em 18/12/2026, 10/10 com ``cod_classe_cnj`` 198."""
    com = scraper.cjsg_download(PESQUISA, paginas=1, classe="198")
    _confere_restricao("classe", com, total_sem_filtro, ("cod_classe_cnj",), _igual_a("198"))


def test_filtro_assunto(scraper: TJRSScraper, total_sem_filtro: int) -> None:
    """O assunto 10291 (Adicional de Insalubridade): 1.082 de 633.166 em 18/12/2026, 10/10 na página 1."""
    com = scraper.cjsg_download(PESQUISA, paginas=1, assunto="10291")
    _confere_restricao("assunto", com, total_sem_filtro, ("cod_assunto_cnj",), _igual_a("10291"))


def test_filtro_orgao_julgador(scraper: TJRSScraper, total_sem_filtro: int) -> None:
    """O órgão 3 (Terceira Câmara Cível): 5.358 de 633.166 em 18/12/2026, 10/10 com ``cod_org_julg`` 3."""
    com = scraper.cjsg_download(PESQUISA, paginas=1, orgao_julgador="3")
    _confere_restricao("orgao_julgador", com, total_sem_filtro, ("cod_org_julg",), _igual_a("3"))


def test_filtro_relator(scraper: TJRSScraper, total_sem_filtro: int) -> None:
    """O relator 510 (Eduardo Delgado): 1.397 de 633.166 em 18/12/2026, 10/10 na página 1.

    O filtro pode casar com o relator ou com o redator do acórdão.
    """
    com = scraper.cjsg_download(PESQUISA, paginas=1, relator="510")
    _confere_restricao("relator", com, total_sem_filtro, ("cod_relator", "cod_redator"), _igual_a("510"))


def test_filtro_numero_processo(scraper: TJRSScraper) -> None:
    """O número antigo acha as decisões do Themis, e o CNJ delas dá zero, com aviso (30/12/2026).

    Se o CNJ passar a achar, o portal mudou: reveja o aviso.
    """
    df = scraper.cjsg("", paginas=1, numero_processo="70068814219")
    assert len(df) >= 2
    assert set(df["numero_themis"]) == {"70068814219"}
    with pytest.warns(UserWarning, match="Themis"):
        assert scraper.cjsg("", paginas=1, numero_processo="0091615-08.2016.8.21.7000").empty


def test_filtro_tipo_processo(scraper: TJRSScraper, total_sem_filtro: int) -> None:
    """O tipo "Apelação Cível": 415.873 de 633.166 em 18/12/2026, 10/10 na página 1."""
    com = scraper.cjsg_download(PESQUISA, paginas=1, tipo_processo="Apelação Cível")
    _confere_restricao("tipo_processo", com, total_sem_filtro, ("tipo_processo",), _igual_a("Apelação Cível"))


@pytest.mark.parametrize(
    ("filtro", "campo", "valor"),
    [
        ({"classe": "agravo de instrumento"}, "cod_classe_cnj", "202"),
        ({"orgao_julgador": "terceira camara civel"}, "cod_org_julg", "3"),
        ({"tipo_processo": "apelacao civel"}, "tipo_processo", "Apelação Cível"),
    ],
)
def test_filtro_pelo_nome(
    scraper: TJRSScraper, total_sem_filtro: int, filtro: dict[str, Any], campo: str, valor: str
) -> None:
    """O nome sem acento vai como o portal o espera: o código ou, no tipo de processo, o texto exato."""
    com = scraper.cjsg_download(PESQUISA, paginas=1, **filtro)
    _confere_restricao(campo, com, total_sem_filtro, (campo,), _igual_a(valor))


@pytest.mark.parametrize("nome", list(FILTROS))
def test_filtro_restringe_o_resultado(scraper: TJRSScraper, total_sem_filtro: int, nome: str) -> None:
    filtro, campos = FILTROS[nome]
    casa = _no_intervalo if nome.startswith("data_") else _igual_a(*filtro.values())
    _confere_restricao(nome, scraper.cjsg_download(PESQUISA, paginas=1, **filtro), total_sem_filtro, campos, casa)


def test_filtro_buscar_em(scraper: TJRSScraper) -> None:
    """O inteiro teor amplia a busca nas decisões do Themis e não acha as do eproc.

    "Recurso" em março de 2018: 24.610 na ementa e 44.036 no inteiro teor; em
    março de 2026: 68.067 e 22 (23/12/2026). Se o segundo par se inverter, o
    portal passou a procurar no texto do eproc: reveja o aviso e as condutas.
    """
    def total(ano: int, buscar_em: str) -> int:
        brutos = scraper.cjsg_download(
            "recurso",
            paginas=1,
            buscar_em=buscar_em,
            data_julgamento_inicio=f"01/03/{ano}",
            data_julgamento_fim=f"31/03/{ano}",
        )
        return total_da_pagina_1(_RESPOSTA, brutos)

    assert 0 < total(2018, "ementa") < total(2018, "inteiro_teor")
    na_ementa = total(2026, "ementa")
    with pytest.warns(SemInteiroTeorDoEprocWarning):
        no_teor = total(2026, "inteiro_teor")
    logger.info("TJRS cjsg buscar_em em março de 2026: ementa=%s inteiro_teor=%s", na_ementa, no_teor)
    assert no_teor < na_ementa / 10
