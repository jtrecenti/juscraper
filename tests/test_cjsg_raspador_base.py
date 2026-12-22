"""O construtor e o ``cjsg_download`` comuns (``juscraper.courts._cjsg``) nos raspadores de TJBA, TJPB, TJPI e TJRN.

Sem requisição: a validação da entrada vem antes de qualquer pedido.
"""
import pytest

import juscraper as jus
from tests._helpers import assert_unknown_kwarg_raises, classe_da_sigla

SIGLAS = ["tjba", "tjpb", "tjpi", "tjrn"]
# Os que herdam o construtor de ``CjsgComDiretorioScraper`` (nível de log e pasta).
COM_DIRETORIO = ["tjpi", "tjrn"]


@pytest.mark.parametrize("sigla", SIGLAS)
def test_construtor_guarda_a_sigla_e_o_sleep_time(sigla):
    padrao = jus.scraper(sigla)
    ajustado = jus.scraper(sigla, sleep_time=0.25)

    assert padrao.tribunal_name == sigla.upper()
    assert (padrao.sleep_time, ajustado.sleep_time) == (1.0, 0.25)


@pytest.mark.parametrize("sigla", COM_DIRETORIO)
def test_construtor_com_diretorio_repassa_log_e_pasta(sigla, tmp_path):
    padrao = jus.scraper(sigla)
    ajustado = jus.scraper(sigla, verbose=1, download_path=str(tmp_path), sleep_time=0.25)

    assert padrao.verbose == 0
    assert (ajustado.verbose, ajustado.download_path, ajustado.sleep_time) == (1, str(tmp_path), 0.25)
    assert ajustado.tribunal_name == sigla.upper()


@pytest.mark.parametrize("sigla", COM_DIRETORIO)
@pytest.mark.parametrize(("metodo", "grau"), [("cpopg", "1º"), ("cposg", "2º")])
def test_consulta_processual_nao_implementada_diz_o_grau_e_o_tribunal(sigla, metodo, grau):
    with pytest.raises(
        NotImplementedError, match=f"^Consulta de processos de {grau} grau não implementada para {sigla.upper()}\\.$"
    ):
        getattr(jus.scraper(sigla), metodo)("0000000-00.0000.0.00.0000")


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
