"""Contratos do texto inteiro das decisões do STF (#1337), com os samples sem corte ``inteiro_teor_completo_*``."""
from typing import Any

import pandas as pd
import pytest
import responses

import juscraper as jus
from juscraper.core.exceptions import PastaRecusadaError
from tests._helpers import gravar_meta_da_retomada, load_sample, meta_da_retomada
from tests.stf._collection_helpers import Source, add_sample, data_payloads, make_rows

pytestmark = pytest.mark.usefixtures("pausas")  # o relógio do intervalo parado, sem dormir

PESQUISA_DOS_ACORDAOS = "id:(sjur525122 OR sjur169061)"


def _acordaos() -> dict[str, dict[Any, Any]]:
    """As linhas da tabela, pelo ``id``."""
    add_sample(
        "inteiro_teor_completo_acordaos.json",
        pesquisa=PESQUISA_DOS_ACORDAOS,
        base="acordaos",
        tamanho_pagina=2,
        incluir_inteiro_teor=True,
    )
    df = jus.scraper("stf").listar_decisoes(
        PESQUISA_DOS_ACORDAOS, base="acordaos", paginas=1, tamanho_pagina=2
    )
    return {linha["id"]: linha for linha in df.to_dict("records")}


@responses.activate
def test_texto_do_acordao_vai_da_primeira_a_ultima_pagina():
    linha = _acordaos()["sjur525122"]
    texto = linha["inteiro_teor"]

    assert "inteiro_teor_texto" not in linha
    assert texto.startswith("Supremo Tribunal Federal\nEmenta e Acórdão\n")
    for pagina in range(1, 14):
        assert f"Inteiro Teor do Acórdão - Página {pagina} de 13" in texto
    partes = ["\nACÓRDÃO\n", "\nRELATÓRIO\n", "\nÉ o relatório.", "\nVOTO\n", "\nÉ como voto.", "\nEXTRATO DE ATA\n"]
    posicoes = [texto.index(parte) for parte in partes]
    assert posicoes == sorted(posicoes)
    assert texto.endswith("sob o código 038B-B897-B9A6-0954 e senha BA9A-3F6E-55DC-8C65")


@responses.activate
def test_texto_do_acordao_sai_sem_caractere_de_controle():
    r"""O ``\f`` entre as páginas do PDF, que o Excel recusa, vira quebra de linha."""
    texto = _acordaos()["sjur525122"]["inteiro_teor"]
    assert r"\f" in load_sample("stf", "listar_decisoes/inteiro_teor_completo_acordaos.json")
    assert not [letra for letra in texto if ord(letra) < 32 and letra not in "\n\t"]


def _acordaos_ficticios(count: int, **campos: Any) -> list[dict[str, Any]]:
    """Sem ``campos``, as linhas vêm sem o campo do texto."""
    linhas: list[dict[str, Any]] = make_rows(count)
    for linha in linhas:
        del linha["inteiro_teor_texto"]
        linha.update(campos)
    return linhas


@responses.activate
def test_outros_caracteres_de_controle_saem():
    Source(_acordaos_ficticios(1, inteiro_teor_texto="V\x0bO\x02TO\fFIM\x1f")).install()

    [texto] = jus.scraper("stf").listar_decisoes("x", base="acordaos")["inteiro_teor"]

    assert texto == "VOTO\nFIM"


@responses.activate
def test_texto_que_nao_e_texto_sai_vazio_com_aviso():
    Source(_acordaos_ficticios(1, inteiro_teor_texto=["VOTO"])).install()

    with pytest.warns(UserWarning, match="inteiro_teor_texto do registro doc-0 veio como list"):
        df = jus.scraper("stf").listar_decisoes("x", base="acordaos")
    assert df["inteiro_teor"].isna().all()


@pytest.mark.parametrize("com_retomada", [False, True])
@responses.activate
def test_api_que_deixa_de_mandar_o_campo_avisa_e_mantem_a_coluna(com_retomada, tmp_path):
    Source(_acordaos_ficticios(2)).install()

    with pytest.warns(UserWarning, match="não devolveu o campo inteiro_teor_texto"):
        df = jus.scraper("stf").listar_decisoes(
            "x", base="acordaos", retomada=tmp_path if com_retomada else None
        )
    assert list(df["inteiro_teor"].isna()) == [True, True]


@responses.activate
def test_acordao_antigo_sem_texto_no_indice_sai_none():
    linha = _acordaos()["sjur169061"]

    assert linha["processo"] == "ADI 1042"
    assert linha["inteiro_teor"] is None
    assert linha["ementa"]


