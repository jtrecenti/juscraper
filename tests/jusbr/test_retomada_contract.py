"""Contrato da retomada no ``cpopg`` e no ``download_documents`` do JusBR (unidade ``item``).

No ``cpopg`` cada CNJ vai para a pasta como as suas linhas; no
``download_documents``, cada processo da base, com os documentos dele.
"""

from __future__ import annotations

import json

import pandas as pd
import pytest
import responses
from responses.matchers import query_param_matcher

from juscraper.aggregators.jusbr.linhas import linha_cpopg
from juscraper.common.cnj import format_cnj
from juscraper.core.exceptions import PastaRecusadaError
from tests._amostras_de_falha import levantar
from tests._helpers import gravar_meta_da_retomada, load_sample, meta_da_retomada
from tests.jusbr._raspador import PROCESSO_INEXISTENTE
from tests.jusbr._retomada_contract import (
    CNJ_1,
    CNJ_2,
    LIST_URL,
    TEXT_URL,
    linha_base,
    raspador_jusbr,
    registrar_texto,
    tabela_base,
)

pytestmark = pytest.mark.usefixtures("pausas")


@responses.activate
def test_documentos_interrompidos_retomam_pelo_processo(tmp_path) -> None:
    """A interrupção no 2º processo deixa o 1º na pasta; a retomada pede só o documento do 2º."""
    jusbr = raspador_jusbr()
    registrar_texto(CNJ_1, "uuid-1")
    registrar_texto(CNJ_2, "uuid-2", callback=levantar(KeyboardInterrupt()))
    pasta = tmp_path / "docs"
    with pytest.raises(KeyboardInterrupt):
        jusbr.download_documents(tabela_base(), retomada=pasta)

    responses.reset()
    registrar_texto(CNJ_2, "uuid-2")
    resultado = jusbr.download_documents(tabela_base(), retomada=pasta)
    assert [str(chamada.request.url).split("?")[0] for chamada in responses.calls] == [
        f"{TEXT_URL}/{CNJ_2}/documentos/uuid-2/texto"
    ]

    registrar_texto(CNJ_1, "uuid-1")
    sem_pasta = jusbr.download_documents(tabela_base())
    pd.testing.assert_frame_equal(resultado, sem_pasta, check_dtype=False)
    assert resultado["processo"].tolist() == [format_cnj(CNJ_1), format_cnj(CNJ_2)]


@responses.activate
def test_documentos_de_outra_base_sao_recusados(tmp_path) -> None:
    jusbr = raspador_jusbr()
    registrar_texto(CNJ_1, "uuid-1")
    registrar_texto(CNJ_2, "uuid-2")
    pasta = tmp_path / "docs"
    jusbr.download_documents(tabela_base(), retomada=pasta)
    responses.reset()

    with pytest.raises(PastaRecusadaError):
        jusbr.download_documents(tabela_base().iloc[::-1], retomada=pasta)
    assert not responses.calls


@responses.activate
def test_mesmos_processos_com_outros_documentos_sao_recusados(tmp_path) -> None:
    """O ``cpopg`` refeito com uma peça nova: seguir a pasta a deixaria de fora, como no PDPJ."""
    jusbr = raspador_jusbr()
    registrar_texto(CNJ_1, "uuid-1")
    pasta = tmp_path / "docs"
    jusbr.download_documents(pd.DataFrame([linha_base(CNJ_1, "uuid-1")]), retomada=pasta)

    with pytest.raises(PastaRecusadaError, match="documentos"):
        jusbr.download_documents(pd.DataFrame([linha_base(CNJ_1, "uuid-2")]), retomada=pasta)


@pytest.mark.parametrize("with_binary", [False, True])
@responses.activate
def test_pasta_da_0_7_0_so_com_a_tramitacao_atual_e_recusada(tmp_path, with_binary) -> None:
    """A 0.7.0 não gravava os documentos pedidos nem ``with_binary``: segui-la deixaria o 1º grau de fora (#1446)."""
    jusbr = raspador_jusbr()
    registrar_texto(CNJ_1, "uuid-1")
    registrar_texto(CNJ_2, "uuid-2")
    pasta = tmp_path / "docs"
    jusbr.download_documents(tabela_base(), retomada=pasta)
    identidade = meta_da_retomada(pasta, "identidade")
    del identidade["busca"]["with_binary"], identidade["busca"]["documentos"]
    gravar_meta_da_retomada(pasta, "identidade", identidade)
    responses.reset()

    with pytest.raises(PastaRecusadaError, match="documentos"):
        jusbr.download_documents(tabela_base(), retomada=pasta, with_binary=with_binary)
    assert not responses.calls


@pytest.mark.parametrize("com_passageira", [False, True])
@pytest.mark.parametrize(
    ("status", "mensagem", "motivo"),
    [
        (404, "Não foram encontrados registros", "nao_encontrado"),
        (400, "Filtro Id do Documento inválido", "entrada_invalida"),
    ],
)
@responses.activate
def test_falha_definitiva_so_sai_da_retomada_sem_falha_passageira_no_processo(
    tmp_path, status, mensagem, motivo, com_passageira
) -> None:
    """O processo com um documento que não vem não é pedido de novo, salvo se outro documento dele pode vir."""
    jusbr = raspador_jusbr()
    base = tabela_base().iloc[[0]]
    documentos = base.iloc[0]["detalhes"]["dadosBasicos"]["documentos"]
    documentos.append(
        {**documentos[0], "idDocumento": "uuid-2", "hrefTexto": f"/processos/{CNJ_1}/documentos/uuid-2/texto"}
    )
    responses.add(
        responses.GET, f"{TEXT_URL}/{CNJ_1}/documentos/uuid-1/texto", status=status,
        json={"code": status, "message": mensagem},
    )
    segundo = responses.add(
        responses.GET, f"{TEXT_URL}/{CNJ_1}/documentos/uuid-2/texto", body="texto",
        status=403 if com_passageira else 200,
    )
    pasta = tmp_path / "docs"
    with pytest.warns(UserWarning, match=motivo):
        jusbr.download_documents(base, retomada=pasta)
    feitos = len(responses.calls)

    responses.replace(responses.GET, segundo.url, body="texto")
    with pytest.warns(UserWarning, match=motivo):
        df = jusbr.download_documents(base, retomada=pasta)

    assert len(responses.calls) - feitos == (2 if com_passageira else 0)
    assert df["texto"].tolist() == [None, "texto"]


