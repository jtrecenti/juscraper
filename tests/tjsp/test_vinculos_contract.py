"""Contratos offline do ``vinculos`` do TJSP no 2º grau, e da junção com o 1º.

O que a página de 1º grau aponta, comum aos seis eSAJ, está em ``tests/_esaj/test_vinculos_contract.py``.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from juscraper.core.exceptions import ColetaParcialError, PastaRecusadaError
from juscraper.courts.tjsp.cposg_parse import cabecalho_da_pagina
from tests._esaj._cpopg_familia_contract import registrar_busca
from tests._helpers import chamadas_para, linhas_com_none, load_sample, load_sample_bytes, rotas_enviadas, trocar
from tests.tjsp._cposg_contract import CD_PROCESSO, CNJ, ESAJ, registrar_busca_do_cposg

pytestmark = pytest.mark.usefixtures("pausas")

COM_DOIS_AGRAVOS = "0016674-44.2023.8.26.0100"
AGRAVO_1, CD_AGRAVO_1 = "2029923-66.2025.8.26.0000", "RI008LC4I0000"
AGRAVO_2, CD_AGRAVO_2 = "2312830-85.2023.8.26.0000", "RI007SY5K0000"
ORIGINARIA = "2293941-83.2023.8.26.0000"
COM_EMBARGOS, CD_APELACAO, CD_EMBARGOS = "0022175-24.2003.8.26.0344", "RI004MGQ40000", "RI004MGQ412KW"
SEM_INCIDENTES = "1009367-76.2017.8.26.0344"

BUSCA = "Resultado da busca pelo número"
ORIGENS = "Números de 1ª Instância"
SUBPROCESSOS = "Subprocessos e Recursos"
DO_OUTRO = ["sentido", "tipo", "processo_vinculado", "id_vinculado", "classe", "relacao", "data"]


def _linhas(tabela: pd.DataFrame, colunas: list[str]) -> list[list]:
    """As linhas de ``tabela``, com ``None`` na célula vazia."""
    return [list(linha.values()) for linha in linhas_com_none(tabela[colunas])]


def _fora_do_primeiro_grau(cnj: str) -> None:
    registrar_busca("tjsp", cnj, "cpopg/search_sem_informacoes.html")


def _registrar_paginas(cnj: str, paginas: dict[str, str]) -> None:
    """A busca de ``cnj`` lista ``paginas`` (``{cdProcesso: html}``), cada uma com o ``show.do`` dela."""
    links = "".join(f'<a class="linkProcesso" href="/cposg/show.do?processo.codigo={cd}">x</a>' for cd in paginas)
    registrar_busca_do_cposg(cnj, f'<div id="listagemDeProcessos">{links}</div>')
    _registrar_shows(paginas)


def _registrar_shows(paginas: dict[str, str]) -> None:
    for codigo, html in paginas.items():
        responses.add(
            responses.GET, f"{ESAJ}/cposg/show.do", body=html, content_type="text/html;charset=UTF-8",
            match=[query_param_matcher({"processo.codigo": codigo})],
        )


def _no_segundo_grau(tmp_path: Path, cnj: str) -> pd.DataFrame:
    """As linhas do 2º grau de ``cnj``, que o 1º não tem."""
    _fora_do_primeiro_grau(cnj)
    tabela = jus.scraper("tjsp", download_path=str(tmp_path)).vinculos(cnj)
    return tabela[tabela["fonte"] == "cposg"].reset_index(drop=True)


@responses.activate
def test_principal_traz_os_agravos_de_cnj_proprio(tmp_path):
    """A busca real do principal lista os dois agravos, e a página de cada um aponta de volta para ele."""
    registrar_busca_do_cposg(COM_DOIS_AGRAVOS, load_sample_bytes("tjsp", "cposg/search_vinculos.html"))
    _registrar_shows({
        CD_AGRAVO_1: load_sample("tjsp", "cposg/vinculos_agravo_1.html"),
        CD_AGRAVO_2: load_sample("tjsp", "cposg/vinculos_agravo_2.html"),
    })

    df = _no_segundo_grau(tmp_path, COM_DOIS_AGRAVOS)

    # Os arquivos são lidos pela ordem do código.
    assert _linhas(df, DO_OUTRO) == [
        ["derivado", "recurso", AGRAVO_2, CD_AGRAVO_2, "Agravo de Instrumento", BUSCA, None],
        ["derivado", "recurso", AGRAVO_1, CD_AGRAVO_1, "Agravo de Instrumento", BUSCA, None],
    ]
    assert chamadas_para("carregarMovimentacoesAjax.do") == []
    assert not list(tmp_path.rglob("*.html"))


@pytest.mark.parametrize(("cnj", "sample", "codigo"), [
    (AGRAVO_1, "vinculos_agravo_1.html", "2S001OODO0000"),
    (AGRAVO_2, "vinculos_agravo_2.html", None),
], ids=["com_link", "sem_link"])
@responses.activate
def test_agravo_volta_ao_principal(cnj, sample, codigo, tmp_path):
    registrar_busca_do_cposg(cnj, load_sample("tjsp", f"cposg/{sample}"))

    df = _no_segundo_grau(tmp_path, cnj)

    assert _linhas(df, DO_OUTRO) == [["principal", "outro", COM_DOIS_AGRAVOS, codigo, None, ORIGENS, None]]


@responses.activate
def test_numero_antigo_do_principal_sai_como_a_pagina_o_escreve(tmp_path):
    """O número de antes do CNJ de outro processo; o do próprio pedido não vira vínculo (ver a apelação abaixo)."""
    pagina = trocar(load_sample("tjsp", "cposg/vinculos_agravo_2.html"), COM_DOIS_AGRAVOS, "533.01.2009.010301-0")
    registrar_busca_do_cposg(AGRAVO_2, pagina)

    df = _no_segundo_grau(tmp_path, AGRAVO_2)

    assert _linhas(df, ["sentido", "processo_vinculado"]) == [["principal", "533.01.2009.010301-0"]]


@pytest.mark.parametrize(("marcado", "sentidos"), [
    (True, ["principal", "relacionado"]), (False, ["relacionado", "relacionado"]),
])
@responses.activate
def test_varios_numeros_de_primeira_instancia(marcado, sentidos, tmp_path):
    """Só o marcado "(Principal)" é o principal; sem marca, a página não diz qual é."""
    pagina = load_sample("tjsp", "cposg/vinculos_agravo_1.html")
    if not marcado:
        pagina = trocar(pagina, "</a> (Principal)", "</a>")
    linha = f'<tr class="fundoClaro"><td>{SEM_INCIDENTES}</td><td>-</td><td>-</td><td>-</td><td>-</td></tr>'
    antes, titulo, depois = pagina.partition(ORIGENS)
    antes_do_numero, numero, resto = depois.partition(COM_DOIS_AGRAVOS)
    pagina = antes + titulo + antes_do_numero + numero + resto.replace("</tr>", f"</tr>{linha}", 1)
    registrar_busca_do_cposg(AGRAVO_1, pagina)

    df = _no_segundo_grau(tmp_path, AGRAVO_1)

    assert _linhas(df, ["sentido", "processo_vinculado"]) == [
        [sentidos[0], COM_DOIS_AGRAVOS], [sentidos[1], SEM_INCIDENTES],
    ]


@responses.activate
def test_apelacao_de_mesmo_numero_com_embargos_e_apenso(tmp_path):
    """Só ``id_vinculado`` separa a apelação dos embargos; os embargos saem uma vez, com a data da seção.

    O número de 1ª instância da página, 344.01.2003.022175-3, é o antigo do próprio processo pedido.
    """
    _registrar_paginas(COM_EMBARGOS, {
        CD_APELACAO: load_sample("tjsp", "cposg/show_com_incidentes.html"),
        CD_EMBARGOS: load_sample("tjsp", "cposg/show_incidente.html"),
    })

    df = _no_segundo_grau(tmp_path, COM_EMBARGOS)

    embargos = "Embargos de Declaração Criminal - 50000"
    assert _linhas(df, DO_OUTRO) == [
        ["derivado", "recurso", COM_EMBARGOS, CD_APELACAO, "Apelação Criminal", BUSCA, None],
        ["derivado", "recurso", None, CD_EMBARGOS, embargos, SUBPROCESSOS, date(2019, 8, 21)],
        ["relacionado", "outro", "278/2016", None, None, "Apensos / Vinculados", None],
    ]


@pytest.mark.parametrize(("apenso", "sai"), [
    ("344.01.2003.022175-3", False),
    ("344.03.022175-3", False),
    (COM_EMBARGOS, False),
    ("533.01.2003.022175-0", True),  # mesmo ano e sequencial, de outro foro
    ("583.00.2003.022175-0", True),
])
@responses.activate
def test_numero_antigo_do_proprio_pedido_nao_vira_vinculo(apenso, sai, tmp_path):
    antes, secao, depois = load_sample("tjsp", "cposg/show_com_incidentes.html").partition("Apensos / Vinculados")
    pagina = antes + secao + depois.replace("278/2016", apenso, 1)
    registrar_busca_do_cposg(COM_EMBARGOS, pagina)

    df = _no_segundo_grau(tmp_path, COM_EMBARGOS)

    apensos = df[df["relacao"] == "Apensos / Vinculados"]["processo_vinculado"].tolist()
    assert apensos == ([apenso] if sai else [])


@pytest.mark.parametrize("origem", ["583.00.2023.016674-0", "583.00.2023.016674-0/000000-000 (Principal)"])
@responses.activate
def test_recurso_que_cita_o_pedido_pelo_numero_antigo_do_foro_central_e_derivado(origem, tmp_path):
    pagina = trocar(load_sample("tjsp", "cposg/vinculos_agravo_2.html"), COM_DOIS_AGRAVOS, origem)
    _registrar_paginas(COM_DOIS_AGRAVOS, {CD_AGRAVO_2: pagina})

    df = _no_segundo_grau(tmp_path, COM_DOIS_AGRAVOS)

    assert _linhas(df, ["sentido", "processo_vinculado"]) == [["derivado", AGRAVO_2]]


@responses.activate
def test_embargos_de_um_agravo_nao_sao_recurso_direto_do_principal(tmp_path):
    """O "Processo Principal" dos embargos é o agravo, mesmo com o pedido em "Números de 1ª Instância"."""
    embargos = load_sample("tjsp", "cposg/show_incidente.html").replace(COM_EMBARGOS, AGRAVO_2)
    embargos = trocar(embargos, "344.01.2003.022175-3", COM_DOIS_AGRAVOS)
    _registrar_paginas(COM_DOIS_AGRAVOS, {
        CD_AGRAVO_2: load_sample("tjsp", "cposg/vinculos_agravo_2.html"), CD_EMBARGOS: embargos,
    })

    df = _no_segundo_grau(tmp_path, COM_DOIS_AGRAVOS)

    assert _linhas(df, ["sentido", "processo_vinculado", "id_vinculado"]) == [
        ["derivado", AGRAVO_2, CD_AGRAVO_2], ["relacionado", AGRAVO_2, CD_EMBARGOS],
    ]


@responses.activate
def test_incidente_que_a_busca_traz_sem_o_recurso_sai_pelo_codigo(tmp_path):
    _registrar_paginas(COM_EMBARGOS, {CD_EMBARGOS: load_sample("tjsp", "cposg/show_incidente.html")})

    df = _no_segundo_grau(tmp_path, COM_EMBARGOS)

    assert _linhas(df, DO_OUTRO) == [
        ["derivado", "recurso", COM_EMBARGOS, CD_EMBARGOS, "Embargos de Declaração Criminal", BUSCA, None],
    ]


@responses.activate
def test_embargos_do_agravo_pedido_nao_apontam_o_proprio_agravo(tmp_path):
    """A página dos embargos traz o número do agravo no cabeçalho e em "Processo Principal"."""
    embargos = load_sample("tjsp", "cposg/show_incidente.html").replace(COM_EMBARGOS, AGRAVO_2)
    embargos = trocar(embargos, "344.01.2003.022175-3", COM_DOIS_AGRAVOS)
    _registrar_paginas(AGRAVO_2, {
        CD_AGRAVO_2: load_sample("tjsp", "cposg/vinculos_agravo_2.html"), CD_EMBARGOS: embargos,
    })

    df = _no_segundo_grau(tmp_path, AGRAVO_2)

    assert _linhas(df, ["sentido", "processo_vinculado", "id_vinculado"]) == [
        ["principal", COM_DOIS_AGRAVOS, None],
        ["derivado", AGRAVO_2, CD_EMBARGOS],
    ]


@responses.activate
def test_processo_principal_de_outro_numero(tmp_path):
    """O recurso com CNJ próprio cujo "Processo Principal" é outro: o principal, com o código dele."""
    pagina = load_sample("tjsp", "cposg/show_incidente.html")
    pagina = trocar(pagina, f"Criminal ({COM_EMBARGOS})", f"Criminal ({AGRAVO_2})")
    _registrar_paginas(AGRAVO_2, {CD_EMBARGOS: pagina})

    df = _no_segundo_grau(tmp_path, AGRAVO_2)

    assert _linhas(df, ["sentido", "processo_vinculado", "id_vinculado", "relacao"])[0] == [
        "principal", COM_EMBARGOS, CD_APELACAO, "Processo Principal",
    ]


@responses.activate
def test_recurso_que_nao_cita_o_pedido_sai_relacionado(tmp_path):
    pagina = trocar(load_sample("tjsp", "cposg/vinculos_agravo_2.html"), COM_DOIS_AGRAVOS, SEM_INCIDENTES)
    _registrar_paginas(COM_DOIS_AGRAVOS, {CD_AGRAVO_2: pagina})

    df = _no_segundo_grau(tmp_path, COM_DOIS_AGRAVOS)

    assert _linhas(df, ["sentido", "processo_vinculado"]) == [["relacionado", AGRAVO_2]]


@pytest.mark.parametrize(("frase", "situacao"), [
    (None, "sem_vinculo"),
    ("Não há processos apensos", "nao_informado"),
    ("Não há números de 1ª instância", "nao_informado"),
    ("Não há subprocessos", "nao_informado"),
])
@responses.activate
def test_sem_vinculo_e_o_que_as_tres_secoes_declaram(frase, situacao, tmp_path):
    pagina = load_sample("tjsp", "cposg/vinculos_sem_nenhum.html")
    registrar_busca_do_cposg(ORIGINARIA, pagina if frase is None else trocar(pagina, frase, "Outro texto"))

    df = _no_segundo_grau(tmp_path, ORIGINARIA)

    assert _linhas(df, ["situacao", *DO_OUTRO, "motivo_falha"]) == [[situacao, *[None] * 8]]


@responses.activate
def test_sem_vinculo_do_primeiro_grau_nao_esconde_o_recurso_do_segundo(tmp_path):
    """Cada grau responde por si, na ordem dos números pedidos, sem aviso pelo que só um dos graus tem."""
    registrar_busca("tjsp", SEM_INCIDENTES, "cpopg/show_outros_assuntos.html")
    apelacao = load_sample("tjsp", "cposg/search_listagem.html").replace(CNJ, SEM_INCIDENTES)
    registrar_busca_do_cposg(SEM_INCIDENTES, apelacao)
    _fora_do_primeiro_grau(AGRAVO_2)
    registrar_busca_do_cposg(AGRAVO_2, load_sample("tjsp", "cposg/vinculos_agravo_2.html"))

    df = jus.scraper("tjsp", download_path=str(tmp_path)).vinculos([SEM_INCIDENTES, AGRAVO_2])

    assert _linhas(df, ["id_cnj", "fonte", "situacao", "processo_vinculado", "motivo_falha"]) == [
        [SEM_INCIDENTES, "cpopg", "sem_vinculo", None, None],
        [SEM_INCIDENTES, "cposg", "vinculado", SEM_INCIDENTES, None],
        [AGRAVO_2, "cpopg", "nao_informado", None, "nao_encontrado"],
        [AGRAVO_2, "cposg", "vinculado", COM_DOIS_AGRAVOS, None],
    ]


@pytest.mark.parametrize("com_retomada", [False, True])
@pytest.mark.parametrize("grau", ["cpopg", "cposg"])
@responses.activate
def test_falha_num_grau_mantem_as_linhas_do_outro(grau, com_retomada, tmp_path, mocker):
    """Com ``retomada``, a repetição consulta só o grau que falhou."""
    mocker.patch("time.sleep")
    pasta = tmp_path / "pasta" if com_retomada else None
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"))
    apelacao = load_sample("tjsp", "cposg/search_listagem.html")
    if grau == "cpopg":
        registrar_busca_do_cposg(CNJ, apelacao)
    else:
        registrar_busca("tjsp", CNJ)
        responses.add(responses.GET, f"{ESAJ}/cposg/open.do", body="")
    falha = responses.add(responses.GET, f"{ESAJ}/{grau}/search.do", body=requests.ConnectionError("fora do ar"))

    with pytest.warns(UserWarning, match=rf"^TJSPScraper\.vinculos: .*{CNJ} \({grau}\): conexao"):
        df = tjsp.vinculos(CNJ, retomada=pasta)

    falhou = [[grau, "nao_informado", "conexao"]]
    cumprimentos, recurso = [["cpopg", "vinculado", None]] * 2, [["cposg", "vinculado", None]]
    esperado = falhou + recurso if grau == "cpopg" else cumprimentos + falhou
    assert _linhas(df, ["fonte", "situacao", "motivo_falha"]) == esperado
    if not com_retomada:
        return

    responses.remove(falha)
    if grau == "cpopg":
        registrar_busca("tjsp", CNJ)
    else:
        registrar_busca_do_cposg(CNJ, apelacao)
    responses.calls.reset()

    df = tjsp.vinculos(CNJ, retomada=pasta)

    assert _linhas(df, ["fonte", "situacao", "motivo_falha"]) == cumprimentos + recurso
    assert df["id_vinculado"].tolist()[-1] == CD_PROCESSO
    assert rotas_enviadas() == (["search.do"] if grau == "cpopg" else ["open.do", "search.do"])


@responses.activate
def test_falha_igual_nos_dois_graus_sai_uma_vez_no_aviso(tmp_path):
    ausente = "9999999-99.2024.8.26.0001"
    _fora_do_primeiro_grau(ausente)
    registrar_busca_do_cposg(ausente, load_sample_bytes("tjsp", "cposg/search_sem_informacoes.html"))

    with pytest.warns(UserWarning, match=rf"^TJSPScraper\.vinculos: 1 .*{ausente}: nao_encontrado"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).vinculos(ausente)

    assert _linhas(df, ["fonte", "motivo_falha"]) == [["cpopg", "nao_encontrado"], ["cposg", "nao_encontrado"]]


@responses.activate
def test_pagina_que_o_parser_recusa_sai_ao_lado_da_lida(tmp_path, mocker):
    _registrar_paginas(COM_DOIS_AGRAVOS, {
        CD_AGRAVO_1: load_sample("tjsp", "cposg/vinculos_agravo_1.html"),
        CD_AGRAVO_2: load_sample("tjsp", "cposg/vinculos_agravo_2.html"),
    })
    _fora_do_primeiro_grau(COM_DOIS_AGRAVOS)
    mocker.patch(
        "juscraper.courts.tjsp.vinculos_cposg.cabecalho_da_pagina",
        side_effect=[AttributeError("página mudou"), mocker.DEFAULT], wraps=cabecalho_da_pagina,
    )

    with pytest.warns(UserWarning, match=rf"{COM_DOIS_AGRAVOS} \(cposg\): resposta_inesperada"):
        df = jus.scraper("tjsp", download_path=str(tmp_path)).vinculos(COM_DOIS_AGRAVOS)

    assert _linhas(df[df["fonte"] == "cposg"], ["situacao", "processo_vinculado", "motivo_falha"]) == [
        ["vinculado", AGRAVO_1, None], ["nao_informado", None, "resposta_inesperada"],
    ]


_VAZIA = pd.DataFrame(columns=["id_cnj", "fonte"])


@responses.activate
def test_coleta_que_para_no_segundo_grau_devolve_tambem_o_primeiro(tmp_path, mocker):
    registrar_busca("tjsp", CNJ)
    raspador = jus.scraper("tjsp", download_path=str(tmp_path))
    mocker.patch.object(
        raspador, "_vinculos_do_cposg", side_effect=ColetaParcialError("parou", resultado=_VAZIA, falhas=[]),
    )

    with pytest.raises(ColetaParcialError) as erro:
        raspador.vinculos(CNJ, retomada=tmp_path / "pasta")

    assert erro.value.resultado["fonte"].tolist() == ["cpopg", "cpopg"]


@responses.activate
def test_erro_inesperado_na_consulta_do_primeiro_grau_devolve_o_segundo(tmp_path, mocker):
    registrar_busca_do_cposg(CNJ, load_sample("tjsp", "cposg/search_listagem.html"))
    raspador = jus.scraper("tjsp", download_path=str(tmp_path))
    mocker.patch.object(raspador, "_vinculos_do_cpopg", side_effect=RuntimeError("erro inesperado"))

    with pytest.raises(ColetaParcialError, match=r"cpopg parou.*erro inesperado") as erro:
        raspador.vinculos(CNJ)

    assert erro.value.resultado["fonte"].tolist() == ["cposg"]


@responses.activate
def test_coleta_que_para_no_primeiro_grau_devolve_o_segundo_ja_gravado(tmp_path, mocker):
    registrar_busca("tjsp", CNJ)
    registrar_busca_do_cposg(CNJ, load_sample("tjsp", "cposg/search_listagem.html"))
    raspador = jus.scraper("tjsp", download_path=str(tmp_path / "download"))
    raspador.vinculos(CNJ, retomada=tmp_path / "pasta")
    mocker.patch.object(
        raspador, "_vinculos_do_cpopg", side_effect=ColetaParcialError("parou", resultado=_VAZIA, falhas=[]),
    )

    with pytest.raises(ColetaParcialError) as erro:
        raspador.vinculos(CNJ, retomada=tmp_path / "pasta")

    assert erro.value.resultado[["fonte", "processo_vinculado"]].values.tolist() == [["cposg", CNJ]]


@responses.activate
def test_pasta_de_outra_coleta_e_recusada_antes_dos_pedidos(tmp_path):
    registrar_busca("tjsp", CNJ)
    tjsp = jus.scraper("tjsp", download_path=str(tmp_path / "download"))
    tjsp.cpopg(CNJ, baixar_movimentacoes=False, retomada=tmp_path / "pasta")
    responses.calls.reset()

    with pytest.raises(PastaRecusadaError, match="subpastas 'cpopg' e 'cposg'"):
        tjsp.vinculos(CNJ, retomada=tmp_path / "pasta")

    assert not responses.calls
