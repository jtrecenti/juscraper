"""A pasta de ``retomada=`` e o laço comum com ela (``utils/pagination/retomada.py``).

As páginas são dicionários de mentira: ``{"pagina": n, "itens": [...]}``, e o
parse vira cada item numa linha. Os contratos por tribunal ficam em
``tests/<sigla>/test_cjsg_retomada_contract.py``.
"""
from __future__ import annotations

import json
import os
import pickle
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path, PureWindowsPath
from typing import Any

import pandas as pd
import pytest

from juscraper.core.exceptions import ColetaParcialError, PaginaInesperadaError, PastaRecusadaError
from juscraper.schemas import DiretorioMixin, PaginasMixin, RetomadaMixin
from juscraper.utils.pagination import (
    Contagem,
    PastaDeRetomada,
    Retomada,
    _identidade,
    _tabelas,
    baixar_com_retomada,
    baixar_paginas_pedidas,
    identidade_da_busca,
    identificar_selecao,
    selecao_de_paginas,
    tabela_da_retomada,
)
from juscraper.utils.pagination.chaves import LIMITE_DA_CHAVE, chave_canonica, chaves_das_listas
from juscraper.utils.pagination.retomada import FORMATO, INDICE, MANIFESTO, abrir_retomada, travar_pasta
from juscraper.utils.params import apply_input_pipeline_search
from tests._helpers import com_nota


def _da_pasta(pasta: PastaDeRetomada, ler: Callable[[list], pd.DataFrame]) -> pd.DataFrame:
    """A tabela da pasta da busca de teste (``TESTE.cjsg``), como o ``*_parse`` de um raspador a lê."""
    return tabela_da_retomada(pasta, ler, tribunal="TESTE", metodo="cjsg")


POR_PAGINA = 2


class _Entrada(PaginasMixin, RetomadaMixin, DiretorioMixin):
    pesquisa: str = "dano"


def _pagina(numero: int, total: int = 5) -> dict:
    inicio = (numero - 1) * POR_PAGINA
    itens = [f"doc{i}" for i in range(inicio, min(inicio + POR_PAGINA, total))]
    return {"pagina": numero, "total": total, "itens": itens}


def _parse(paginas: list[dict]) -> pd.DataFrame:
    linhas = [{"id": item, "pagina": p["pagina"], "data": date(2024, 1, 1) if item != "doc1" else pd.NaT}
              for p in paginas for item in p["itens"]]
    return pd.DataFrame(linhas, columns=["id", "pagina", "data"])


