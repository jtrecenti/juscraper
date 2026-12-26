"""Páginas da busca do TJMG sem a lista de resultados.

O portal respondeu HTTP 200 com o erro ``ORA-20000 ... DRG-10599`` nas buscas
sem filtro de data (em 15/11/2026), e responde com a busca categorizada quando
há acórdãos de repetitivos no resultado. As duas viravam um DataFrame vazio,
sem aviso. O erro do banco levanta logo depois da página 1; a busca
categorizada é seguida nas listas de cada categoria. Samples capturados ao vivo por
``python -m tests.fixtures.capture.tjmg``.

A busca comum com resultados demais também volta sem lista, com o aviso
"muitos resultados" (11.170 no sample; a busca comum só é listada até 5.000).
Esse é um limite do portal à consulta, não um erro disfarçado: com
``paginas=None`` o ``cjsg`` divide a busca por data
(``test_cjsg_auto_chunk_contract.py``), e com ``paginas`` explícito ou
``auto_chunk=False`` o download levanta ``ValueError``.
"""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pandas as pd
import pytest
import requests
import responses
from responses.registries import OrderedRegistry

import juscraper as jus
from juscraper.core.base import _texto_ausente_como_none
from juscraper.core.exceptions import BuscaRecusadaError, ColetaParcialError, HTTPSemanticError
from juscraper.courts.tjmg.parse import TJMGBuscaSemListaError, cjsg_parse
from tests._helpers import load_sample, load_sample_bytes, trocar, trocar_a_primeira, urls_enviadas
from tests.tjmg._helpers import SEARCH_URL, TAMANHO_DOS_SAMPLES, add_busca, add_falha_persistente, add_sessao

_DATAS: dict[str, Any] = {"data_julgamento_inicio": "01/01/2025", "data_julgamento_fim": "31/12/2025"}


def _pagina(nome: str) -> str:
    # O scraper lê a busca como latin-1 (``resp.encoding = "iso-8859-1"``).
    return load_sample("tjmg", f"cjsg/{nome}", encoding="iso-8859-1")


def _consultas_da_busca() -> list[dict[str, list[str]]]:
    return [parse_qs(urlsplit(url).query) for url in urls_enviadas() if url.startswith(SEARCH_URL)]


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_erro_ora_levanta_logo_depois_da_pagina_1(mocker, metodo):
    """O ``cjsg_download`` sozinho também levanta, sem pedir outras páginas."""
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("erro_ora.html")

    with pytest.raises(TJMGBuscaSemListaError, match="ORA-20000") as exc:
        getattr(jus.scraper("tjmg"), metodo)("dano moral", paginas=range(1, 4), tamanho_pagina=TAMANHO_DOS_SAMPLES)

    assert "DRG-10599: a coluna não está indexada" in str(exc.value)
    assert isinstance(exc.value, HTTPSemanticError)
    assert len(_consultas_da_busca()) == 1


