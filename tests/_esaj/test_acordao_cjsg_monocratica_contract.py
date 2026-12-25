"""``baixar_acordaos`` com linhas de monocrática no TJSP, no TJCE e no TJMS (#1342).

O código da rota é um só (:mod:`juscraper.courts._esaj.acordao_cjsg`); o que
muda é a página real do cjsg, ``samples/cjsg/monocratica_single_page.html`` de
cada tribunal. O ``getArquivo.do`` recebe o ``cd_acordao`` da monocrática como o
do acórdão. Que o PDF é o da decisão da linha se confere ao vivo, no
``test_acordao_integration.py`` do TJSP e do TJMS.
"""

from pathlib import Path

import pytest
import responses
from responses.matchers import query_param_matcher

import juscraper as jus
from tests._helpers import PDF_FALSO, caminho_do_sample, params_enviados


@pytest.mark.parametrize("sigla", ["tjsp", "tjce", "tjms"])
@responses.activate
def test_baixar_acordaos_baixa_a_monocratica_pelo_cd_acordao_da_linha(sigla, tmp_path, mocker):
    mocker.patch("time.sleep")
    scraper = jus.scraper(sigla, download_path=str(tmp_path))
    cjsg = scraper.cjsg_parse(str(caminho_do_sample(sigla, "cjsg/monocratica_single_page.html"))).head(2)
    assert set(cjsg["tipo_decisao"]) == {"monocratica"}
    esperados = [
        {"cdAcordao": linha.cd_acordao, "cdForo": linha.cd_foro, "casChecked": "true"} for linha in cjsg.itertuples()
    ]
    for params in esperados:
        responses.add(
            responses.GET,
            f"{scraper.BASE_URL}cjsg/getArquivo.do",
            body=PDF_FALSO,
            content_type="application/pdf;charset=UTF-8",
            match=[query_param_matcher(params)],
        )

    saida = scraper.baixar_acordaos(cjsg)

    assert saida["motivo_falha"].tolist() == [None] * len(cjsg)
    assert [Path(caminho).name for caminho in saida["caminho_acordao"]] == [f"{cd}.pdf" for cd in cjsg["cd_acordao"]]
    assert [params_enviados(chamada.request) for chamada in responses.calls] == esperados