def _contagem(pagina: dict) -> Contagem:
    total = pagina["total"]
    return Contagem(n_pags=-(-total // POR_PAGINA), n_resultados=total)


def _itens(pagina: dict) -> tuple[int, list[str]]:
    return len(pagina["itens"]), pagina["itens"]


class _Portal:
    """O ``buscar`` de mentira: conta as páginas pedidas e falha nas de ``falhar``."""

    def __init__(self, total: int = 5, falhar: tuple[int, ...] = (), nota: str | None = None) -> None:
        self.total = total
        self.falhar = set(falhar)
        self.nota = nota
        self.pedidas: list[int] = []

    def __call__(self, pagina: int) -> dict:
        self.pedidas.append(pagina)
        if pagina in self.falhar:
            raise com_nota(ConnectionError(f"página {pagina}"), self.nota)
        return _pagina(pagina, self.total)


def _baixar(pasta, portal: _Portal, paginas=None, **extra) -> pd.DataFrame:
    """Baixa como o ``cjsg_download`` + ``cjsg_parse`` de um raspador: abre a pasta, roda o laço e lê a pasta."""
    inp = _Entrada(paginas=paginas, retomada=pasta, **extra)
    caminho = baixar_com_retomada(
        inp,
        tribunal="TESTE",
        metodo="cjsg",
        baixar=lambda retomada: baixar_paginas_pedidas(
            inp.paginas_normalizadas, portal, _contagem, tribunal="TESTE", ler_parcial=_parse, sleep_time=0,
            itens_da_pagina=_itens, retomada=retomada,
        ),
    )
    assert caminho == str(pasta)
    return _da_pasta(caminho, _parse)


def test_coleta_com_retomada_da_o_mesmo_resultado(tmp_path):
    portal = _Portal()
    df = _baixar(tmp_path / "coleta", portal)

    esperado = _parse([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(df, esperado)
    assert portal.pedidas == [1, 2, 3]
    assert repr(df.loc[1, "data"]) == "NaT"  # a data ausente volta NaT, como no parse, e não None


def test_interrupcao_e_retomada_sem_repetir_pagina(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    assert list(erro.value.resultado["id"]) == ["doc0", "doc1", "doc2", "doc3"]
    assert "mesma retomada=" in str(erro.value)

    portal = _Portal()
    df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 3]  # a página 1 de novo, só para ler o total de agora
    pd.testing.assert_frame_equal(df, _parse([_pagina(n) for n in (1, 2, 3)]))


def test_nota_da_falha_entra_na_mensagem(tmp_path):
    """A nota do erro da página sai na mensagem, que o ``{exc!r}`` não mostrava."""
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,), nota="Antes do 401, 2 download(s) falharam."))
    assert "a coleta parou (ConnectionError('página 3') Antes do 401, 2 download(s) falharam)" in str(erro.value)


def test_falha_da_primeira_requisicao_com_paginas_de_outra_sessao_e_coleta_parcial(tmp_path):
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    assert len(erro.value.resultado) == 4


def test_falha_sem_pagina_gravada_relanca_com_nota_da_pasta(tmp_path):
    with pytest.raises(ConnectionError) as erro:
        _baixar(tmp_path, _Portal(falhar=(1,)))
    assert any("mesma retomada=" in nota for nota in erro.value.__notes__)


def test_coleta_completa_nao_requisita(tmp_path):
    _baixar(tmp_path, _Portal())
    portal = _Portal()

    _baixar(tmp_path, portal)

    assert portal.pedidas == []


def test_parametros_diferentes_levantam_antes_de_requisitar(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=[1, 2])
    portal = _Portal()

    with pytest.raises(ValueError, match="paginas"):
        _baixar(tmp_path, portal, paginas=[1, 2, 3])
    with pytest.raises(ValueError, match="pesquisa"):
        _baixar(tmp_path, portal, paginas=[1, 2], pesquisa="outra")
    assert portal.pedidas == []


def test_selecao_equivalente_e_a_mesma_busca(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=2)
    portal = _Portal()

    _baixar(tmp_path, portal, paginas=range(1, 3))

    assert portal.pedidas == []


def test_ordem_pedida_e_preservada(tmp_path):
    df = _baixar(tmp_path, _Portal(), paginas=[3, 1])

    assert list(df["pagina"].drop_duplicates()) == [3, 1]


def test_total_que_muda_recomeca_com_aviso_sem_apagar_arquivos(tmp_path):
    """Com outro total, as páginas gravadas saem da leitura, e a busca é baixada de novo: a coleta é a de agora."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    arquivos = sorted(tmp_path.rglob("*.json.gz"))
    portal = _Portal(total=7)

    with pytest.warns(UserWarning, match=r"mudou de 5 para 7 .*As 2 página\(s\) gravadas .*saem do resultado"):
        df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 2, 3, 4]  # a 1 conta e é gravada de novo, e a 2 volta
    pd.testing.assert_frame_equal(df, _parse([_pagina(n, 7) for n in (1, 2, 3, 4)]))
    assert arquivos
    assert all(arquivo.exists() for arquivo in arquivos)
    portal = _Portal(total=7)
    pd.testing.assert_frame_equal(_baixar(tmp_path, portal), df)
    assert portal.pedidas == []  # completa pelos totais novos


def test_total_que_muda_com_a_pagina_que_repete_uma_gravada_nao_prende_a_retomada(tmp_path):
    """O item que saiu do portal desloca os seguintes: a página nova repetiria uma gravada, e toda sessão levantaria."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(total=7, falhar=(3,)))  # gravadas 1 (doc0, doc1) e 2 (doc2, doc3)

    class _SemODoc0(_Portal):
        def __call__(self, pagina: int) -> dict:
            self.pedidas.append(pagina)
            itens = [f"doc{i}" for i in range(1, 7)][(pagina - 1) * POR_PAGINA:pagina * POR_PAGINA]
            return {"pagina": pagina, "total": 6, "itens": itens}

    with pytest.warns(UserWarning, match="mudou de 7 para 6"):
        df = _baixar(tmp_path, _SemODoc0())

    assert df["id"].tolist() == [f"doc{i}" for i in range(1, 7)]


def test_parte_completa_com_a_pagina_1_avisa_do_total_novo_e_fica_como_estava(tmp_path):
    """O portal que abre a busca na página 1 lê o total também com a pasta completa; com outro, ela não recomeça.

    Como a janela completa da divisão: a coleta completa fica como a sessão que a concluiu, sem as páginas do
    total novo, que se misturariam às gravadas, e o total gravado fica, para a sessão seguinte avisar de novo.
    """
    def baixar(portal: _Portal) -> pd.DataFrame:
        inp = _Entrada(retomada=tmp_path)
        with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
            baixar_paginas_pedidas(None, portal, _contagem, tribunal="TESTE", ler_parcial=_parse, sleep_time=0,
                                   pagina_1=portal(1), itens_da_pagina=_itens, retomada=retomada)
        return _da_pasta(tmp_path, _parse)

    completa = baixar(_Portal())
    portal = _Portal(total=7)
    for _ in range(2):
        with pytest.warns(UserWarning, match=r"mudou de 5 para 7 .*está completa e fica como"):
            df = baixar(portal)
        pd.testing.assert_frame_equal(df, completa)
    assert portal.pedidas == [1, 1]  # só a página 1 de cada sessão, a que abre a busca


def test_queda_entre_o_descarte_e_os_totais_novos_recomeca_de_novo(tmp_path):
    """A linha que descarta vai antes dos totais novos: a queda entre os dois faz a sessão seguinte recomeçar."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.descartar()  # a sessão caiu logo depois do descarte, antes de gravar os totais novos
    portal = _Portal(total=7)

    df = _baixar(tmp_path, portal)  # sem página gravada, nada a descartar nem a avisar

    assert portal.pedidas == [1, 2, 3, 4]
    assert len(df) == 7


def test_pagina_nova_que_repete_uma_gravada_levanta(tmp_path):
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))

    class _Repete(_Portal):
        def __call__(self, pagina: int) -> dict:
            return {**_pagina(2), "pagina": pagina}

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Repete())
    assert isinstance(erro.value.__cause__, PaginaInesperadaError)


def test_linha_cortada_e_tabela_ausente_sao_pedidas_de_novo(tmp_path):
    _baixar(tmp_path, _Portal())
    indice = tmp_path / INDICE
    linhas = indice.read_text(encoding="utf-8").splitlines()
    indice.write_text("\n".join([*linhas[:-1], linhas[-1][:10]]) + "\n", encoding="utf-8")
    primeira = json.loads(linhas[0])
    (tmp_path / primeira["arquivo"]).unlink()
    portal = _Portal()

    df = _baixar(tmp_path, portal)

    assert sorted(portal.pedidas) == [1, 3]
    assert len(df) == 5


@pytest.mark.parametrize(
    ("primeira", "segunda"),
    [
        ("pdfs/", Path("pdfs")),
        (Path("pdfs"), "pdfs/"),
        ("./pdfs", "pdfs"),
        ("pdfs", Path("./pdfs/")),
        ("a//b/./c/", "a/b/c"),
    ],
)
def test_caminho_escrito_de_outro_jeito_e_a_mesma_busca(tmp_path, primeira, segunda):
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio=primeira)
    portal = _Portal()

    _baixar(pasta, portal, diretorio=segunda)

    assert portal.pedidas == []
    manifesto = json.loads((pasta / MANIFESTO).read_text(encoding="utf-8"))
    assert manifesto["identidade"]["busca"]["diretorio"] == Path(segunda).as_posix()


def test_caminho_relativo_e_absoluto_sao_buscas_diferentes(tmp_path):
    """O caminho não é resolvido: ``pdfs`` e ``/abs/pdfs`` são buscas diferentes."""
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio="pdfs")
    portal = _Portal()

    with pytest.raises(PastaRecusadaError, match="diretorio"):
        _baixar(pasta, portal, diretorio=tmp_path / "pdfs")
    assert portal.pedidas == []


@pytest.mark.parametrize("segunda", ["pdfs/", Path("pdfs"), "./pdfs"])
def test_manifesto_gravado_com_o_caminho_sem_normalizar_retoma(tmp_path, segunda):
    """A pasta gravada antes da normalização (``"pdfs/"`` no manifesto) retoma com a pasta escrita de outro jeito."""
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(total=7), paginas=[1, 2], diretorio="pdfs/")
    manifesto = json.loads((pasta / MANIFESTO).read_text(encoding="utf-8"))
    manifesto["identidade"]["busca"]["diretorio"] = "pdfs/"  # como a versão anterior gravava
    (pasta / MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")
    portal = _Portal(total=7)

    _baixar(pasta, portal, paginas=[1, 2], diretorio=segunda)

    assert portal.pedidas == []


def test_diretorio_vazio_nao_e_a_pasta_atual(tmp_path):
    """``diretorio=""`` é lido como ausente (``download_path``), e ``"."`` é a pasta atual: buscas diferentes."""
    pasta = tmp_path / "coleta"
    _baixar(pasta, _Portal(), diretorio="")

    with pytest.raises(PastaRecusadaError, match="diretorio"):
        _baixar(pasta, _Portal(), diretorio=".")


def test_caminho_do_windows_entra_com_barra_normal(monkeypatch):
    """A identidade não depende do sistema: no Windows, a barra invertida entra como ``/``, a do Linux."""
    monkeypatch.setattr(_identidade, "PurePath", PureWindowsPath)

    def normalizada(busca: dict[str, Any]) -> Any:
        return _identidade.normalizar_caminhos({"busca": busca}, {"diretorio"})["busca"]

    assert normalizada({"diretorio": "dados\\pdfs\\", "pesquisa": "a\\b"}) == {
        "diretorio": "dados/pdfs", "pesquisa": "a\\b",
    }
    assert normalizada({"diretorio": "dados/pdfs/"}) == {"diretorio": "dados/pdfs"}


def test_identidade_normaliza_so_o_campo_de_caminho():
    """O texto de outro campo (``pesquisa``) entra como veio: só o campo de caminho é normalizado."""
    busca = identidade_da_busca(
        _Entrada(pesquisa="dano/", diretorio="./pdfs/"), tribunal="TESTE", metodo="cjsg"
    )["busca"]

    assert (busca["pesquisa"], busca["diretorio"]) == ("dano/", "pdfs")


def test_pasta_com_outros_arquivos_levanta(tmp_path):
    (tmp_path / "outro.txt").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="não é de uma retomada"):
        _baixar(tmp_path, _Portal())
    assert [p.name for p in tmp_path.iterdir()] == ["outro.txt"]  # nem a trava fica


def test_pasta_em_uso_levanta(tmp_path):
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg"), pytest.raises(ValueError, match="em uso"):
        Retomada(tmp_path, identidade_da_busca(inp, tribunal="TESTE", metodo="cjsg"))


@pytest.mark.usefixtures("copia_da_trava")
def test_pasta_fechada_reabre_no_mesmo_processo_com_copia_da_trava_aberta(tmp_path):
    """Interrompida ou recusada, a pasta fechada reabre, mesmo com a cópia da trava que um filho de ``fork`` herda."""
    _baixar(tmp_path, _Portal(), paginas=[1])
    inp = _Entrada(paginas=[1], retomada=tmp_path)
    with pytest.raises(PastaRecusadaError, match="outra busca"):
        Retomada(tmp_path, identidade_da_busca(inp, tribunal="TESTE", metodo="cpopg"))
    with pytest.raises(KeyboardInterrupt), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg"):
        raise KeyboardInterrupt

    _baixar(tmp_path, _Portal(), paginas=[1])


@pytest.mark.usefixtures("copia_da_trava")
def test_filho_de_fork_que_fecha_a_trava_nao_solta_a_do_pai(tmp_path, monkeypatch):
    """No filho de ``fork`` (outro processo), fechar a trava herdada só fecha a cópia dele; a do pai continua."""
    trava = travar_pasta(tmp_path)
    with monkeypatch.context() as filho:
        filho.setattr(os, "getpid", lambda: -1)
        trava.close()

    with pytest.raises(PastaRecusadaError, match="em uso"):
        travar_pasta(tmp_path)


def test_versao_diferente_avisa(tmp_path):
    _baixar(tmp_path, _Portal(), paginas=[1])
    manifesto = json.loads((tmp_path / MANIFESTO).read_text(encoding="utf-8"))
    manifesto["juscraper"] = "0.0.1"
    (tmp_path / MANIFESTO).write_text(json.dumps(manifesto), encoding="utf-8")

    with pytest.warns(UserWarning, match="0.0.1"):
        _baixar(tmp_path, _Portal(), paginas=[1])


def test_sem_retomada_nada_muda():
    inp = _Entrada()
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is None
    brutos = baixar_paginas_pedidas(
        None, _Portal(), _contagem, tribunal="TESTE", ler_parcial=_parse, sleep_time=0, itens_da_pagina=_itens,
    )
    assert [p["pagina"] for p in brutos] == [1, 2, 3]


def test_pagina_1_aberta_antes_do_laco(tmp_path):
    """Com ``pagina_1`` (portal que abre a busca nela), a página 1 gravada não é regravada nem conferida de novo."""
    inp = _Entrada(retomada=tmp_path)
    for portal in (_Portal(falhar=(3,)), _Portal()):
        with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
            try:
                baixar_paginas_pedidas(
                    None, portal, _contagem, tribunal="TESTE", ler_parcial=_parse, sleep_time=0,
                    pagina_1=_pagina(1), itens_da_pagina=_itens, retomada=retomada,
                )
            except ColetaParcialError:
                assert portal.pedidas == [2, 3]
    assert portal.pedidas == [3]  # com pagina_1, o total já veio nela
    assert len(_da_pasta(tmp_path, _parse)) == 5


def test_tabela_da_retomada_sem_pagina_le_a_busca_vazia(tmp_path):
    df = _baixar(tmp_path, _Portal(total=0))
    pd.testing.assert_frame_equal(df, _parse([]))


def test_tabela_da_retomada_de_pasta_que_nao_e_retomada(tmp_path):
    with pytest.raises(ValueError, match="não é uma pasta de retomada"):
        _da_pasta(tmp_path, _parse)


@pytest.mark.parametrize(("tribunal", "metodo"), [("OUTRO", "cjsg"), ("TESTE", "cjpg")])
def test_tabela_da_retomada_recusa_a_pasta_de_outra_coleta_sem_apagar(tmp_path, tribunal, metodo):
    """A pasta de outro tribunal ou método levanta ``PastaRecusadaError`` antes de ler, e fica como estava."""
    _baixar(tmp_path, _Portal())
    antes = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    recusa = rf"guarda a coleta de TESTE\.cjsg, e esta leitura é a de {tribunal}\.{metodo}"
    with pytest.raises(PastaRecusadaError, match=recusa):
        tabela_da_retomada(tmp_path, _parse, tribunal=tribunal, metodo=metodo)
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == antes


@pytest.mark.parametrize("manifesto", ["{quebrado", json.dumps({"formato": FORMATO}), "[]"])
def test_tabela_da_retomada_recusa_o_manifesto_ilegivel(tmp_path, manifesto):
    (tmp_path / MANIFESTO).write_text(manifesto, encoding="utf-8")
    with pytest.raises(PastaRecusadaError, match="Manifesto de retomada corrompido"):
        _da_pasta(tmp_path, _parse)


def test_tabela_da_retomada_diz_que_o_formato_antigo_e_outro_formato(tmp_path):
    """O manifesto de outro formato pode não ter ``identidade``: a recusa diz o formato, não "corrompido"."""
    (tmp_path / MANIFESTO).write_text(json.dumps({"formato": FORMATO - 1, "identity": {}}), encoding="utf-8")
    with pytest.raises(PastaRecusadaError, match="é de outro formato de retomada"):
        _da_pasta(tmp_path, _parse)


@pytest.mark.parametrize(
    ("paginas", "esperado"),
    [(None, None), (3, {"inicio": 1, "fim": 4, "passo": 1}), (range(1, 4), {"inicio": 1, "fim": 4, "passo": 1}),
     ([3, 1, 3], [3, 1])],
)
def test_identificar_selecao(paginas, esperado):
    assert identificar_selecao(selecao_de_paginas(paginas)) == esperado


def test_coluna_de_tipos_mistos_volta_com_o_tipo_de_cada_valor(tmp_path):
    """O portal que mistura número e texto numa coluna (TJDFT, ``codigoClasseCnj``) não quebra a gravação."""
    def _parse_misto(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "classe": 198 if item.endswith(("0", "2", "4")) else "198", "nada": None}
                  for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "classe", "nada"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(
            None, _Portal(), _contagem, tribunal="TESTE", ler_parcial=_parse_misto, sleep_time=0,
            itens_da_pagina=_itens, retomada=retomada,
        )

    df = _da_pasta(tmp_path, _parse_misto)

    pd.testing.assert_frame_equal(df, _parse_misto([_pagina(n) for n in (1, 2, 3)]))
    assert list(df["classe"]) == [198, "198", 198, "198", 198]


def test_pagina_de_tipos_mistos_e_pagina_de_texto_se_juntam_sem_trocar_tipos(tmp_path):
    """A página de tipos mistos e a seguinte, só de texto, juntam-se sem que o texto vire número."""
    def _parse_misto(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "classe": 198 if item == "doc0" else "198"} for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "classe"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(
            None, _Portal(), _contagem, tribunal="TESTE", ler_parcial=_parse_misto, sleep_time=0,
            itens_da_pagina=_itens, retomada=retomada,
        )

    assert list(_da_pasta(tmp_path, _parse_misto)["classe"]) == [198, "198", "198", "198", "198"]


class _EntradaComData(PaginasMixin, RetomadaMixin):
    pesquisa: str = "dano"
    data_julgamento_inicio: str | None = None
    data_julgamento_fim: str | None = None


def _entrada_no_dia(pasta, dia: date, mocker, **datas) -> _EntradaComData:
    """A entrada como o pipeline de parâmetros a monta no ``dia``, com o ``*_fim`` aberto preenchido."""

    class _Relogio(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ARG003 - assinatura de datetime.now
            return datetime(dia.year, dia.month, dia.day, 12, tzinfo=UTC)

    mocker.patch("juscraper.utils.params.datetime", _Relogio)
    with pytest.warns(UserWarning, match="não foi informada"):
        return apply_input_pipeline_search(
            _EntradaComData, "teste", pesquisa="dano", paginas=None, kwargs={"retomada": pasta}, **datas
        )


def test_fim_aberto_retoma_em_outro_dia_com_o_fim_da_primeira_sessao(tmp_path, mocker):
    """A busca só com início ganha ``*_fim`` = hoje; no dia seguinte, a retomada repete o fim da primeira sessão."""
    inp = _entrada_no_dia(tmp_path, date(2026, 12, 1), mocker, data_julgamento_inicio="01/01/2020")
    assert inp.data_julgamento_fim == "01/12/2026"
    with pytest.raises(ColetaParcialError), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, _Portal(falhar=(3,)), _contagem, tribunal="TESTE", ler_parcial=_parse,
                               sleep_time=0, itens_da_pagina=_itens, retomada=retomada)

    inp = _entrada_no_dia(tmp_path, date(2026, 12, 2), mocker, data_julgamento_inicio="01/01/2020")
    assert inp.data_julgamento_fim == "01/12/2026"
    portal = _Portal()
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, portal, _contagem, tribunal="TESTE", ler_parcial=_parse, sleep_time=0,
                               itens_da_pagina=_itens, retomada=retomada)
    assert portal.pedidas == [1, 3]

    # O fim informado e diferente é outra busca.
    nova = _EntradaComData(retomada=tmp_path, data_julgamento_inicio="01/01/2020", data_julgamento_fim="02/12/2026")
    with pytest.raises(ValueError, match="data_julgamento_fim"), abrir_retomada(nova, tribunal="TESTE", metodo="cjsg"):
        pass


def test_pasta_sem_pagina_aceita_outra_busca(tmp_path):
    """A chamada que parou antes de baixar algo (argumento recusado, falha da 1ª página) não prende a pasta."""
    with pytest.raises(ConnectionError):
        _baixar(tmp_path, _Portal(falhar=(1,)), paginas=[1, 2])
    portal = _Portal()

    df = _baixar(tmp_path, portal, paginas=[1])

    assert portal.pedidas == [1]
    assert len(df) == 2


def test_coluna_de_listas_e_dicionarios_volta_como_era(tmp_path):
    def _parse_aninhado(paginas: list[dict]) -> pd.DataFrame:
        linhas = [{"id": item, "destinatarios": [{"nome": item}] if item != "doc1" else [{"nome": "x", "polo": "A"}]}
                  for p in paginas for item in p["itens"]]
        return pd.DataFrame(linhas, columns=["id", "destinatarios"])

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(None, _Portal(), _contagem, tribunal="TESTE", ler_parcial=_parse_aninhado,
                               sleep_time=0, itens_da_pagina=_itens, retomada=retomada)

    df = _da_pasta(tmp_path, _parse_aninhado)

    pd.testing.assert_frame_equal(df, _parse_aninhado([_pagina(n) for n in (1, 2, 3)]))
    assert df.loc[0, "destinatarios"] == [{"nome": "doc0"}]


def test_falha_ao_ler_a_pasta_nao_esconde_a_da_pagina(tmp_path, mocker):
    """A falha da página sobe no erro; a da leitura da pasta, só no acesso a ``.resultado``, com uma nota."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    mocker.patch.object(_tabelas, "juntar", side_effect=MemoryError("pasta grande"))

    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    assert isinstance(erro.value.__cause__, ConnectionError)
    assert "página 3" in str(erro.value.__cause__)
    with pytest.raises(MemoryError) as leitura:
        _ = erro.value.resultado
    assert any("não pôde ser lido" in nota for nota in leitura.value.__notes__)


def test_resultado_le_a_pasta_so_no_acesso(tmp_path, mocker):
    """O erro sobe sem ler as tabelas; o primeiro acesso a ``.resultado`` as lê, e os seguintes usam a leitura."""
    juntar = mocker.spy(_tabelas, "juntar")
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    juntar.assert_not_called()

    primeiro = erro.value.resultado
    assert erro.value.resultado is primeiro
    assert juntar.call_count == 1
    assert list(primeiro["id"]) == ["doc0", "doc1", "doc2", "doc3"]


def test_resultado_le_a_pasta_relativa_depois_de_mudar_de_diretorio(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ColetaParcialError) as erro:
        _baixar("coleta", _Portal(falhar=(3,)))
    (tmp_path / "outro").mkdir()
    monkeypatch.chdir(tmp_path / "outro")

    assert len(erro.value.resultado) == 4


def test_resultado_preguicoso_vai_no_pickle_e_aceita_ajuste(tmp_path):
    """O ajuste de quem relança o erro espera a leitura; o pickle lê a pasta antes e leva a tabela ajustada."""
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    erro.value.ajustar_resultado(lambda tabela: tabela.head(1))

    clone = pickle.loads(pickle.dumps(erro.value))

    assert list(clone.resultado["id"]) == ["doc0"]
    assert list(erro.value.resultado["id"]) == ["doc0"]
    assert str(clone) == str(erro.value)


def test_pickle_com_leitura_que_falha_leva_o_erro_e_relanca_no_acesso(tmp_path, mocker):
    """A falha da leitura não derruba o pickle: a cópia leva a mensagem e a causa, e o acesso relança a leitura."""
    mocker.patch.object(_tabelas, "juntar", side_effect=OSError("arquivo truncado"))
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))

    clone = pickle.loads(pickle.dumps(erro.value))

    assert str(clone) == str(erro.value)
    assert "página 3" in str(clone.__cause__)
    with pytest.raises(OSError, match="arquivo truncado"):
        _ = clone.resultado


