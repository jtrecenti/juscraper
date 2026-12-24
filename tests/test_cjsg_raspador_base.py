"""O ``cjsg_download`` comum (``juscraper.courts._cjsg``) nos raspadores de TJBA, TJPB, TJPI e TJRN.

A consulta processual não implementada (``sem_cpopg`` e ``sem_cposg``) vale para todo tribunal que a usa, e a
sigla guardada no construtor, para todo tribunal.

Sem requisição: a validação da entrada vem antes de qualquer pedido.
"""
import pytest

import juscraper as jus
from juscraper import _SCRAPERS
from juscraper.courts._cjsg import sem_cpopg, sem_cposg
from tests._helpers import assert_unknown_kwarg_raises, classe_da_sigla
from tests.schemas._registro import raspadores_tribunais

SIGLAS = ["tjba", "tjpb", "tjpi", "tjrn"]
# Os métodos que vêm de ``sem_cpopg`` e ``sem_cposg`` de ``juscraper.courts._cjsg``, em todo tribunal que os usa.
_SEM_OS_DOIS = (
    "tjdft", "tjes", "tjgo", "tjmt", "tjpa", "tjpb", "tjpi", "tjpr", "tjrj", "tjrn", "tjro", "tjrr", "tjrs", "tjsc",
    "tjto",
)
SEM_CONSULTA_PROCESSUAL = [
    *[(sigla, "cpopg", "1º") for sigla in (*_SEM_OS_DOIS, "tjmg")],
    *[(sigla, "cposg", "2º") for sigla in (*_SEM_OS_DOIS, "tjba", "tjpe")],
]


def _mesma_funcao(atributo: object, funcao: object) -> bool:
    """Pelo módulo e pelo nome: o pacote importado de novo nos testes cria outro objeto da mesma função."""
    chave = ("__module__", "__qualname__")
    return [getattr(atributo, nome, None) for nome in chave] == [getattr(funcao, nome) for nome in chave]


def test_lista_da_consulta_nao_implementada_e_a_dos_raspadores():
    """A lista literal acima é a dos raspadores que usam ``sem_cpopg`` e ``sem_cposg``: o tribunal novo entra nela."""
    usam = {
        (sigla, metodo, grau)
        for sigla in _SCRAPERS
        for metodo, funcao, grau in (("cpopg", sem_cpopg, "1º"), ("cposg", sem_cposg, "2º"))
        if _mesma_funcao(getattr(classe_da_sigla(sigla), metodo, None), funcao)
    }

    assert set(SEM_CONSULTA_PROCESSUAL) == usam


@pytest.mark.parametrize(("sigla", "metodo", "grau"), SEM_CONSULTA_PROCESSUAL)
def test_consulta_processual_nao_implementada_diz_o_grau_e_o_tribunal(sigla, metodo, grau):
    with pytest.raises(
        NotImplementedError, match=f"^Consulta de processos de {grau} grau não implementada para {sigla.upper()}\\.$"
    ):
        getattr(jus.scraper(sigla), metodo)("0000000-00.0000.0.00.0000")


@pytest.mark.parametrize("sigla", sorted(raspadores_tribunais()))
def test_tribunal_name_e_a_sigla(sigla):
    """A sigla que vai nas mensagens e nos avisos do tribunal."""
    assert jus.scraper(sigla).tribunal_name == sigla.upper()


@pytest.mark.parametrize("sigla", SIGLAS)
def test_cjsg_download_sem_pesquisa_levanta_typeerror(sigla):
    with pytest.raises(TypeError, match="É necessário fornecer o parâmetro 'pesquisa'"):
        jus.scraper(sigla).cjsg_download(None, paginas=1)


@pytest.mark.parametrize("sigla", SIGLAS)
def test_cjsg_download_com_filtro_desconhecido_nomeia_o_metodo(sigla):
    rotulo = f"{classe_da_sigla(sigla).__name__}.cjsg_download()"
    assert_unknown_kwarg_raises(
        jus.scraper(sigla).cjsg_download, "filtro_inexistente", "dano moral", rotulo=rotulo, paginas=1
    )
