"""Contrato do ``numero_processo`` no cjsg do TJPR: o campo do formulário, a validação e o sistema novo."""
import warnings

import pytest
import responses

import juscraper as jus
from tests._helpers import corpo_form_enviado
from tests.fixtures.capture.tjpr import NUMEROS
from tests.tjpr._helpers import add_ementa_completa, add_home, add_search_page, corpo_da_busca

pytestmark = pytest.mark.usefixtures("pausas")

_DO_PROCESSO, _SEM_DECISAO = NUMEROS["do_processo"], NUMEROS["sem_decisao"]


@pytest.mark.parametrize("numero", [_DO_PROCESSO, _DO_PROCESSO.replace("-", "").replace(".", ""), f" {_DO_PROCESSO} "])
@responses.activate
def test_numero_vai_no_campo_processo(numero):
    """Só o acórdão do processo: o precedente da Corte IDH, que o portal junta a toda busca, sai."""
    add_home()
    add_search_page("", 1, "cjsg/numero_do_processo.html", numero_processo=_DO_PROCESSO)
    add_ementa_completa()

    df = jus.scraper("tjpr").cjsg("", numero_processo=numero)

    busca = next(c for c in responses.calls if c.request.method == "POST")
    assert corpo_form_enviado(busca.request) == corpo_da_busca(criterioPesquisa="", processo=_DO_PROCESSO)
    assert list(df["processo"]) == [_DO_PROCESSO]


@pytest.mark.parametrize("incluir_corte_idh", [False, True])
@responses.activate
def test_numero_do_sistema_novo_sem_decisao_avisa(incluir_corte_idh):
    """A linha da Corte IDH não é decisão do processo, e não cala o aviso."""
    add_home()
    add_search_page("", 1, "cjsg/numero_sem_decisao.html", numero_processo=_SEM_DECISAO)
    add_ementa_completa(cidh=True)

    with pytest.warns(UserWarning, match="sistema novo"):
        df = jus.scraper("tjpr").cjsg("", numero_processo=_SEM_DECISAO, incluir_corte_idh=incluir_corte_idh)

    assert df["processo"].notna().sum() == 0


@pytest.mark.parametrize("numero", ["0000001-00.2024.8.16.0000", "612345-6"])
@responses.activate
def test_numero_do_sistema_antigo_sem_decisao_nao_avisa(numero):
    add_home()
    add_search_page("", 1, "cjsg/numero_sem_decisao.html", numero_processo=numero)

    assert jus.scraper("tjpr").cjsg("", numero_processo=numero).empty


@pytest.mark.parametrize("numero", ["138114-2", "0433250-2", "138114-2/01"])
def test_numero_antigo_vai_como_veio(numero):
    entrada = jus.scraper("tjpr").INPUT_CJSG(pesquisa="", numero_processo=numero)

    assert entrada.numero_processo == numero


@pytest.mark.parametrize(
    "numero",
    ["", " ", "0002216-78.2021.8.16", "2216782021816000", "abc", "0002216-78.2021.8.16.0000x", "0002216", "000221678"],
)
def test_numero_incompleto_levanta_antes_do_pedido(numero):
    """O campo vazio traria a base inteira, e o número incompleto, zero, os dois sem erro."""
    with pytest.raises(ValueError, match="numero_processo inválido"):
        jus.scraper("tjpr").cjsg("", numero_processo=numero)


@pytest.mark.parametrize("sigla", ["tjpr", "tjmg"])
@pytest.mark.parametrize("termo", ["0002216-78.2021.8.16.0000", '"00022167820218160000"'])
def test_numero_no_termo_avisa_do_filtro(sigla, termo):
    """O falso vazio das duas buscas: o portal procura o termo no texto, e não no número do processo."""
    entrada = jus.scraper(sigla).INPUT_CJSG
    with pytest.warns(UserWarning, match="o termo da busca é um número de processo.*use numero_processo"):
        entrada.model_validate({"pesquisa": termo, **({"base": "acordaos"} if sigla == "tjmg" else {})})


@pytest.mark.parametrize("termo", ["dano moral 0002216-78.2021.8.16.0000", "dano moral", "2021", ""])
def test_outro_termo_nao_avisa(termo):
    with warnings.catch_warnings(record=True) as avisos:
        warnings.simplefilter("always")
        jus.scraper("tjpr").INPUT_CJSG(pesquisa=termo)

    assert avisos == []