def test_resultado_atribuido_sem_leitura_vai_no_pickle(tmp_path):
    with pytest.raises(ColetaParcialError) as erro:
        _baixar(tmp_path, _Portal(falhar=(3,)))
    erro.value.resultado = pd.DataFrame({"id": ["x"]})

    assert list(pickle.loads(pickle.dumps(erro.value)).resultado["id"]) == ["x"]


def test_total_que_encolheu_nao_prende_a_retomada(tmp_path):
    """Com o total menor, a página que faltava pode estar além do fim: a retomada lê o total na menor pedida."""
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(total=7, falhar=(4,)))  # 4 páginas; gravadas 1, 2 e 3

    portal = _Portal(total=4, falhar=(3, 4))  # agora 2 páginas: a 3 e a 4 nem existem
    with pytest.warns(UserWarning, match="mudou de 7 para 4"):
        df = _baixar(tmp_path, portal)

    assert portal.pedidas == [1, 2]  # outro total: a busca recomeça, só nas páginas de agora
    pd.testing.assert_frame_equal(df, _parse([_pagina(n, 4) for n in (1, 2)]))  # a 3 gravada sai da leitura


def test_pagina_1_fora_da_selecao_e_conferida(tmp_path):
    """Como no laço sem retomada, a página pedida que repete a ``pagina_1`` levanta."""
    class _Ignora(_Portal):
        def __call__(self, pagina: int) -> dict:
            return {**_pagina(1), "pagina": pagina}

    inp = _Entrada(retomada=tmp_path, paginas=[2])
    with pytest.raises(PaginaInesperadaError), abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        baixar_paginas_pedidas(inp.paginas_normalizadas, _Ignora(), _contagem, tribunal="TESTE",
                               ler_parcial=_parse, sleep_time=0, pagina_1=_pagina(1), itens_da_pagina=_itens,
                               retomada=retomada)


