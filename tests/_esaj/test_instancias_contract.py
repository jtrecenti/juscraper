"""``segundo_grau`` e ``turmas_recursais`` no ``cjsg`` do eSAJ: o pedido, a coluna e os nomes antigos (#1457)."""
from collections import Counter
from typing import Any

import pytest
import responses
from pydantic import ValidationError

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._esaj.cjsg import BASES, add_get
from tests._helpers import corpo_enviado, gravar_meta_da_retomada, load_sample_bytes, meta_da_retomada

#: O nome antigo da instância, com o valor de cada uma: do tribunal e do Colégio Recursal.
NOMES_ANTIGOS: dict[str, tuple[str, object, object]] = {
    sigla: ("baixar_sg", True, False) if sigla == "tjsp" else ("origem", "T", "R") for sigla in BASES
}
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
    posts = [c.request for c in responses.calls if c.request.method == "POST"]
    pares = corpo_enviado(posts[numero]).split("&")
    return [par.partition("=")[2] for par in pares if par.startswith("dados.origensSelecionadas=")]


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
@pytest.mark.parametrize("do_tribunal", [True, False])
@responses.activate
def test_nome_antigo_faz_a_mesma_busca_com_um_aviso(sigla, do_tribunal):
    nome, tribunal, colegio = NOMES_ANTIGOS[sigla]
    novo = "turmas_recursais" if do_tribunal else "segundo_grau"
    _responder(sigla)
    raspador = jus.scraper(sigla)

    with pytest.warns(DeprecationWarning, match=rf"{nome}=.* sai na 0\.9\.0: use {novo}=False") as avisos:
        antes = raspador.cjsg("dano moral", paginas=1, **{nome: tribunal if do_tribunal else colegio})
    depois = raspador.cjsg("dano moral", paginas=1, **{novo: False})

    # No TJSP, o aviso da cobertura do eproc sai junto.
    deprecados = [aviso for aviso in avisos if aviso.category is DeprecationWarning]
    assert [aviso.filename for aviso in deprecados] == [__file__]
    assert antes.equals(depois)
    assert _origens(0) == _origens(1) == (["T"] if do_tribunal else ["R"])


@pytest.mark.parametrize("sigla", BASES)
@responses.activate
def test_nome_antigo_com_o_novo_e_recusado(sigla):
    nome, tribunal, _ = NOMES_ANTIGOS[sigla]
    with pytest.raises(ValidationError, match=f"{nome} é o nome antigo .* não combina com turmas_recursais"):
        jus.scraper(sigla).cjsg("dano moral", turmas_recursais=True, **{nome: tribunal})
    assert not responses.calls


def _pasta_da_0_7_0(sigla: str, pasta: Any, valor: object) -> None:
    """Uma coleta de uma página, com a busca gravada na pasta como a 0.7.0 a gravava: só o nome antigo."""
    _responder(sigla)
    nome, tribunal, _ = NOMES_ANTIGOS[sigla]
    desligada = "turmas_recursais" if valor == tribunal else "segundo_grau"
    jus.scraper(sigla).cjsg("dano moral", paginas=1, retomada=pasta, **{desligada: False})
    identidade = meta_da_retomada(pasta, "identidade")
    assert nome not in identidade["busca"]
    busca = {k: v for k, v in identidade["busca"].items() if k not in ("segundo_grau", "turmas_recursais")}
    gravar_meta_da_retomada(pasta, "identidade", {**identidade, "busca": {**busca, nome: valor}})
    responses.calls.reset()


@pytest.mark.parametrize("sigla", BASES)
@pytest.mark.parametrize("do_tribunal", [True, False])
@responses.activate
def test_pasta_antiga_continua_a_mesma_busca_e_recusa_o_padrao_novo(sigla, do_tribunal, tmp_path):
    """O padrão era só o tribunal até a 0.7.0: a pasta daquela época não se mistura com a busca nas duas instâncias."""
    _, tribunal, colegio = NOMES_ANTIGOS[sigla]
    desligada = "turmas_recursais" if do_tribunal else "segundo_grau"
    _pasta_da_0_7_0(sigla, tmp_path, tribunal if do_tribunal else colegio)
    raspador = jus.scraper(sigla)

    with pytest.raises(PastaRecusadaError, match=rf"parâmetros que diferem: {desligada} \(na pasta, False\)"):
        raspador.cjsg("dano moral", paginas=1, retomada=tmp_path)

    assert len(raspador.cjsg("dano moral", paginas=1, retomada=tmp_path, **{desligada: False}))
    assert not responses.calls


def test_a_decisao_sem_o_codigo_do_foro_fica_sem_instancia(tmp_path):
    pagina = load_sample_bytes("tjsp", "cjsg/duas_instancias.html").replace(b"cdForo=", b"semForo=")
    (tmp_path / "cjsg_00001.html").write_bytes(pagina)
    df = jus.scraper("tjsp").cjsg_parse(tmp_path)
    assert len(df)
    assert df["instancia"].isna().all()
