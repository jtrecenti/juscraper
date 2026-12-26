"""``segundo_grau`` e ``turmas_recursais`` no ``cjsg`` do eSAJ: o pedido, a coluna e os nomes antigos (#1457)."""
from collections import Counter
from urllib.parse import parse_qs

import pandas as pd
import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._esaj.cjsg import BASES, add_get
from tests._helpers import chamadas_para, corpo_enviado, gravar_instancia_como_a_0_7_0, load_sample_bytes

#: O nome antigo da instância e o valor que equivale a desligar cada parâmetro novo.
NOMES_ANTIGOS: dict[str, tuple[str, dict[str, object]]] = {
    sigla: ("baixar_sg", {"turmas_recursais": True, "segundo_grau": False}) if sigla == "tjsp"
    else ("origem", {"turmas_recursais": "T", "segundo_grau": "R"})
    for sigla in BASES
}
ORIGEM_QUE_FICA = {"turmas_recursais": ["T"], "segundo_grau": ["R"]}
#: Quantas decisões de cada instância o ``duas_instancias.html`` traz. O TJAM e o TJCE não responderam em 26/12/2026.
DUAS_INSTANCIAS = {
    "tjac": {"segundo_grau": 13, "turma_recursal": 3},
    "tjal": {"segundo_grau": 17, "turma_recursal": 3},
    "tjms": {"segundo_grau": 17, "turma_recursal": 4},
    "tjsp": {"segundo_grau": 12, "turma_recursal": 3},
}

pytestmark = pytest.mark.usefixtures("pausas")


def _origens(numero: int = 0) -> list[str]:
    """Os valores de ``dados.origensSelecionadas`` do POST ``numero``, na ordem."""
    pedido = chamadas_para("resultadoCompleta.do")[numero]
    return parse_qs(corpo_enviado(pedido))["dados.origensSelecionadas"]


def _responder(sigla: str, sample: str = "cjsg/single_page.html") -> None:
    responses.add(responses.POST, f"{BASES[sigla]}/resultadoCompleta.do", body=b"")
    add_get(sigla, 1, sample)


@pytest.mark.parametrize("sigla", BASES)
@pytest.mark.parametrize(
    ("filtros", "origens"),
    [({}, ["T", "R"]), ({"turmas_recursais": False}, ["T"]), ({"segundo_grau": False}, ["R"])],
    ids=["padrao", "so-tribunal", "so-turmas"],
)
@responses.activate
def test_o_padrao_marca_as_duas_origens_na_mesma_busca(sigla, filtros, origens):
    _responder(sigla)

    jus.scraper(sigla).cjsg("dano moral", paginas=1, **filtros)

    assert _origens() == origens
    assert len(responses.calls) == 2


@pytest.mark.parametrize("sigla", DUAS_INSTANCIAS)
@responses.activate
def test_a_coluna_instancia_separa_as_decisoes_da_busca(sigla):
    _responder(sigla, "cjsg/duas_instancias.html")

    df = jus.scraper(sigla).cjsg("telefonia", paginas=1)

    assert Counter(df["instancia"]) == DUAS_INSTANCIAS[sigla]
    da_turma = df["orgao_julgador"].str.contains("Turma Recursal")
    assert (df["instancia"] == "turma_recursal").tolist() == da_turma.tolist()


@pytest.mark.parametrize("sigla", BASES)
@responses.activate
def test_as_duas_desligadas_sao_recusadas_antes_da_rede(sigla):
    with pytest.raises(ValidationError, match="segundo_grau e turmas_recursais não podem ser False ao mesmo tempo"):
        jus.scraper(sigla).cjsg("dano moral", segundo_grau=False, turmas_recursais=False)
    assert not responses.calls