def test_linha_cortada_nao_engole_a_seguinte(tmp_path):
    with pytest.raises(ColetaParcialError):
        _baixar(tmp_path, _Portal(falhar=(3,)))
    indice = tmp_path / INDICE
    texto = indice.read_text(encoding="utf-8")
    indice.write_text(texto + texto.splitlines()[0][:10], encoding="utf-8")  # queda no meio de uma linha

    _baixar(tmp_path, _Portal())
    portal = _Portal()
    _baixar(tmp_path, portal)

    assert portal.pedidas == []


def _laco(retomada, portal: _Portal, parse=_parse) -> None:
    baixar_paginas_pedidas(
        None, portal, _contagem, tribunal="TESTE", ler_parcial=parse, sleep_time=0, itens_da_pagina=_itens,
        retomada=retomada,
    )


def test_partes_separam_paginas_e_totais_e_a_tabela_as_junta_na_ordem(tmp_path):
    """Cada parte (lista do índice, meio de tramitação) tem os seus totais e páginas; a pasta as junta na ordem."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        _laco(retomada.parte("Eletrônicos"), _Portal(total=3))
        fisicos = _Portal(total=5, falhar=(3,))
        with pytest.raises(ColetaParcialError) as erro:
            _laco(retomada.parte("Físicos"), fisicos)
        assert len(erro.value.resultado) == 3 + 4  # a pasta inteira: as duas partes
        assert retomada.parte("Eletrônicos").tem_itens()
        assert not retomada.parte("Outra").tem_itens()

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        eletronicos, fisicos = _Portal(total=3), _Portal(total=5)
        _laco(retomada.parte("Eletrônicos"), eletronicos)
        _laco(retomada.parte("Físicos"), fisicos)

    assert eletronicos.pedidas == []  # completa pelos totais da parte
    assert fisicos.pedidas == [1, 3]
    esperado = pd.concat([_parse([_pagina(n, 3) for n in (1, 2)]), _parse([_pagina(n) for n in (1, 2, 3)])])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado.reset_index(drop=True))
    assert {caminho.parent.name for caminho in tmp_path.rglob("*.json.gz")} == {"Eletronicos", "Fisicos"}


def test_total_e_listas_da_janela_valem_pelo_ultimo_registro(tmp_path):
    """A lista recontada e o índice relido com outra lista substituem o gravado, também na pasta reaberta."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.registrar_janela("j/b", 40)
        retomada.registrar_listas("j", ["a", "b"])
        retomada.registrar_janela("j/b", 70)
        retomada.registrar_listas("j", ["a", "b", "c"])
        retomada.registrar_listas("j", ["a", "b", "c"])  # igual: não grava de novo

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.total_da_janela("j/b") == 70
        assert retomada.listas("j") == ["a", "b", "c"]
    assert len((tmp_path / INDICE).read_text(encoding="utf-8").splitlines()) == 4