@responses.activate
def test_limite_conta_os_documentos_ja_gravados_do_processo(tmp_path) -> None:
    """O processo em linhas separadas não passa do limite quando a primeira parte dele já está na pasta."""
    jusbr = raspador_jusbr()
    base = pd.DataFrame([linha_base(CNJ_1, "uuid-1"), linha_base(CNJ_2, "uuid-2"), linha_base(CNJ_1, "uuid-3")])
    registrar_texto(CNJ_1, "uuid-1")
    registrar_texto(CNJ_2, "uuid-2", callback=levantar(KeyboardInterrupt()))
    pasta = tmp_path / "docs"
    with pytest.raises(KeyboardInterrupt):
        jusbr.download_documents(base, max_docs_per_process=1, retomada=pasta)
    responses.reset()
    registrar_texto(CNJ_2, "uuid-2")

    df = jusbr.download_documents(base, max_docs_per_process=1, retomada=pasta)

    assert df["processo"].tolist() == [format_cnj(CNJ_1), format_cnj(CNJ_2)]


def _registrar_listagem(conteudo: list[dict]) -> None:
    responses.add(
        responses.GET,
        LIST_URL,
        json={"total": len(conteudo), "numberOfElements": len(conteudo), "maxElementsSize": 1, "content": conteudo},
        match=[query_param_matcher({"numeroProcesso": CNJ_1})],
    )


@responses.activate
def test_cpopg_refeito_sem_o_processo_mantem_os_detalhes_gravados(tmp_path) -> None:
    """O CNJ com um detalhe gravado e outro de falha passageira, refeito sem o processo na listagem, fica como estava.

    Antes, a linha "Nao encontrado na lista inicial" substituía os detalhes gravados, e o CNJ não era mais pedido.
    """
    jusbr = raspador_jusbr()
    lista = json.loads(load_sample("jusbr", "cpopg/list_two_first.json"))["content"]
    numero = lista[0]["numeroProcesso"]
    outro = {**lista[0], "numeroProcesso": "99999999999999999999"}
    detalhes = load_sample("jusbr", "cpopg/list_two_first_details.json")
    _registrar_listagem([lista[0], outro])
    responses.add(responses.GET, f"{LIST_URL}{numero}", body=detalhes, content_type="application/json")
    responses.add(responses.GET, f"{LIST_URL}{outro['numeroProcesso']}", status=503)
    pasta = tmp_path / "cpopg"
    with pytest.warns(UserWarning, match="503"):
        gravada = jusbr.cpopg([CNJ_1], retomada=pasta)
    assert gravada["motivo_falha"].notna().tolist() == [False, True]

    responses.reset()
    _registrar_listagem([])
    # O aviso da linha gravada com falha passageira sai de novo, com o da consulta refeita.
    with pytest.warns(UserWarning, match="retry_esgotado_503"), pytest.warns(
        UserWarning, match=f"consulta refeita voltou sem os dados de 1 item.*{CNJ_1}: nao_encontrado"
    ):
        mantida = jusbr.cpopg([CNJ_1], retomada=pasta)
    assert len(responses.calls) == 1
    pd.testing.assert_frame_equal(mantida, gravada)

    responses.reset()
    _registrar_listagem([lista[0], outro])
    responses.add(responses.GET, f"{LIST_URL}{numero}", body=detalhes, content_type="application/json")
    responses.add(responses.GET, f"{LIST_URL}{outro['numeroProcesso']}", body=detalhes, content_type="application/json")
    recuperada = jusbr.cpopg([CNJ_1], retomada=pasta)
    assert recuperada["motivo_falha"].isna().all()
    assert len(recuperada) == 2


@responses.activate
def test_processo_ausente_da_pasta_da_0_7_0_sai_nao_encontrado(tmp_path, mocker) -> None:
    """A 0.7.0 gravava a ausência com ``motivo_falha`` ``None``; ela não é pedida de novo e sai com o motivo."""
    responses.add(responses.GET, LIST_URL, status=404, json=PROCESSO_INEXISTENTE)
    pasta = tmp_path / "cpopg"
    antiga = linha_cpopg(CNJ_1, "Nao encontrado na lista inicial")
    mocker.patch("juscraper.aggregators.jusbr.client.linha_nao_encontrada", return_value=antiga)
    with pytest.warns(UserWarning, match="nao_encontrado"):
        raspador_jusbr().cpopg([CNJ_1], retomada=pasta)
    responses.calls.reset()

    with pytest.warns(UserWarning, match="nao_encontrado"):
        df = raspador_jusbr().cpopg([CNJ_1], retomada=pasta)

    assert df["motivo_falha"].tolist() == ["nao_encontrado"]
    assert not responses.calls