_MUITOS_RESULTADOS = (
    'TJMG: a busca tem 11170 resultados, mais do que o portal lista ("muitos resultados"). Com paginas=None e '
    "auto_chunk=True (o padrão), o cjsg divide a busca por data de julgamento e a baixa inteira; ou restrinja a "
    "busca por data_julgamento_inicio/data_julgamento_fim ou pelos termos."
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.parametrize(
    "selecao",
    [{"paginas": range(1, 4)}, {"paginas": None, "auto_chunk": False}],
    ids=["paginas-explicito", "auto_chunk-false"],
)
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_muitos_resultados_levanta_value_error_logo_depois_da_pagina_1(mocker, metodo, selecao):
    """Sem a divisão por data, o aviso "muitos resultados" levanta ``ValueError`` sem pedir outras páginas.

    A mensagem traz o total e sugere ``paginas=None``, que divide a busca
    (``test_cjsg_auto_chunk_contract.py``).
    """
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("muitos_resultados.html")

    with pytest.raises(ValueError, match=f"^{re.escape(_MUITOS_RESULTADOS)}$"):
        getattr(jus.scraper("tjmg"), metodo)("dano moral", **selecao, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)

    assert len(_consultas_da_busca()) == 1


# A ementa que cita a frase do aviso do portal, com um número: ela não é a recusa, que vem no ``p.aviso`` da página.
_EMENTA_COM_A_FRASE = "Sua pesquisa encontrou muitos resultados (12) e não pode ser exibida"


def _lista_com_a_frase_na_ementa() -> bytes:
    return trocar_a_primeira(
        load_sample_bytes("tjmg", "cjsg/single_page.html"),
        b"Ementa:</strong>",
        f"Ementa:</strong> {_EMENTA_COM_A_FRASE}.".encode("iso-8859-1"),
    )


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_ementa_com_muitos_resultados_nao_e_a_recusa_do_portal(mocker):
    """A lista cuja ementa cita "muitos resultados (12)" sai inteira, sem ``ValueError``."""
    mocker.patch("time.sleep")
    add_sessao()
    responses.add(
        responses.GET, SEARCH_URL, body=_lista_com_a_frase_na_ementa(), status=200,
        content_type="text/html; charset=ISO-8859-1",
    )

    df = jus.scraper("tjmg").cjsg("dano moral", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)

    assert len(df) == 10
    assert df["ementa"].iloc[0].startswith(_EMENTA_COM_A_FRASE)
    assert len(_consultas_da_busca()) == 1


def test_cjsg_parse_da_ementa_com_muitos_resultados_le_a_lista():
    """O parse da página salva também não toma a frase da ementa pela recusa."""
    df = cjsg_parse([_lista_com_a_frase_na_ementa().decode("iso-8859-1")])

    assert len(df) == 10


def _add_busca_categorizada(repetitivos: str = "categorizada_repetitivos.html") -> None:
    add_sessao()
    add_busca("categorizada.html", {"numeroRegistro": "1"})
    add_busca(repetitivos, {"listaClasse": "600", "numeroRegistro": "1"})
    add_busca("categorizada_acordaos_page_01.html", {"excluirRepetitivos": "true", "numeroRegistro": "1"})


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_busca_categorizada_segue_a_lista_de_cada_categoria(mocker):
    """``paginas`` vale para cada lista: a de repetitivos tem uma página, a de acórdãos, 253."""
    mocker.patch("time.sleep")
    _add_busca_categorizada()
    add_busca(
        "categorizada_acordaos_page_02.html",
        {"excluirRepetitivos": "true", "numeroRegistro": "11", "totalLinhas": "2522", "paginaNumero": "2"},
    )

    df = jus.scraper("tjmg").cjsg("usucapiao", paginas=range(1, 3), tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)

    esperado = _texto_ausente_como_none(cjsg_parse([
        _pagina(nome) for nome in (
            "categorizada_repetitivos.html", "categorizada_acordaos_page_01.html", "categorizada_acordaos_page_02.html"
        )
    ]))
    pd.testing.assert_frame_equal(df, esperado)
    assert len(df) == 21
    assert df["processo"].is_unique
    consultas = _consultas_da_busca()
    assert len(consultas) == 4
    for consulta in consultas[1:]:
        assert consulta["palavras"] == ["usucapiao"]
        assert consulta["dataJulgamentoInicial"] == ["01/01/2025"]
        assert consulta["dataJulgamentoFinal"] == ["31/12/2025"]
        assert consulta["linhasPorPagina"] == ["10"]


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_busca_categorizada_com_pagina_que_falha_guarda_as_listas_anteriores(mocker):
    mocker.patch("time.sleep")
    _add_busca_categorizada()
    add_falha_persistente({"excluirRepetitivos": "true", "numeroRegistro": "11"})

    falha = r"página 2 da lista 'Acórdãos' falhou.*da lista 'Acórdãos', faltam as páginas \[2, 3\]\.$"
    with pytest.raises(ColetaParcialError, match=falha) as erro:
        jus.scraper("tjmg").cjsg_download(
            "usucapiao", paginas=range(1, 4), tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS
        )

    assert len(erro.value.resultado) == 11
    assert isinstance(erro.value.__cause__, requests.ConnectionError)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_busca_categorizada_abaixo_do_teto_com_paginas_none_guarda_as_listas_anteriores(mocker):
    """Com ``paginas=None``, a busca categorizada que cabe no teto não é dividida: a falha guarda o que veio."""
    mocker.patch("time.sleep")
    _add_busca_categorizada()
    add_falha_persistente({"excluirRepetitivos": "true", "numeroRegistro": "11"})

    with pytest.raises(ColetaParcialError, match=r"página 2 da lista 'Acórdãos' falhou.*range\(2, 254\)") as erro:
        jus.scraper("tjmg").cjsg_download("usucapiao", tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)

    assert len(erro.value.resultado) == 11


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_recusa_do_formulario_numa_lista_seguinte_sobe_sem_virar_parcial(mocker):
    """Com a lista de repetitivos já baixada, a recusa do portal na de acórdãos sobe como ``BuscaRecusadaError``."""
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("categorizada.html", {"numeroRegistro": "1"})
    add_busca("categorizada_repetitivos.html", {"listaClasse": "600", "numeroRegistro": "1"})
    add_busca("sem_palavras.html", {"excluirRepetitivos": "true", "numeroRegistro": "1"})

    with pytest.raises(BuscaRecusadaError, match="pelo menos um dos campos"):
        jus.scraper("tjmg").cjsg_download("usucapiao", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_busca_categorizada_com_lista_seguinte_que_falha_na_pagina_1(mocker):
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("categorizada.html", {"numeroRegistro": "1"})
    add_busca("categorizada_repetitivos.html", {"listaClasse": "600"})
    add_falha_persistente({"excluirRepetitivos": "true"})

    with pytest.raises(ColetaParcialError, match=r"página 1 da lista 'Acórdãos'.*faltam a lista inteira\.$") as erro:
        jus.scraper("tjmg").cjsg_download("usucapiao", paginas=[1, 3], tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)

    assert len(erro.value.resultado) == 1


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_lista_da_busca_categorizada_com_erro_do_banco_levanta(mocker):
    """A página 1 de cada lista passa pela mesma checagem da página 1 da busca."""
    mocker.patch("time.sleep")
    _add_busca_categorizada(repetitivos="erro_ora.html")

    with pytest.raises(TJMGBuscaSemListaError, match="ORA-20000"):
        jus.scraper("tjmg").cjsg_download("usucapiao", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_erro_do_banco_numa_lista_seguinte_sobe_sem_virar_parcial(mocker):
    """Com a lista de repetitivos já baixada, o erro do banco na de acórdãos sobe como ``TJMGBuscaSemListaError``."""
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("categorizada.html", {"numeroRegistro": "1"})
    add_busca("categorizada_repetitivos.html", {"listaClasse": "600", "numeroRegistro": "1"})
    add_busca("erro_ora.html", {"excluirRepetitivos": "true", "numeroRegistro": "1"})

    with pytest.raises(TJMGBuscaSemListaError, match="ORA-20000"):
        jus.scraper("tjmg").cjsg_download("usucapiao", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)


@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_busca_categorizada_com_link_sem_parametro_proprio_levanta(mocker):
    """Sem o parâmetro que distingue a lista, segui-la repetiria a busca categorizada."""
    mocker.patch("time.sleep")
    add_sessao()
    pagina = trocar(load_sample_bytes("tjmg", "cjsg/categorizada.html"), b"&amp;&amp;listaClasse=600", b"")
    responses.add(responses.GET, SEARCH_URL, body=pagina, content_type="text/html; charset=ISO-8859-1")

    with pytest.raises(TJMGBuscaSemListaError, match="categorizada"):
        jus.scraper("tjmg").cjsg_download("usucapiao", paginas=1, tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS)
    assert len(_consultas_da_busca()) == 1


def test_parse_busca_categorizada_levanta_com_as_contagens():
    """Páginas baixadas antes de o ``cjsg_download`` seguir as listas."""
    with pytest.raises(TJMGBuscaSemListaError, match="categorizada") as exc:
        cjsg_parse([_pagina("categorizada.html")])

    assert "Acórdãos de Repetitivos: 1; Acórdãos: 2522" in str(exc.value)


@pytest.mark.parametrize(
    "sample",
    [
        "no_results.html",
        "single_page.html",
        "results_normal_page_01.html",
        "categorizada_repetitivos.html",
        "categorizada_acordaos_page_01.html",
    ],
)
def test_parse_nao_confunde_paginas_comuns_com_busca_sem_lista(sample):
    cjsg_parse([_pagina(sample)])


def test_cjsg_parse_da_pagina_muitos_resultados_levanta_o_mesmo_value_error():
    """O ``cjsg_parse`` de uma página "muitos resultados" salva levanta como o ``cjsg``.

    Antes, devolvia um DataFrame vazio, como se a busca não tivesse resultados.
    A busca sem resultados continua vazia, e a categorizada, ``TJMGBuscaSemListaError``.
    """
    with pytest.raises(ValueError, match=f"^{re.escape(_MUITOS_RESULTADOS)}$") as exc:
        cjsg_parse([_pagina("muitos_resultados.html")])

    assert not isinstance(exc.value, TJMGBuscaSemListaError)
    assert cjsg_parse([_pagina("no_results.html")]).empty
    with pytest.raises(TJMGBuscaSemListaError):
        cjsg_parse([_pagina("categorizada.html")])


_RECUSA_DO_FORMULARIO = (
    'Informe o(a) Critério de pesquisa "palavras". Informe o(a) Órgão Julgador. Informe o(a) Relator. '
    "Informe o(a) Sigla Legislativa. Informe o(a) Número da Referência Legislativa. "
    "Informe o(a) Referência Legislativa. * pelo menos um dos campos é obrigatório."
)


@pytest.mark.parametrize("metodo", ["cjsg", "cjsg_download"])
@pytest.mark.usefixtures("txtcaptcha_falso")
@responses.activate(registry=OrderedRegistry)
def test_recusa_do_formulario_levanta_com_a_mensagem_do_portal(mocker, metodo):
    """O formulário de volta com ``p.erro`` (sem palavras, 01/12/2026) sai com o texto do portal.

    A busca sem palavras é recusada antes, no schema; aqui o portal recusa
    uma busca que passou por ele. Antes, o erro dizia que o captcha podia ter
    expirado ou o layout mudado.
    """
    mocker.patch("time.sleep")
    add_sessao()
    add_busca("sem_palavras.html")

    with pytest.raises(BuscaRecusadaError) as exc:
        getattr(jus.scraper("tjmg"), metodo)(
            "dano moral", paginas=range(1, 4), tamanho_pagina=TAMANHO_DOS_SAMPLES, **_DATAS
        )

    assert exc.value.mensagem_do_portal == _RECUSA_DO_FORMULARIO
    assert "captcha" not in str(exc.value)
    assert len(_consultas_da_busca()) == 1


def test_parse_da_recusa_do_formulario_levanta():
    """A página da recusa não vira busca vazia no parse."""
    with pytest.raises(BuscaRecusadaError, match="pelo menos um dos campos"):
        cjsg_parse([_pagina("sem_palavras.html")])