@pytest.mark.parametrize(
    ("primeira", "segunda", "esperado"),
    [(False, False, False), (True, False, True), (False, True, UserWarning), (True, True, True)],
)
def test_manter_divisao_fica_com_o_caminho_da_primeira_sessao(tmp_path, primeira, segunda, esperado):
    """A dividida segue dividida; a baixada sem divisão, com item gravado, recomeça dividida quando passa do teto."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        meio = retomada.parte("Físicos")
        assert meio.manter_divisao(dividir=primeira) is primeira
        meio.gravar(1, _parse([_pagina(1)]), (1, ["x"]), janela="2025-01-01_2025-01-31" if primeira else None)
        assert retomada.parte("Eletrônicos").manter_divisao(dividir=segunda) is segunda  # outra parte, outro caminho

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        if esperado is UserWarning:
            fisicos = retomada.parte("Físicos")
            fisicos.parte("lista").gravar(1, _parse([_pagina(2)]), (1, ["y"]))
            with pytest.warns(UserWarning, match=r"passou do teto .*As 2 página\(s\) gravadas .*dividida por data"):
                assert fisicos.manter_divisao(dividir=segunda) is True
            assert not fisicos.tem_itens()  # as do laço e as das listas dele saem; as de outra parte ficam
            assert retomada.parte("Eletrônicos").manter_divisao(dividir=True) is True
            assert fisicos.manter_divisao(dividir=False) is True  # agora, dividida
        else:
            assert retomada.parte("Físicos").manter_divisao(dividir=segunda) is esperado


def test_laco_sem_contagem_de_itens_que_passa_do_teto_tambem_sai_da_leitura(tmp_path):
    """A página gravada sem a contagem de itens (``lidos=None``) tem linhas: sai também ao passar à divisão."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.manter_divisao(dividir=False) is False
        retomada.gravar(1, _parse([_pagina(1)]), None)

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        with pytest.warns(UserWarning, match=r"As 1 página\(s\) gravadas"):
            assert retomada.manter_divisao(dividir=True) is True
    assert _da_pasta(tmp_path, _parse).empty


