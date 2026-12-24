"""``baixar_inteiros_teores`` do TSE com o DataFrame do ``cjsg``: a decisão sem PDF sai sem pedido (#1343)."""
from __future__ import annotations

import io
import json

import numpy as np
import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from juscraper.courts.tse.download import INTEIRO_TEOR_URL
from tests._helpers import load_sample, load_sample_bytes
from tests.tse._inteiro_teor_contract import PDF_PURO, TEXTO, _registrar

pytestmark = pytest.mark.usefixtures("pausas")

# As duas monocráticas da amostra do TRE-SP, sem PDF, e o acórdão, com PDF.
MONOCRATICAS, ACORDAO = [3660185, 3660186], 3660095
SEM_PDF = r"nao_encontrado: a busca marca a decisão como sem PDF \(temInteiroTeorPDF falso\)"


def _cjsg() -> pd.DataFrame:
    return jus.scraper("tse").cjsg_parse(json.loads(load_sample("tse", "cjsg/tre_sp.json"))["content"])


def _pedidos() -> list[str]:
    return [str(chamada.request.url).removeprefix(f"{INTEIRO_TEOR_URL}/") for chamada in responses.calls]


@responses.activate
def test_tabela_misturada_pede_so_a_decisao_com_pdf_e_guarda_as_colunas(tmp_path):
    _registrar(str(ACORDAO), PDF_PURO)
    cjsg = _cjsg().set_index(pd.Index([5, 6, 7]))

    with pytest.warns(UserWarning, match=rf"2 download\(s\).*{SEM_PDF}"):
        df = jus.scraper("tse").baixar_inteiros_teores(cjsg, tmp_path)

    assert _pedidos() == [str(ACORDAO)]
    assert df["codigo_decisao"].tolist() == [*MONOCRATICAS, ACORDAO]
    assert df["motivo_falha"].tolist() == ["nao_encontrado", "nao_encontrado", None]
    assert df["caminho_inteiro_teor"].tolist() == [None, None, str(tmp_path / "inteiro_teor" / f"{ACORDAO}.pdf")]
    pd.testing.assert_frame_equal(df[cjsg.columns], cjsg)
    assert "motivo_falha" not in cjsg.columns


@responses.activate
def test_so_decisoes_sem_pdf_nao_faz_pedido(tmp_path):
    cjsg = _cjsg().iloc[:2]

    with pytest.warns(UserWarning, match=SEM_PDF):
        df = jus.scraper("tse").baixar_inteiros_teores(cjsg, tmp_path)

    assert df["motivo_falha"].tolist() == ["nao_encontrado"] * 2
    assert not responses.calls


@responses.activate
@pytest.mark.parametrize("falso", ["false", "False", False, np.False_])
def test_marca_falsa_em_texto_ou_bool_dispensa_o_pedido(tmp_path, falso):
    tabela = pd.DataFrame({"codigo_decisao": [1], "temInteiroTeorPDF": pd.Series([falso], dtype=object)})

    with pytest.warns(UserWarning, match=SEM_PDF):
        jus.scraper("tse").baixar_inteiros_teores(tabela, tmp_path)

    assert not responses.calls


@responses.activate
@pytest.mark.parametrize("marca", ["true", True, None, float("nan"), pd.NA, ""])
def test_marca_verdadeira_ou_ausente_faz_o_pedido(tmp_path, marca):
    _registrar("2972172", PDF_PURO)
    tabela = pd.DataFrame({"codigo_decisao": [2972172], "temInteiroTeorPDF": pd.Series([marca], dtype=object)})

    df = jus.scraper("tse").baixar_inteiros_teores(tabela, tmp_path)

    assert _pedidos() == ["2972172"]
    assert df["motivo_falha"].tolist() == [None]


@responses.activate
def test_tabela_sem_a_marca_pede_todas(tmp_path):
    _registrar("2972172", PDF_PURO)

    jus.scraper("tse").baixar_inteiros_teores(pd.DataFrame({"codigo_decisao": [2972172]}), tmp_path)

    assert _pedidos() == ["2972172"]


@responses.activate
def test_tabela_que_voltou_de_csv_com_marca_vazia(tmp_path):
    """No CSV, ``"false"`` volta ``False``, e a célula vazia, ``NaN``: só a primeira dispensa o pedido."""
    _registrar("2972172", PDF_PURO)
    csv = "codigo_decisao,temInteiroTeorPDF\n3660185,false\n2972172,\n"

    with pytest.warns(UserWarning, match="3660185: nao_encontrado"):
        df = jus.scraper("tse").baixar_inteiros_teores(pd.read_csv(io.StringIO(csv)), tmp_path)

    assert _pedidos() == ["2972172"]
    assert df["motivo_falha"].tolist() == ["nao_encontrado", None]