@responses.activate
def test_decisao_texto_da_monocratica_e_a_decisao_inteira():
    pesquisa = "id:despacho1788313"
    add_sample("inteiro_teor_completo_monocratica.json", pesquisa=pesquisa, base="decisoes", tamanho_pagina=1)

    [texto] = jus.scraper("stf").listar_decisoes(
        pesquisa, base="decisoes", paginas=1, tamanho_pagina=1
    )["decisao_texto"]

    assert texto.startswith("DECISÃO\n")
    assert texto.endswith(
        "Brasília, 8 de junho de 2026.\n\nMinistro NUNES MARQUES\nRelator\nDocumento assinado digitalmente"
    )


@responses.activate
def test_sem_o_texto_ele_nao_e_pedido_nem_sai():
    source = Source(_acordaos_ficticios(1)).install()

    df = jus.scraper("stf").listar_decisoes("pejotização", base="acordaos", incluir_inteiro_teor=False)

    assert "inteiro_teor" not in df.columns
    assert not any("inteiro_teor_texto" in corpo["_source"] for corpo in source.payloads)


@responses.activate
def test_por_padrao_o_texto_e_pedido_em_toda_pagina():
    source = Source(_acordaos_ficticios(3, inteiro_teor_texto="VOTO")).install()

    df = jus.scraper("stf").listar_decisoes("x", base="acordaos", tamanho_pagina=2)

    paginas = data_payloads(source)
    assert len(paginas) == 2
    assert all(corpo["_source"].count("inteiro_teor_texto") == 1 for corpo in paginas)
    assert list(df["inteiro_teor"]) == ["VOTO"] * 3


@responses.activate
def test_busca_vazia_traz_a_coluna_salvo_sem_o_texto():
    Source([]).install()
    stf = jus.scraper("stf")

    assert "inteiro_teor" in stf.listar_decisoes("x", base="acordaos").columns
    assert "inteiro_teor" not in stf.listar_decisoes("x", base="acordaos", incluir_inteiro_teor=False).columns


@responses.activate
def test_monocraticas_nao_pedem_o_campo_com_nenhum_valor(tmp_path):
    """O parâmetro sem efeito também não separa as pastas de ``retomada``."""
    source = Source(make_rows(2, base="decisoes")).install()
    stf = jus.scraper("stf")
    busca = {"pesquisa": "x", "base": "decisoes", "retomada": tmp_path}

    df = stf.listar_decisoes(**busca)

    assert "inteiro_teor" not in df.columns
    assert not any("inteiro_teor_texto" in corpo["_source"] for corpo in source.payloads)
    responses.calls.reset()
    for valor in (True, False):
        pd.testing.assert_frame_equal(stf.listar_decisoes(incluir_inteiro_teor=valor, **busca), df)
    assert not responses.calls


@responses.activate
def test_retomada_guarda_o_texto_e_separa_as_duas_buscas(tmp_path):
    Source(_acordaos_ficticios(2, inteiro_teor_texto="VOTO")).install()
    stf = jus.scraper("stf")
    com_texto, sem_texto = tmp_path / "com", tmp_path / "sem"
    completa = stf.listar_decisoes("x", base="acordaos", retomada=com_texto)
    stf.listar_decisoes("x", base="acordaos", incluir_inteiro_teor=False, retomada=sem_texto)
    responses.calls.reset()

    relida = stf.listar_decisoes("x", base="acordaos", retomada=com_texto)

    pd.testing.assert_frame_equal(relida, completa)
    with pytest.raises(PastaRecusadaError, match="incluir_inteiro_teor"):
        stf.listar_decisoes("x", base="acordaos", retomada=sem_texto)
    assert not responses.calls


@pytest.mark.parametrize("base", ["decisoes", "acordaos"])
@responses.activate
def test_pasta_de_antes_do_texto_continua_sem_ele(base, tmp_path):
    """A pasta gravada sem ``incluir_inteiro_teor`` na identidade é a da busca sem o texto."""
    Source(make_rows(2, base=base)).install()
    stf = jus.scraper("stf")
    completa = stf.listar_decisoes("x", base=base, incluir_inteiro_teor=False, retomada=tmp_path)
    identidade = meta_da_retomada(tmp_path, "identidade")
    assert identidade["busca"].pop("incluir_inteiro_teor") is False
    gravar_meta_da_retomada(tmp_path, "identidade", identidade)
    responses.calls.reset()

    relida = stf.listar_decisoes("x", base=base, incluir_inteiro_teor=False, retomada=tmp_path)
    pd.testing.assert_frame_equal(relida, completa)
    if base == "decisoes":  # sem o parâmetro, que não muda nada nelas, é a mesma pasta
        pd.testing.assert_frame_equal(stf.listar_decisoes("x", base=base, retomada=tmp_path), completa)
    else:
        with pytest.raises(PastaRecusadaError, match="incluir_inteiro_teor"):
            stf.listar_decisoes("x", base=base, retomada=tmp_path)
    assert not responses.calls