def test_manter_divisao_sem_item_gravado_troca_de_caminho(tmp_path):
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.manter_divisao(dividir=False) is False
        assert retomada.manter_divisao(dividir=True) is True
        assert retomada.manter_divisao(dividir=False) is True


def test_data_ausente_de_uma_pagina_volta_nat_ao_juntar(tmp_path):
    """A página sem a coluna de data (os eletrônicos do TJPE) volta com NaT nela, como no parse das páginas juntas."""
    def _parse_sem_data_na_2(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.drop(columns="data") if all(p["pagina"] == 2 for p in paginas) else df

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_sem_data_na_2)

    df = _da_pasta(tmp_path, _parse)

    assert [repr(valor) for valor in df["data"]] == ["datetime.date(2024, 1, 1)", "NaT", "NaT", "NaT",
                                                       "datetime.date(2024, 1, 1)"]


def test_coluna_datetime_em_segundos_volta_na_mesma_unidade(tmp_path):
    """A coluna ``datetime64[s]`` (o ``to_datetime`` do pandas 3) volta em segundos, e não em ns ou ms."""
    def _parse_com_hora(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.assign(hora=pd.Series(pd.to_datetime(["2025-01-15"] * len(df)), dtype="datetime64[s]"))

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_com_hora)

    esperado = _parse_com_hora([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado)


def test_coluna_datetime_com_fuso_volta_como_era(tmp_path):
    """A coluna com fuso volta com o fuso e a unidade dela."""
    def _parse_com_fuso(paginas: list[dict]) -> pd.DataFrame:
        df = _parse(paginas)
        return df.assign(hora=pd.to_datetime(["2025-01-15T10:00"] * len(df), utc=True))

    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        _laco(retomada, _Portal(), _parse_com_fuso)

    esperado = _parse_com_fuso([_pagina(n) for n in (1, 2, 3)])
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, _parse), esperado)