@responses.activate
def test_lote_encerrado_pelas_recusas_nao_muda_o_motivo_das_decisoes_sem_pdf(tmp_path):
    """A decisão sem PDF não separa duas recusas seguidas, e a que vem depois do fim do lote não sai como recusa."""
    recusa = load_sample_bytes("tse", "inteiro_teor/excesso_requisicoes.txt")
    _registrar("1", recusa, TEXTO)
    _registrar("3", recusa, TEXTO)
    tabela = pd.DataFrame(
        {"codigo_decisao": [1, 2, 3, 4, 5], "temInteiroTeorPDF": ["true", "false", "true", "true", "false"]}
    )

    with pytest.warns(UserWarning, match="3 download"), pytest.warns(UserWarning, match=rf"2 download.*{SEM_PDF}"):
        df = jus.scraper("tse").baixar_inteiros_teores(tabela, tmp_path)

    limite = "limite_de_requisicoes"
    assert df["motivo_falha"].tolist() == [limite, "nao_encontrado", limite, limite, "nao_encontrado"]
    assert _pedidos() == ["1", "3"]


@responses.activate
def test_retomada_da_tabela_pede_so_a_que_falhou_por_motivo_passageiro(tmp_path):
    _registrar(str(ACORDAO), load_sample_bytes("tse", "inteiro_teor/excesso_requisicoes.txt"), TEXTO)
    tse, pasta = jus.scraper("tse"), tmp_path / "pasta"
    cjsg = _cjsg().set_index(pd.Index([5, 6, 7]))
    with pytest.warns(UserWarning, match="1 download"), pytest.warns(UserWarning, match=SEM_PDF):
        tse.baixar_inteiros_teores(cjsg, tmp_path, retomada=pasta)
    responses.reset()
    _registrar(str(ACORDAO), PDF_PURO)

    for _ in range(2):  # a segunda volta da pasta completa, sem pedido
        with pytest.warns(UserWarning, match=rf"2 download\(s\).*{SEM_PDF}"):
            df = tse.baixar_inteiros_teores(cjsg, tmp_path, retomada=pasta)

        assert _pedidos() == [str(ACORDAO)]
        assert df.index.tolist() == [0, 1, 2]
        assert df["codigo_decisao"].tolist() == [*MONOCRATICAS, ACORDAO]
        assert df["motivo_falha"].tolist() == ["nao_encontrado", "nao_encontrado", None]
        assert df["ementa"].tolist() == cjsg["ementa"].tolist()


@responses.activate
def test_retomada_so_com_decisoes_sem_pdf(tmp_path):
    with pytest.warns(UserWarning, match=SEM_PDF):
        df = jus.scraper("tse").baixar_inteiros_teores(_cjsg().iloc[:2], tmp_path, retomada=tmp_path / "pasta")

    assert df["motivo_falha"].tolist() == ["nao_encontrado"] * 2


@responses.activate
def test_retomada_com_a_marca_mudada_recusa_a_pasta(tmp_path):
    """A decisão que passa a ter PDF muda a lista de códigos: a pasta não devolve o ``nao_encontrado`` antigo."""
    _registrar(str(ACORDAO), PDF_PURO)
    tse, pasta = jus.scraper("tse"), tmp_path / "pasta"
    with pytest.warns(UserWarning, match=SEM_PDF):
        tse.baixar_inteiros_teores(_cjsg(), tmp_path, retomada=pasta)

    with pytest.raises(PastaRecusadaError):
        tse.baixar_inteiros_teores(_cjsg().assign(temInteiroTeorPDF="true"), tmp_path, retomada=pasta)


@responses.activate
def test_dataframe_vazio_volta_vazio_sem_pedido():
    vazio = jus.scraper("tse").cjsg_parse([])

    df = jus.scraper("tse").baixar_inteiros_teores(vazio)

    assert list(df.columns) == [*vazio.columns, "caminho_inteiro_teor", "motivo_falha"]
    assert df.empty
    assert not responses.calls


def test_inteiro_teor_da_monocratica_vai_ate_a_assinatura():
    df = _cjsg()

    assert df["tipo_decisao"].tolist() == ["Decisão monocrática", "Decisão monocrática", "Acórdão"]
    for texto, decisao in zip(df["inteiro_teor"][:2], df["decisao"][:2], strict=True):
        assert texto == decisao
        assert texto.startswith("TRIBUNAL REGIONAL ELEITORAL")
        assert texto.endswith("Juiz Eleitoral")
    assert pd.isna(df["inteiro_teor"][2])
    assert df["decisao"][2].startswith("Por maioria de votos, negaram provimento ao recurso")


@pytest.mark.parametrize(
    ("tipo", "preenche"),
    [("Decisão monocrática", True), ("Sentença", True), ("Resolução", False), ("Decisão sem resolução", False)],
)
def test_inteiro_teor_depende_do_tipo_e_nao_da_marca_de_pdf(tipo, preenche):
    """A decisão sem resolução 38261 não tem PDF, e ``decisao`` dela é só o resultado."""
    registro = json.loads(load_sample("tse", "cjsg/tre_sp.json"))["content"][0]

    linha = jus.scraper("tse").cjsg_parse([{**registro, "descricaoTipoDecisao": tipo}]).iloc[0]

    assert linha["temInteiroTeorPDF"] == "false"
    assert linha["inteiro_teor"] == (linha["decisao"] if preenche else None)