@pytest.mark.parametrize("sigla", BASES)
@pytest.mark.parametrize("desligada", ORIGEM_QUE_FICA)
@responses.activate
def test_nome_antigo_faz_a_mesma_busca_com_um_aviso(sigla, desligada):
    nome, valores = NOMES_ANTIGOS[sigla]
    _responder(sigla)
    raspador = jus.scraper(sigla)

    with pytest.warns(DeprecationWarning, match=rf"{nome}=.* sai na 0\.9\.0: use {desligada}=False") as avisos:
        antes = raspador.cjsg("dano moral", paginas=1, **{nome: valores[desligada]})
    depois = raspador.cjsg("dano moral", paginas=1, **{desligada: False})

    # No TJSP, o aviso da cobertura do eproc sai junto.
    deprecados = [aviso for aviso in avisos if aviso.category is DeprecationWarning]
    assert [aviso.filename for aviso in deprecados] == [__file__]
    assert antes.equals(depois)
    assert _origens(0) == _origens(1) == ORIGEM_QUE_FICA[desligada]


@pytest.mark.parametrize("sigla", BASES)
@responses.activate
def test_nome_antigo_com_o_novo_e_recusado(sigla):
    nome, valores = NOMES_ANTIGOS[sigla]
    with pytest.raises(ValidationError, match=f"{nome} é o nome antigo .* não combina com turmas_recursais"):
        jus.scraper(sigla).cjsg("dano moral", turmas_recursais=True, **{nome: valores["segundo_grau"]})
    assert not responses.calls


@pytest.mark.parametrize("sigla", BASES)
@pytest.mark.parametrize("desligada", ORIGEM_QUE_FICA)
@responses.activate
def test_pasta_antiga_continua_a_mesma_busca_e_recusa_o_padrao_novo(sigla, desligada, tmp_path):
    """O padrão era só o tribunal até a 0.7.0: a pasta daquela época não se mistura com a busca nas duas instâncias."""
    nome, valores = NOMES_ANTIGOS[sigla]
    _responder(sigla)
    raspador = jus.scraper(sigla)
    raspador.cjsg("dano moral", paginas=1, retomada=tmp_path, **{desligada: False})
    gravar_instancia_como_a_0_7_0(tmp_path, nome=nome, valor=valores[desligada])
    responses.calls.reset()

    with pytest.raises(PastaRecusadaError, match=rf"parâmetros que diferem: {desligada} \(na pasta, False\)"):
        raspador.cjsg("dano moral", paginas=1, retomada=tmp_path)

    assert len(raspador.cjsg("dano moral", paginas=1, retomada=tmp_path, **{desligada: False}))
    assert not responses.calls


@responses.activate
def test_a_pagina_gravada_sem_a_coluna_ganha_a_instancia_pelo_foro(tmp_path, mocker):
    _responder("tjsp", "cjsg/duas_instancias.html")
    tjsp = jus.scraper("tjsp")
    sem_coluna = tjsp.cjsg("telefonia", paginas=1).drop(columns="instancia")
    mocker.patch("juscraper.courts._esaj.base.ler_pasta_do_esaj", return_value=sem_coluna)
    assert Counter(tjsp.cjsg_parse(tmp_path)["instancia"]) == DUAS_INSTANCIAS["tjsp"]


@responses.activate
def test_janelas_guardam_o_mesmo_codigo_em_foros_diferentes(mocker):
    raspador = jus.scraper("tjac")
    mocker.patch.object(raspador, "_cjsg_baixar", return_value="/dev/null")
    mocker.patch.object(raspador, "_cjsg_parse", side_effect=[
        pd.DataFrame({"cd_acordao": ["1", "2"], "cd_foro": ["0", "0"]}),
        pd.DataFrame({"cd_acordao": ["1", "2"], "cd_foro": ["9000", "0"]}),
    ])
    df = raspador.cjsg("dano", data_julgamento_inicio="01/01/2024", data_julgamento_fim="30/06/2025")
    assert df.values.tolist() == [["1", "0"], ["2", "0"], ["1", "9000"]]


def test_a_decisao_sem_o_codigo_do_foro_fica_sem_instancia(tmp_path):
    pagina = load_sample_bytes("tjsp", "cjsg/duas_instancias.html").replace(b"cdForo=", b"semForo=")
    (tmp_path / "cjsg_00001.html").write_bytes(pagina)
    df = jus.scraper("tjsp").cjsg_parse(tmp_path)
    assert len(df)
    assert df["instancia"].isna().all()