def test_chaves_das_listas_nao_dependem_da_ordem_entre_nomes_diferentes():
    """``"A/B"`` e ``"A_B"`` dão a mesma chave simples: o sufixo vem do nome, e a ordem do índice não as troca."""
    chaves = chaves_das_listas(["A/B", "A_B", "Outra"])
    trocadas = chaves_das_listas(["A_B", "A/B", "Outra"])

    assert len(set(chaves)) == 3
    assert chaves[:2] == trocadas[1::-1]
    assert chaves[2] == "Outra"
    assert chaves_das_listas(["", ""]) == ["_", "_-2"]  # nome igual: só a posição separa


def test_chave_longa_vira_o_resumo_estavel_dela():
    """Inteiro e texto curto ficam; o texto longo (o documento inteiro) vira o sha256 dele, e o resumo não muda."""
    documento = {"processo": "0001", "ementa": "x" * 5000}
    resumo = chave_canonica(tuple(sorted(documento.items())))

    assert chave_canonica(7) == 7
    assert chave_canonica(None) is None
    assert chave_canonica("a" * LIMITE_DA_CHAVE) == "a" * LIMITE_DA_CHAVE
    assert chave_canonica(("0001", "2024-01-01")) == '["0001", "2024-01-01"]'
    assert isinstance(resumo, str)
    assert resumo.startswith("sha256:")
    assert len(resumo) == 71
    assert chave_canonica(resumo) == resumo
    # A chave longa gravada como texto (a pasta de antes da regra) dá o mesmo resumo da chave nova.
    assert chave_canonica(json.dumps(tuple(sorted(documento.items())), ensure_ascii=False)) == resumo


def test_chave_longa_vai_para_o_indice_como_o_resumo_e_volta_igual(tmp_path):
    """``gravar`` não põe a chave longa no índice, nem a que chegou sem passar por ``chaves_canonicas``."""
    longa = "texto " * 1000
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.gravar(1, _parse([_pagina(1)]), (2, ["doc0", longa]))
        gravada = retomada.gravadas()[1]

    linhas = (tmp_path / INDICE).read_text(encoding="utf-8").splitlines()
    assert json.loads(linhas[-1])["chaves"] == ["doc0", chave_canonica(longa)]
    assert len(linhas[-1]) < 500
    assert gravada.chaves == ("doc0", chave_canonica(longa))


def test_pasta_recusada_no_meio_da_coleta_nao_vira_coleta_parcial(tmp_path):
    """A recusa da pasta (o caminho que mudou) sobe como veio: repetir a chamada não a resolve."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.gravar(1, _parse([_pagina(1)]), (2, ["doc0", "doc1"]))
        recusa = PastaRecusadaError("use outra pasta")
        assert retomada.coleta_parcial(recusa, lambda: _parse([])) is None
        assert retomada.coleta_parcial(ConnectionError("x"), lambda: _parse([])) is not None


def test_pasta_de_outro_formato_levanta(tmp_path):
    _baixar(tmp_path, _Portal())
    manifesto = json.loads((tmp_path / MANIFESTO).read_text(encoding="utf-8"))
    (tmp_path / MANIFESTO).write_text(json.dumps({**manifesto, "formato": 1}), encoding="utf-8")

    with pytest.raises(PastaRecusadaError, match="outro formato"):
        _baixar(tmp_path, _Portal())


def _tabela(*ids: str) -> pd.DataFrame:
    return pd.DataFrame({"id": list(ids)})


def _tabelas_gravadas(pasta) -> list[str]:
    return sorted(caminho.relative_to(pasta).as_posix() for caminho in pasta.rglob("*.json.gz"))


def test_descartar_tira_as_unidades_da_parte_da_leitura_sem_apagar_arquivos(tmp_path):
    """A tentativa que recomeça: as unidades gravadas antes saem do índice e da tabela, e as depois valem."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        janela = retomada.parte("2024-01-01_2024-01-31")
        janela.gravar(1, _tabela("a", "b"), (2, ["a", "b"]))
        janela.gravar(2, _tabela("c"), (1, ["c"]))
        retomada.gravar(1, _tabela("raiz"), (1, ["raiz"]))
        janela.registrar_janela("", 3)
        janela.concluir()
        assert janela.descartar() == 2
        assert janela.gravadas() == {}
        assert janela.descartar() == 0  # sem unidade gravada, não grava nada
        assert janela.total_da_janela("") == 3
        assert janela.concluida  # o total e a conclusão ficam
        arquivos = _tabelas_gravadas(tmp_path)
        janela.gravar(1, _tabela("x"), (1, ["x"]))

    assert _tabelas_gravadas(tmp_path) == arquivos  # nada apagado; a unidade nova grava por cima da de mesmo número
    linhas = [json.loads(linha) for linha in (tmp_path / INDICE).read_text(encoding="utf-8").splitlines()]
    assert linhas.count({"janela": "2024-01-01_2024-01-31", "descartar": True}) == 1
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert set(retomada.parte("2024-01-01_2024-01-31").gravadas()) == {1}
        assert set(retomada.gravadas()) == {1}  # a outra parte não muda
    # A janela apareceu antes da raiz no índice: a leitura segue a ordem das partes.
    pd.testing.assert_frame_equal(_da_pasta(tmp_path, lambda _: _tabela()), _tabela("x", "raiz"))


def test_trocar_total_esquece_na_pasta_os_totais_das_partes(tmp_path):
    """O total que mudou tira da leitura as unidades da janela e das partes dela, e esquece os totais das partes.

    O total esquecido fica gravado: na sessão seguinte a lista é contada de
    novo, também a de total 0, que estaria completa sem página alguma.
    """
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.registrar_janela("j", 3)
        retomada.registrar_janela("j/a", 2)
        retomada.registrar_janela("j/b", 0)
        retomada.gravar(1, _tabela("a"), (2, ["a"]), janela="j/a")  # como a divisão grava as listas
        retomada.gravar(1, _tabela("j"), (1, ["j"]), janela="j")
        assert retomada.trocar_total("j", 3, ["j/a", "j/b"]) == (3, 0)  # o mesmo total: nada muda
        assert retomada.total_da_janela("j/a") == 2
        assert retomada.trocar_total("j", 5, ["j/a", "j/b"]) == (3, 2)

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.total_da_janela("j") == 5
        assert retomada.total_da_janela("j/a") is None
        assert retomada.total_da_janela("j/b") is None
        assert retomada.gravadas("j") == {}
        assert retomada.gravadas("j/a") == {}
        assert retomada.trocar_total("k", 1) == (None, 0)  # a janela nova só grava o total
        assert retomada.total_da_janela("k") == 1


def test_descartar_com_queda_antes_da_linha_da_unidade_nova_pede_a_unidade_de_novo(tmp_path):
    """A unidade nova grava por cima do arquivo descartado; sem a linha dela, a retomada não lê o arquivo antigo."""
    inp = _Entrada(retomada=tmp_path)
    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        retomada.gravar(1, _tabela("velho"), (1, ["velho"]))
        assert retomada.descartar() == 1
        retomada.gravar(1, _tabela("novo"), (1, ["novo"]))
    # A queda entre os dois passos da unidade nova: o arquivo dela fica, a linha não.
    indice = tmp_path / INDICE
    linhas = indice.read_text(encoding="utf-8").splitlines()
    assert json.loads(linhas[-1])["chaves"] == ["novo"]
    indice.write_text("".join(f"{linha}\n" for linha in linhas[:-1]), encoding="utf-8")

    with abrir_retomada(inp, tribunal="TESTE", metodo="cjsg") as retomada:
        assert retomada is not None
        assert retomada.gravadas() == {}
    assert _da_pasta(tmp_path, lambda _: _tabela()).empty
